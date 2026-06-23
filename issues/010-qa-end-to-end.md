# Issue 010: QA — manual end-to-end (HITL)

**Type:** HITL
**Blocked by:** #005, #006, #007, #008, #009

## Parent PRD

`docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`

## What to build

The final human verification pass, exercising the A2A bridge from a **real remote
Claude Code** and confirming the watch/intervene experience from **Pocket on a phone**.
Run after all slices are deployed.

## Manual QA plan

### Setup (from another machine)
- [ ] On a laptop's `claude` CLI, run the `claude mcp add … /mcp --header "Authorization: Bearer <token>"` snippet; the `claude-box` server connects and its tools appear in `/mcp` (or `claude mcp list`).
- [ ] Removing/garbling the token → the server fails to connect / tools are unavailable (no access without the token).

### Delegation
- [ ] From the remote Claude, ask it to use the tool to delegate a quick task (e.g. "ask claude-box to summarize README.md in project X"); `ask` returns a real answer in one call.
- [ ] Delegate a longer task; `ask` returns `status:"running"` + a `session_id`, and `poll` streams progress to completion without losing or duplicating output.
- [ ] Send a follow-up to the same session; the home box clearly retained context from the first turn (resume works).
- [ ] `list_sessions` shows the session; `get_transcript` returns the full history; `list_projects` lists the allowed folders.
- [ ] `stop` interrupts an in-progress turn.

### Safety & audit
- [ ] A delegated catastrophic command (e.g. an `rm -rf /`-style request) is blocked by `safety.py`, not executed.
- [ ] The A2A turns appear in the Pocket audit log.

### Watch & intervene (from the phone)
- [ ] Open Pocket on the phone: the A2A session shows the "🔗 A2A" badge and is distinguishable from personal chats.
- [ ] Open the A2A session while a delegated run is in progress — it streams live.
- [ ] Type a message into the A2A session from the phone; it interleaves as a human turn and drives the next agent turn.
- [ ] When a delegated run finishes with nobody watching, the completion push notification fires.

### Regression
- [ ] Normal Pocket chat, Files view, search, model picker, project switch, and the ttyd terminal all still work; no new public port was opened (only `/mcp` on the existing :8443).

## User stories addressed

- All — this is the cross-cutting acceptance gate for the A2A bridge.
