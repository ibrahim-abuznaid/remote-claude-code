# Pocket Claude — Debug Snapshot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a one-tap (and auto-on-error) "Debug Snapshot" that bundles the rendered chat DOM, a client log/error/WebSocket ring buffer, the conversation transcript + tool I/O + audit log, and a secret-scrubbed server journal tail into a gitignored folder Claude Code reads directly — so a bug reported from the phone can be seen exactly as it appeared.

**Architecture:** A new client module `web/debug.js` (`window.PocketDebug`, mirroring `web/md.js`/`PocketMd`) captures browser-only state and POSTs it to a new `POST /api/debug/snapshot` route. A new server module `server/debugdump.py` merges that payload with DB + system data and writes a `snapshot.json` + a standalone, viewport-locked `snapshot.html` into `pocket/debug-dumps/<ts>-conv<id>-<hash>/`. Every external read (journal, git, CSS) is independently guarded so a partial bundle is always written.

**Tech Stack:** Python 3 / FastAPI (no new runtime deps), vanilla browser JS (no build step, no Node), SQLite via existing `server/store.py`, pytest for server-side tests (dev-only dep).

## Global Constraints

- **No build step, no Node, vanilla JS only.** `web/debug.js` is a plain IIFE exposing a `window.PocketDebug` global, exactly like `web/md.js` exposes `window.PocketMd`.
- **No new runtime dependencies.** `requirements.txt` stays as-is. Test-only deps go in a new `pocket/requirements-dev.txt`.
- **Capture must never break the app.** Every capture/IO path is wrapped in try/catch; a failed sub-capture records `{"error": <msg>}` and the bundle is still written.
- **Auth on every API route** via `Depends(require_auth)` (the `pocket_session` cookie), same as all existing routes.
- **No secrets written to disk.** Client state carries none; the journal tail is secret-scrubbed; signing key / VAPID / password / credentials are never read.
- **`pocket/debug-dumps/` is gitignored** — bundles hold conversation content + paths and stay local on the trusted box.
- **Shell changes require a service-worker cache bump.** Any change to a precached asset bumps `CACHE` in `web/sw.js` (`pocket-v4` → `pocket-v5`).
- **No auto-reload.** After server-side changes, restart: `systemctl --user restart claude-pocket.service`.
- Font URLs in `web/styles.css` are `url("/fonts/<name>.woff2")` — the standalone HTML rewrites the `url("/fonts/` prefix to an absolute `file://` path into `web/fonts/`.
- **Package convention:** the app's top-level package is `server` (launched as `server.app:app` with cwd `pocket/`; there is no `pocket/__init__.py`). Test code therefore imports `from server import …` — NOT `from pocket.server import …` — and tests run with `cd pocket && .venv/bin/python -m pytest tests/...`. The `pocket/tests/` directory has no `__init__.py` (pytest prepend-import mode). Module-internal imports stay relative (`from . import config`).

## File Structure

| Path | Responsibility |
|---|---|
| `pocket/server/config.py` | (modify) add `DEBUG_DUMP_DIR` + mkdir |
| `pocket/server/debugdump.py` | (new) snapshot assembler: scrub, journal tail, git, standalone HTML, `build_snapshot` |
| `pocket/server/app.py` | (modify) `POST /api/debug/snapshot` route; import `debugdump` |
| `pocket/web/debug.js` | (new) `PocketDebug` client capture module + `GET /debug.js` route |
| `pocket/web/index.html` | (modify) `🐛` drawer button + `/debug.js` script tag |
| `pocket/web/app.js` | (modify) `PocketDebug.init(...)` in boot; feed WS/notice/api events; button/modal handler |
| `pocket/web/sw.js` | (modify) precache `/debug.js`; cache `pocket-v4` → `pocket-v5` |
| `pocket/requirements-dev.txt` | (new) `pytest`, `httpx` (test-only) |
| `pocket/tests/test_debugdump.py` | (new) server-side tests for `debugdump` + the endpoint |
| `.gitignore` | (modify) add `pocket/debug-dumps/` |

---

### Task 1: Config dir + gitignore + dev deps

Foundation: the dump directory the assembler writes into, the ignore rule, and the test runner.

**Files:**
- Modify: `pocket/server/config.py` (after line 24, the `SCRATCH_DIR` definition; and the mkdir block near line 45)
- Modify: `.gitignore`
- Create: `pocket/requirements-dev.txt`

**Interfaces:**
- Produces: `config.DEBUG_DUMP_DIR: Path` — the directory `debugdump.build_snapshot` writes snapshot folders into.

- [ ] **Step 1: Add `DEBUG_DUMP_DIR` to config.py**

In `pocket/server/config.py`, add after the `SCRATCH_DIR` line (currently line 24):

```python
DEBUG_DUMP_DIR = POCKET_DIR / "debug-dumps"   # debug snapshots, gitignored
```

