# Issues — Pocket Claude UI/UX Refresh

Local issue tracker for the refresh. Source PRD:
`docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`.
Phased plan: `plans/pocket-claude-ui-refresh.md`.
Detailed code reference: `docs/superpowers/plans/2026-06-18-pocket-claude-ui-refresh.md`.

| # | Title | Type | Blocked by | Status |
|---|---|---|---|---|
| [001](001-foundation-warm-shell.md) | Foundation — warm shell, fonts, fluid layout | AFK | — | ✅ done (084aba8) |
| [002](002-conversation-feel.md) | Conversation feel — messages, markdown, tool cards | AFK | 001 | ✅ done (78bdc48) |
| [003](003-chrome-and-ship.md) | Chrome & ship — login, modals, PWA, deploy | AFK | 002 | ✅ done (ea3d235), deployed |
| [004](004-qa-visual-verification.md) | QA — manual visual verification (phone + PC) | HITL | 001, 002, 003 | ✅ approved → merged |

Dependency chain: **001 → 002 → 003 → 004 (QA)**.
