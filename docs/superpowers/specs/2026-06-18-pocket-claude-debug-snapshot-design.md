# Pocket Claude — Debug Snapshot

**Date:** 2026-06-18
**Status:** Design approved, pending implementation plan

## Problem

When Ibrahim uses Pocket Claude on his phone and something goes wrong, he wants to
hand the problem to Claude Code (running in the terminal on the same box) and have
Claude see **exactly what he saw** — without describing it from memory or copy-pasting.

Three classes of "something's wrong" must all be covered (confirmed in brainstorming):

1. **Visual / rendering** — markdown looks wrong, layout broken on phone, a tool card
   renders weird, text overflows. Requires *seeing the screen*.
2. **Claude behaved wrong** — bad answer, wrong tool, misunderstanding. Requires the full
   transcript plus tool inputs/outputs.
3. **Crash / error / blank** — something threw, the WebSocket dropped, a toast said
   "failed", the screen went blank. Requires client-side console/network/WS state and
   server logs.

The existing persistence (`pocket.db`) holds conversations, messages (with tool I/O in
`meta`), and a per-tool audit log — but it does **not** capture the visual rendering, any
client-side error, dropped WebSocket events, or server-side tracebacks. A plain DB read is
therefore insufficient. The capture must run **in the browser** and merge in server-side
data.

## Goal

A **Debug Snapshot**: a one-tap (or automatic) capture that bundles everything about a
conversation at a moment in time into a folder on the box that Claude Code reads directly.
No cloud round-trip, no copy-paste — the DB and Claude Code are on the same machine.

### Non-goals (YAGNI)

- No snapshot-listing/browsing API — Claude Code reads the filesystem directly.
- No in-browser PNG rasterizer (html2canvas) — rejected for fidelity bugs and for cutting
  against Pocket's no-build / no-Node ethos. A native phone screenshot covers pixel-perfect
  cases instead.
- No retention/cleanup policy in v1 — dumps are gitignored and small; prune manually.
- No JS test harness — the project is deliberately no-build.

## What a snapshot contains

A snapshot is a folder. It merges **client-side** data (only the browser knows this) with
**server-side** data (assembled from the DB + system).

### Client-side (captured in the browser, POSTed to the server)

| Piece | Covers | How |
|---|---|---|
| Rendered chat DOM (`#chat` `outerHTML`) | Visual | Serialized as-is |
| Client log ring buffer (last ~200 events) | Crash/error | Hooks on `console.log/warn/error`, `window.onerror`, `unhandledrejection`, WebSocket open/close/error (incl. close code), failed `api()` calls, every toast/notice shown to the user — each entry `{t, level, kind, msg}` |
| Environment | Repro fidelity | `userAgent`, viewport W×H, `devicePixelRatio`, PWA `display-mode`, `navigator.onLine`, service-worker controller state + cache version, `location.href` |
| Client state | Behavioral | `convId`, project path/name/branch, `running`, `ws.readyState`, attachment count, turn-in-progress flag (no secrets exist client-side) |
| Optional native screenshot | Pixel-perfect visual | Reuses existing `POST /api/upload` → `/scratch/<name>`; the returned path is referenced in the bundle |
| Note | Context | One free-text line: "what looks wrong" |

The client payload also carries `{auto: bool, reason: string}` so the server can distinguish
manual from automatic captures.

### Server-side (assembled by the new endpoint from DB + system)

| Piece | Covers | Source |
|---|---|---|
| Full transcript (incl. tool inputs/outputs in `meta`) | Behavioral | `store.get_messages(conv_id)` |
| Conversation record (title, `project_path`, `claude_session_id`, timestamps) | Repro | `store.get_conversation(conv_id)` |
| Audit log for the conversation | Behavioral | `store.list_audit(conv_id=conv_id)` |
| Server journal tail (~300 lines, light secret-pattern scrub) | Server-side crash/error | `journalctl --user -u claude-pocket.service -n 300 --no-pager` |
| Run-active flag | Repro | `agent.manager.is_active(conv_id)` |
| Current git commit of the repo | Repro | `git rev-parse HEAD` (and short status) |

**Secret scrub:** drop any journal line matching a case-insensitive pattern of
`token`, `secret`, `password`, `authorization`, `api[_-]?key`, `bearer`, `credential`,
replacing it with `«scrubbed»`. Cheap insurance; bundles are local + gitignored regardless.

