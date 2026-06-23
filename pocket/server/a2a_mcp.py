"""A2A MCP bridge: a FastMCP Streamable-HTTP app mounted into the Pocket app.

This is the thin glue layer (issue 005 tracer bullet). It exposes ONE read-only
tool — ``list_projects`` — over MCP Streamable HTTP at ``/mcp``, gated by a shared
bearer token (``a2a_auth``). Later issues add the RunManager-backed session tools.

Wiring notes (verified against mcp 1.27.2):
- We mount the raw ``StreamableHTTPASGIApp`` (which ignores the request path and
  just hands the scope to the session manager) at ``/mcp``. We deliberately do NOT
  mount ``streamable_http_app()`` — that wraps the handler in a Starlette ``Route``
  at ``streamable_http_path``, which under a ``Mount("/mcp", ...)`` makes the
  canonical path ``/mcp/`` and 307-redirects ``/mcp`` → ``/mcp/``. Mounting the raw
  ASGI app keeps the public path exactly ``/mcp`` (no redirect, no ``/mcp/mcp``).
- ``stateless_http=True``: this is a tool-only, read-only server with no state to
  carry between requests, so each request stands alone — no session-id bookkeeping
  and a simpler session manager, while the initialize/tools-list/tools-call
  handshake still works.
- ``streamable_http_app()`` carries its own lifespan (``session_manager.run()``),
  but we don't use that app, and a mounted sub-app's lifespan wouldn't be run by
  the parent anyway. So the parent FastAPI app runs the session manager itself via
  ``lifespan()`` below, inside the FastAPI ``lifespan=`` context manager.
"""
from __future__ import annotations

import contextlib
from typing import AsyncIterator

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import StreamableHTTPASGIApp
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from . import a2a_auth, a2a_service, config, projects


def _transport_security() -> TransportSecuritySettings:
    """Build the DNS-rebinding / Host-header policy for the /mcp mount.

    FastMCP's default validates the Host header against a fixed allow-list
    (127.0.0.1/localhost). Behind the Tailscale Funnel the request arrives with
    the public hostname's Host header, so leaving validation ON would 421 every
    real call — but committing that hostname is undesirable (it was scrubbed for
    public release).

    So: when ``config.A2A_ALLOWED_HOSTS`` is SET (via ``POCKET_A2A_ALLOWED_HOSTS``)
    enable Host validation for those hosts plus loopback; when UNSET keep the
    historical behavior (validation OFF) so the Funnel works by default. The
    bearer-token gate below is the primary auth boundary either way.
    """
    hosts = list(config.A2A_ALLOWED_HOSTS)
    if not hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    allowed = hosts + ["127.0.0.1", "localhost", "127.0.0.1:*", "localhost:*"]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed,
    )


server = FastMCP(
    "claude-box", stateless_http=True, transport_security=_transport_security()
)


@server.tool()
def list_projects() -> dict:
    """List the project folders this box's Claude Code can work in.

    Returns the same project list and default the Pocket REST endpoint
    (``GET /api/projects``) serves, so a caller can pass a valid ``project``
    path without guessing.
    """
    return {
        "projects": projects.list_projects(),
        "default": str(config.DEFAULT_PROJECT),
    }


# --- session tools (thin adapters over a2a_service) ---------------------------

@server.tool()
def open_session(project: str | None = None, title: str | None = None,
                 model: str | None = None) -> dict:
    """Open a multi-turn session with this box's Claude Code.

    Returns ``{"session_id": <int>}``. ``project`` must be one of the paths from
    ``list_projects`` (omit to use the default). ``model`` is one of opus/sonnet/
    haiku (omit for the account default). Follow with ``send`` + ``poll``.
    """
    return a2a_service.open(project=project, title=title, model=model, caller="mcp")


@server.tool()
def send(session_id: int, text: str) -> dict:
    """Start a turn in the background and return immediately.

    Returns ``{"status": "running"}``. If a turn is already running on this
    session the prompt is NOT queued — returns ``{"status": "busy"}`` so you can
    ``poll`` the active turn to completion before sending again.
    """
    return a2a_service.send(session_id, text)


