# Pocket Claude — UI/UX Refresh

- **Date:** 2026-06-18
- **Status:** Approved (design)
- **Scope:** Front-end only — `pocket/web/`
- **Mockups:** `.superpowers/mockups/direction-a-v2.html` (approved direction + layout)

## 1. Goal

Refresh Pocket Claude's chat interface to feel modern and polished, and make it
work well on **both phone and PC** (today it is mobile-only). This is a
presentation-layer redesign: all existing functionality stays exactly as-is and
only the look, layout, and interaction feel change.

## 2. Scope

**In scope (re-skin / restructure):**
- `pocket/web/index.html` — markup restructured for the responsive shell.
- `pocket/web/styles.css` — full rewrite to the new theme + fluid layout.
- `pocket/web/app.js` — richer markdown rendering, tool-card/diff rendering,
  drawer/scroll/micro-interaction behavior. **No change to API calls, the
  WebSocket protocol, or state shape.**
- `pocket/web/login.html` — restyled to match.
- `pocket/web/manifest.webmanifest` — update `theme_color` / `background_color`
  to the warm palette; relax `"orientation": "portrait"` to `"any"` so it isn't
  forced portrait on desktop.
- `pocket/web/fonts/` (new) — self-hosted woff2 font files.
- `<meta name="theme-color">` in both HTML files → warm background color.

**Out of scope (unchanged):**
- All Python server code (`pocket/server/*`), the agent SDK wiring, safety,
  auth, push, digest, projects, store.
- Endpoints, request/response shapes, WebSocket message types.
- App icons (current `◐` icons kept). Optional warm re-color is a follow-up,
  not part of this work.

**No dark mode.** Per decision, ship the single warm-light theme only.

## 3. Visual direction — "Claude Warm"

Warm, editorial, on-brand (Anthropic coral/clay accent). Light theme only.

### Color tokens (CSS custom properties on `:root`)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#F4EFE7` | app background (warm paper) |
| `--surface` | `#FFFFFF` | cards, bubbles, inputs |
| `--surface2` | `#FBF7F1` | sidebar, recessed areas |
| `--text` | `#26211B` | primary text |
| `--muted` | `#7C7264` | secondary text |
| `--faint` | `#A89C8B` | placeholders, hints |
| `--line` | `#E8DECE` | borders / dividers |
| `--accent` | `#D97757` | coral/clay — buttons, accents, send |
| `--accent-deep` | `#C25E3F` | accent text on light, hovers |
| `--accent-ink` | `#FFFFFF` | text/icon on accent fills |
| `--user-bg` | `#D97757` | user bubble fill |
| `--user-text` | `#FFF7F2` | user bubble text |
| `--asst-bg` | `#FFFFFF` | assistant bubble |
| `--asst-line` | `#EBE2D4` | assistant bubble border |
| `--tool-bg` | `#FBF6EF` | tool-card background |
| `--shadow` | `0 1px 2px rgba(80,60,40,.06), 0 6px 18px rgba(120,90,50,.05)` | resting elevation |
| `--shadow-lg` | `0 24px 60px rgba(120,90,50,.18)` | drawer / overlays |
| `--bubble-r` | `20px` | bubble radius |

Background carries a subtle warm radial wash:
`radial-gradient(120% 55% at 95% -8%, #F9E9DE 0%, transparent 52%)` over `--bg`.

Tool-card left-border colors (by tool kind):
- Bash → `#B5754F` (clay)  · Edit/Write → `#C2873F` (amber) ·
  Read/Grep/Glob → `#7C9A6E` (sage) · Error → `#C2503F` (red).

### Typography — self-hosted

- **Headings / brand / empty-state:** **Fraunces** (warm serif). Weights 500/600.
- **Body / UI / messages:** **Inter** (clean sans). Weights 400/500/600/700.
- **Code / tool output:** system monospace stack (`ui-monospace, Menlo, Consolas, monospace`).
- Both families are SIL OFL-licensed. Download `.woff2` at build time into
  `pocket/web/fonts/`, declare via `@font-face` with `font-display: swap`.
  **No runtime external font requests** (fits the tailnet/offline posture).
