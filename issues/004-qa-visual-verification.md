# Issue 004: QA — manual visual verification (phone + PC)

**Type:** HITL
**Blocked by:** #001, #002, #003

## Parent PRD

`docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`

## What to build

The final human verification pass. After all implementation slices are deployed,
open `https://claude-box.your-tailnet.ts.net:8443` on **both a phone and a PC** and
confirm the refresh end-to-end. Hard-reload once (or DevTools → Application → Service
Workers → Update) to clear the old `pocket-v3` service worker.

## Manual QA plan

- [ ] **Theme:** warm light palette throughout; Fraunces visible for brand/headings (not Times/Georgia fallback); Inter for body.
- [ ] **Phone layout:** ☰ opens the drawer with slide + scrim; tapping the scrim closes it; chat is full-bleed; composer is a rounded pill.
- [ ] **Desktop layout:** persistent sidebar; active conversation title in the top bar; chat centered (~64rem); dragging the window narrower/wider reflows between layouts live at ~860px.
- [ ] **Markdown:** a real assistant reply shows headings, lists, links, inline code, and a fenced code block; the **Copy** button copies the code.
- [ ] **Tool cards:** expand/collapse on tap; Edit/Write show red/green diff lines; Bash/Read/etc. show the right accent color.
- [ ] **Context ring:** fills and shifts color (coral → amber → red) as usage grows.
- [ ] **Running state:** send button morphs into a pulsing Stop button while Claude works; auto-scroll follows streaming.
- [ ] **Chrome:** audit log, project-context, and folder-browser modals look correct; toasts appear; login page matches.
- [ ] **PWA:** reinstall/refresh shows the warm theme color; app is usable in landscape on desktop.
- [ ] **Reduced motion:** with OS "reduce motion" on, animations are suppressed.
- [ ] **Regression:** sending messages, switching projects/conversations, attaching an image, enabling notifications, and deleting a conversation all still work.

## User stories addressed

- All — this is the cross-cutting acceptance gate for the refresh.
