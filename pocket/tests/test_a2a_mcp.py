"""Integration test for the mounted A2A MCP bridge.

Drives a genuine MCP Streamable-HTTP protocol exchange (initialize → tools/list →
tools/call) against the mounted ASGI app *in-process* via an httpx ASGITransport,
with no network. The parent FastAPI lifespan is driven explicitly so the MCP
Streamable-HTTP session manager is actually running (without it the handshake
fails). Also asserts the bearer gate: a missing/wrong token is rejected with 401
before any tool runs.
"""
import json

import anyio
import httpx
import pytest

from server import a2a_auth, config, store


@pytest.fixture
def mcp_env(tmp_path, monkeypatch):
    """Isolate the token file + DB, then hand back the live app + token.

    The MCP Streamable-HTTP session manager can only be ``run()`` once per
    instance, so we give each test a fresh one (rebuilding the gated app and
    re-pointing the ``/mcp`` route) — exercising the real wiring repeatably.
    """
    monkeypatch.setattr(config, "A2A_TOKEN_FILE", tmp_path / ".a2a-token")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(a2a_auth, "_token", None)
    store._conn = None
    store.init()

    from server import a2a_mcp
    from server import app as appmod

    # Fresh session manager + gated app for this test.
    a2a_mcp.server._session_manager = None
    gated = a2a_mcp.build_asgi_app()
    for route in appmod.app.router.routes:
        if getattr(route, "path", None) == "/mcp":
            monkeypatch.setattr(route, "app", gated)

    token = a2a_auth.load_token()
    yield appmod.app, token
    store._conn = None