@server.tool()
def poll(session_id: int, since: int | None = None) -> dict:
    """Read incremental progress for a session via a cursor.

    Returns ``{status, new_text, new_events, done, cursor}``. Pass the ``cursor``
    from the previous poll as ``since`` to get only what's new (no duplicates).
    ``done`` is true once the turn finishes; ``new_text`` is the assistant text in
    this slice.
    """
    return a2a_service.poll(session_id, since=since)


@server.tool()
def get_transcript(session_id: int) -> dict:
    """Retrieve the full ordered message history for a session.

    Returns ``{"messages": [...]}``.  Each message has role, content, meta, and
    created_at.  Useful for resuming work or inspecting what a prior turn did.
    Raises an error for an unknown session_id.
    """
    return a2a_service.get_transcript(session_id)


@server.tool()
def list_sessions() -> dict:
    """List all A2A sessions for this token.

    Returns ``{"sessions": [{id, title, project, status, updated_at}, ...]}``.
    ``status`` is one of ``running`` / ``done`` / ``error`` / ``stopped`` /
    ``idle`` (brand-new session with no turns yet).  Use ``get_transcript`` on
    any session to inspect its history, or ``send`` to continue it.
    """
    return a2a_service.list_sessions()


@server.tool()
async def stop_session(session_id: int) -> dict:
    """Interrupt an in-progress turn.

    Returns ``{"stopped": true}`` if the run was interrupted, ``{"stopped":
    false}`` if the session was already idle or the id is unknown (no error).
    """
    return await a2a_service.stop(session_id)


@server.tool()
async def ask(task: str, project: str | None = None, model: str | None = None,
              wait_seconds: int = 60) -> dict:
    """Delegate a task and wait a bounded time for the answer (one-call common case).

    Opens a session, sends ``task``, and polls until it finishes or ``wait_seconds``
    elapses (clamped to a safe ceiling). If it finishes in time → ``{session_id,
    status, reply}``; otherwise → ``{session_id, status: "running"}`` and you can
    ``poll`` that session to completion in the background.
    """
    return await a2a_service.ask(
        task, project=project, model=model, wait_seconds=wait_seconds
    )


def _extract_bearer(scope: Scope) -> str | None:
    """Pull the token out of an ``Authorization: Bearer <token>`` ASGI header."""
    for key, value in scope.get("headers", []):
        if key == b"authorization":
            raw = value.decode("latin-1")
            prefix = "Bearer "
            if raw.startswith(prefix):
                return raw[len(prefix):].strip()
            return None
    return None


class BearerGate:
    """ASGI middleware that rejects unauthenticated MCP requests with 401.

    Wraps the mounted MCP app so a missing/wrong bearer token is rejected
    BEFORE any MCP handshake or tool runs. Non-HTTP scopes (lifespan) pass
    straight through untouched.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if not a2a_auth.verify(_extract_bearer(scope)):
            await _send_401(send)
            return
        await self.app(scope, receive, send)


async def _send_401(send: Send) -> None:
    body = b'{"error":"unauthorized"}'
    await send({
        "type": "http.response.start",
        "status": 401,
        "headers": [
            (b"content-type", b"application/json"),
            (b"www-authenticate", b"Bearer"),
            (b"content-length", str(len(body)).encode()),
        ],
    })
    await send({"type": "http.response.body", "body": body})


def build_asgi_app() -> ASGIApp:
    """Return the bearer-gated MCP ASGI app to mount at ``/mcp``.

    Calling ``streamable_http_app()`` lazily creates ``server.session_manager``
    (which ``lifespan()`` then runs); we wrap the raw ``StreamableHTTPASGIApp`` so
    the mounted path stays exactly ``/mcp`` with no trailing-slash redirect.
    """
    server.streamable_http_app()  # side effect: create the session manager
    return BearerGate(StreamableHTTPASGIApp(server.session_manager))


@contextlib.asynccontextmanager
async def lifespan() -> AsyncIterator[None]:
    """Run the MCP Streamable-HTTP session manager.

    Must be awaited inside the parent FastAPI lifespan; without it the handshake
    fails. ``build_asgi_app()`` must have run first (it creates the manager).
    """
    async with server.session_manager.run():
        yield
