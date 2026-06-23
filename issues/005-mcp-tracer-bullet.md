# Issue 005: Tracer bullet — mounted MCP server + bearer auth + `list_projects`

**Type:** AFK
**Blocked by:** None — can start immediately

## Parent PRD

`docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`

## What to build

The thinnest end-to-end path that proves the whole architecture, retiring the
biggest risk first (mounting a FastMCP **Streamable-HTTP** app into the existing
Pocket FastAPI/uvicorn process with its lifespan wired in correctly).

Add the official `mcp` package to `pocket/requirements.txt` and install it in `.venv`.
Build the **`a2a_auth`** module: load a bearer token from a gitignored file
(`pocket/.a2a-token`, mode 600), auto-generating a 32+ char random token on first run
if absent, plus a constant-time `verify(token) -> bool`. Build the **`a2a_mcp`** FastMCP
app mounted at `/mcp` inside the existing app, gated by an `Authorization: Bearer …`
check, with the Streamable-HTTP session-manager lifespan attached to the parent FastAPI
lifespan. Expose **one real, read-only tool** — `list_projects()` returning the same
project list/default the Pocket REST endpoint serves (no RunManager needed yet).

After this slice, a remote client can complete an MCP handshake against
`https://claude-box…:8443/mcp`, get rejected without a valid token, and call
`list_projects` to receive real data.

## Acceptance criteria

- [ ] `mcp` is in `pocket/requirements.txt` and importable in `.venv`.
- [ ] `pocket/.a2a-token` is gitignored; absent → auto-generated (≥32 chars, mode 600); `a2a_auth.verify` accepts the live token and rejects others (constant-time).
- [ ] The FastMCP app is mounted at `/mcp` in the existing app; the app still starts cleanly (`systemctl --user restart claude-pocket.service` → `active`) with the MCP lifespan running.
- [ ] An MCP `initialize` + `tools/list` over Streamable HTTP **with** a valid bearer token succeeds and lists `list_projects`; **without/with a wrong** token returns 401 before any tool runs.
- [ ] `tools/call list_projects` returns the real project list + default.
- [ ] Tests: `a2a_auth` unit tests (accept/reject/generate); an integration test driving the mounted ASGI app through an MCP handshake + `list_projects` call.

## User stories addressed

- 1 (register once with `claude mcp add`), 2 (bearer token), 3 (gitignored auto-generated token), 4 (401 before any run), 13 (`list_projects` discovery), 23 (served on existing Funnel port/path).
