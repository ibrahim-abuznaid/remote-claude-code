# Issue 008: Watch & intervene in Pocket — A2A badge + operator-send into an A2A session

**Type:** AFK
**Blocked by:** #006 (needs A2A sessions existing as conversations)

## Parent PRD

`docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`

## What to build

The "supervise remote delegation from my phone" payoff that the mount-in-process design
makes possible. Because A2A sessions are ordinary `source='a2a'` conversations, they
already appear in Pocket — this slice makes them **distinguishable** and confirms the
operator can **jump in**.

In `web/` (`app.js` + `styles.css`): render a small **"🔗 A2A"** badge on
agent-originated conversations in the sidebar/list. Confirm an operator opening an A2A
session sees its messages stream live (existing WebSocket attach/replay path) and can
send their own message into it — i.e. a human turn interleaves with agent turns in the
same conversation. Surface `source` (and `caller` if set) wherever the conversation list
is built. Bump the web cache per the cache-busting rule: `?v=` in `index.html` **and**
the `CACHE` name in `sw.js` — otherwise clients run a stale `app.js`.

After this slice, Ibrahim can spot A2A sessions at a glance, watch one stream live, and
type a message into it to course-correct the remote agent.

## Acceptance criteria

- [ ] `source` (and `caller`) is included in the conversation-list API payload and `source='a2a'` conversations show a distinct "🔗 A2A" badge in Pocket.
- [ ] Opening an A2A session in Pocket streams its in-progress run live (reconnect/replay works, same as a normal conversation).
- [ ] An operator can send a message into an A2A session from Pocket; it persists as a user turn and drives the next agent turn in that same session.
- [ ] `?v=` in `index.html` and the `sw.js` `CACHE` name are both bumped so clients fetch the updated `app.js`.
- [ ] After `systemctl --user restart claude-pocket.service`, the badge renders and the conversation list still loads (no regression for `source='pocket'` chats).

## User stories addressed

- 18 (A2A sessions marked in Pocket), 19 (watch an A2A session stream live), 20 (operator intervenes by sending a message), 22 (completion push still fires).