And extend the runtime-dirs block (currently `SCRATCH_DIR.mkdir(parents=True, exist_ok=True)` near line 45):

```python
# Make sure runtime dirs exist.
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
DEBUG_DUMP_DIR.mkdir(parents=True, exist_ok=True)
```

- [ ] **Step 2: Gitignore the dump dir**

In `.gitignore`, under the `# secrets / runtime — never commit` block (after the `pocket/scratch/` line), add:

```
pocket/debug-dumps/
```

- [ ] **Step 3: Create the dev requirements file**

Create `pocket/requirements-dev.txt`:

```
pytest
httpx
```

- [ ] **Step 4: Install the dev deps into the venv**

This is a small, fast install (a few seconds, negligible memory — safe to run alone on WSL2).

Run: `cd pocket && .venv/bin/pip install -r requirements-dev.txt`
Expected: ends with `Successfully installed ... pytest-<v> ... httpx-<v> ...` (or "Requirement already satisfied").

- [ ] **Step 5: Verify config import + dir creation**

Run: `cd pocket && .venv/bin/python -c "from server import config; print(config.DEBUG_DUMP_DIR); print(config.DEBUG_DUMP_DIR.is_dir())"`
Expected: prints the absolute `.../pocket/debug-dumps` path and `True`.

- [ ] **Step 6: Commit**

```bash
git add pocket/server/config.py pocket/requirements-dev.txt .gitignore
git commit -m "chore(pocket): add DEBUG_DUMP_DIR, dev deps, gitignore debug-dumps"
```

---

### Task 2: `debugdump` pure helpers (scrub + standalone HTML)

The two side-effect-free helpers, testable without a DB.

**Files:**
- Create: `pocket/server/debugdump.py`
- Test: `pocket/tests/test_debugdump.py`

**Interfaces:**
- Produces:
  - `debugdump._scrub_journal(text: str) -> str` — replaces secret-bearing lines with `«scrubbed»`.
  - `debugdump._standalone_html(dom: str, env: dict, commit) -> str` — self-contained, viewport-locked HTML wrapping the captured DOM, with `styles.css` inlined and font URLs rewritten to `file://`. `commit` is a dict like `{"commit": <sha>}` or a `{"error": ...}` dict.

- [ ] **Step 1: Write the failing tests**

Create `pocket/tests/test_debugdump.py`:

```python
import json

import pytest

from server import config, debugdump, store


def test_scrub_journal_redacts_secret_lines():
    raw = "starting up\nAUTHORIZATION: Bearer abc123\nready on 7682\napi_key=zzz"
    out = debugdump._scrub_journal(raw)
    assert "abc123" not in out
    assert "zzz" not in out
    assert "starting up" in out
    assert "ready on 7682" in out
    assert out.count("«scrubbed»") == 2


def test_standalone_html_inlines_css_and_locks_viewport():
    dom = "<main id='chat'><div class='msg'>hi</div></main>"
    html = debugdump._standalone_html(dom, {"viewportW": 390, "viewportH": 844}, {"commit": "deadbeef"})
    assert "id='chat'" in html
    assert "width:390px" in html          # viewport-locked frame
    assert "@font-face" in html           # styles.css was inlined
    assert 'url("file://' in html         # font URLs rewritten to file://
    assert "/fonts/inter-400.woff2" in html


def test_standalone_html_degrades_without_css(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "WEB_DIR", tmp_path / "noweb")  # no styles.css here
    html = debugdump._standalone_html("<div>x</div>", {}, {"error": "no git"})
    assert "styles.css unavailable" in html
    assert "<div>x</div>" in html
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd pocket && .venv/bin/python -m pytest tests/test_debugdump.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'pocket.server.debugdump'` (module not created yet).

- [ ] **Step 3: Write the helpers**

Create `pocket/server/debugdump.py`:

