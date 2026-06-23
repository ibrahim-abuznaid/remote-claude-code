"""SQLite persistence: conversations, messages, audit log, push subs, settings.

Single-user, low-traffic — a module-level connection guarded by a lock with WAL
mode is plenty and keeps calls fast enough to run inline on the event loop.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any, Optional

from . import config

_lock = threading.Lock()
_conn: Optional[sqlite3.Connection] = None


def _connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
    return _conn


def init() -> None:
    with _lock:
        c = _connect()
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_path TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT 'New chat',
                claude_session_id TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                source TEXT NOT NULL DEFAULT 'pocket',
                caller TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                meta TEXT,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER,
                tool_name TEXT,
                tool_input TEXT,
                decision TEXT,
                reason TEXT,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS push_subs (
                endpoint TEXT PRIMARY KEY,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);
            CREATE INDEX IF NOT EXISTS idx_conv_project ON conversations(project_path);
            """
        )
        # Lightweight migration: existing DBs gain the per-conversation model
        # column. Kept out of CREATE TABLE so fresh + existing DBs converge here.
        cols = {r[1] for r in c.execute("PRAGMA table_info(conversations)").fetchall()}
        if "model" not in cols:
            c.execute("ALTER TABLE conversations ADD COLUMN model TEXT")
        # A2A attribution: who originated the conversation. Existing rows backfill
        # to 'pocket' via the column default; A2A sessions are created as 'a2a'.
        if "source" not in cols:
            c.execute("ALTER TABLE conversations ADD COLUMN source TEXT NOT NULL DEFAULT 'pocket'")
        if "caller" not in cols:
            c.execute("ALTER TABLE conversations ADD COLUMN caller TEXT")
        c.commit()


# --- conversations ---

def create_conversation(project_path: str, title: str = "New chat",
                         source: str = "pocket", caller: Optional[str] = None) -> int:
    now = time.time()
    with _lock:
        c = _connect()
        cur = c.execute(
            "INSERT INTO conversations(project_path,title,created_at,updated_at,source,caller) "
            "VALUES(?,?,?,?,?,?)",
            (project_path, title, now, now, source, caller),
        )
        c.commit()
        return cur.lastrowid


def list_conversations(project_path: Optional[str] = None,
                       source: Optional[str] = None) -> list[dict]:
    clauses, params = [], []
    if project_path:
        clauses.append("project_path=?")
        params.append(project_path)
    if source is not None:
        clauses.append("source=?")
        params.append(source)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with _lock:
        c = _connect()
        rows = c.execute(
            f"SELECT * FROM conversations{where} ORDER BY updated_at DESC", params
        ).fetchall()
        return [dict(r) for r in rows]


def list_a2a_conversations() -> list[dict]:
    """Conversations originated by remote A2A callers (source='a2a')."""
    return list_conversations(source="a2a")


def get_conversation(conv_id: int) -> Optional[dict]:
    with _lock:
        c = _connect()
        row = c.execute("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
        return dict(row) if row else None


def set_session_id(conv_id: int, session_id: str) -> None:
    with _lock:
        c = _connect()
        c.execute(
            "UPDATE conversations SET claude_session_id=?, updated_at=? WHERE id=?",
            (session_id, time.time(), conv_id),
        )
        c.commit()


def set_title(conv_id: int, title: str) -> None:
    with _lock:
        c = _connect()
        c.execute("UPDATE conversations SET title=? WHERE id=?", (title, conv_id))
        c.commit()


def set_model(conv_id: int, model: Optional[str]) -> None:
    with _lock:
        c = _connect()
        c.execute("UPDATE conversations SET model=? WHERE id=?", (model, conv_id))
        c.commit()


def touch(conv_id: int) -> None:
    with _lock:
        c = _connect()
        c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (time.time(), conv_id))
        c.commit()


def delete_conversation(conv_id: int) -> None:
    with _lock:
        c = _connect()
        c.execute("DELETE FROM conversations WHERE id=?", (conv_id,))
        c.commit()


# --- messages ---

