"""Unit tests for the deep ``a2a_service`` module.

The primary test boundary: ``a2a_service`` is exercised against a MOCKED
``agent.manager`` (a fake with ``start`` / ``is_active`` / ``get`` and a Run-like
object whose ``events`` / ``status`` the test controls) + a temp ``store``. No real
Claude run, no network — pure cursor / timeout / state logic.
"""
import asyncio

import pytest

from server import a2a_service, config, projects, store


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------

class FakeRun:
    """Stand-in for agent.Run: a controllable event buffer + status."""

    def __init__(self, conv_id):
        self.conv_id = conv_id
        self.status = "running"
        self.events = []

    def feed_text(self, text):
        self.events.append({"type": "text", "delta": text})

    def feed(self, ev):
        self.events.append(ev)

    def finish(self, status="done"):
        self.status = status
        self.events.append({"type": "status", "state": status})
        self.events.append({"type": "done"})


class FakeManager:
    """Stand-in for RunManager. Records start() calls; never spawns tasks."""

    def __init__(self):
        self.runs = {}
        self.start_calls = []

    def is_active(self, conv_id):
        r = self.runs.get(conv_id)
        return bool(r and r.status == "running")

    def get(self, conv_id):
        return self.runs.get(conv_id)

    def start(self, conv_id, prompt, images, q=None):
        # Mirror RunManager.start: return the existing run if one is active.
        existing = self.runs.get(conv_id)
        if existing and existing.status == "running":
            return existing
        run = FakeRun(conv_id)
        self.runs[conv_id] = run
        self.start_calls.append((conv_id, prompt, images, q))
        return run


