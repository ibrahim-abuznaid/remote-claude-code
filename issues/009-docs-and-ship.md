# Issue 009: Docs & ship

**Type:** AFK
**Blocked by:** #005, #006, #007, #008 (deploy comes after the surface is built)

## Parent PRD

`docs/superpowers/specs/2026-06-23-agent-to-agent-mcp-design.md`

## What to build

Make the A2A bridge installable by another agent and documented for future-me.

Confirm `mcp` is pinned in `pocket/requirements.txt`. Add an **A2A section** to
`CONTEXT.md` (the full story: mount-in-process, `/mcp` over the existing :8443 Funnel,
bearer token, sessions-as-conversations, safety/audit reuse, phase-2 deferrals) and to
`pocket/README-pocket.md` (a short "Agent-to-Agent" blurb). Include the copy-pasteable
remote setup snippet:

```
claude mcp add --transport http claude-box \
  https://claude-box.your-tailnet.ts.net:8443/mcp \
  --header "Authorization: Bearer <token from pocket/.a2a-token>"
```

Restart the service and run automated smoke checks.

## Acceptance criteria

- [ ] `pocket/requirements.txt` pins `mcp`; a clean `.venv` install succeeds.
- [ ] `CONTEXT.md` has an A2A section and `pocket/README-pocket.md` has an Agent-to-Agent blurb, both including the `claude mcp add` snippet and noting the token lives in the gitignored `pocket/.a2a-token`.
- [ ] No secret token value is committed anywhere (only the file path is referenced).
- [ ] `systemctl --user restart claude-pocket.service` → `active`; smoke checks pass: `/mcp` MCP `initialize` returns 200 with a valid token and **401** with a bad/absent one; existing Pocket asset routes (`/`, `/app.js`, `/styles.css`, `/sw.js`) still return 200.
- [ ] `CLAUDE.md` quick-facts mention the A2A endpoint if appropriate (kept terse).

## User stories addressed

- 5 (copy-pasteable setup snippet), 24 (deploy = restart, no new port/service), 25 (documented in CONTEXT.md + README-pocket.md).
