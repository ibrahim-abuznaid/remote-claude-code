"""Store migration + helpers for A2A attribution (source / caller columns)."""
import sqlite3

import pytest

from server import config, store


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    yield
    store._conn = None


# ---------- schema / migration ----------

def test_fresh_init_has_source_and_caller_columns(db):
    cols = {r[1] for r in store._connect().execute(
        "PRAGMA table_info(conversations)").fetchall()}
    assert "source" in cols
    assert "caller" in cols


def test_migration_adds_columns_and_backfills_existing_rows(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy.db"
    raw = sqlite3.connect(legacy)
    raw.execute(
        """
        CREATE TABLE conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_path TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT 'New chat',
            claude_session_id TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    raw.execute(
        "INSERT INTO conversations(project_path,title,created_at,updated_at) VALUES(?,?,?,?)",
        ("/tmp/p", "old chat", 1.0, 1.0),
    )
    raw.commit()
    raw.close()

    monkeypatch.setattr(config, "DB_PATH", legacy)
    store._conn = None
    store.init()
    row = store.get_conversation(1)
    store._conn = None
    assert row is not None
    assert row["title"] == "old chat"
    # Existing rows backfill to 'pocket' via the column default; caller is null.
    assert row["source"] == "pocket"
    assert row["caller"] is None


# ---------- create_conversation: additive args ----------

def test_create_conversation_defaults_to_pocket_source(db):
    cid = store.create_conversation("/tmp/p", "t")
    row = store.get_conversation(cid)
    assert row["source"] == "pocket"
    assert row["caller"] is None


def test_create_conversation_with_a2a_source_and_caller(db):
    cid = store.create_conversation("/tmp/p", "t", source="a2a", caller="laptop")
    row = store.get_conversation(cid)
    assert row["source"] == "a2a"
    assert row["caller"] == "laptop"


# ---------- listing ----------

def test_list_a2a_conversations_filters_by_source(db):
    store.create_conversation("/tmp/p", "pocket one")
    a = store.create_conversation("/tmp/p", "a2a one", source="a2a")
    rows = store.list_a2a_conversations()
    assert [r["id"] for r in rows] == [a]


def test_list_conversations_source_filter(db):
    store.create_conversation("/tmp/p", "pocket one")
    store.create_conversation("/tmp/p", "a2a one", source="a2a")
    assert len(store.list_conversations()) == 2  # no filter -> all
    assert len(store.list_conversations(source="pocket")) == 1
    assert len(store.list_conversations(source="a2a")) == 1
