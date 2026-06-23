# PRD: Agent-to-Agent — remote MCP bridge into this box's Claude Code

**Date:** 2026-06-23
**Status:** Approved (brainstorm) → ready for plan
**Topic:** A2A / `a2a`

## Problem Statement

Ibrahim runs an always-on, fully-autonomous Claude Code on his home Ubuntu box —
it has his projects, full machine access, and the Pocket stack around it. But when
he's working from *another* Claude (a `claude` CLI on his laptop, an Agent-SDK
script, a second machine, or Claude.ai), that other Claude has no way to hand work
to the home box. He ends up copy-pasting context between agents and re-doing setup,
which wastes time. He wants other Claude instances to be able to **talk to the Claude
running here** through something simple and "very agentic" — fire off a task,
let the home box churn on it autonomously, and get the result back — without babysitting.

## Solution

A **remote MCP server** mounted inside the existing Pocket app that exposes this box's
agentic Claude Code as a small set of MCP tools. Another Claude adds it once
(`claude mcp add --transport http claude-box https://claude-box…:8443/mcp --header
"Authorization: Bearer <token>"`) and from then on can autonomously **delegate
multi-turn work** to the home box: open a session, send a task, and poll for the
result while a long agentic run proceeds in the background.

Because the server runs *in the same process* as Pocket and reuses the existing
`RunManager` + `store`, A2A sessions are ordinary conversations in the same database —
so Ibrahim can **watch (and jump into) a remote agent's session live from Pocket on his
phone**, runs survive disconnects, resume works, and every action is still gated by the
existing `safety.py` catastrophic-command net and recorded in the audit log.

This PRD covers **v1: the inbound direction only** (others delegate *to* this box).
Outbound (this box reaching out to other agents) and Claude.ai OAuth are explicitly
deferred to phase 2.

## User Stories

### Connecting & auth
1. As a developer on my laptop's Claude Code, I want to register the home box once with `claude mcp add`, so that its tools appear in every future session without re-setup.
2. As an operator, I want inbound callers to present a secret bearer token, so that only agents I've given the token to can drive my machine.
3. As an operator, I want the token stored in a gitignored file (auto-generated on first run if absent), so that I never commit it and never have to invent one by hand.
4. As an operator, I want a caller with a missing/wrong token to be rejected with 401 before any agent run starts, so that unauthenticated traffic can't touch the machine.
5. As a developer, I want a copy-pasteable setup snippet (URL + header) in the docs, so that wiring up a new client takes seconds.

### Delegating work (the time-saver)
6. As a remote Claude, I want a single `ask(task, project?)` tool that delegates a task and waits a bounded time for the answer, so that the common "go do this for me" case is one tool call.
7. As a remote Claude, I want `ask` to return a `session_id` and `status:"running"` if the job outlasts the wait window, so that a long agentic run never trips my tool-call timeout and I can keep following it.
8. As a remote Claude, I want to `open_session(project?, title?, model?)` and get a `session_id`, so that I can hold a multi-turn conversation with the home box.
9. As a remote Claude, I want `send(session_id, text)` to start a turn in the background and return immediately, so that I'm not blocked while the home box works.
10. As a remote Claude, I want `poll(session_id, since?)` to return new text/events and a `done` flag using a cursor, so that I can stream progress incrementally without duplicates.
11. As a remote Claude, I want `get_transcript(session_id)` to return the full message history, so that I can resume a session I (or another agent) started earlier.
12. As a remote Claude, I want `list_sessions()` to show the sessions my token can see, so that I can find and continue prior work.
13. As a remote Claude, I want `list_projects()` to discover which project folders I'm allowed to work in, so that I can pass a valid `project` without guessing paths.
14. As a remote Claude, I want `stop(session_id)` to interrupt a running turn, so that I can abort work that's going the wrong way.
15. As a remote Claude, I want to pick the model (opus/sonnet/haiku) per session, so that I can match cost/speed to the task.

### Safety, visibility & continuity
16. As an operator, I want A2A runs to go through the same `safety.py` net as Pocket, so that a remote agent can't run catastrophic commands.
17. As an operator, I want every A2A turn recorded in the audit log, so that I can review what remote agents did.
18. As an operator, I want A2A sessions to appear in Pocket marked as agent-originated, so that I can tell them apart from my own chats.
19. As an operator, I want to open an A2A session in Pocket and watch it stream live, so that I can supervise remote delegation from my phone.
20. As an operator, I want to send my own message into an A2A session from Pocket, so that I can intervene or course-correct a remote agent's work.
21. As a remote Claude, I want a session's run to keep going even if my connection drops, so that delegated work completes unattended (reusing the decoupled RunManager).
22. As an operator, I want a remote-started run to fire the existing push notification on completion, so that I'm told when delegated work finishes.

### Operating it
23. As an operator, I want the MCP endpoint served on my existing Funnel port/path, so that I don't have to open or configure any new public port.
24. As an operator, I want deploying it to be just `systemctl --user restart claude-pocket.service`, so that shipping changes stays as simple as the rest of Pocket.
25. As an operator, I want the A2A surface documented in CONTEXT.md and README-pocket.md, so that future-me (and other agents reading the repo) understand it.

## Implementation Decisions

