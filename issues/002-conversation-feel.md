# Issue 002: Conversation feel — messages, rich markdown, tool cards

**Type:** AFK
**Blocked by:** #001 (needs the warm tokens + responsive shell in place)

## Parent PRD

`docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`
(Detailed code reference: `docs/superpowers/plans/2026-06-18-pocket-claude-ui-refresh.md` — Tasks 2, 5; message/tool styles in Task 4 Step 3.)

## What to build

The chat experience, end-to-end: extract and upgrade the markdown renderer into
`pocket/web/md.js` (`window.PocketMd.formatMd`) with a red→green browser test
harness; rewire `app.js` to use it; add code-block copy behavior; add the desktop
conversation title (`#main-title`) and the warm Fraunces empty state. Style message
bubbles (user coral / assistant card), thinking blocks, the streaming caret, and tool
cards (colored by tool type, expand/collapse, red/green diffs).

## Acceptance criteria

- [ ] `__mdtest.html` reports **11/11 PASS** in a browser; `app.js` references only `PocketMd.formatMd` (no inline definition remains).
- [ ] An assistant reply renders headings, lists, links, inline code, and fenced code blocks with a working **Copy** button.
- [ ] User/assistant bubbles, thinking blocks, and the streaming caret match the warm design.
- [ ] Tool cards expand/collapse; Edit/Write show red/green diff lines; the context ring fills and shifts color.
- [ ] Desktop top bar shows the active conversation title (updates on open/rename/switch); empty state shows the Fraunces "What are we building?" prompt.

## User stories addressed

- "As a user, my conversation renders beautifully — rich markdown, copyable code, readable expandable tool output — and on desktop I see the active conversation title."