def add_message(conv_id: int, role: str, content: str, meta: Optional[dict] = None) -> int:
    with _lock:
        c = _connect()
        cur = c.execute(
            "INSERT INTO messages(conversation_id,role,content,meta,created_at) VALUES(?,?,?,?,?)",
            (conv_id, role, content, json.dumps(meta) if meta else None, time.time()),
        )
        c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (time.time(), conv_id))
        c.commit()
        return cur.lastrowid


def get_messages(conv_id: int) -> list[dict]:
    with _lock:
        c = _connect()
        rows = c.execute(
            "SELECT * FROM messages WHERE conversation_id=? ORDER BY id ASC", (conv_id,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["meta"] = json.loads(d["meta"]) if d["meta"] else None
        out.append(d)
    return out


# --- search ---

def _snippet(content: str, query: str, span: int = 120) -> str:
    """~span chars of context around the first case-insensitive match (whole
    string if shorter). Adds … ellipses when truncated."""
    if len(content) <= span:
        return content
    pos = content.lower().find(query.lower())
    if pos < 0:
        return content[:span] + "…"
    half = span // 2
    start = max(0, pos - half)
    end = min(len(content), pos + len(query) + half)
    snip = content[start:end]
    if start > 0:
        snip = "…" + snip
    if end < len(content):
        snip = snip + "…"
    return snip


def search_messages(query: str, limit: int = 40) -> list[dict]:
    """Case-insensitive substring search over message content across ALL
    conversations. Blank query -> []. Most-recent message first (ORDER BY m.id DESC).
    Each result dict: {message_id, conversation_id, role, created_at, title,
    project_path, snippet}.  (do NOT include the full content)"""
    query = query.strip()
    if not query:
        return []
    # Escape LIKE metacharacters so a query containing % or _ matches them
    # literally (otherwise "100%" would match everything via the trailing %).
    esc_q = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    with _lock:
        c = _connect()
        rows = c.execute(
            r"""
            SELECT m.id AS message_id, m.conversation_id AS conversation_id,
                   m.role AS role, m.content AS content, m.created_at AS created_at,
                   conv.title AS title, conv.project_path AS project_path
            FROM messages m
            JOIN conversations conv ON conv.id = m.conversation_id
            WHERE m.content LIKE ? ESCAPE '\' COLLATE NOCASE
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (f"%{esc_q}%", limit),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        content = d.pop("content")
        d["snippet"] = _snippet(content, query)
        out.append(d)
    return out


# --- audit ---

def add_audit(conv_id: Optional[int], tool_name: str, tool_input: Any, decision: str, reason: str = "") -> None:
    with _lock:
        c = _connect()
        c.execute(
            "INSERT INTO audit(conversation_id,tool_name,tool_input,decision,reason,created_at) VALUES(?,?,?,?,?,?)",
            (conv_id, tool_name, json.dumps(tool_input)[:4000], decision, reason, time.time()),
        )
        c.commit()


def list_audit(limit: int = 200, conv_id: Optional[int] = None) -> list[dict]:
    with _lock:
        c = _connect()
        if conv_id is not None:
            rows = c.execute(
                "SELECT * FROM audit WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                (conv_id, limit),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]


# --- push subscriptions ---

def save_subscription(endpoint: str, p256dh: str, auth: str) -> None:
    with _lock:
        c = _connect()
        c.execute(
            "INSERT OR REPLACE INTO push_subs(endpoint,p256dh,auth,created_at) VALUES(?,?,?,?)",
            (endpoint, p256dh, auth, time.time()),
        )
        c.commit()


def list_subscriptions() -> list[dict]:
    with _lock:
        c = _connect()
        return [dict(r) for r in c.execute("SELECT * FROM push_subs").fetchall()]


def delete_subscription(endpoint: str) -> None:
    with _lock:
        c = _connect()
        c.execute("DELETE FROM push_subs WHERE endpoint=?", (endpoint,))
        c.commit()


# --- settings ---

def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    with _lock:
        c = _connect()
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with _lock:
        c = _connect()
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))
        c.commit()
