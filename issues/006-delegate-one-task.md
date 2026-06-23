# Issue 006: Delegate one task — `a2a_service` + sessions + `open_session`/`send`/`poll`/`ask`

**Type:** AFK
**Blocked by:** #005 (needs the mounted MCP server + auth in place)

## Parent PRD

`docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`

## What to build

The core time-saver: a remote Claude can delegate a task and get the result, end-to-end.

Extend `store` with an additive migration — `conversations.source` (default `'pocket'`,
A2A sets `'a2a'`) and an optional `caller` label — plus helpers to create and list A2A
conversations. Build the deep **`a2a_service`** module mapping the A2A surface onto
`store` + `agent.manager` (RunManager):
- `open(project?, title?, model?)` → `session_id` (a `source='a2a'` conversation)
- `send(session_id, text)` → starts a turn via `manager.start` and returns immediately
- `poll(session_id, since?)` → cursor over the run's event buffer →
  `{status, new_text, new_events, done, cursor}`
- `ask(task, project?, model?, wait_seconds=60)` → composes open+send+bounded-poll;
  returns the reply if it finishes in time, else `{session_id, status:"running"}`
  (`wait_seconds` clamped to a safe ceiling)

Wire these four as MCP tools in `a2a_mcp`. Runs go through the existing `safety.py`
`PreToolUse` hook and are recorded via `store.add_audit`, exactly like Pocket runs.

After this slice, a client can `ask("…")` and get an answer in one call, or
`open_session`→`send`→`poll` for a long job that keeps running in the background.

## Acceptance criteria

- [ ] Migration adds `source` (default `'pocket'`) and `caller` to `conversations` without breaking existing rows; A2A sessions are created with `source='a2a'`.
- [ ] `open_session` returns a `session_id`; `send` returns `{status:"running"}` immediately (non-blocking); `poll` returns incremental `new_text`/`new_events` via cursor with no dupes, then `done:true` with the final reply.
- [ ] `ask` returns the reply when the run finishes within `wait_seconds`; when it doesn't, returns `status:"running"` + a `session_id` that `poll` can follow to completion. `wait_seconds` is clamped to the ceiling.
- [ ] A run started via A2A is still blocked by `safety.py` for a catastrophic command, and the turn is written to the audit log.
- [ ] Tests: `a2a_service` unit tests against a **mocked** `manager` + temp `store` (open/send/poll cursor semantics, `ask` bounded-wait both branches, safety-deny path); integration test calling the tools through the mounted MCP app.

## User stories addressed

- 6 (one-call `ask`), 7 (bounded wait → `session_id`), 8 (`open_session`), 9 (non-blocking `send`), 10 (cursor `poll`), 15 (per-session model), 16 (safety net), 17 (audit log), 21 (run survives disconnect).