### Output files (written into the snapshot folder)

- `snapshot.json` — all structured data above (client payload + server-assembled blocks).
- `snapshot.html` — **standalone, self-contained**: the captured chat DOM, with the
  contents of `web/styles.css` inlined in a `<style>` tag, wrapped in a container constrained
  to the captured viewport width (and a note line showing UA / viewport / commit). Opening it
  in a desktop browser reproduces the exact rendering at the exact phone width. The inlined
  CSS still references fonts at the web-absolute `/fonts/...` paths, which do not resolve over
  `file://`; rewrite those `@font-face` URLs to absolute `file://` paths into the repo's
  `web/fonts/` so fonts render when the file is opened directly (the browser falls back to
  Inter/serif if a path is wrong). If `styles.css` cannot be read, the DOM is still written
  with an inline note.
- The optional screenshot is **not** copied; `snapshot.json` references its `/scratch/<name>`
  path (the image already lives under `pocket/scratch/`).

## Triggers

### Manual

A `🐛 Save debug snapshot` button in the drawer foot (alongside Audit log / View project
context). Tap → small modal with an optional note field and an optional "attach screenshot"
control (the latter reuses the existing upload flow). Confirm → client gathers its data →
`POST /api/debug/snapshot` → server assembles + writes the folder → toast
`Saved: <folder-name>` so Ibrahim can tell Claude which one.

### Auto-on-error

`PocketDebug.init()` installs global hooks at boot:

- `window.addEventListener("error", …)` and `"unhandledrejection"` → append to ring buffer
  **and** fire an automatic snapshot.
- WebSocket `onerror` and abnormal `onclose` (close code not in `{1000, 1001}`) → append to
  ring buffer; fire an automatic snapshot.
- `api()` failures and `handleEvent` `"error"`/`"blocked"` events → append to ring buffer
  (these are surfaced to the user already; logged for context, no auto-fire on their own).

Auto snapshots are **debounced to at most one per 30 seconds** so an error loop cannot spam
the disk. They carry `{auto: true, reason}`.

### Iron rule

All capture is wrapped in try/catch. If a sub-capture fails, its section records
`{error: <message>}` and capture continues. **The debug tool must never break the app.**

## Components / code units

Each unit has one clear purpose, a small interface, and is testable/understandable on its own.

### `web/debug.js` (new) — client capture module

Mirrors the existing `web/md.js` / `PocketMd` pattern (a plain global, no build step).
Exposes a `PocketDebug` global:

- `PocketDebug.init(getContext)` — installs the console/error/WebSocket hooks and the ring
  buffer. `getContext` is a callback supplied by `app.js` returning the current client state
  (convId, project, running, ws.readyState, etc.) so `debug.js` stays decoupled from app
  internals.
- `PocketDebug.log(kind, level, msg)` — append an entry to the ring buffer; called by
  `app.js` for WS/notice/api events it already handles.
- `PocketDebug.snapshot({note, screenshotPath, auto, reason})` — gather client data
  (DOM, ring buffer, environment, state via `getContext`), `POST /api/debug/snapshot`,
  return the created folder name. Debounce logic for auto-fires lives here.

`app.js` changes are minimal: call `PocketDebug.init(() => ({…state…}))` in `boot()`, wire
the drawer button, and feed existing WS/notice/api events into `PocketDebug.log(...)`.

### `server/debugdump.py` (new) — snapshot assembler

- `build_snapshot(conv_id, client_payload) -> dict` — pulls transcript/conversation/audit
  from `store`, tails + scrubs the journal, reads the git commit, inlines `styles.css`,
  writes the folder (`snapshot.json` + `snapshot.html`), and returns
  `{folder, files, bytes}`. Each external read (journal, git, css) is independently
  try/caught so one failure degrades to `{error}` rather than aborting the bundle.

### `server/app.py` — one new route

- `POST /api/debug/snapshot` (auth-guarded via `Depends(require_auth)`): reads the JSON
  client payload, calls `debugdump.build_snapshot(conv_id, payload)`, returns
  `{folder, ok: true}`.

### Small touches