def _asgi_http_client(app, token):
    """An in-process httpx client (no network) with the bearer header baked in."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30.0,
    )


async def _run_handshake(app, token):
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    # Run the FastAPI lifespan so the MCP session manager is live.
    async with app.router.lifespan_context(app):
        async with _asgi_http_client(app, token) as http_client:
            async with streamable_http_client(
                "http://testserver/mcp", http_client=http_client,
            ) as (read, write, _get_session_id):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    call = await session.call_tool("list_projects", {})
                    return tools, call


def test_mcp_handshake_lists_and_calls_list_projects(mcp_env):
    app, token = mcp_env
    tools, call = anyio.run(_run_handshake, app, token)

    # tools/list exposes list_projects.
    tool_names = [t.name for t in tools.tools]
    assert "list_projects" in tool_names

    # tools/call returns the real project list + default (same shape as the
    # /api/projects REST payload: projects[] of {name,path,is_git,branch} + default).
    assert call.isError is False
    payload = json.loads(call.content[0].text)
    assert payload["default"] == str(config.DEFAULT_PROJECT)
    assert isinstance(payload["projects"], list) and payload["projects"]
    assert set(payload["projects"][0]) >= {"name", "path", "is_git", "branch"}


def _raw_post(app, headers):
    """Send a single raw initialize JSON-RPC POST to /mcp; return the status.

    Deliberately does NOT enter the app lifespan: the bearer gate must reject
    unauthenticated requests with 401 *before* the MCP handshake/session manager
    is ever reached, so the session manager need not be running for this to pass.
    """
    async def go():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as c:
            r = await c.post(
                "/mcp",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                    **headers,
                },
                json={
                    "jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                },
            )
            return r.status_code
    return anyio.run(go)


def test_mcp_rejects_missing_token_with_401(mcp_env):
    app, _token = mcp_env
    assert _raw_post(app, headers={}) == 401


def test_mcp_rejects_wrong_token_with_401(mcp_env):
    app, _token = mcp_env
    assert _raw_post(app, headers={"Authorization": "Bearer wrong-token"}) == 401


# ---------- new session tools exposed through the mounted MCP app ----------

async def _call_tools(app, token):
    """Initialize, list tools, and exercise open_session -> send/poll through MCP."""
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with app.router.lifespan_context(app):
        async with _asgi_http_client(app, token) as http_client:
            async with streamable_http_client(
                "http://testserver/mcp", http_client=http_client,
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    opened = await session.call_tool("open_session", {})
                    sid = json.loads(opened.content[0].text)["session_id"]
                    # send with a missing session id is a clean error, not a crash.
                    polled = await session.call_tool("poll", {"session_id": sid})
                    return tools, opened, sid, polled


def test_mcp_exposes_new_session_tools(mcp_env):
    app, token = mcp_env
    tools, opened, sid, polled = anyio.run(_call_tools, app, token)
    names = {t.name for t in tools.tools}
    assert {"ask", "open_session", "send", "poll", "list_projects"} <= names
    # open_session returned a real session id; it is a source='a2a' conversation.
    assert opened.isError is False
    assert isinstance(sid, int)
    assert store.get_conversation(sid)["source"] == "a2a"
    # poll on the just-opened session (no run yet) falls back to done:true.
    pj = json.loads(polled.content[0].text)
    assert pj["done"] is True


async def _call_continuity_tools(app, token):
    """Exercise get_transcript, list_sessions, and stop_session through MCP."""
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with app.router.lifespan_context(app):
        async with _asgi_http_client(app, token) as http_client:
            async with streamable_http_client(
                "http://testserver/mcp", http_client=http_client,
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()

                    # Open an A2A session and get its id.
                    opened = await session.call_tool("open_session", {"title": "007 test"})
                    sid = json.loads(opened.content[0].text)["session_id"]

                    # get_transcript on a fresh session returns an empty list.
                    transcript = await session.call_tool("get_transcript", {"session_id": sid})
                    # list_sessions must include the new session.
                    listing = await session.call_tool("list_sessions", {})
                    # stop on an idle session returns stopped:false.
                    stopped = await session.call_tool("stop", {"session_id": sid})

                    return tools, sid, transcript, listing, stopped


def test_mcp_exposes_continuity_tools(mcp_env):
    app, token = mcp_env
    tools, sid, transcript, listing, stopped = anyio.run(_call_continuity_tools, app, token)

    names = {t.name for t in tools.tools}
    assert {"get_transcript", "list_sessions", "stop"} <= names

    # get_transcript: fresh session -> empty messages list.
    tj = json.loads(transcript.content[0].text)
    assert transcript.isError is False
    assert tj == {"messages": []}

    # list_sessions: our new session appears in the result.
    lj = json.loads(listing.content[0].text)
    assert listing.isError is False
    assert "sessions" in lj
    ids = [s["id"] for s in lj["sessions"]]
    assert sid in ids
    s = next(x for x in lj["sessions"] if x["id"] == sid)
    assert s["title"] == "007 test"
    assert "project" in s
    assert "updated_at" in s
    # status must be one of the known status strings (not merely present).
    assert s["status"] in {"running", "done", "error", "stopped", "idle"}

    # stop on idle returns stopped:false without error.
    sj = json.loads(stopped.content[0].text)
    assert stopped.isError is False
    assert sj == {"stopped": False}


# ---------- Host-header allow-list wiring (DNS-rebinding hardening) ----------

def test_transport_security_disabled_when_no_allowed_hosts(monkeypatch):
    from server import a2a_mcp
    monkeypatch.setattr(config, "A2A_ALLOWED_HOSTS", [])
    ts = a2a_mcp._transport_security()
    assert ts.enable_dns_rebinding_protection is False


def test_transport_security_enabled_with_allowed_hosts_plus_loopback(monkeypatch):
    from server import a2a_mcp
    monkeypatch.setattr(config, "A2A_ALLOWED_HOSTS", ["box.example.ts.net"])
    ts = a2a_mcp._transport_security()
    assert ts.enable_dns_rebinding_protection is True
    assert "box.example.ts.net" in ts.allowed_hosts
    # loopback is always allowed so local + in-process callers keep working.
    assert "127.0.0.1" in ts.allowed_hosts
    assert "localhost" in ts.allowed_hosts


def test_allowed_hosts_parsed_from_env(monkeypatch):
    import importlib

    from server import config as cfgmod
    monkeypatch.setenv("POCKET_A2A_ALLOWED_HOSTS", "a.example.com, b.example.com ,")
    importlib.reload(cfgmod)
    try:
        assert cfgmod.A2A_ALLOWED_HOSTS == ["a.example.com", "b.example.com"]
    finally:
        monkeypatch.delenv("POCKET_A2A_ALLOWED_HOSTS", raising=False)
        importlib.reload(cfgmod)
