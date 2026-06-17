# Issue 003: Chrome & ship — login, modals, PWA, deploy

**Type:** AFK
**Blocked by:** #002 (deploy must come after the chat experience is built)

## Parent PRD

`docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`
(Detailed code reference: `docs/superpowers/plans/2026-06-18-pocket-claude-ui-refresh.md` — Tasks 6, 7; modal/login styles in Task 4 Step 4.)

## What to build

The surrounding chrome and the ship, end-to-end: restyle `login.html`; confirm the
audit / project-context / folder-browser modals and toasts are skinned by the new
`styles.css`; update `manifest.webmanifest` (warm colors, `orientation: "any"`); bump
the service-worker cache to `pocket-v4` and precache the font files; then restart the
service and run the automated smoke checks.

## Acceptance criteria

- [ ] Login page matches the warm theme and still logs in (ids `login-form`/`pw`/`login-btn`/`login-err` intact).
- [ ] Audit, project-context, and folder-browser modals + toasts render correctly in the warm theme.
- [ ] `manifest.webmanifest` uses warm `theme_color`/`background_color` and `orientation: "any"`; `sw.js` cache is `pocket-v4` and precaches the fonts.
- [ ] `systemctl --user restart claude-pocket.service` → `active`; all asset routes (`/`, `/login`, `/styles.css`, `/app.js`, `/md.js`, `/manifest.webmanifest`, `/sw.js`, a `/fonts/*.woff2`) return 200.

## User stories addressed

- "As a user, the login screen, modals, and installed PWA all match the new look, and the refresh is live on my device."
