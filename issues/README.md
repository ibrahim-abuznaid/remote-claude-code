# Issues

Local issue tracker (markdown files, grouped by epic).

## Epic: Agent-to-Agent — remote MCP bridge (v1, inbound)

Source PRD: `docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`.

Expose this box's agentic Claude Code as a token-authed, remote **MCP server** (mounted
into Pocket at `/mcp` over the existing :8443 Funnel) so other Claude instances can
delegate multi-turn async work to it.

| # | Title | Type | Blocked by | Status |
|---|---|---|---|---|
| [005](005-mcp-tracer-bullet.md) | Tracer bullet — mounted MCP server + bearer auth + `list_projects` | AFK | — | ☐ todo |
| [006](006-delegate-one-task.md) | Delegate one task — `a2a_service` + sessions + `open_session`/`send`/`poll`/`ask` | AFK | 005 | ☐ todo |
| [007](007-continuity-and-control.md) | Continuity & control — `get_transcript`/`list_sessions`/`stop` + resume | AFK | 006 | ☐ todo |
| [008](008-watch-and-intervene-in-pocket.md) | Watch & intervene in Pocket — A2A badge + operator-send | AFK | 006 | ☐ todo |
| [009](009-docs-and-ship.md) | Docs & ship | AFK | 005, 006, 007, 008 | ☐ todo |
| [010](010-qa-end-to-end.md) | QA — manual end-to-end (HITL) | HITL | 005–009 | ☐ todo |

Dependency chain: **005 → 006 → {007, 008} → 009 → 010 (QA)**.

---

## Epic: Pocket Claude UI/UX Refresh ✅

Source PRD: `docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`.
Phased plan: `plans/pocket-claude-ui-refresh.md`.
Detailed code reference: `docs/superpowers/plans/2026-06-18-pocket-claude-ui-refresh.md`.

| # | Title | Type | Blocked by | Status |
|---|---|---|---|---|
| [001](001-foundation-warm-shell.md) | Foundation — warm shell, fonts, fluid layout | AFK | — | ✅ done (084aba8) |
| [002](002-conversation-feel.md) | Conversation feel — messages, markdown, tool cards | AFK | 001 | ✅ done (78bdc48) |
| [003](003-chrome-and-ship.md) | Chrome & ship — login, modals, PWA, deploy | AFK | 002 | ✅ done (ea3d235), deployed |
| [004](004-qa-visual-verification.md) | QA — manual visual verification (phone + PC) | HITL | 001, 002, 003 | ✅ approved → merged |

Dependency chain: **001 → 002 → 003 → 004 (QA)**.
