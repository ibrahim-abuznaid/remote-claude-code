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

from . import a2a_auth, config, projects

# DNS-rebinding protection (FastMCP's default) validates the Host header against
# a fixed allow-list (127.0.0.1/localhost only by default). Here the request
# reaches uvicorn through the Tailscale Funnel with the public hostname's Host
# header, so the default would 421 every real call. Disable it: the real auth
# boundary is the bearer token gate below, and Host/Origin rebinding protection
# guards browsers — not the CLI / Agent-SDK callers this bridge serves.
_TRANSPORT_SECURITY = TransportSecuritySettings(enable_dns_rebinding_protection=False)

server = FastMCP("claude-box", stateless_http=True, transport_security=_TRANSPORT_SECURITY)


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
