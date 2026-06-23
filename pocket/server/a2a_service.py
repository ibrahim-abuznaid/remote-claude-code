"""The deep A2A module: maps the agent-to-agent surface onto ``store`` +
``agent.manager`` (RunManager).

A remote Claude drives this box's Claude Code through four operations:

- ``open``  — create an ``source='a2a'`` conversation and get a ``session_id``.
- ``send``  — start a turn in the background (non-blocking) and return at once.
- ``poll``  — read incremental progress via an integer cursor over the run's
  event buffer; no duplicates across successive polls.
- ``ask``   — compose open+send+bounded-poll for the one-call common case.

All of the async / cursor / timeout / already-active logic lives here so the MCP
tools in ``a2a_mcp`` stay thin adapters. A2A runs reuse the SAME ``RunManager``,
so they pass through ``safety.py`` and ``store.add_audit`` exactly like Pocket
runs, and a completed run still fires the existing push notification (because an
A2A run has no WebSocket subscribers — see ``agent._execute``).

Unit-tested against a mocked ``manager`` + a temp ``store`` (the primary boundary).
"""
from __future__ import annotations

import asyncio
from typing import Optional

from . import config, projects, store
from .agent import manager  # the shared RunManager (mocked in unit tests)

# Canonical model allow-list, shared with the Pocket REST endpoint ``api_set_model``
# (app.ALLOWED_MODELS aliases this) so both paths validate identically.
# None / "" = account default.
ALLOWED_MODELS = {"opus", "sonnet", "haiku"}

# ``ask`` polls the run's event buffer every _POLL_INTERVAL seconds until the run
# leaves "running" or the (clamped) deadline passes. Patched small in tests.
_POLL_INTERVAL = 0.25

# Safety ceiling for ``ask(wait_seconds=...)`` so a single tool call can't hold a
# request open indefinitely (the caller falls back to ``poll`` past this).
_ASK_MAX_WAIT = 120


def _clamp_wait(wait_seconds: float) -> float:
    """Clamp a caller-supplied wait into ``[0, _ASK_MAX_WAIT]`` seconds."""
    try:
        w = float(wait_seconds)
    except (TypeError, ValueError):
        return _ASK_MAX_WAIT
    return max(0.0, min(w, float(_ASK_MAX_WAIT)))


def _resolve_project(project: Optional[str]) -> str:
    """Default to ``config.DEFAULT_PROJECT``; else accept only a known path."""
    if not project:
        return str(config.DEFAULT_PROJECT)
    known = {p["path"] for p in projects.list_projects()}
    if project not in known:
        raise ValueError(
            f"unknown project {project!r}; call list_projects first and pass one of its paths"
        )
    return project


def _validate_model(model: Optional[str]) -> Optional[str]:
    """Mirror ``api_set_model``: accept None/'' (account default) or a known id."""
    model = model or None
    if model is not None and model not in ALLOWED_MODELS:
        raise ValueError(f"invalid model {model!r}; choose one of {sorted(ALLOWED_MODELS)}")
    return model


def _require_conv(session_id: int) -> dict:
    conv = store.get_conversation(session_id)
    if not conv:
        raise ValueError(f"unknown session {session_id}")
    return conv


# --------------------------------------------------------------------------
# open
# --------------------------------------------------------------------------

def open(project: Optional[str] = None, title: Optional[str] = None,
         model: Optional[str] = None, caller: Optional[str] = None) -> dict:
    """Create a ``source='a2a'`` conversation. Returns ``{"session_id": int}``."""
    project_path = _resolve_project(project)
    model = _validate_model(model)
    session_id = store.create_conversation(
        project_path, title=title or "New chat", source="a2a", caller=caller,
    )
    if model:
        store.set_model(session_id, model)
    return {"session_id": session_id}


# --------------------------------------------------------------------------
# send
# --------------------------------------------------------------------------

def send(session_id: int, text: str) -> dict:
    """Start a turn in the background; return immediately.

    Mirrors the Pocket WebSocket pre-start steps (``ws_chat``): persist the user
    message, set the title on the first turn, then ``manager.start(...)`` with NO
    queue so the A2A run has no subscribers and the completion push fires.

    Guards against an already-active run: ``RunManager.start`` returns the existing
    Run (silently dropping a second prompt), so when a run is active we reject with
    ``{"status": "busy"}`` rather than persisting+dropping the text.
    """
    _require_conv(session_id)
    if manager.is_active(session_id):
        return {"status": "busy", "session_id": session_id}

    store.add_message(session_id, "user", text)
    conv = store.get_conversation(session_id)
    if conv and conv.get("title") in (None, "", "New chat") and text:
        store.set_title(session_id, text[:48])
    # No queue -> no subscribers -> agent._execute fires the completion push.
    manager.start(session_id, text, [], None)
    return {"status": "running"}


# --------------------------------------------------------------------------
# poll
# --------------------------------------------------------------------------

def _text_from_events(events: list[dict]) -> str:
    return "".join(e.get("delta", "") for e in events if e.get("type") == "text")


