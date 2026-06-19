# Pocket Claude — Files View (browse, open, edit & save)

**Date:** 2026-06-19
**Status:** Design approved, pending implementation plan

## Problem

Pocket Claude is a mobile/desktop chat front-end to Claude Code on the home box, reachable
from anywhere via Tailscale Funnel. Today the only way to touch a file on the machine from
Pocket is to *ask Claude* to do it. Ibrahim wants to **open a file directly from the app,
edit its text, and save it back to disk — from anywhere**, without going through a chat turn
or dropping to the ttyd terminal.

The app already has half the machinery: `projects.browse()` / `GET /api/browse` walks the
filesystem for the project picker — but it lists **directories only**, never files, and
there is no way to read or write file contents. This feature extends that machinery into a
real file browser + editor.

## Goal

A dedicated **Files** view in the PWA:

1. Browse the whole machine (same trust level as the terminal).
2. Tap a file to open it.
3. Edit its text in an in-app editor.
4. Save back to disk, writing a `.bak` backup first.
5. Every save is logged to the existing audit log.

### Non-goals (YAGNI — explicitly out of scope, confirmed in brainstorming)

- **No create / rename / delete.** Save (overwrite of an existing file) only. A save to a
  path that doesn't exist is a 404, not a create.
- **No syntax highlighting / code-editor library.** A plain monospace `<textarea>`. The app
  is deliberately *no build step, no external requests, self-hosted only* (CSP blocks CDNs);
  vendoring CodeMirror/Monaco would reintroduce a build pipeline and cut against that ethos.
- **No in-app diff/merge, no git operations.** Recovery is the `.bak` file plus the user's
  own git.
- **No multi-file tabs.** One file open at a time.
- **No download-to-device as a primary feature.** A raw-bytes endpoint exists (needed for
  image preview), and binary/oversized files expose a Download link via it, but there is no
  separate "export" UX.

## Decisions (from brainstorming)

| Question | Decision |
|----------|----------|
| Core action | View **+ edit + save** |
| Scope | **Anywhere on the machine** (same trust as the terminal) |
| Entry point | **Dedicated full-screen Files view** |
| Operations | **Save (overwrite)** + **log the changes** (create/rename/delete excluded) |
| Save safety | **Write a `.bak` backup, then overwrite** |
| Editor tech | **Plain `<textarea>`** (no highlighting) — approved |
| Edit size cap | **1 MB** (text larger than this is read-only, metadata only) |

## Architecture

```
phone/PC PWA  ──HTTPS──>  Funnel :8443  ──>  uvicorn 127.0.0.1:7682 (FastAPI)
  Files view (web/app.js + styles.css)        server/files.py  (list / read / write / raw)
    ├ GET  /api/files/list?path=               server/app.py    (4 routes, require_auth)
    ├ GET  /api/files/read?path=               store.add_audit(...) on save  ──> existing
    ├ POST /api/files/save  {path, content}                                     Audit modal
    └ GET  /api/files/raw?path=   (image preview / binary download)
```

Auth, transport, and the public edge are unchanged. The feature is purely additive: a new
server module, four routes, and a new client view.

## Backend — `server/files.py` (new module)

A focused module mirroring the existing one-concern-per-file layout (`auth`, `push`,
`digest`, `projects`, `debugdump`). Pure functions over `pathlib.Path`; no global state.

### Constants
- `MAX_EDIT_BYTES = 1_000_000` — files larger than this are not editable (metadata only).
- `TEXT_EXTS` / `IMAGE_EXTS` — extension hints for `kind` classification.
- Reuse `projects._SKIP_BROWSE` to keep known-noise directories
  (`node_modules`, `.git`, `__pycache__`, `.venv`, `venv`, `.cache`, `.npm`) out of listings,
  **but show files** — including dotfiles and dotfile dirs not on that list, so configs like
  `.env`/`.bashrc` are reachable and editable. Only the named noise directories are skipped.

