# Issue 001: Foundation — warm shell, fonts, fluid layout

**Type:** AFK
**Blocked by:** None — can start immediately

## Parent PRD

`docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`
(Detailed code reference: `docs/superpowers/plans/2026-06-18-pocket-claude-ui-refresh.md` — Tasks 1, 3, 4.)

## What to build

The visual + structural foundation, end-to-end: self-host the Fraunces + Inter
woff2 fonts and serve them via an additive `/fonts` FastAPI mount; restructure
`index.html` into the responsive app shell (sidebar + main column) while preserving
every DOM id `app.js` queries; and write the warm `styles.css` token system plus the
CSS container-query layout (≥860px sidebar + 64rem column / <860px drawer +
full-bleed). After this slice the app loads in the warm theme with the correct fonts
and reflows live between layouts.

## Acceptance criteria

- [ ] Six woff2 files exist under `pocket/web/fonts/`; `/fonts/inter-400.woff2` returns HTTP 200 after restart.
- [ ] `index.html` contains every required DOM id (the Task 3 grep check prints no `MISSING:`); `md.js` is loaded before `app.js`.
- [ ] App renders in the warm-light palette; Fraunces renders for brand/headings.
- [ ] Wide window → persistent sidebar + centered ~64rem chat column; narrow window → drawer behind ☰ + full-bleed; reflow happens at ~860px.
- [ ] `styles.css` defines every runtime classname `app.js` emits (the Task 4 grep check prints no `UNSTYLED:`).

## User stories addressed

- "As a user, I open Pocket Claude and see a modern warm-themed interface that works on phone and PC, reflowing as the window resizes."