@pytest.fixture
def svc(tmp_path, monkeypatch):
    """A fresh service over a temp store + a fake manager + a known project."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()

    # A deterministic project list so open() validation is predictable.
    proj = str(tmp_path)
    monkeypatch.setattr(config, "DEFAULT_PROJECT", proj)
    monkeypatch.setattr(projects, "list_projects",
                        lambda: [{"name": "p", "path": proj, "is_git": False, "branch": None}])

    mgr = FakeManager()
    monkeypatch.setattr(a2a_service, "manager", mgr)
    # Make ask()'s loop fast.
    monkeypatch.setattr(a2a_service, "_POLL_INTERVAL", 0.001)
    yield a2a_service, mgr, proj
    store._conn = None


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------
# open
# --------------------------------------------------------------------------

def test_open_creates_a2a_conversation(svc):
    service, mgr, proj = svc
    res = service.open()
    sid = res["session_id"]
    row = store.get_conversation(sid)
    assert row["source"] == "a2a"
    assert row["project_path"] == proj


def test_open_defaults_to_default_project(svc):
    service, mgr, proj = svc
    sid = service.open()["session_id"]
    assert store.get_conversation(sid)["project_path"] == config.DEFAULT_PROJECT


def test_open_rejects_unknown_project(svc):
    service, mgr, proj = svc
    with pytest.raises(ValueError):
        service.open(project="/not/a/known/project")


def test_open_accepts_valid_model_and_records_caller(svc):
    service, mgr, proj = svc
    sid = service.open(model="opus", caller="laptop", title="hi")["session_id"]
    row = store.get_conversation(sid)
    assert row["model"] == "opus"
    assert row["caller"] == "laptop"
    assert row["title"] == "hi"


def test_open_rejects_invalid_model(svc):
    service, mgr, proj = svc
    with pytest.raises(ValueError):
        service.open(model="gpt-4")


# --------------------------------------------------------------------------
# send
# --------------------------------------------------------------------------

def test_send_persists_user_message_sets_title_and_starts(svc):
    service, mgr, proj = svc
    sid = service.open()["session_id"]
    res = service.send(sid, "do the thing")
    assert res == {"status": "running"}
    # user message persisted
    msgs = store.get_messages(sid)
    assert msgs[-1]["role"] == "user"
    assert msgs[-1]["content"] == "do the thing"
    # title set on first turn (was "New chat")
    assert store.get_conversation(sid)["title"] == "do the thing"[:48]
    # manager.start called with (conv_id, text, [], None) -> no subscribers
    assert mgr.start_calls == [(sid, "do the thing", [], None)]


def test_send_does_not_overwrite_existing_title(svc):
    service, mgr, proj = svc
    sid = service.open(title="my title")["session_id"]
    service.send(sid, "first message")
    assert store.get_conversation(sid)["title"] == "my title"


def test_send_rejects_when_run_already_active(svc):
    service, mgr, proj = svc
    sid = service.open()["session_id"]
    service.send(sid, "first")
    # run is active now (FakeManager left it running)
    before = len(mgr.start_calls)
    res = service.send(sid, "second")
    assert res["status"] == "busy"
    # did NOT start a second run / drop the prompt silently into a no-op start
    assert len(mgr.start_calls) == before
    # the dropped prompt was not appended as a user message either
    user_msgs = [m for m in store.get_messages(sid) if m["role"] == "user"]
    assert [m["content"] for m in user_msgs] == ["first"]


def test_send_unknown_session_raises(svc):
    service, mgr, proj = svc
    with pytest.raises(ValueError):
        service.send(99999, "hi")


# --------------------------------------------------------------------------
# poll  (cursor semantics, no dupes)
# --------------------------------------------------------------------------

def test_poll_cursor_no_duplicate_events_then_done(svc):
    service, mgr, proj = svc
    sid = service.open()["session_id"]
    service.send(sid, "go")
    run_obj = mgr.get(sid)

    run_obj.feed_text("Hello ")
    run_obj.feed({"type": "tool_use", "id": "1", "name": "Bash", "input": {}})
    run_obj.feed_text("world")

    first = service.poll(sid)
    assert first["done"] is False
    assert first["new_text"] == "Hello world"
    assert len(first["new_events"]) == 3
    cursor = first["cursor"]
    assert cursor == 3

    # Second poll with no new events -> empty, no dupes.
    second = service.poll(sid, since=cursor)
    assert second["new_events"] == []
    assert second["new_text"] == ""
    assert second["cursor"] == cursor
    assert second["done"] is False

    # More output, then finish.
    run_obj.feed_text("!")
    run_obj.finish("done")
    third = service.poll(sid, since=cursor)
    assert third["new_text"] == "!"
    # the slice includes the status + done terminal events
    assert {e["type"] for e in third["new_events"]} >= {"text", "status", "done"}
    assert third["done"] is True
    assert third["status"] == "done"
    assert third["cursor"] == len(run_obj.events)


def test_poll_since_none_returns_full_buffer(svc):
    service, mgr, proj = svc
    sid = service.open()["session_id"]
    service.send(sid, "go")
    run_obj = mgr.get(sid)
    run_obj.feed_text("abc")
    res = service.poll(sid)  # since omitted == 0
    assert res["new_text"] == "abc"
    assert res["cursor"] == 1


def test_poll_fallback_when_no_in_memory_run(svc):
    service, mgr, proj = svc
    # A conversation that never had a run (e.g. process restarted): persist a
    # prior assistant turn directly.
    sid = service.open()["session_id"]
    store.add_message(sid, "user", "earlier")
    store.add_message(sid, "assistant", "the persisted reply",
                      meta={"status": "done"})
    res = service.poll(sid)  # no run in mgr.runs
    assert res["done"] is True
    assert res["status"] == "done"
    # surfaces the last persisted assistant message when since is 0/None
    assert res["new_text"] == "the persisted reply"
    # subsequent poll with a cursor does NOT re-surface it
    res2 = service.poll(sid, since=res["cursor"])
    assert res2["new_text"] == ""
    assert res2["done"] is True


def test_poll_unknown_session_raises(svc):
    service, mgr, proj = svc
    with pytest.raises(ValueError):
        service.poll(99999)


# --------------------------------------------------------------------------
# ask  (bounded wait, both branches + clamp)
# --------------------------------------------------------------------------

def test_ask_returns_reply_when_finishes_in_time(svc):
    service, mgr, proj = svc

    async def scenario():
        # Drive the run to completion shortly after ask() starts polling.
        task = asyncio.ensure_future(service.ask("compute", wait_seconds=5))
        # Let ask() open+send and begin polling.
        await asyncio.sleep(0.02)
        sid = list(mgr.runs)[0]
        run_obj = mgr.get(sid)
        run_obj.feed_text("the answer is 42")
        run_obj.finish("done")
        return await task

    res = run(scenario())
    assert res["status"] == "done"
    assert res["reply"] == "the answer is 42"
    assert "session_id" in res


def test_ask_returns_running_when_exceeds_wait(svc):
    service, mgr, proj = svc
    # Run never finishes; wait_seconds tiny -> ask gives up and returns running.
    res = run(service.ask("long job", wait_seconds=0.05))
    assert res["status"] == "running"
    assert "session_id" in res
    assert not res.get("reply")
    # the session is still pollable
    poll = service.poll(res["session_id"])
    assert poll["done"] is False


def test_ask_clamps_wait_seconds_to_ceiling(svc):
    service, mgr, proj = svc
    # Pass an absurd wait; the clamp must cap it. We assert via the helper that
    # computes the effective wait so we don't actually sleep for 1e9 seconds.
    assert service._clamp_wait(10**9) == service._ASK_MAX_WAIT
    assert service._clamp_wait(-5) >= 0
    assert service._clamp_wait(30) == 30


def test_ask_error_status_propagates_reply(svc):
    service, mgr, proj = svc

    async def scenario():
        task = asyncio.ensure_future(service.ask("boom", wait_seconds=5))
        await asyncio.sleep(0.02)
        sid = list(mgr.runs)[0]
        run_obj = mgr.get(sid)
        run_obj.feed_text("partial output before error")
        run_obj.finish("error")
        return await task

    res = run(scenario())
    assert res["status"] == "error"
    assert res["reply"] == "partial output before error"


# --------------------------------------------------------------------------
# safety net + audit log on an A2A-originated run
# --------------------------------------------------------------------------

def test_a2a_run_safety_denies_catastrophic_and_audits(svc, monkeypatch):
    """An A2A session's run uses the SAME RunManager safety hook as Pocket.

    Build the real ``_safety_hook`` against an A2A conversation and invoke it with
    a catastrophic command: it must return a PreToolUse 'deny' decision, emit a
    ``blocked`` event, and write a ``deny`` row to the audit log (criterion #4).
    """
    from server import agent

    service, mgr, proj = svc
    sid = service.open()["session_id"]
    assert store.get_conversation(sid)["source"] == "a2a"

    real_run = agent.Run(sid)
    hook = agent.RunManager()._safety_hook(real_run)

    out = run(hook(
        {"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}},
        "tool-use-1", None,
    ))
    decision = out["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert any(e["type"] == "blocked" for e in real_run.events)

    audit = store.list_audit(conv_id=sid)
    assert audit and audit[0]["decision"] == "deny"
    assert audit[0]["tool_name"] == "Bash"

    # A safe command on the same A2A session is allowed + audited 'allow'.
    out2 = run(hook(
        {"tool_name": "Bash", "tool_input": {"command": "ls -la"}},
        "tool-use-2", None,
    ))
    assert out2 == {}
    assert store.list_audit(conv_id=sid)[0]["decision"] == "allow"
