# Pocket Claude — Files View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Files view to Pocket Claude that lets the user browse the whole machine, open a file, edit its text, and save it back to disk (writing a `.bak` first), with every save logged to the audit log.

**Architecture:** A new focused server module `server/files.py` (pure functions over `pathlib.Path`) exposes list/read/write/raw. Four thin auth-guarded routes in `server/app.py` wrap it; the save route also writes an audit row via the existing `store.add_audit`. The PWA gets a new full-screen Files view (vanilla JS, plain `<textarea>` editor — no build step, no external requests) added to `web/`.

**Tech Stack:** Python 3.12 / FastAPI / Starlette `TestClient`, pytest; vanilla JS PWA (no framework, no bundler), SQLite via `server/store.py`.

## Global Constraints

- **No build step, no external requests, no Node.** Client is hand-written JS/CSS; CSP blocks CDNs. Editor is a plain `<textarea>` — no syntax-highlight library.
- **Trust = auth only.** Full-machine access is intended (same as the terminal). Every route is `Depends(require_auth)`. The only path check is "it exists" (and, for read/write/raw, "is a regular file").
- **Save safety:** never overwrite without first writing a `.bak`. Saving to a non-existent path is a 404 — **no file creation** (create/rename/delete are out of scope).
- **Edit cap:** `MAX_EDIT_BYTES = 1_000_000`. Larger text is read-only.
- **Log, don't store bodies:** the audit row records `{path, bytes, backup}` only — never the file content.
- **Tests live in `pocket/tests/`** and import via `from server import ...`. Run from `pocket/` with the venv: `./.venv/bin/python -m pytest`.
- After server code changes: `systemctl --user restart claude-pocket.service` (no auto-reload).

---

### Task 1: `files.py` — constants + `classify_name` + `_looks_binary`

**Files:**
- Create: `pocket/server/files.py`
- Test: `pocket/tests/test_files.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `MAX_EDIT_BYTES: int` (= 1_000_000)
  - `IMAGE_EXTS: set[str]`, `BINARY_EXTS: set[str]`
  - `classify_name(name: str) -> str` → `"image" | "binary" | "text"` (extension-only; an icon hint for listings)
  - `_looks_binary(data: bytes) -> bool` → True if `data` has a NUL byte or is not valid UTF-8

- [ ] **Step 1: Write the failing test**

```python
# pocket/tests/test_files.py
from server import files


def test_classify_name_by_extension():
    assert files.classify_name("photo.PNG") == "image"
    assert files.classify_name("archive.zip") == "binary"
    assert files.classify_name("notes.md") == "text"
    assert files.classify_name("Makefile") == "text"      # no extension → text
    assert files.classify_name(".env") == "text"          # dotfile, no ext → text


def test_looks_binary():
    assert files._looks_binary(b"hello world") is False
    assert files._looks_binary("héllo".encode("utf-8")) is False
    assert files._looks_binary(b"PK\x03\x04\x00\x00") is True       # NUL byte
    assert files._looks_binary(b"\xff\xfe\xfa\xfb") is True         # invalid UTF-8
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.files'`

- [ ] **Step 3: Write minimal implementation**

```python
# pocket/server/files.py
"""Filesystem browse + read/write for the Files view.

Same trust level as the terminal: any path the user account can reach is fair
game. Auth is enforced at the route layer; here we only require that a path
resolves to something that exists (and, for read/write, a regular file).
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from . import projects

MAX_EDIT_BYTES = 1_000_000  # text larger than this is read-only (metadata only)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif"}
BINARY_EXTS = {
    ".zip", ".gz", ".tar", ".tgz", ".bz2", ".xz", ".7z", ".rar",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".bin", ".class", ".pyc",
    ".mp3", ".mp4", ".mov", ".avi", ".mkv", ".wav", ".flac", ".ogg",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".db", ".sqlite", ".sqlite3", ".wal", ".shm",
}


def classify_name(name: str) -> str:
    """Cheap, extension-only kind for directory listings (an icon hint). The
    authoritative text/binary decision happens in read_file via sniffing."""
    ext = Path(name).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in BINARY_EXTS:
        return "binary"
    return "text"


def _looks_binary(data: bytes) -> bool:
    """A blob is binary if it has a NUL byte or isn't valid UTF-8."""
    if b"\x00" in data:
        return True
    try:
        data.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add pocket/server/files.py pocket/tests/test_files.py
git commit -m "feat(pocket): files.py classify_name + binary sniff"
```