```python
"""Assemble a Debug Snapshot: merge client-captured browser state with
server-side data (transcript, audit, journal tail, git commit) into a
self-contained folder Claude Code reads directly.

A snapshot must never raise on a sub-capture failure — each external read is
independently guarded and degrades to {"error": ...} so a partial bundle is
always written.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from typing import Any

from . import agent, config, store

# Lines whose content looks secret-bearing are dropped from the journal tail.
_SECRET_RE = re.compile(
    r"(token|secret|password|authorization|api[_-]?key|bearer|credential)",
    re.IGNORECASE,
)


def _scrub_journal(text: str) -> str:
    """Replace any line matching a secret-bearing pattern with a marker."""
    return "\n".join(
        "«scrubbed»" if _SECRET_RE.search(line) else line
        for line in text.splitlines()
    )


def _standalone_html(dom: str, env: dict, commit: Any) -> str:
    """Wrap the captured chat DOM into a self-contained, viewport-locked page.

    Inlines styles.css and rewrites the self-hosted font URLs to absolute
    file:// paths so the page renders correctly when opened off the filesystem.
    """
    try:
        css = (config.WEB_DIR / "styles.css").read_text()
        fonts_uri = (config.WEB_DIR / "fonts").as_uri()  # file:///.../web/fonts
        css = css.replace('url("/fonts/', f'url("{fonts_uri}/')
        css_block = f"<style>{css}</style>"
    except Exception as e:  # styles.css missing/unreadable
        css_block = f"<!-- styles.css unavailable: {e} -->"

    vw = env.get("viewportW") or 390
    sha = commit.get("commit", "?") if isinstance(commit, dict) else "?"
    note = (
        f"viewport {env.get('viewportW')}x{env.get('viewportH')} · "
        f"dpr {env.get('devicePixelRatio')} · commit {str(sha)[:8]} · "
        f"{env.get('userAgent', '')}"
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"{css_block}"
        "<style>body{margin:0;background:#cfc7ba}"
        ".snap-note{font:12px/1.4 monospace;padding:8px 12px;color:#333;"
        "background:#efe9df;white-space:pre-wrap;word-break:break-word}"
        f".snap-frame{{width:{int(vw)}px;max-width:100%;margin:0 auto;"
        "box-shadow:0 0 0 1px rgba(0,0,0,.15);background:var(--bg,#F4EFE7)}}"
        "</style></head><body>"
        f"<div class='snap-note'>Pocket Claude debug snapshot — {note}</div>"
        f"<div class='snap-frame'>{dom}</div>"
        "</body></html>"
    )
```