### `kind` classification
`classify(path) -> "dir" | "image" | "text" | "binary"`:
- directory → `dir`
- image extension → `image`
- otherwise sniff the first ~8 KB: if it contains a NUL byte or fails UTF-8 decode → `binary`,
  else → `text`. (Extension is a hint; the sniff is authoritative for text vs binary.)

### Functions
- `list_dir(path: str | None) -> dict`
  Returns `{path, parent, entries:[{name, path, is_dir, is_git, size, kind}]}`.
  - Start at `path` if given and valid, else `$HOME`.
  - Sort **dirs first**, then files, each alphabetically (case-insensitive).
  - Skip the known-noise directories (as `browse()` does); list everything else incl. files.
  - `is_git` true for a dir containing `.git` (matches `browse()`).
  - `size` in bytes for files (`None`/0 for dirs).

- `read_file(path: str) -> dict`
  Returns `{path, kind, size, editable: bool, content: str | None, reason: str | None}`.
  - Missing or not-a-file → raise (404 at the route layer).
  - `kind == "text"` and `size <= MAX_EDIT_BYTES` → `editable: true`, `content` = UTF-8 text.
  - `kind == "text"` but too big → `editable: false`, `content: None`, `reason: "too_large"`.
  - `kind in ("image","binary")` → `editable: false`, `content: None`,
    `reason: "image" | "binary"` (client fetches `/api/files/raw` for these).