### Architecture
- **Mount-in-process (Approach A).** A FastMCP app is mounted at `/mcp` inside the
  existing Pocket FastAPI/uvicorn process. This gives the MCP tools *direct* access to
  the in-memory `RunManager` — live runs, event buffers, resume, the `PreToolUse` safety
  hook — none of which can be shared across a separate process. Rejected: a standalone
  MCP process (can only share SQLite, would have to rebuild live-run/resume logic) and a
  curl-the-REST-API hack (not discoverable as tools, not real MCP).
- **Transport:** MCP **Streamable HTTP**, reachable at `https://claude-box…:8443/mcp`
  through the **existing** Tailscale Funnel (:8443 → 127.0.0.1:7682). No new service, no
  new Funnel port.
- **Interaction model:** multi-turn **async sessions**. Turns run in the background via
  `RunManager`; callers await via cursor-based `poll`. A bounded-wait `ask` convenience
  wraps open+send+poll for the one-call common case.

### Modules (deep, isolated, testable)
- **`a2a_auth`** — bearer-token load/generate (gitignored file, mode 600, auto-generated
  if absent) + constant-time `verify(token) -> bool`. Tiny, pure, unit-tested.
- **`a2a_service`** — the deep module: maps the A2A surface onto `store` + `agent.manager`.
  Methods roughly: `open`, `send` (non-blocking; calls `manager.start`), `poll` (cursor
  over the run's event buffer → `{status, new_text, new_events, done}`), `transcript`,
  `list`, `stop`, and `ask` (compose open+send+bounded-poll). Encapsulates all the
  async/cursor/timeout logic behind a simple interface; unit-tested against a mocked
  `manager` + a temp `store`. **This is the primary test boundary.**
- **`a2a_mcp`** — FastMCP app defining the 8 tools as thin adapters over `a2a_service`,
  plus the bearer-auth gate; mounted into the app with its Streamable-HTTP lifespan wired
  into the parent FastAPI lifespan. Thin glue; covered by an integration test through the
  mounted ASGI app.
- **`store` (extend)** — additive migration: `conversations.source` (default `'pocket'`,
  A2A sets `'a2a'`) and optional `caller` label; helpers to create/list A2A conversations.
  `ALTER TABLE ... ADD COLUMN` with defaults — backward compatible.
- **Pocket web (small)** — an "A2A" badge on agent-originated conversations in the sidebar
  so they're distinguishable and watchable. Triggers the cache-busting rule (bump `?v=` in
  index.html + the `sw.js` CACHE name).

### Tool contracts (MCP surface)
- `ask(task, project?, model?, wait_seconds=60)` → `{session_id, status, reply}`
- `open_session(project?, title?, model?)` → `{session_id}`
- `send(session_id, text)` → `{status:"running"}` (returns immediately)
- `poll(session_id, since?)` → `{status, new_text, new_events, done, cursor}`
- `get_transcript(session_id)` → `{messages:[...]}`
- `list_sessions()` → `{sessions:[...]}`
- `list_projects()` → `{projects:[...], default}`
- `stop(session_id)` → `{stopped: bool}`

`session_id` = the integer conversation id (acceptable behind bearer auth for v1).
`wait_seconds` is clamped to a safe ceiling so `ask` can't hold a request open indefinitely.

### Auth & safety
- Single shared bearer token (gitignored, e.g. `pocket/.a2a-token`). Validated by a
  dependency/middleware on the `/mcp` mount with constant-time comparison; 401 otherwise.
- Authenticated callers get the **same** autonomy as Pocket, still behind `safety.py`.
- Every turn logged via the existing `store.add_audit`; A2A conversations tagged
  `source='a2a'` for attribution.

### Deploy
- Add the official `mcp` Python package to `pocket/requirements.txt` (verify it installs
  in `.venv` and the FastMCP version supports mounting + Streamable HTTP).
- Ship via `systemctl --user restart claude-pocket.service` (no auto-reload). No new
  systemd unit, no new Funnel port.
- Bump web cache (`?v=` + `sw.js` CACHE) for the A2A badge change.

## Out of Scope

- **Outbound** (this box initiating calls to other agents) and any `delegate(agent, task)`
  tool or agent registry — **phase 2**.
- **Claude.ai web custom-connector OAuth** — phase 2 (v1's bearer token already serves the
  Claude Code CLI, Agent-SDK scripts, and peer boxes).
- **Per-caller tokens / individual identity & revocation** — phase 2 (v1 is a single shared
  token).
- **Stricter remote sandbox** (project allowlist / read-only tools for remote callers
  beyond the standard safety net) — phase 2.
- **MCP streaming/progress notifications** — v1 uses polling; streaming is a later
  enhancement.
- **MCP resources/prompts** — v1 ships tools only.

## Further Notes

- The "watch a remote agent's session live in Pocket" property falls out for free from the
  mount-in-process decision and is a key reason to prefer Approach A.
- Concurrency is already bounded by `RunManager`'s `_MAX_CONCURRENT=3` semaphore; A2A runs
  share that budget with Pocket runs — no separate limiter needed for v1.
- Main implementation risk to retire early: wiring the FastMCP Streamable-HTTP **lifespan**
  into the existing FastAPI app correctly (the session manager needs its lifespan run). The
  first slice should prove a trivial mounted tool end-to-end before building the real ones.
- Follows the repo convention: this spec lives in `docs/superpowers/specs/`, issues are
  local markdown in `issues/`, and a phased plan will live in `plans/`.
