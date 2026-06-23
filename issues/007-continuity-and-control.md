# Issue 007: Continuity & control — `get_transcript`/`list_sessions`/`stop` + resume

**Type:** AFK
**Blocked by:** #006 (needs sessions + the `a2a_service` module)

## Parent PRD

`docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`

## What to build

Round out the multi-turn surface so a remote agent can inspect, resume, and abort work.

Add to `a2a_service` and expose as MCP tools:
- `get_transcript(session_id)` → `{messages:[...]}` (full history for resuming/inspecting)
- `list_sessions()` → `{sessions:[...]}` (A2A sessions visible to this token)
- `stop(session_id)` → `{stopped: bool}` (maps to `manager.stop` / `client.interrupt`)

Confirm **resume** works: a second `send` to an existing session continues the same
underlying `claude_session_id` (the conversation's stored session id), so context
carries across turns — including a session another agent (or Ibrahim, from Pocket)
started earlier.

After this slice, an agent can list prior sessions, re-read a transcript, continue a
conversation with full context, and stop a runaway turn.

## Acceptance criteria

- [ ] `list_sessions` returns A2A sessions (id, title, project, status, updated_at); `get_transcript` returns the ordered message history for a session.
- [ ] A second `send` to an existing session resumes it (reuses the stored `claude_session_id`); the reply demonstrates retained context from the prior turn.
- [ ] `stop` interrupts an in-progress run and the run's status becomes `stopped`; `stop` on an idle/unknown session returns `{stopped:false}` without erroring.
- [ ] Tests: `a2a_service` unit tests for transcript/list/stop and the resume path (second send passes the prior session id to `manager.start`); integration test through the mounted MCP app.

## User stories addressed

- 11 (`get_transcript` / resume), 12 (`list_sessions`), 14 (`stop`).