def poll(session_id: int, since: Optional[int] = None) -> dict:
    """Return progress since the cursor ``since`` (an index into ``run.events``).

    ``new_events`` = ``run.events[since or 0:]``; ``new_text`` = the concatenated
    deltas of the ``text`` events in that slice; ``cursor`` = ``len(run.events)``;
    ``done`` = the run is missing or no longer "running". The cursor guarantees no
    duplicate events across successive polls.

    Fallback when no in-memory run exists (e.g. the process restarted): report
    ``done:true`` with a status derived from the store, and — only on the first
    poll (``since`` 0/None) — surface the last persisted assistant message as
    ``new_text`` so the caller still gets the result.
    """
    conv = _require_conv(session_id)
    start = since or 0

    run = manager.get(session_id)
    if run is None:
        return _poll_fallback(session_id, conv, start)

    new_events = run.events[start:]
    return {
        "status": run.status,
        "new_text": _text_from_events(new_events),
        "new_events": new_events,
        "done": run.status != "running",
        "cursor": len(run.events),
    }


def _poll_fallback(session_id: int, conv: dict, start: int) -> dict:
    """No live run: derive a terminal result from the persisted transcript.

    Uses "done" as the default status (contrast with _derive_status which
    defaults to "idle"): here we know a run existed but its in-memory state
    was lost (e.g. process restart), so "done" is the safest terminal status.
    _derive_status uses "idle" for sessions that never had a run at all.
    """
    messages = store.get_messages(session_id)
    last_assistant = next(
        (m for m in reversed(messages) if m["role"] == "assistant"), None
    )
    status = "done"
    if last_assistant and isinstance(last_assistant.get("meta"), dict):
        status = last_assistant["meta"].get("status") or "done"
    # Only surface the persisted reply on a from-scratch poll; once the caller
    # holds a cursor (> 0) we report no new text (it already saw the result).
    # The cursor is the persisted-message count so a follow-up poll's ``since``
    # is non-zero and won't re-surface the reply.
    new_text = ""
    if start == 0 and last_assistant:
        new_text = last_assistant.get("content") or ""
    return {
        "status": status,
        "new_text": new_text,
        "new_events": [],
        "done": True,
        "cursor": len(messages),
    }


# --------------------------------------------------------------------------
# ask
# --------------------------------------------------------------------------

def _derive_status(session_id: int) -> str:
    """Derive the status string for a session consistently with poll/_poll_fallback.

    Priority:
    1. If a run is active in memory -> "running".
    2. Last persisted assistant message's ``meta["status"]`` if present.
    3. "idle" when there are no assistant messages at all (brand-new session).
    """
    if manager.is_active(session_id):
        return "running"
    messages = store.get_messages(session_id)
    last_assistant = next(
        (m for m in reversed(messages) if m["role"] == "assistant"), None
    )
    if last_assistant and isinstance(last_assistant.get("meta"), dict):
        return last_assistant["meta"].get("status") or "done"
    return "idle"


# --------------------------------------------------------------------------
# get_transcript
# --------------------------------------------------------------------------

def get_transcript(session_id: int) -> dict:
    """Return the full ordered message history for a session.

    Returns ``{"messages": [...]}``.  Each message has the same shape as
    ``store.get_messages`` (role, content, meta, created_at, …).
    Raises ``ValueError`` for an unknown session_id.
    """
    _require_conv(session_id)
    return {"messages": store.get_messages(session_id)}


# --------------------------------------------------------------------------
# list_sessions
# --------------------------------------------------------------------------

def list_sessions() -> dict:
    """Return all A2A sessions visible to this shared token.

    Returns ``{"sessions": [{id, title, project, status, updated_at}, ...]}``.
    Status is derived consistently with ``poll``/``_poll_fallback`` via
    ``_derive_status``.  In v1 a single token covers all A2A sessions.
    """
    convs = store.list_a2a_conversations()
    sessions = []
    for conv in convs:
        sessions.append({
            "id": conv["id"],
            "title": conv["title"],
            "project": conv["project_path"],
            "status": _derive_status(conv["id"]),
            "updated_at": conv["updated_at"],
        })
    return {"sessions": sessions}


# --------------------------------------------------------------------------
# stop
# --------------------------------------------------------------------------

async def stop(session_id: int) -> dict:
    """Interrupt an active run.

    Returns ``{"stopped": True}`` if the run was interrupted,
    ``{"stopped": False}`` if the session was idle or unknown (no raise).
    Delegates to ``manager.stop`` which calls ``client.interrupt()``.
    """
    conv = store.get_conversation(session_id)
    if not conv:
        return {"stopped": False}
    stopped = await manager.stop(session_id)
    return {"stopped": stopped}


async def ask(task: str, project: Optional[str] = None, model: Optional[str] = None,
              wait_seconds: float = 60) -> dict:
    """Compose open + send + a bounded poll loop for the one-call common case.

    If the run finishes within the (clamped) wait window, return
    ``{"session_id", "status": "done"|"error"|"stopped", "reply": <full text>}``.
    Otherwise return ``{"session_id", "status": "running"}`` so the caller can
    ``poll`` the same session to completion (its run keeps going in the background).
    """
    deadline = asyncio.get_running_loop().time() + _clamp_wait(wait_seconds)
    session_id = open(project=project, model=model, caller="ask")["session_id"]
    started = send(session_id, task)
    if started.get("status") == "busy":  # brand-new session -> shouldn't happen
        return {"session_id": session_id, "status": "running"}

    while True:
        run = manager.get(session_id)
        if run is not None and run.status != "running":
            return {
                "session_id": session_id,
                "status": run.status,
                "reply": _text_from_events(run.events),
            }
        if asyncio.get_running_loop().time() >= deadline:
            return {"session_id": session_id, "status": "running"}
        await asyncio.sleep(_POLL_INTERVAL)
