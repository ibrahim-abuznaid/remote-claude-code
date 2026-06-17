# Plan: Pocket Claude UI/UX Refresh

> Source PRD: `docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`
> Detailed implementation reference (exact code per task): `docs/superpowers/plans/2026-06-18-pocket-claude-ui-refresh.md`

A front-end-only refresh of Pocket Claude (`pocket/web/`) to the warm "Claude Warm"
light theme, made fluidly responsive for phone **and** PC. Sliced into three
independently verifiable vertical phases. Each phase points to specific tasks in
the detailed implementation reference for the exact code.

## Architectural decisions

Durable decisions that apply across all phases:

- **Theme:** single warm-light theme ("Claude Warm"). Palette is CSS custom
  properties on `:root` — warm paper `--bg:#F4EFE7`, coral accent `--accent:#D97757`,
  plus `--warn`/`--err` (required by the context-ring JS). **No dark mode.**
- **Typography:** self-hosted woff2 — **Fraunces** (serif, headings/brand) +
  **Inter** (sans, body/UI). No runtime external font requests.
- **Layout:** one responsive layout driven by **CSS container queries** on the app
  root (`container-type: inline-size`), breakpoint **860px** of the app's own width.
  ≥860px → persistent sidebar + chat column capped at **64rem**; <860px → off-canvas
  drawer + full-bleed chat.
- **Asset routes:** assets are served by explicit FastAPI routes; add one additive
  `app.mount("/fonts", StaticFiles(...))` so `/fonts/*.woff2` resolves. This is the
  **only** backend change.
- **Compatibility contract (do not break):** the refreshed markup must preserve every
  DOM `id` that `app.js` queries (~32 ids) and `styles.css` must define every CSS
  classname `app.js` generates at runtime (~25 classes). No change to the
  WebSocket/API contract, event types, or `state` shape.
- **Markdown:** renderer extracted to its own `pocket/web/md.js`
  (`window.PocketMd.formatMd`), escape-safe, with a browser test harness.
- **PWA:** keep `manifest.webmanifest` + `sw.js`; bump the service-worker cache
  version and precache the new font files; warm `theme_color`.
- **Persistence/scope:** no database, no auth, no agent/safety changes. Deploy via
  `systemctl --user restart claude-pocket.service`.

---

## Phase 1: Foundation — warm shell, fonts, fluid layout

**User stories**: As a user, I open Pocket Claude and see a modern, warm-themed
interface that works well on both my phone and my PC, reflowing as the window
resizes.

### What to build

The end-to-end visual + structural foundation: self-host the fonts and serve them
(`/fonts` mount), restructure `index.html` into the responsive app shell (sidebar +
main column, all existing ids preserved), and write the warm `styles.css` token
system and the container-query layout. After this phase the app loads in the warm
theme with Fraunces/Inter, and the sidebar↔drawer layout switches live with width.

*Detailed reference: Tasks 1, 3, 4.*

### Acceptance criteria

- [ ] Six woff2 files exist under `pocket/web/fonts/` and `/fonts/inter-400.woff2` returns HTTP 200.
- [ ] `index.html` contains every required DOM id (grep check passes) and loads `md.js` before `app.js`.
- [ ] App renders in the warm-light palette; Fraunces is visible for the brand/headings (not a serif fallback).
- [ ] On a wide window: persistent sidebar + centered chat column (~64rem). On a narrow window: drawer behind ☰ + full-bleed chat. Resizing reflows live at ~860px.
- [ ] `styles.css` defines every runtime classname `app.js` emits (grep check passes).

---

## Phase 2: Conversation feel — messages, rich markdown, tool cards

**User stories**: As a user, my conversation renders beautifully — rich markdown,
copyable code blocks, and readable, expandable tool output — and on desktop I see
the active conversation title.

### What to build

The chat experience: extract and upgrade the markdown renderer (`md.js`) with a
red→green browser test, wire `app.js` to use it, add code-copy behavior, the warm
empty state, and the desktop conversation title. Style message bubbles (user coral /
assistant card), thinking blocks, streaming caret, and tool cards (colored by tool
type, expand/collapse, red/green diffs).

*Detailed reference: Tasks 2, 5 (and the message/tool styles in Task 4 Step 3).*

### Acceptance criteria

- [ ] `__mdtest.html` reports **11/11 PASS** in the browser; `app.js` references only `PocketMd.formatMd` (no inline definition).
- [ ] An assistant reply renders headings, lists, links, inline code, and fenced code blocks with a working **Copy** button.
- [ ] User/assistant bubbles, thinking blocks, and the streaming caret match the warm design.
- [ ] Tool cards expand/collapse; Edit/Write show red/green diff lines; the context ring fills and shifts color as usage grows.
- [ ] On desktop, the top bar shows the active conversation title (updates on open/rename/switch); the empty state shows the Fraunces "What are we building?" prompt.

---

## Phase 3: Chrome & ship — login, modals, PWA, deploy

**User stories**: As a user, the login screen, modals, and the installed PWA all
match the new look, and the refresh is live on my device.

### What to build

Finish the surrounding chrome and ship: restyle `login.html`, confirm the
audit/digest/folder-browser modals and toasts are skinned by the new `styles.css`,
update `manifest.webmanifest` (warm colors, orientation `any`), bump the
service-worker cache to `pocket-v4` and precache the fonts, then deploy and verify
on phone + PC.

*Detailed reference: Tasks 6, 7 (and the modal/login styles in Task 4 Step 4).*

### Acceptance criteria

- [ ] Login page matches the warm theme and still logs in (ids `login-form`/`pw`/`login-btn`/`login-err` intact).
- [ ] Audit log, project-context, and folder-browser modals + toasts render correctly in the warm theme.
- [ ] `manifest.webmanifest` uses warm `theme_color`/`background_color` and `orientation: "any"`; `sw.js` cache is `pocket-v4` and precaches the font files.
- [ ] Service restarts cleanly; all assets return 200; after a hard reload the app is fully on the new design on both phone and PC.
- [ ] Dev-only `__mdtest.html` removed from `pocket/web/` after verification.