- `write_file(path: str, content: str) -> dict`
  Returns `{ok: true, bytes, backup}`.
  - The target **must already exist and be a regular file** → else raise (404). (No create.)
  - Backup: copy current contents to a sibling `"<name>.<YYYYMMDD-HHMMSS>.bak"` next to the
    file (timestamped so repeated saves don't clobber a single `.bak`). `backup` = its path.
  - Then overwrite the original with `content` encoded UTF-8.
  - Best-effort: if the backup write fails (e.g. read-only dir), abort the save and raise —
    never overwrite without a backup.

- `raw_path(path: str) -> Path`
  Resolve + validate an existing regular file for `FileResponse` (image preview / download).

### Path handling / safety
- Every path is `Path(p).expanduser().resolve()`.
- "Anywhere on the machine" is intended, so there is **no sandbox root** to enforce — the gate
  is auth (every route is `Depends(require_auth)`) plus "the path must resolve to something
  that exists." This matches `projects.is_allowed()` ("any existing directory is selectable")
  and the agent's existing full-autonomy posture.
- Reject only: nonexistent paths, and for read/write a path that isn't a regular file.

## Backend — routes in `server/app.py`

All under `Depends(require_auth)`, placed near the existing `# ---------- projects ----------`
block (they share the filesystem-browsing concern):

- `GET /api/files/list?path=` → `files.list_dir(path)`
- `GET /api/files/read?path=` → `files.read_file(path)` (404 on missing/not-a-file)
- `POST /api/files/save` body `{path, content}` →
  `files.write_file(path, content)`, then
  `store.add_audit(None, "pocket.file_save", {"path": path, "bytes": n, "backup": bak}, "saved")`.
  Returns the `write_file` result. (404 if the file doesn't exist.)
- `GET /api/files/raw?path=` → `FileResponse(files.raw_path(path))` (404 on missing/not-a-file).

`store.add_audit` already truncates `tool_input` to 4000 chars and the existing
`GET /api/audit` + "🛡 Audit log" modal render any `tool_name`, so saves appear there with no
extra UI work. (We do **not** log the file *content*, only path/size/backup — keeps the audit
row small and avoids persisting file bodies in the DB.)

## Frontend — Files view in `web/`

### Entry & layout
- New sidebar button **"🗂 Files"** in the `.drawer-foot` group of `index.html`, beside
  Audit / Notifications / Digest / Debug.
- A new full-screen view. Implementation: a `#files-view` container (sibling of the chat
  `.main` content) toggled visible by adding a class on `#app` (e.g. `app.classList.toggle
  ("files-open")`). Full-bleed on phone; occupies the main column on desktop. A back/close
  control returns to chat. The drawer/sidebar still works for switching away.

### Browser pane
- Breadcrumb / current-path line (reuse `.fb-path` styling).
- Listing built with the existing `elem()` helper: dirs first (`📁`, optional `git` chip),
  then files with a kind icon (📄 text · 🖼 image · ⬚ binary) and a small size label.
- ".." row to go up (when `parent` present); tap a dir to descend; tap a file to open it.
- Initial path: the currently selected project (`state.project.path`), falling back to `$HOME`
  server-side.

### Editor pane
- Header: file path (ellipsized), size, a **Save** button, and an unsaved-changes dot.
- Body by `kind`/`editable`:
  - **editable text** → monospace `<textarea class="code">` prefilled with `content`.
    Tab key inserts a `\t` (preventDefault) rather than moving focus.
  - **image** → `<img src="/api/files/raw?path=…">` preview.
  - **too_large / binary** → a notice with the size and a **Download** link to
    `/api/files/raw?path=…`.
- **Dirty tracking:** compare textarea value to the loaded content; show the dot when dirty;
  `beforeunload` / in-app navigation guard prompts to confirm before discarding edits.
- **Save:** `POST /api/files/save`; on success `toast("Saved · .bak written")`, clear dirty
  state, and update the shown size. Errors surface through the existing `api()` → toast path.

### Other client touches
- New `.files-*` CSS in `styles.css`, reusing the `.fb-*` / modal vocabulary; warm theme,
  container-query aware (consistent with the 2026-06-18 UI refresh).
- Bump the service-worker cache name (`pocket-v5` → `pocket-v6`) in `web/sw.js` and add the
  view's assets so the shell updates on next load.

## Error handling

| Case | Behavior |
|------|----------|
| Read/save/raw of a missing path | 404 → `api()` shows the detail as a toast |
| Save to a path that isn't an existing regular file | 404 (no create) |
| Non-UTF-8 / NUL-containing "text" file | classified `binary`, read-only, Download offered |
| File > 1 MB | read-only (`reason: too_large`), Download offered |
| Backup write fails | save aborts, error toast — original never overwritten |
| Auth missing/expired | existing `api()` 401 handler redirects to `/login` |

## Testing

- **pytest** for `server/files.py` (in the existing `tests/` layout), against a `tmp_path`:
  - `list_dir`: dirs-first ordering, files listed, noise dirs skipped, `is_git`, sizes.
  - `classify`: text vs image vs binary (NUL byte; non-UTF-8 bytes).
  - `read_file`: editable text returns content; oversized → `too_large`; binary → `binary`;
    missing → raises.
  - `write_file`: writes a timestamped `.bak` with the **old** contents, overwrites with new;
    missing target raises; backup-failure aborts without overwriting.
- **Manual**: open the Files view on phone + desktop — browse, edit a text file, save,
  confirm the `.bak` appears and the save shows in the Audit log; preview an image; confirm a
  large/binary file is read-only with a working Download link; confirm the unsaved-changes
  guard fires.

## Files touched

| Path | Change |
|------|--------|
| `pocket/server/files.py` | **new** — list / read / write / raw + classify helpers |
| `pocket/server/app.py` | **+4 routes** under the projects block |
| `pocket/web/index.html` | "🗂 Files" sidebar button + `#files-view` container |
| `pocket/web/app.js` | Files view: browser pane, editor pane, dirty/save logic |
| `pocket/web/styles.css` | `.files-*` styles |
| `pocket/web/sw.js` | cache bump `pocket-v5` → `pocket-v6` |
| `pocket/tests/test_files.py` | **new** — unit tests for `files.py` |

After code changes: `systemctl --user restart claude-pocket.service` (no auto-reload).