---

### Task 2: `files.py` — `list_dir`

**Files:**
- Modify: `pocket/server/files.py`
- Test: `pocket/tests/test_files.py`

**Interfaces:**
- Consumes: `classify_name`, `projects._SKIP_BROWSE` (the noise-dir set in `server/projects.py`).
- Produces: `list_dir(path: str | None) -> dict` returning
  `{"path": str, "parent": str | None, "entries": list[dict]}` where each entry is
  `{"name", "path", "is_dir": bool, "is_git": bool, "size": int | None, "kind": str}`.
  Dirs come first (alpha, case-insensitive), then files (alpha). Noise dirs from
  `_SKIP_BROWSE` are skipped; **dotfiles and other dot-dirs are listed**. Invalid/missing
  `path` falls back to `$HOME`.

- [ ] **Step 1: Write the failing test**

```python
# add to pocket/tests/test_files.py

def test_list_dir_orders_dirs_first_and_lists_files(tmp_path):
    (tmp_path / "zeta").mkdir()
    (tmp_path / "alpha").mkdir()
    (tmp_path / "node_modules").mkdir()          # noise dir -> skipped
    (tmp_path / "readme.md").write_text("hi")
    (tmp_path / ".env").write_text("SECRET=1")   # dotfile -> listed
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / ".git").mkdir()

    res = files.list_dir(str(tmp_path))

    assert res["path"] == str(tmp_path.resolve())
    assert res["parent"] == str(tmp_path.resolve().parent)
    names = [e["name"] for e in res["entries"]]
    assert "node_modules" not in names
    # dirs first (alpha), then files (alpha)
    assert names == ["alpha", "repo", "zeta", ".env", "readme.md"]
    by_name = {e["name"]: e for e in res["entries"]}
    assert by_name["alpha"]["is_dir"] is True and by_name["alpha"]["kind"] == "dir"
    assert by_name["repo"]["is_git"] is True
    assert by_name["readme.md"]["is_dir"] is False
    assert by_name["readme.md"]["size"] == 2
    assert by_name["readme.md"]["kind"] == "text"


def test_list_dir_bad_path_falls_back_to_home(tmp_path):
    res = files.list_dir(str(tmp_path / "does-not-exist"))
    assert res["path"] == str(Path.home().resolve())
```

Add `from pathlib import Path` to the test file's imports (top of file).

- [ ] **Step 2: Run test to verify it fails**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py::test_list_dir_orders_dirs_first_and_lists_files -v`
Expected: FAIL — `AttributeError: module 'server.files' has no attribute 'list_dir'`

- [ ] **Step 3: Write minimal implementation**

Append to `pocket/server/files.py`:

```python
def list_dir(path: str | None = None) -> dict:
    """List a directory's immediate children (dirs first, then files)."""
    try:
        base = (Path(path).expanduser() if path else Path.home()).resolve()
    except Exception:
        base = Path.home().resolve()
    if not base.is_dir():
        base = Path.home().resolve()

    dirs: list[dict] = []
    file_entries: list[dict] = []
    try:
        for name in sorted(os.listdir(base), key=str.lower):
            if name in projects._SKIP_BROWSE:
                continue
            p = base / name
            try:
                is_dir = p.is_dir()
            except OSError:
                continue
            if is_dir:
                dirs.append({
                    "name": name, "path": str(p), "is_dir": True,
                    "is_git": (p / ".git").exists(), "size": None, "kind": "dir",
                })
            else:
                try:
                    size = p.stat().st_size
                except OSError:
                    size = None
                file_entries.append({
                    "name": name, "path": str(p), "is_dir": False,
                    "is_git": False, "size": size, "kind": classify_name(name),
                })
    except OSError:
        pass

    parent = str(base.parent) if base != base.parent else None
    return {"path": str(base), "parent": parent, "entries": dirs + file_entries}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add pocket/server/files.py pocket/tests/test_files.py