- `server/config.py`: add `DEBUG_DUMP_DIR = POCKET_DIR / "debug-dumps"` and `mkdir`.
- `web/index.html`: add the `🐛 Save debug snapshot` button to `.drawer-foot`; add
  `<script src="/debug.js"></script>` before `app.js`; add a `GET /debug.js` route in
  `app.py` (mirrors `/md.js`).
- `web/sw.js`: precache `/debug.js`; bump cache name `pocket-v4` → `pocket-v5`.
- `.gitignore`: add `pocket/debug-dumps/`.

## Data flow

```
[phone PWA]                                  [box: uvicorn 127.0.0.1:7682]
 user taps 🐛  ──or── auto-on-error
      │
 PocketDebug.snapshot()
   gather: DOM, ring buffer, env, state, note, screenshotPath
      │  POST /api/debug/snapshot  {conv_id, client_payload}
      ▼
                                   debugdump.build_snapshot(conv_id, payload)
                                     store.get_messages / get_conversation / list_audit
                                     journalctl tail + scrub
                                     git rev-parse HEAD
                                     read web/styles.css → inline
                                     write debug-dumps/<ts>-conv<id>-<hash>/
                                        snapshot.json
                                        snapshot.html   (standalone, viewport-locked)
      ◀── {folder, ok}
 toast "Saved: <folder>"
                                   ── later ──
                                   Claude Code:  ls -t pocket/debug-dumps/ ; open snapshot.html
```

## Storage, security, privacy

- Folder name: `pocket/debug-dumps/<unixtime>-conv<id>-<shorthash>/` (shorthash = first 8 of
  a uuid, so concurrent captures never collide).
- `pocket/debug-dumps/` is **gitignored** — bundles contain conversation content, file paths,
  and server log lines, and must never be committed. They stay local on the trusted box.
- The endpoint is auth-guarded by the same session cookie as every other API route.
- No secrets are written: client state has none; the journal tail is secret-scrubbed; the
  signing key / VAPID / password / credentials are never touched.

## Error handling (summary)

| Failure | Behavior |
|---|---|
| A client sub-capture throws | That section → `{error}`, capture continues |
| `journalctl` unavailable (e.g. dev run) | Journal block → `{error}`, bundle still written |
| `git`/`styles.css` read fails | That block → `{error}`; `snapshot.html` still written (with note) |
| Rapid repeated auto-fires | Debounced to ≤1 per 30s |
| Endpoint error | Returns 500 with detail; client shows a toast, never crashes the app |

## Testing

- **`pocket/tests/test_debugdump.py` (pytest, server-side):**
  - Build a snapshot against a temp DB seeded with a conversation + messages + audit rows and
    a fake client payload; assert the folder, `snapshot.json`, and `snapshot.html` exist and
    that `snapshot.json` contains the transcript and the client payload.
  - Assert that a failing `journalctl` (monkeypatched to raise) and an unreadable
    `styles.css` both degrade to `{error}` blocks instead of raising, and the bundle is still
    written.
- **Client module:** manual verification — load the app, tap the button, force an error
  (`throw` in console / kill the WS), then open the produced `snapshot.html` and confirm it
  reproduces the rendering. No automated JS tests (no-build / no-Node project).

## Files touched

| Path | Change |
|---|---|
| `pocket/web/debug.js` | **new** — `PocketDebug` client capture module |
| `pocket/server/debugdump.py` | **new** — snapshot assembler |
| `pocket/server/app.py` | new `POST /api/debug/snapshot` + `GET /debug.js` routes |
| `pocket/server/config.py` | `DEBUG_DUMP_DIR` + mkdir |
| `pocket/web/index.html` | drawer button + `/debug.js` script tag |
| `pocket/web/app.js` | `PocketDebug.init(...)` in boot; feed WS/notice/api events to `PocketDebug.log` |
| `pocket/web/sw.js` | precache `/debug.js`; cache `pocket-v4` → `pocket-v5` |
| `pocket/tests/test_debugdump.py` | **new** — server-side tests |
| `.gitignore` | add `pocket/debug-dumps/` |

## Deploy note

No auto-reload: after merge, `systemctl --user restart claude-pocket.service`. The `sw.js`
cache bump (`pocket-v5`) forces clients to pick up the new `debug.js` and shell.