> Note: `from . import agent, config, store` is needed now so Task 3 can use them without re-editing the import. `agent` import pulls in the SDK (a runtime dep, already installed) — that is fine.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd pocket && .venv/bin/python -m pytest tests/test_debugdump.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add pocket/server/debugdump.py pocket/tests/test_debugdump.py
git commit -m "feat(pocket): debugdump helpers — journal scrub + standalone HTML"
```

---

### Task 3: `build_snapshot` orchestration

The assembler that pulls DB + system data, writes the folder, and degrades gracefully.

**Files:**
- Modify: `pocket/server/debugdump.py` (append helpers + `build_snapshot`)
- Test: `pocket/tests/test_debugdump.py` (append fixture + tests)

**Interfaces:**
- Consumes: `_scrub_journal`, `_standalone_html` (Task 2); `store.get_conversation/get_messages/list_audit`, `agent.manager.is_active`, `config.DEBUG_DUMP_DIR`.
- Produces: `debugdump.build_snapshot(conv_id: int, client: dict) -> dict` returning `{"folder": str, "files": list[str], "bytes": int}`. `client` is the browser payload `{dom, log, env, state, note, screenshotPath, auto, reason}`. Writes `snapshot.json` + `snapshot.html` into `config.DEBUG_DUMP_DIR/<folder>`. Never raises on partial-capture failure.

- [ ] **Step 1: Write the failing tests**

Append to `pocket/tests/test_debugdump.py`:

```python
@pytest.fixture
def temp_env(tmp_path, monkeypatch):
    """Point store + dumps at a temp dir and reset the cached connection."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "DEBUG_DUMP_DIR", tmp_path / "dumps")
    (tmp_path / "dumps").mkdir()
    store._conn = None
    store.init()
    yield tmp_path
    store._conn = None


def _seed():
    cid = store.create_conversation("/tmp/proj", "Broken render")
    store.add_message(cid, "user", "do a thing")
    store.add_message(cid, "assistant", "ok", meta={
        "events": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}]
    })
    store.add_audit(cid, "Bash", {"command": "ls"}, "allow", "")
    return cid


def test_build_snapshot_writes_full_bundle(temp_env):
    cid = _seed()
    client = {
        "dom": "<main id='chat'><div class='msg'>hi</div></main>",
        "log": [{"t": 1, "level": "error", "kind": "ws", "msg": "closed 1006"}],
        "env": {"viewportW": 390, "viewportH": 844, "devicePixelRatio": 3, "userAgent": "iPhone"},
        "state": {"convId": cid, "running": False},
        "note": "tool card looks wrong", "auto": False,
    }
    res = debugdump.build_snapshot(cid, client)

    folder = config.DEBUG_DUMP_DIR / res["folder"]
    assert folder.is_dir()
    assert set(res["files"]) == {"snapshot.json", "snapshot.html"}
    assert res["bytes"] > 0

    data = json.loads((folder / "snapshot.json").read_text())
    assert data["client"]["note"] == "tool card looks wrong"
    assert len(data["server"]["messages"]) == 2
    assert data["server"]["audit"][0]["tool_name"] == "Bash"
    assert data["server"]["conversation"]["title"] == "Broken render"
    assert data["server"]["run_active"] is False

    html = (folder / "snapshot.html").read_text()
    assert "id='chat'" in html
    assert "width:390px" in html


def test_build_snapshot_degrades_on_subprocess_and_css_failure(temp_env, tmp_path, monkeypatch):
    cid = _seed()

    def boom(*a, **k):
        raise FileNotFoundError("journalctl: not found")

    monkeypatch.setattr(debugdump.subprocess, "run", boom)
    monkeypatch.setattr(config, "WEB_DIR", tmp_path / "noweb")  # styles.css unreadable

    res = debugdump.build_snapshot(cid, {"dom": "<div>x</div>", "env": {}})
    folder = config.DEBUG_DUMP_DIR / res["folder"]
    assert folder.is_dir()  # bundle still written

    data = json.loads((folder / "snapshot.json").read_text())
    assert "error" in data["server"]["journal"]
    assert "error" in data["server"]["git"]
    assert "styles.css unavailable" in (folder / "snapshot.html").read_text()


def test_build_snapshot_handles_missing_conversation(temp_env):
    res = debugdump.build_snapshot(999999, {"dom": "<div></div>", "env": {}})
    data = json.loads((config.DEBUG_DUMP_DIR / res["folder"] / "snapshot.json").read_text())
    assert data["server"]["conversation"] is None
    assert data["server"]["messages"] == []
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `cd pocket && .venv/bin/python -m pytest tests/test_debugdump.py -k "build_snapshot" -v`
Expected: FAIL — `AttributeError: module 'pocket.server.debugdump' has no attribute 'build_snapshot'`.

- [ ] **Step 3: Implement `_journal_tail`, `_git_commit`, `build_snapshot`**

Append to `pocket/server/debugdump.py`:

```python
def _journal_tail(lines: int = 300) -> Any:
    """Last N lines of the service journal, secret-scrubbed. {error} on failure."""
    try:
        res = subprocess.run(
            ["journalctl", "--user", "-u", "claude-pocket.service",
             "-n", str(lines), "--no-pager"],
            capture_output=True, text=True, timeout=10,
        )
        return _scrub_journal(res.stdout or res.stderr)
    except Exception as e:  # journalctl absent (dev), timeout, permission
        return {"error": f"{type(e).__name__}: {e}"}


def _git_commit() -> Any:
    """Current repo commit + short status. {error} on failure."""
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=config.REPO_ROOT,
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--short"], cwd=config.REPO_ROOT,
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        return {"commit": head, "status": status}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def build_snapshot(conv_id: int, client: dict) -> dict:
    """Assemble + write a debug snapshot folder. Returns {folder, files, bytes}.

    Never raises on partial-capture failure — guarded sub-captures degrade to
    {"error": ...} so a bundle is always written.
    """
    client = client or {}
    conv = store.get_conversation(conv_id)
    server = {
        "conversation": conv,
        "messages": store.get_messages(conv_id) if conv else [],
        "audit": store.list_audit(conv_id=conv_id) if conv else [],
        "run_active": agent.manager.is_active(conv_id),
        "git": _git_commit(),
        "journal": _journal_tail(),
        "captured_at": time.time(),
    }
    snapshot = {"client": client, "server": server}

    name = f"{int(time.time())}-conv{conv_id}-{uuid.uuid4().hex[:8]}"
    folder = config.DEBUG_DUMP_DIR / name
    folder.mkdir(parents=True, exist_ok=True)

    (folder / "snapshot.json").write_text(json.dumps(snapshot, indent=2, default=str))
    html = _standalone_html(client.get("dom") or "", client.get("env") or {}, server["git"])
    (folder / "snapshot.html").write_text(html)

    files = sorted(p.name for p in folder.iterdir())
    total = sum((folder / f).stat().st_size for f in files)
    return {"folder": name, "files": files, "bytes": total}
```

- [ ] **Step 4: Run the full test file to verify it passes**

Run: `cd pocket && .venv/bin/python -m pytest tests/test_debugdump.py -v`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add pocket/server/debugdump.py pocket/tests/test_debugdump.py
git commit -m "feat(pocket): build_snapshot assembler with graceful degradation"
```

---

### Task 4: `POST /api/debug/snapshot` endpoint

The thin authed route that hands the client payload to the assembler.

**Files:**
- Modify: `pocket/server/app.py` (import line 18; new route after the audit section, ~line 233)
- Test: `pocket/tests/test_endpoint.py` (new)

**Interfaces:**
- Consumes: `debugdump.build_snapshot` (Task 3), `auth.issue_cookie`, `config.COOKIE_NAME`.
- Produces: `POST /api/debug/snapshot` — body `{"conv_id": int, "client": {...}}` → `{"ok": true, "folder": str, "files": [...], "bytes": int}`. Returns 400 if `conv_id` missing, 401 if unauthed.

- [ ] **Step 1: Write the failing test**

Create `pocket/tests/test_endpoint.py`:

```python
import json

import pytest
from starlette.testclient import TestClient

from server import app as appmod, auth, config, store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "DEBUG_DUMP_DIR", tmp_path / "dumps")
    (tmp_path / "dumps").mkdir()
    store._conn = None
    store.init()
    c = TestClient(appmod.app)
    c.cookies.set(config.COOKIE_NAME, auth.issue_cookie())
    yield c
    store._conn = None


def test_snapshot_endpoint_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)  # no cookie
    r = c.post("/api/debug/snapshot", json={"conv_id": 1, "client": {}})
    assert r.status_code == 401


def test_snapshot_endpoint_creates_bundle(client):
    cid = store.create_conversation("/tmp/p", "t")
    r = client.post("/api/debug/snapshot",
                    json={"conv_id": cid, "client": {"dom": "<div>x</div>", "env": {}}})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    folder = config.DEBUG_DUMP_DIR / body["folder"]
    assert folder.is_dir()
    assert (folder / "snapshot.json").exists()


def test_snapshot_endpoint_rejects_missing_conv_id(client):
    r = client.post("/api/debug/snapshot", json={"client": {}})
    assert r.status_code == 400
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd pocket && .venv/bin/python -m pytest tests/test_endpoint.py -v`
Expected: FAIL — the route returns 404/405 (not yet defined), so the assertions fail.

- [ ] **Step 3: Add the import**

In `pocket/server/app.py`, change line 18 from:

```python
from . import agent, auth, config, digest, projects, push, store
```

to:

```python
from . import agent, auth, config, debugdump, digest, projects, push, store
```

- [ ] **Step 4: Add the route**

In `pocket/server/app.py`, immediately after the audit section (after the `api_audit` function, ~line 233), add:

```python
# ---------- debug snapshot ----------

@app.post("/api/debug/snapshot")
async def api_debug_snapshot(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    conv_id = (body or {}).get("conv_id")
    client = (body or {}).get("client") or {}
    if conv_id is None:
        raise HTTPException(status_code=400, detail="conv_id required")
    return {"ok": True, **debugdump.build_snapshot(int(conv_id), client)}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `cd pocket && .venv/bin/python -m pytest tests/test_endpoint.py -v`
Expected: 3 passed.

- [ ] **Step 6: Run the whole suite**

Run: `cd pocket && .venv/bin/python -m pytest -v`
Expected: all tests pass (9 total across both files).

- [ ] **Step 7: Commit**

```bash
git add pocket/server/app.py pocket/tests/test_endpoint.py
git commit -m "feat(pocket): POST /api/debug/snapshot endpoint"
```

---

### Task 5: `web/debug.js` client capture module + route

The browser-side capture module, served and loadable, smoke-tested end-to-end.

**Files:**
- Create: `pocket/web/debug.js`
- Modify: `pocket/server/app.py` (new `GET /debug.js` route, next to `/md.js` ~line 81)
- Modify: `pocket/web/index.html` (script tag before `app.js`)

**Interfaces:**
- Produces: `window.PocketDebug` with:
  - `init(getContext: () => object)` — installs console/error/unhandledrejection hooks + ring buffer; stores `getContext` (returns current client state incl. `convId`).
  - `log(kind: string, level: string, msg: any)` — append a ring-buffer entry.
  - `wsEvent(type: string, detail?)` — record a WebSocket lifecycle event; `type === "abnormal"` auto-fires a (debounced) snapshot.
  - `snapshot({note?, screenshotPath?, auto?, reason?}) -> Promise<string|null>` — capture + POST; resolves to the created folder name (or `null` on failure / no `convId`).

- [ ] **Step 1: Create the module**

Create `pocket/web/debug.js`:

```javascript
/* Pocket Claude — debug snapshot capture. Exposes window.PocketDebug.
   Captures the rendered chat DOM, a ring buffer of client log/error/WebSocket
   events, environment + state, and POSTs them to /api/debug/snapshot so a
   reported bug can be inspected exactly as it appeared on the device. */
(() => {
  "use strict";
  const RING = 200;            // max log entries kept
  const AUTO_DEBOUNCE = 30000; // ms between auto-fired snapshots
  const ring = [];
  let getContext = () => ({});
  let lastAuto = 0;

  function log(kind, level, msg) {
    try {
      ring.push({ t: Date.now(), kind, level, msg: String(msg).slice(0, 1000) });
      if (ring.length > RING) ring.shift();
    } catch {}
  }

  function env() {
    const sw = navigator.serviceWorker;
    let display = "browser";
    try { if (matchMedia("(display-mode: standalone)").matches) display = "standalone"; } catch {}
    return {
      userAgent: navigator.userAgent,
      viewportW: window.innerWidth, viewportH: window.innerHeight,
      devicePixelRatio: window.devicePixelRatio,
      online: navigator.onLine, displayMode: display,
      swController: !!(sw && sw.controller), url: location.href,
    };
  }

  async function snapshot(opts = {}) {
    let ctx;
    try { ctx = getContext() || {}; } catch (e) { ctx = { error: String(e) }; }
    const convId = ctx.convId;
    if (!convId) return null; // nothing to attach a snapshot to
    let dom;
    try { dom = document.getElementById("chat").outerHTML; }
    catch (e) { dom = "<!-- dom capture failed: " + e + " -->"; }
    const payload = {
      conv_id: convId,
      client: {
        dom, log: ring.slice(), env: env(), state: ctx,
        note: opts.note || "", screenshotPath: opts.screenshotPath || null,
        auto: !!opts.auto, reason: opts.reason || "",
      },
    };
    try {
      const r = await fetch("/api/debug/snapshot", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!r.ok) throw new Error("HTTP " + r.status);
      return (await r.json()).folder;
    } catch (e) {
      log("snapshot", "error", "POST failed: " + e);
      return null;
    }
  }

  function autoSnapshot(reason) {
    const t = Date.now();
    if (t - lastAuto < AUTO_DEBOUNCE) return;
    lastAuto = t;
    snapshot({ auto: true, reason });
  }

  function wsEvent(type, detail) {
    const level = (type === "error" || type === "abnormal") ? "error" : "info";
    log("ws", level, "ws " + type + (detail != null ? " " + detail : ""));
    if (type === "abnormal") autoSnapshot("ws abnormal close " + detail);
  }

  function init(ctxFn) {
    if (typeof ctxFn === "function") getContext = ctxFn;

    ["log", "warn", "error"].forEach((lvl) => {
      const orig = console[lvl].bind(console);
      console[lvl] = (...args) => {
        log("console", lvl, args.map((a) => {
          try { return typeof a === "string" ? a : JSON.stringify(a); } catch { return String(a); }
        }).join(" "));
        orig(...args);
      };
    });

    window.addEventListener("error", (e) => {
      log("window", "error", (e.message || "error") + " @ " + (e.filename || "") + ":" + (e.lineno || ""));
      autoSnapshot("window.onerror");
    });
    window.addEventListener("unhandledrejection", (e) => {
      const r = e.reason;
      log("window", "error", "unhandledrejection: " + ((r && r.message) || r));
      autoSnapshot("unhandledrejection");
    });

    log("init", "info", "PocketDebug ready");
  }

  window.PocketDebug = { init, log, snapshot, wsEvent };
})();
```

- [ ] **Step 2: Add the `/debug.js` route**

In `pocket/server/app.py`, after the `md_js` function (~line 84), add:

```python
@app.get("/debug.js")
def debug_js():
    return _file("debug.js", "application/javascript")
```

- [ ] **Step 3: Add the script tag**

In `pocket/web/index.html`, find where `app.js` is loaded (near the end of `<body>`) and add `debug.js` immediately before it so `PocketDebug` exists when `app.js` boots. Locate:

```html
<script src="/md.js"></script>
<script src="/app.js"></script>
```

and change to:

```html
<script src="/md.js"></script>
<script src="/debug.js"></script>
<script src="/app.js"></script>
```

> If `md.js`/`app.js` are loaded on separate non-adjacent lines, just add `<script src="/debug.js"></script>` on its own line directly above the `app.js` script tag.

- [ ] **Step 4: Restart the service**

Run: `systemctl --user restart claude-pocket.service`
Then: `systemctl --user is-active claude-pocket.service`
Expected: `active`.

- [ ] **Step 5: Manual smoke test (end-to-end)**

1. Open the app: `https://claude-box.your-tailnet.ts.net:8443`, log in, open (or create) a conversation.
2. Open the browser DevTools console and run:
   ```js
   PocketDebug.init(() => ({ convId: 1 }));   // use a real conversation id
   await PocketDebug.snapshot({ note: "smoke test" });
   ```
   Expected: the call resolves to a folder name string (e.g. `"1718...-conv1-ab12cd34"`), not `null`.
3. On the box:
   ```bash
   ls -t pocket/debug-dumps/ | head -1
   ```
   Expected: the folder name printed in step 2.
4. Open its `snapshot.html` in a browser and confirm it renders the chat with fonts/styles (the warm theme), wrapped in the viewport-locked frame with the grey note bar at top. Confirm `snapshot.json` contains a `client.note` of `"smoke test"`.

- [ ] **Step 6: Commit**

```bash
git add pocket/web/debug.js pocket/server/app.py pocket/web/index.html
git commit -m "feat(pocket): PocketDebug client capture module + /debug.js route"
```

---

### Task 6: Wire into app.js + sw.js (button, modal, auto-on-error, cache bump)

Connect the module to the live app: real client context, fed events, the `🐛` button + modal, and the service-worker precache.

**Files:**
- Modify: `pocket/web/app.js` (boot, `connectWs`, `notice`, `api`, drawer wiring; add `showDebugModal`)
- Modify: `pocket/web/index.html` (drawer-foot button)
- Modify: `pocket/web/sw.js` (cache name + SHELL)

**Interfaces:**
- Consumes: `window.PocketDebug` (Task 5); existing `api`, `openModal`, `closeDrawer`, `toast`, `uploadFile`/`/api/upload`, `$`, `elem`, `state`.

- [ ] **Step 1: Add the drawer button**

In `pocket/web/index.html`, in the `.drawer-foot` block (currently holds Audit log / notifications / project context / Sign out), add a button before the Sign out button:

```html
<button class="row-btn" id="debug-btn">🐛 Save debug snapshot</button>
```

So the foot becomes:

```html
<div class="drawer-section drawer-foot">
  <button class="row-btn" id="audit-btn">🛡 Audit log</button>
  <button class="row-btn" id="push-btn">🔔 Enable notifications</button>
  <button class="row-btn" id="digest-btn">🗺 View project context</button>
  <button class="row-btn" id="debug-btn">🐛 Save debug snapshot</button>
  <button class="row-btn danger" id="logout-btn">⎋ Sign out</button>
</div>
```

- [ ] **Step 2: Initialize PocketDebug with live context in `boot()`**

In `pocket/web/app.js`, inside `boot()`, add as the first line of the function body (before the service-worker registration):

```javascript
    PocketDebug.init(() => ({
      convId: state.convId,
      project: state.project ? { path: state.project.path, name: state.project.name, branch: state.project.branch } : null,
      running: state.running,
      wsState: state.ws ? state.ws.readyState : null,
      attachments: state.attachments.length,
      turnInProgress: !!state.turn,
    }));
```

- [ ] **Step 3: Feed WebSocket lifecycle into PocketDebug**

In `pocket/web/app.js`, in `connectWs(id)`, augment the handlers. Change:

```javascript
    ws.onopen = () => { if (state.turn) { /* reconnect: rebuild from server */ state.turn.wrap.remove(); state.turn = null; } };
    ws.onmessage = (e) => { try { handleEvent(JSON.parse(e.data)); } catch {} };
    ws.onclose = () => { if (state.convId === id && !document.hidden) setTimeout(() => { if (state.convId === id) connectWs(id); }, 1500); };
```

to:

```javascript
    ws.onopen = () => { PocketDebug.wsEvent("open"); if (state.turn) { /* reconnect: rebuild from server */ state.turn.wrap.remove(); state.turn = null; } };
    ws.onmessage = (e) => { try { handleEvent(JSON.parse(e.data)); } catch (err) { PocketDebug.log("ws", "error", "bad event: " + err); } };
    ws.onerror = () => PocketDebug.wsEvent("error");
    ws.onclose = (ev) => {
      const abnormal = ev.code !== 1000 && ev.code !== 1001;
      PocketDebug.wsEvent(abnormal ? "abnormal" : "close", ev.code);
      if (state.convId === id && !document.hidden) setTimeout(() => { if (state.convId === id) connectWs(id); }, 1500);
    };
```

- [ ] **Step 4: Feed user-facing notices + api failures into the ring buffer**

In `pocket/web/app.js`, in `notice(text, kind)`, add a log line as the first statement:

```javascript
  function notice(text, kind) {
    PocketDebug.log("notice", kind === "blocked" ? "error" : "info", text);
    chat.appendChild(elem("div", `notice ${kind || ""}`, esc(text)));
    scrollDown();
  }
```

And in the `api` helper, log non-OK responses before throwing. Change:

```javascript
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
```

to:

```javascript
    if (!r.ok) {
      const detail = (await r.json().catch(() => ({}))).detail || r.statusText;
      if (window.PocketDebug) PocketDebug.log("api", "error", path + " → " + r.status + " " + detail);
      throw new Error(detail);
    }
```

- [ ] **Step 5: Add the `showDebugModal` function and wire the button**

In `pocket/web/app.js`, add a new function near the other modal helpers (`showAudit`/`showDigest`, ~line 432-444):

```javascript
  function showDebugModal() {
    openModal("🐛 Save debug snapshot",
      `<p style="color:var(--muted);margin:0 0 10px">Captures the current screen, logs, transcript and server state into a folder on the box for Claude to inspect.</p>` +
      `<textarea id="dbg-note" placeholder="What looks wrong? (optional)" style="width:100%;min-height:64px;margin-bottom:10px"></textarea>` +
      `<input type="file" id="dbg-shot" accept="image/*" style="margin-bottom:10px"/>` +
      `<button class="fb-use" id="dbg-save">✓ Save snapshot</button>`);
    let shotPath = null;
    $("dbg-shot").addEventListener("change", async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try { const res = await api("/api/upload", { method: "POST", body: (() => { const fd = new FormData(); fd.append("file", f); return fd; })() }); shotPath = res.path; toast("Screenshot attached"); }
      catch { toast("Upload failed"); }
    });
    $("dbg-save").addEventListener("click", async () => {
      const note = $("dbg-note").value.trim();
      const folder = await PocketDebug.snapshot({ note, screenshotPath: shotPath });
      $("modal-scrim").hidden = true;
      toast(folder ? "Saved: " + folder : "Snapshot failed");
    });
  }
```

Then wire the button alongside the other drawer-foot handlers (near `$("audit-btn").onclick`, ~line 455):

```javascript
  $("debug-btn").onclick = () => { showDebugModal(); closeDrawer(); };
```

- [ ] **Step 6: Bump the service-worker cache + precache debug.js**

In `pocket/web/sw.js`, change line 2:

```javascript
const CACHE = "pocket-v4";
```

to:

```javascript
const CACHE = "pocket-v5";
```

and add `"/debug.js"` to the `SHELL` array (after `"/md.js"`):

```javascript
const SHELL = ["/", "/app.js", "/md.js", "/debug.js", "/styles.css", "/manifest.webmanifest",
  "/icons/icon-192.png", "/icons/icon-512.png",
  "/fonts/inter-400.woff2", "/fonts/inter-500.woff2", "/fonts/inter-600.woff2",
  "/fonts/inter-700.woff2", "/fonts/fraunces-500.woff2", "/fonts/fraunces-600.woff2"];
```

- [ ] **Step 7: Restart + verify server still healthy**

Run: `systemctl --user restart claude-pocket.service && systemctl --user is-active claude-pocket.service`
Expected: `active`.

- [ ] **Step 8: Manual end-to-end verification**

1. Reload the app on the phone/desktop (hard-reload once so the `pocket-v5` SW activates). Open a conversation and send a message so the chat has content.
2. Open the drawer → tap **🐛 Save debug snapshot** → type a note (e.g. "render check"), optionally pick a screenshot → tap **✓ Save snapshot**.
   Expected: toast `Saved: <folder>`.
3. On the box: `ls -t pocket/debug-dumps/ | head -1`, then open that folder's `snapshot.html`.
   Expected: renders the actual chat at the captured width; `snapshot.json` shows your note, the transcript under `server.messages`, audit rows, a `server.journal` string (or `{error}` in dev), and `client.env`/`client.state`.
4. **Auto-on-error check:** in DevTools console run `setTimeout(() => { throw new Error("boom-test"); }, 0)`.
   Expected: a *new* folder appears in `pocket/debug-dumps/` (auto snapshot), and its `snapshot.json` has `client.auto === true` and `client.reason` containing `window.onerror`, with a `client.log` entry for `boom-test`.
5. **Debounce check:** immediately throw a second error the same way. Expected: no second folder within 30s (debounced).

- [ ] **Step 9: Commit**

```bash
git add pocket/web/app.js pocket/web/index.html pocket/web/sw.js
git commit -m "feat(pocket): wire Debug Snapshot — button, modal, auto-on-error, sw v5"
```

---

## Self-Review

**Spec coverage** — every spec section maps to a task:
- Client capture (DOM, ring buffer, env, state, note, optional screenshot) → Tasks 5 (module) + 6 (live context, fed events, modal screenshot upload).
- Server assembly (transcript, conversation, audit, journal tail + scrub, run-active, git) → Tasks 2–3.
- Standalone viewport-locked HTML with inlined CSS + font URL rewrite → Task 2 (`_standalone_html`), verified Tasks 2/5/6.
- Triggers: manual button → Task 6 Step 5; auto-on-error + 30s debounce → Task 5 (`autoSnapshot`, `init` hooks, `wsEvent`) + Task 6 (WS feed), verified Task 6 Steps 8.4–8.5.
- Endpoint `POST /api/debug/snapshot` (authed) → Task 4.
- Storage `pocket/debug-dumps/<ts>-conv<id>-<hash>/`, gitignored → Tasks 1 + 3.
- Secret scrub, no-secrets, never-break-the-app degradation → Tasks 2–3 (tested), Task 5 (try/catch everywhere).
- Small touches: config, index.html script+button, sw cache bump, .gitignore → Tasks 1, 5, 6.
- Testing: pytest server-side (Tasks 2–4); manual client verification (Tasks 5–6).
- Deploy note (restart, sw bump) → Tasks 5/6 restart steps + Task 6 Step 6.

**Placeholder scan:** none — every code step contains complete code; every command has expected output.

**Type/name consistency:** `PocketDebug.{init, log, snapshot, wsEvent}` are defined in Task 5 and consumed with matching names/signatures in Task 6. `build_snapshot(conv_id, client) -> {folder, files, bytes}` is defined in Task 3 and consumed identically in Task 4's endpoint and tests. `config.DEBUG_DUMP_DIR` is defined in Task 1 and used in Tasks 3–5. `_scrub_journal` / `_standalone_html` defined in Task 2, used in Task 3. WebSocket `wsEvent` types (`open`/`close`/`abnormal`/`error`) are consistent between Task 5's definition and Task 6's `connectWs` calls.