git commit -m "feat(pocket): files.list_dir (dirs-first, files listed, noise skipped)"
```

---

### Task 3: `files.py` — `read_file` + `raw_path`

**Files:**
- Modify: `pocket/server/files.py`
- Test: `pocket/tests/test_files.py`

**Interfaces:**
- Consumes: `classify_name`, `_looks_binary`, `MAX_EDIT_BYTES`.
- Produces:
  - `raw_path(path: str) -> Path` — resolve an existing regular file; raise `FileNotFoundError` otherwise. (Used by both `read_file` and the raw route.)
  - `read_file(path: str) -> dict` returning
    `{"path": str, "kind": str, "size": int, "editable": bool, "content": str | None, "reason": str | None}`.
    `editable=True` with `content` for UTF-8 text ≤ cap. Otherwise `content=None` and
    `reason ∈ {"image", "too_large", "binary"}`. Missing/not-a-file → `FileNotFoundError`.

- [ ] **Step 1: Write the failing test**

```python
# add to pocket/tests/test_files.py
import pytest


def test_read_file_text_is_editable(tmp_path):
    f = tmp_path / "hello.py"
    f.write_text("print('hi')\n")
    res = files.read_file(str(f))
    assert res["kind"] == "text"
    assert res["editable"] is True
    assert res["content"] == "print('hi')\n"
    assert res["reason"] is None
    assert res["size"] == f.stat().st_size


def test_read_file_too_large_is_read_only(tmp_path):
    f = tmp_path / "big.txt"
    f.write_bytes(b"a" * (files.MAX_EDIT_BYTES + 1))
    res = files.read_file(str(f))
    assert res["editable"] is False
    assert res["content"] is None
    assert res["reason"] == "too_large"


def test_read_file_binary_is_read_only(tmp_path):
    f = tmp_path / "blob.dat"
    f.write_bytes(b"\x00\x01\x02ELF")
    res = files.read_file(str(f))
    assert res["kind"] == "binary"
    assert res["editable"] is False
    assert res["reason"] == "binary"


def test_read_file_image_is_read_only(tmp_path):
    f = tmp_path / "pic.png"
    f.write_bytes(b"\x89PNG\r\n\x1a\n")
    res = files.read_file(str(f))
    assert res["kind"] == "image"
    assert res["editable"] is False
    assert res["reason"] == "image"


def test_read_file_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        files.read_file(str(tmp_path / "nope.txt"))
    with pytest.raises(FileNotFoundError):
        files.read_file(str(tmp_path))   # a directory is not a regular file