- CSS vars: `--serif: "Fraunces", Georgia, serif;` `--sans: "Inter", system-ui, sans-serif;`
  Georgia/system remain as graceful fallbacks if a file is missing.

## 4. Layout — fluid & responsive

Single layout that reflows by **container width** (CSS container queries on the
app root: `container-type: inline-size`). Breakpoint at **860px** of the app's
own width — so it adapts whether driven by viewport or by a constrained
container.

**Desktop (app width ≥ 860px):**
- Persistent **left sidebar** (~288px): Fraunces brand wordmark, `＋ New chat`,
  project picker, conversation list, footer actions (Audit log, Notifications,
  Project context, Sign out).
- **Main column:** slim top bar (active conversation title in Fraunces + branch,
  context ring on the right) → chat → composer.
- Chat content centered in a **wide, fluid column capped at 64rem (~1024px)** so
  long replies stay readable on large monitors. Composer + quick chips align to
  the same column width.

**Mobile (app width < 860px):**
- Sidebar becomes an **off-canvas drawer** behind `☰` with a scrim + slide
  transition; **swipe-to-close**.
- Top bar shows `☰` + project pill + context ring.
- Chat is full-bleed; composer full width.

Implementation note: the flex/block split lives on an inner `.shell` element
(the app root only provides the query context), since an element cannot respond
to its own container query.

## 5. Components

- **Top bar** — sticky, translucent (`backdrop-filter: blur`), warm tint. Mobile:
  `☰` + project pill (name + branch) + ring. Desktop: conversation title + ring.
- **Context ring** — SVG arc; animates the dash on change; stroke shifts
  coral → deeper clay as usage approaches full.
- **Message bubbles** — user: coral fill, right, tail at bottom-right; assistant:
  white card + `--shadow`, left, tail at bottom-left. Rise+fade entry animation.
- **Markdown rendering (`app.js`)** — extend the current minimal renderer to:
  headings, ordered/unordered lists, links, italics, blockquotes, inline code,
  and fenced code blocks. **Code blocks get a copy button + optional language
  label.** Keep rendering escape-safe (escape first, then format) as it is today.
- **Tool cards** — colored left border by kind, header (tool name + one-line
  summary + chevron), smooth expand/collapse, monospace body. **Edit/Write render
  diff lines** in red/green.
- **Thinking blocks** — muted italic, pulsing dot while active, collapsed by default.
- **Streaming** — blinking caret on the live bubble; smooth append.
- **Empty state** — centered Fraunces prompt ("What are we building?") with
  quick-action chips beneath.
- **Composer** — rounded pill containing 📎 attach, growing textarea, and a
  circular send button. Attachment thumbnails row above when images are queued.
- **Quick chips** — horizontally scrollable on mobile; centered to the column on desktop.
- **Drawer / modals (audit, digest, folder browser) / toasts** — re-skinned to
  the warm palette; same behavior.
- **Login page** — warm card, Fraunces wordmark, coral unlock button.

## 6. Micro-interactions

- Message entry: subtle rise + fade-in.
- Send button: press-scale; morphs into a pulsing **Stop** button while running.
- Drawer: slide + scrim fade; swipe-to-close on mobile.
- Auto-scroll to bottom while streaming; show a "↓ jump to latest" pill when the
  user has scrolled up.
- Tap/active feedback on rows, chips, buttons.
- Toasts for actions (copy, errors, etc.).

## 7. Accessibility

- Respect `prefers-reduced-motion`: disable rise/pulse/slide animations, keep
  instant state changes.
- Maintain WCAG-AA contrast for text on `--bg`/`--surface`/`--accent`.
- Visible focus states for keyboard use (now that it runs on desktop).
- Tap targets ≥ 44px on touch.

## 8. Constraints / notes

- PWA: keep `manifest.webmanifest` + `sw.js` working; bump the service-worker
  cache version and add the font files to the precache list so they're available
  offline.
- No backend changes — verify the refreshed `app.js` still speaks the existing
  WebSocket/API contract unchanged.
- Restart after deploy: `systemctl --user restart claude-pocket.service`.
- Repo is not a git repository, so this design doc is not committed (noted for
  the process; nothing to do).

## 9. Non-goals

- Dark mode.
- Icon redesign.
- Any change to agent behavior, safety, auth, projects, push, or digest logic.
