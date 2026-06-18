"""Assemble a Debug Snapshot: merge client-captured browser state with
server-side data (transcript, audit, journal tail, git commit) into a
self-contained folder Claude Code reads directly.

A snapshot must never raise on a sub-capture failure — each external read is
independently guarded and degrades to {"error": ...} so a partial bundle is
always written.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import time
import uuid
from typing import Any

from . import agent, config, store

# Lines whose content looks secret-bearing are dropped from the journal tail.
_SECRET_RE = re.compile(
    r"(token|secret|password|authorization|api[_-]?key|bearer|credential)",
    re.IGNORECASE,
)


def _scrub_journal(text: str) -> str:
    """Replace any line matching a secret-bearing pattern with a marker."""
    return "\n".join(
        "«scrubbed»" if _SECRET_RE.search(line) else line
        for line in text.splitlines()
    )


def _standalone_html(dom: str, env: dict, commit: Any) -> str:
    """Wrap the captured chat DOM into a self-contained, viewport-locked page.

    Inlines styles.css and rewrites the self-hosted font URLs to absolute
    file:// paths so the page renders correctly when opened off the filesystem.
    """
    try:
        css = (config.WEB_DIR / "styles.css").read_text()
        fonts_uri = (config.WEB_DIR / "fonts").as_uri()  # file:///.../web/fonts
        css = css.replace('url("/fonts/', f'url("{fonts_uri}/')
        css_block = f"<style>{css}</style>"
    except Exception as e:  # styles.css missing/unreadable
        css_block = f"<!-- styles.css unavailable: {e} -->"

    vw = env.get("viewportW") or 390
    sha = commit.get("commit", "?") if isinstance(commit, dict) else "?"
    note = (
        f"viewport {env.get('viewportW')}x{env.get('viewportH')} · "
        f"dpr {env.get('devicePixelRatio')} · commit {str(sha)[:8]} · "
        f"{env.get('userAgent', '')}"
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"{css_block}"
        "<style>body{margin:0;background:#cfc7ba}"
        ".snap-note{font:12px/1.4 monospace;padding:8px 12px;color:#333;"
        "background:#efe9df;white-space:pre-wrap;word-break:break-word}"
        f".snap-frame{{width:{int(vw)}px;max-width:100%;margin:0 auto;"
        "box-shadow:0 0 0 1px rgba(0,0,0,.15);background:var(--bg,#F4EFE7)}}"
        "</style></head><body>"
        f"<div class='snap-note'>Pocket Claude debug snapshot — {html.escape(note)}</div>"
        f"<div class='snap-frame'>{dom}</div>"
        "</body></html>"
    )


def _journal_tail(lines: int = 300) -> Any:
    """Last N lines of the service journal, secret-scrubbed. {error} on failure."""
    try:
        res = subprocess.run(
            ["journalctl", "--user", "-u", "claude-pocket.service",
             "-n", str(lines), "--no-pager"],
            capture_output=True, text=True, timeout=10,
        )
        return _scrub_journal(res.stdout or res.stderr)
    except Exception as e:  # journalctl absent (dev), timeout, permission
        return {"error": f"{type(e).__name__}: {e}"}


def _git_commit() -> Any:
    """Current repo commit + short status. {error} on rev-parse failure;
    {commit, status_error} if status fails after a good commit hash."""
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=config.REPO_ROOT,
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    try:
        status = subprocess.run(
            ["git", "status", "--short"], cwd=config.REPO_ROOT,
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        return {"commit": head, "status": status}
    except Exception as e:
        return {"commit": head, "status_error": f"{type(e).__name__}: {e}"}


def build_snapshot(conv_id: int, client: dict) -> dict:
    """Assemble + write a debug snapshot folder. Returns {folder, files, bytes}.

    A bundle is ALWAYS written even when sub-captures fail: failed store reads
    degrade to empty collections plus a ``store_error`` key; a failed
    ``is_active`` call degrades to ``{"error": ...}``; subprocess helpers
    (_git_commit, _journal_tail) handle their own failures internally.
    """
    client = client or {}
    server: dict = {"captured_at": time.time()}
    try:
        conv = store.get_conversation(conv_id)
        server["conversation"] = conv
        server["messages"] = store.get_messages(conv_id) if conv else []
        server["audit"] = store.list_audit(conv_id=conv_id) if conv else []
    except Exception as e:
        server.setdefault("conversation", None)
        server.setdefault("messages", [])
        server.setdefault("audit", [])
        server["store_error"] = f"{type(e).__name__}: {e}"
    try:
        server["run_active"] = agent.manager.is_active(conv_id)
    except Exception as e:
        server["run_active"] = {"error": f"{type(e).__name__}: {e}"}
    server["git"] = _git_commit()
    server["journal"] = _journal_tail()
    snapshot = {"client": client, "server": server}

    name = f"{int(time.time())}-conv{conv_id}-{uuid.uuid4().hex[:8]}"
    folder = config.DEBUG_DUMP_DIR / name
    folder.mkdir(parents=True, exist_ok=True)

    (folder / "snapshot.json").write_text(json.dumps(snapshot, indent=2, default=str))
    html = _standalone_html(client.get("dom") or "", client.get("env") or {}, server["git"])
    (folder / "snapshot.html").write_text(html)

    files = sorted(p.name for p in folder.iterdir())
    total = sum((folder / f).stat().st_size for f in files)
    return {"folder": name, "files": files, "bytes": total}