def test_raw_path_returns_existing_file(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"data")
    assert files.raw_path(str(f)) == f.resolve()
    with pytest.raises(FileNotFoundError):
        files.raw_path(str(tmp_path / "missing"))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -k "read_file or raw_path" -v`
Expected: FAIL — `AttributeError: module 'server.files' has no attribute 'read_file'`

- [ ] **Step 3: Write minimal implementation**

Append to `pocket/server/files.py`:

```python
def raw_path(path: str) -> Path:
    """Resolve an existing regular file; raise FileNotFoundError otherwise."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(path)
    return p


def read_file(path: str) -> dict:
    """Read a file for the editor. Text under the cap returns content; images,
    binary, and oversized files return metadata only (the client fetches the
    raw bytes via the raw route)."""
    p = raw_path(path)
    size = p.stat().st_size

    if classify_name(p.name) == "image":
        return {"path": str(p), "kind": "image", "size": size,
                "editable": False, "content": None, "reason": "image"}
    if size > MAX_EDIT_BYTES:
        return {"path": str(p), "kind": "text", "size": size,
                "editable": False, "content": None, "reason": "too_large"}

    data = p.read_bytes()
    if _looks_binary(data):
        return {"path": str(p), "kind": "binary", "size": size,
                "editable": False, "content": None, "reason": "binary"}
    return {"path": str(p), "kind": "text", "size": size,
            "editable": True, "content": data.decode("utf-8"), "reason": None}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -v`
Expected: PASS (10 tests)

- [ ] **Step 5: Commit**

```bash
git add pocket/server/files.py pocket/tests/test_files.py
git commit -m "feat(pocket): files.read_file + raw_path (text/image/binary/too-large)"
```

---

### Task 4: `files.py` — `write_file` (`.bak` then overwrite)

**Files:**
- Modify: `pocket/server/files.py`
- Test: `pocket/tests/test_files.py`

**Interfaces:**
- Consumes: `raw_path`.
- Produces: `write_file(path: str, content: str) -> dict` returning
  `{"ok": True, "bytes": int, "backup": str}`. The target **must already exist** (else
  `FileNotFoundError` — no create). Writes the prior contents to a sibling
  `"<name>.<YYYYMMDD-HHMMSS>.bak"` first; if the backup write fails the original is **not**
  overwritten (the `OSError` propagates).

- [ ] **Step 1: Write the failing test**

```python
# add to pocket/tests/test_files.py

def test_write_file_backs_up_then_overwrites(tmp_path):
    f = tmp_path / "conf.txt"
    f.write_text("old contents")
    res = files.write_file(str(f), "new contents")

    assert res["ok"] is True
    assert res["bytes"] == len(b"new contents")
    assert f.read_text() == "new contents"

    backup = Path(res["backup"])
    assert backup.exists()
    assert backup.parent == f.parent
    assert backup.name.startswith("conf.txt.") and backup.name.endswith(".bak")
    assert backup.read_text() == "old contents"   # backup holds the PRIOR contents


def test_write_file_missing_target_raises_no_create(tmp_path):
    with pytest.raises(FileNotFoundError):
        files.write_file(str(tmp_path / "new.txt"), "x")
    assert not (tmp_path / "new.txt").exists()      # nothing created


def test_write_file_backup_failure_aborts_overwrite(tmp_path, monkeypatch):
    f = tmp_path / "conf.txt"
    f.write_text("original")

    def boom(self, data):                            # fail the .bak write
        raise OSError("read-only filesystem")

    monkeypatch.setattr(Path, "write_bytes", boom)
    with pytest.raises(OSError):
        files.write_file(str(f), "should not land")
    # write_bytes is patched, so re-read at the OS layer to confirm no overwrite:
    assert f.read_text() == "original"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -k write_file -v`
Expected: FAIL — `AttributeError: module 'server.files' has no attribute 'write_file'`

- [ ] **Step 3: Write minimal implementation**

Append to `pocket/server/files.py`:

```python
def write_file(path: str, content: str) -> dict:
    """Back up the current file to a timestamped sibling .bak, then overwrite.
    Refuses to create a new file: the target must already exist."""
    p = raw_path(path)                                 # raises if missing/not a file
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = p.with_name(f"{p.name}.{ts}.bak")
    backup.write_bytes(p.read_bytes())                 # if this fails, abort (no overwrite)
    data = content.encode("utf-8")
    p.write_bytes(data)
    return {"ok": True, "bytes": len(data), "backup": str(backup)}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_files.py -v`
Expected: PASS (13 tests)

- [ ] **Step 5: Commit**

```bash
git add pocket/server/files.py pocket/tests/test_files.py
git commit -m "feat(pocket): files.write_file with .bak backup before overwrite"
```

---

### Task 5: Routes in `app.py` + endpoint tests

**Files:**
- Modify: `pocket/server/app.py` (import `files`; add 4 routes after the `# ---------- projects ----------` block, before `# ---------- conversations ----------`)
- Modify: `pocket/tests/test_endpoint.py`

**Interfaces:**
- Consumes: `files.list_dir`, `files.read_file`, `files.write_file`, `files.raw_path`, `store.add_audit`.
- Produces (HTTP):
  - `GET /api/files/list?path=` → `files.list_dir(path)`
  - `GET /api/files/read?path=` → `files.read_file(path)` (404 if missing)
  - `POST /api/files/save` `{path, content}` → `files.write_file`, then audit row; 400 if no `path`, 404 if missing, 400 on other `OSError`
  - `GET /api/files/raw?path=` → `FileResponse` (404 if missing)

- [ ] **Step 1: Write the failing test**

```python
# add to pocket/tests/test_endpoint.py

def test_files_list_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)  # no cookie
    assert c.get("/api/files/list").status_code == 401


def test_files_read_and_save_roundtrip_with_audit(client, tmp_path):
    f = tmp_path / "hello.txt"
    f.write_text("before")

    r = client.get(f"/api/files/read?path={f}")
    assert r.status_code == 200
    assert r.json()["content"] == "before" and r.json()["editable"] is True

    r = client.post("/api/files/save", json={"path": str(f), "content": "after"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["bytes"] == len(b"after")
    assert f.read_text() == "after"
    assert Path(body["backup"]).read_text() == "before"

    audit = store.list_audit()
    assert any(a["tool_name"] == "pocket.file_save" for a in audit)


def test_files_read_missing_is_404(client, tmp_path):
    assert client.get(f"/api/files/read?path={tmp_path/'nope'}").status_code == 404


def test_files_save_missing_is_404_no_create(client, tmp_path):
    target = tmp_path / "new.txt"
    assert client.post("/api/files/save", json={"path": str(target), "content": "x"}).status_code == 404
    assert not target.exists()


def test_files_raw_serves_bytes(client, tmp_path):
    f = tmp_path / "pic.bin"
    f.write_bytes(b"\x00\x01rawbytes")
    r = client.get(f"/api/files/raw?path={f}")
    assert r.status_code == 200
    assert r.content == b"\x00\x01rawbytes"
```

Add `from pathlib import Path` to the top of `test_endpoint.py`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/test_endpoint.py -k files -v`
Expected: FAIL — routes return 404/Not Found (routes don't exist yet)

- [ ] **Step 3: Write minimal implementation**

In `pocket/server/app.py`, add `files` to the package import:

```python
from . import agent, auth, config, debugdump, digest, files, projects, push, store
```

Then insert this block immediately after the projects routes (after the `api_digest` function, before `# ---------- conversations ----------`):

```python
# ---------- files ----------

@app.get("/api/files/list")
def api_files_list(path: str | None = None, _: bool = Depends(require_auth)):
    return files.list_dir(path)


@app.get("/api/files/read")
def api_files_read(path: str, _: bool = Depends(require_auth)):
    try:
        return files.read_file(path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="file not found")


@app.post("/api/files/save")
async def api_files_save(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    path = (body or {}).get("path", "")
    content = (body or {}).get("content", "")
    if not path:
        raise HTTPException(status_code=400, detail="path required")
    try:
        res = files.write_file(path, content)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="file not found")
    except OSError as e:
        raise HTTPException(status_code=400, detail=f"save failed: {e}")
    store.add_audit(None, "pocket.file_save",
                    {"path": path, "bytes": res["bytes"], "backup": res["backup"]}, "saved")
    return res


@app.get("/api/files/raw")
def api_files_raw(path: str, _: bool = Depends(require_auth)):
    try:
        return FileResponse(files.raw_path(path))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="file not found")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd pocket && ./.venv/bin/python -m pytest tests/ -v`
Expected: PASS (all existing + 5 new endpoint tests + 13 files tests)

- [ ] **Step 5: Commit**

```bash
git add pocket/server/app.py pocket/tests/test_endpoint.py
git commit -m "feat(pocket): /api/files list/read/save/raw routes (+audit on save)"
```

---

### Task 6: Files view in the PWA (browser + editor) + manual verification

No JS test harness exists in this project (tests are Python-only), so this task is built then verified manually + by curling the live routes. Reuse the existing app.js helpers — do **not** reimplement them: `$(id)`, `api(path, opts)`, `elem(tag, cls, html)`, `esc(str)`, `toast(msg)`, `closeDrawer()`, and the `state` object (`state.project.path`).

**Files:**
- Modify: `pocket/web/index.html` (sidebar button + full-screen `#files-view` overlay)
- Modify: `pocket/web/app.js` (Files view logic)
- Modify: `pocket/web/styles.css` (`.files-*` styles)
- Modify: `pocket/web/sw.js` (cache bump `pocket-v5` → `pocket-v6`)

**Interfaces:**
- Consumes: the four `/api/files/*` routes from Task 5.
- Produces: a `#files-btn` entry point and a self-contained Files view; no exports other tasks depend on.

- [ ] **Step 1: Add the sidebar button + overlay markup (`index.html`)**

In the `.drawer-foot` section, add as the first button (before `audit-btn`):

```html
<button class="row-btn" id="files-btn">🗂 Files</button>
```

Add this overlay as a sibling of `<div class="modal-scrim" …>` (inside `#app`, just before it):

```html
  <!-- files view (full-screen overlay) -->
  <div class="files-view" id="files-view" hidden>
    <header class="files-top">
      <button class="icon-btn" id="files-close" aria-label="Back">←</button>
      <div class="files-crumb" id="files-crumb">…</div>
    </header>
    <div class="files-list" id="files-list"></div>
    <div class="files-editor" id="files-editor" hidden>
      <div class="files-edhead">
        <button class="icon-btn" id="files-edclose" aria-label="Close file">←</button>
        <span class="files-edpath" id="files-edpath"></span>
        <span class="files-edsize" id="files-edsize"></span>
        <span class="files-dirty" id="files-dirty" hidden>●</span>
        <button class="files-save" id="files-save">Save</button>
      </div>
      <div class="files-edbody" id="files-edbody"></div>
    </div>
  </div>
```

- [ ] **Step 2: Add the Files view logic (`app.js`)**

Add this block inside the main IIFE, next to the folder-browser section (after `selectFolder`/`renderBrowser`). It mirrors that section's style:

```js
  // ---------- files view ----------
  const filesState = { dir: null, file: null, loaded: "", dirty: false };

  function fmtSize(n) {
    if (n == null) return "";
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }
  function setDirty(d) { filesState.dirty = d; $("files-dirty").hidden = !d; }
  function confirmDiscard() { return !filesState.dirty || confirm("Discard unsaved changes?"); }

  async function openFiles() {
    closeDrawer();
    $("files-view").hidden = false;
    showFileList();
    await renderFilesDir(state.project ? state.project.path : null);
  }
  function closeFiles() { if (confirmDiscard()) { setDirty(false); $("files-view").hidden = true; } }
  function showFileList() {
    $("files-editor").hidden = true;
    $("files-list").hidden = false;
    filesState.file = null;
    setDirty(false);
  }

  async function renderFilesDir(path) {
    const data = await api(`/api/files/list${path ? `?path=${encodeURIComponent(path)}` : ""}`);
    filesState.dir = data.path;
    $("files-crumb").textContent = data.path;
    const list = $("files-list");
    list.innerHTML = "";
    if (data.parent) {
      const up = elem("div", "files-row files-up", "⬆&nbsp;&nbsp; ..");
      up.addEventListener("click", () => renderFilesDir(data.parent));
      list.appendChild(up);
    }
    data.entries.forEach((e) => {
      const icon = e.is_dir ? "📁" : e.kind === "image" ? "🖼" : e.kind === "binary" ? "▢" : "📄";
      const meta = e.is_dir
        ? (e.is_git ? '<span class="files-git">git</span>' : "")
        : `<span class="files-size">${fmtSize(e.size)}</span>`;
      const row = elem("div", "files-row", `${icon}&nbsp; ${esc(e.name)} ${meta}`);
      row.addEventListener("click", () => (e.is_dir ? renderFilesDir(e.path) : openFile(e.path)));
      list.appendChild(row);
    });
    if (!data.entries.length) list.appendChild(elem("div", "files-empty", "(empty)"));
  }

  async function openFile(path) {
    const data = await api(`/api/files/read?path=${encodeURIComponent(path)}`);
    filesState.file = data.path;
    $("files-list").hidden = true;
    $("files-editor").hidden = false;
    $("files-edpath").textContent = data.path;
    $("files-edsize").textContent = fmtSize(data.size);
    const body = $("files-edbody");
    body.innerHTML = "";
    const url = `/api/files/raw?path=${encodeURIComponent(data.path)}`;
    if (data.editable) {
      const ta = elem("textarea", "files-code");
      ta.value = data.content;
      filesState.loaded = data.content;
      const onChange = () => setDirty(ta.value !== filesState.loaded);
      ta.addEventListener("input", onChange);
      ta.addEventListener("keydown", (ev) => {
        if (ev.key === "Tab") {
          ev.preventDefault();
          const s = ta.selectionStart, en = ta.selectionEnd;
          ta.value = ta.value.slice(0, s) + "\t" + ta.value.slice(en);
          ta.selectionStart = ta.selectionEnd = s + 1;
          onChange();
        }
      });
      body.appendChild(ta);
      $("files-save").hidden = false;
      setDirty(false);
    } else {
      $("files-save").hidden = true;
      if (data.reason === "image") {
        const img = elem("img", "files-img"); img.src = url; img.alt = data.path;
        body.appendChild(img);
      } else {
        const why = data.reason === "too_large"
          ? `Too large to edit (${fmtSize(data.size)}).`
          : "Binary file — not editable.";
        body.appendChild(elem("div", "files-notice", esc(why)));
        const dl = elem("a", "files-dl", "⬇ Download");
        dl.href = url; dl.setAttribute("download", "");
        body.appendChild(dl);
      }
    }
  }

  async function saveFile() {
    const ta = $("files-edbody").querySelector("textarea");
    if (!ta || !filesState.file) return;
    try {
      const r = await api("/api/files/save", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: filesState.file, content: ta.value }),
      });
      filesState.loaded = ta.value;
      setDirty(false);
      $("files-edsize").textContent = fmtSize(r.bytes);
      toast("Saved · .bak written");
    } catch (e) {
      toast("Save failed: " + e.message);
    }
  }
```

Add the wiring near the other `$("…").onclick`/`addEventListener` handlers at the bottom of the IIFE (close to `$("browse-btn").onclick = …`):

```js
  $("files-btn").onclick = openFiles;
  $("files-close").addEventListener("click", closeFiles);
  $("files-edclose").addEventListener("click", () => { if (confirmDiscard()) showFileList(); });
  $("files-save").addEventListener("click", saveFile);
  window.addEventListener("beforeunload", (e) => { if (filesState.dirty) { e.preventDefault(); e.returnValue = ""; } });
```

- [ ] **Step 3: Add styles (`styles.css`)**

Append (uses existing theme tokens; if a variable name differs, match the file's existing custom-property names):

```css
/* ---------- files view ---------- */
.files-view { position: fixed; inset: 0; z-index: 60; display: flex; flex-direction: column;
  background: var(--bg, #F4EFE7); }
.files-top, .files-edhead { display: flex; align-items: center; gap: .5rem;
  padding: .6rem .8rem; border-bottom: 1px solid rgba(0,0,0,.08); }
.files-crumb, .files-edpath { font-family: ui-monospace, Menlo, monospace; font-size: .8rem;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
.files-list { flex: 1; overflow: auto; padding: .4rem .2rem; }
.files-row { padding: .6rem .8rem; border-radius: 8px; cursor: pointer; font-size: .95rem; }
.files-row:hover { background: rgba(217,119,87,.10); }
.files-up { opacity: .7; }
.files-git { font-size: .7rem; color: #D97757; border: 1px solid #D97757; border-radius: 6px;
  padding: 0 .35rem; margin-left: .4rem; }
.files-size { float: right; opacity: .55; font-size: .8rem; }
.files-empty { padding: 1rem; opacity: .6; }
.files-editor { flex: 1; display: flex; flex-direction: column; min-height: 0; }
.files-edsize { opacity: .55; font-size: .8rem; }
.files-dirty { color: #D97757; }
.files-save { margin-left: auto; background: #D97757; color: #fff; border: 0; border-radius: 8px;
  padding: .4rem .9rem; font-weight: 600; cursor: pointer; }
.files-edbody { flex: 1; min-height: 0; display: flex; }
.files-code { flex: 1; width: 100%; border: 0; resize: none; padding: .8rem;
  font-family: ui-monospace, Menlo, monospace; font-size: .85rem; line-height: 1.5;
  tab-size: 4; background: #fff; color: #1c1c1c; }
.files-img { max-width: 100%; max-height: 100%; object-fit: contain; margin: auto; }
.files-notice { padding: 1rem; }
.files-dl { display: inline-block; margin: 0 1rem; color: #D97757; font-weight: 600; }
```

- [ ] **Step 4: Bump the service-worker cache (`sw.js`)**

Change line 2:

```js
const CACHE = "pocket-v6";
```

(The SHELL list needs no new entry — Files lives inside the already-cached `app.js`/`styles.css`/`index.html`, and `/api/files/*` is excluded from caching by the existing `/api/` guard.)

- [ ] **Step 5: Restart the service and smoke-test the routes**

```bash
systemctl --user restart claude-pocket.service
sleep 1
COOKIE=$(cd /home/ibrahim/projects/remote-claude/pocket && ./.venv/bin/python -c "from server import auth; print(auth.issue_cookie())")
curl -s --cookie "pocket_session=$COOKIE" "http://127.0.0.1:7682/api/files/list" | head -c 400
```
Expected: JSON `{"path": "...", "parent": "...", "entries": [...]}` for `$HOME`. A 401 means the cookie/auth wiring is off; a 500 means a server error — check `journalctl --user -u claude-pocket.service -n 40`.

- [ ] **Step 6: Manual UI verification (Ibrahim, on phone + desktop)**

Open `https://claude-box.your-tailnet.ts.net:8443`, then confirm:
- [ ] "🗂 Files" appears in the sidebar; tapping it opens the full-screen view at the current project.
- [ ] Tapping folders descends; ".." goes up; dotfiles show, `node_modules`/`.git` don't.
- [ ] Tapping a text file opens the editor; editing shows the ● dirty dot; **Save** writes and toasts "Saved · .bak written".
- [ ] A sibling `*.YYYYMMDD-HHMMSS.bak` appears next to the saved file, and the save shows in **🛡 Audit log** as `pocket.file_save`.
- [ ] Tapping an image previews it; a large/binary file shows a notice + working **Download** link.
- [ ] Closing the editor / view with unsaved edits prompts to confirm.

- [ ] **Step 7: Commit**

```bash
git add pocket/web/index.html pocket/web/app.js pocket/web/styles.css pocket/web/sw.js
git commit -m "feat(pocket): Files view — browse, edit, save with .bak (sw v6)"
```

---

## Self-Review

**Spec coverage:**
- Browse anywhere → Task 2 (`list_dir`) + Task 5 (`/api/files/list`) + Task 6 (browser pane). ✓
- Open/read incl. image/binary/too-large → Task 3 + `/api/files/read` + `/api/files/raw` + editor pane. ✓
- Edit + save (overwrite, existing only) → Task 4 (`write_file`) + `/api/files/save` + Save button. ✓
- `.bak` backup before overwrite → Task 4 (+ test for prior-contents + abort-on-backup-failure). ✓
- Log the changes → Task 5 (`store.add_audit("pocket.file_save", …)`, surfaces in existing Audit modal). ✓
- Dedicated full-screen view → Task 6 (`#files-view` overlay). ✓
- Plain textarea, no build/CDN → Task 6 (`.files-code` textarea). ✓
- 1 MB cap → Task 1 constant + Task 3 `too_large`. ✓
- No create/rename/delete → enforced by `write_file` requiring existing file (Task 4) + 404 (Task 5). ✓
- SW cache bump → Task 6 Step 4. ✓
- Tests in existing layout → Tasks 1–5. ✓

**Placeholder scan:** No TBD/TODO/"handle edge cases"; every code step shows full code. ✓

**Type consistency:** `read_file`/`write_file`/`list_dir`/`raw_path`/`classify_name`/`_looks_binary`/`MAX_EDIT_BYTES` are named identically across Tasks 1–6; entry dict keys (`name/path/is_dir/is_git/size/kind`) and read dict keys (`path/kind/size/editable/content/reason`) match between server and client. Route paths (`/api/files/list|read|save|raw`) match between Task 5 and Task 6. ✓
