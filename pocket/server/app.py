"""FastAPI app: auth, REST API, WebSocket chat, static PWA serving."""
from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from pathlib import Path
from typing import AsyncIterator

from fastapi import (
    Cookie, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile,
    WebSocket, WebSocketDisconnect,
)
from fastapi.responses import (
    FileResponse, JSONResponse, RedirectResponse, Response,
)
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from . import (
    a2a_mcp, a2a_service, agent, auth, config, debugdump, digest, export, files,
    projects, push, store,
)

# Build the bearer-gated MCP ASGI app once at import time. This also lazily
# creates the Streamable-HTTP session manager that `lifespan` below runs.
_mcp_app = a2a_mcp.build_asgi_app()


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Existing Pocket startup: open + migrate the SQLite store.
    store.init()
    # Run the MCP session manager for the lifetime of the app (mounted sub-apps'
    # own lifespans are not run by the parent, so we run it here explicitly).
    async with a2a_mcp.lifespan():
        yield


# Disable public API docs — this endpoint guards full machine control, so we
# don't advertise the route map. Endpoints still require auth regardless.
app = FastAPI(
    title="Pocket Claude",
    docs_url=None, redoc_url=None, openapi_url=None,
    lifespan=lifespan,
)

# A2A agent-to-agent MCP bridge, gated by a bearer token (see server/a2a_mcp.py).
# A Route (not Mount) at exactly "/mcp": Mount("/mcp", ...) 307-redirects "/mcp"
# -> "/mcp/", but the raw MCP ASGI app must be served at the exact path "/mcp".
# Starlette treats a non-function (class-instance) endpoint as a raw ASGI app and
# allows all methods, which Streamable HTTP (POST/GET/DELETE) needs.
app.router.routes.append(Route("/mcp", endpoint=_mcp_app))

# Canonical model allow-list lives in a2a_service so the A2A surface and the
# Pocket REST endpoint validate identically (None / "" = account default).
ALLOWED_MODELS = a2a_service.ALLOWED_MODELS


# ---------- helpers ----------

def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "?"


def require_auth(pocket_session: str | None = Cookie(default=None)) -> bool:
    if not auth.verify_cookie(pocket_session):
        raise HTTPException(status_code=401, detail="auth required")
    return True


def _ws_authed(websocket: WebSocket) -> bool:
    cookie_header = websocket.headers.get("cookie", "")
    token = None
    for part in cookie_header.split(";"):
        part = part.strip()
        if part.startswith(config.COOKIE_NAME + "="):
            token = part[len(config.COOKIE_NAME) + 1:]
    return auth.verify_cookie(token)


# ---------- static / shell ----------

WEB = config.WEB_DIR


def _file(name: str, media: str | None = None) -> FileResponse:
    return FileResponse(WEB / name, media_type=media)


@app.get("/")
def index(pocket_session: str | None = Cookie(default=None)):
    if not auth.verify_cookie(pocket_session):
        return RedirectResponse("/login")
    return _file("index.html", "text/html")


@app.get("/login")
def login_page():
    return _file("login.html", "text/html")


@app.get("/app.js")
def app_js():
    return _file("app.js", "application/javascript")


@app.get("/md.js")
def md_js():
    return _file("md.js", "application/javascript")


@app.get("/debug.js")
def debug_js():
    return _file("debug.js", "application/javascript")


@app.get("/styles.css")
def styles():
    return _file("styles.css", "text/css")


@app.get("/manifest.webmanifest")
def manifest():
    return _file("manifest.webmanifest", "application/manifest+json")


@app.get("/sw.js")
def service_worker():
    # served at root so its scope covers the whole app
    return _file("sw.js", "application/javascript")


if (WEB / "icons").exists():
    app.mount("/icons", StaticFiles(directory=WEB / "icons"), name="icons")

if (WEB / "fonts").exists():
    app.mount("/fonts", StaticFiles(directory=WEB / "fonts"), name="fonts")


# ---------- auth ----------

@app.post("/api/login")
def api_login(request: Request, password: str = Form(...)):
    ip = _client_ip(request)
    if auth.is_locked(ip):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    if not auth.check_password(password):
        auth.record_fail(ip)
        raise HTTPException(status_code=401, detail="Wrong password")
    auth.clear_fails(ip)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        config.COOKIE_NAME, auth.issue_cookie(),
        max_age=config.COOKIE_MAX_AGE, httponly=True, samesite="lax", secure=True, path="/",
    )
    return resp


@app.post("/api/logout")
def api_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(config.COOKIE_NAME, path="/")
    return resp


@app.get("/api/me")
def api_me(_: bool = Depends(require_auth)):
    return {"authed": True}


# ---------- projects ----------

@app.get("/api/projects")
def api_projects(_: bool = Depends(require_auth)):
    return {"projects": projects.list_projects(), "default": str(config.DEFAULT_PROJECT)}


@app.post("/api/projects/roots")
async def api_add_root(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    path = (body or {}).get("path", "")
    if path:
        projects.add_root(path)
    return {"projects": projects.list_projects()}


@app.get("/api/browse")
def api_browse(path: str | None = None, _: bool = Depends(require_auth)):
    return projects.browse(path)


@app.post("/api/projects/select")
async def api_select(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    path = (body or {}).get("path", "")
    if not path or not projects.is_allowed(path):
        raise HTTPException(status_code=400, detail="not a valid folder")
    projects.pin(path)
    from pathlib import Path as _P
    return {"projects": projects.list_projects(), "selected": str(_P(path).resolve())}


@app.post("/api/projects/unpin")
async def api_unpin(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    path = (body or {}).get("path", "")
    if path:
        projects.unpin(path)
    return {"projects": projects.list_projects()}


@app.get("/api/digest")
def api_digest(project: str, _: bool = Depends(require_auth)):
    if not projects.is_allowed(project):
        raise HTTPException(status_code=403, detail="project not allowed")
    return {"digest": digest.build_digest(project, force=True)}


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


# ---------- conversations ----------

@app.get("/api/conversations")
def api_list_convs(project: str | None = None, _: bool = Depends(require_auth)):
    return {"conversations": store.list_conversations(project)}


@app.post("/api/conversations")
async def api_create_conv(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    project_path = (body or {}).get("project_path") or str(config.DEFAULT_PROJECT)
    if not projects.is_allowed(project_path):
        raise HTTPException(status_code=403, detail="project not allowed")
    cid = store.create_conversation(project_path)
    return {"conversation": store.get_conversation(cid)}


@app.get("/api/conversations/{conv_id}/messages")
def api_messages(conv_id: int, _: bool = Depends(require_auth)):
    conv = store.get_conversation(conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="not found")
    return {
        "conversation": conv,
        "messages": store.get_messages(conv_id),
        "active": agent.manager.is_active(conv_id),
    }


@app.get("/api/conversations/{conv_id}/export")
def api_export(conv_id: int, _: bool = Depends(require_auth)):
    res = export.conversation_markdown(conv_id)
    if res is None:
        raise HTTPException(status_code=404, detail="not found")
    filename, text = res
    return Response(
        content=text, media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.delete("/api/conversations/{conv_id}")
def api_delete_conv(conv_id: int, _: bool = Depends(require_auth)):
    store.delete_conversation(conv_id)
    return {"ok": True}


@app.post("/api/conversations/{conv_id}/stop")
async def api_stop(conv_id: int, _: bool = Depends(require_auth)):
    return {"stopped": await agent.manager.stop(conv_id)}


@app.post("/api/conversations/{conv_id}/model")
async def api_set_model(conv_id: int, request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    model = (body or {}).get("model") or None
    if model is not None and model not in ALLOWED_MODELS:
        raise HTTPException(status_code=400, detail="invalid model")
    if not store.get_conversation(conv_id):
        raise HTTPException(status_code=404, detail="not found")
    store.set_model(conv_id, model)
    return {"ok": True, "model": model}


# ---------- search ----------

@app.get("/api/search")
def api_search(q: str, _: bool = Depends(require_auth)):
    return {"results": store.search_messages(q)}


# ---------- audit ----------

@app.get("/api/audit")
def api_audit(conv_id: int | None = None, _: bool = Depends(require_auth)):
    return {"audit": store.list_audit(conv_id=conv_id)}


# ---------- debug snapshot ----------

@app.post("/api/debug/snapshot")
async def api_debug_snapshot(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    conv_id = (body or {}).get("conv_id")
    client = (body or {}).get("client") or {}
    if conv_id is None:
        raise HTTPException(status_code=400, detail="conv_id required")
    return {"ok": True, **debugdump.build_snapshot(int(conv_id), client)}


# ---------- uploads ----------

@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...), _: bool = Depends(require_auth)):
    ext = Path(file.filename or "img").suffix.lower()[:8] or ".png"
    name = f"{int(time.time())}-{uuid.uuid4().hex[:8]}{ext}"
    dest = config.SCRATCH_DIR / name
    data = await file.read()
    dest.write_bytes(data)
    return {"path": str(dest), "url": f"/scratch/{name}", "bytes": len(data)}


@app.get("/scratch/{name}")
def api_scratch(name: str, _: bool = Depends(require_auth)):
    p = (config.SCRATCH_DIR / name).resolve()
    if p.parent != config.SCRATCH_DIR.resolve() or not p.exists():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(p)


# ---------- push ----------

@app.get("/api/vapid-public-key")
def api_vapid(_: bool = Depends(require_auth)):
    return {"key": push.public_key()}


@app.post("/api/push/subscribe")
async def api_push_sub(request: Request, _: bool = Depends(require_auth)):
    body = await request.json()
    sub = (body or {}).get("subscription") or {}
    keys = sub.get("keys", {})
    if not sub.get("endpoint") or not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(status_code=400, detail="bad subscription")
    store.save_subscription(sub["endpoint"], keys["p256dh"], keys["auth"])
    return {"ok": True}


@app.post("/api/push/test")
def api_push_test(_: bool = Depends(require_auth)):
    return {"sent": push.broadcast("Pocket Claude", "Push notifications are working 🎉", url="/")}


# ---------- websocket chat ----------

@app.websocket("/ws/{conv_id}")
async def ws_chat(websocket: WebSocket, conv_id: int):
    if not _ws_authed(websocket):
        await websocket.close(code=4401)
        return
    conv = store.get_conversation(conv_id)
    if not conv:
        await websocket.close(code=4404)
        return
    await websocket.accept()

    q: asyncio.Queue = asyncio.Queue()
    # Resume an in-progress run (e.g. reconnect after locking the phone).
    for ev in agent.manager.attach(conv_id, q):
        await websocket.send_json(ev)
    if agent.manager.is_active(conv_id):
        await websocket.send_json({"type": "status", "state": "running"})

    async def sender():
        while True:
            ev = await q.get()
            await websocket.send_json(ev)

    async def receiver():
        while True:
            data = await websocket.receive_json()
            kind = data.get("type")
            if kind == "user":
                text = (data.get("text") or "").strip()
                images = data.get("images") or []
                if not text and not images:
                    continue
                if agent.manager.is_active(conv_id):
                    await websocket.send_json({"type": "error", "message": "A run is already in progress."})
                    continue
                store.add_message(conv_id, "user", text, meta={"images": images} if images else None)
                cur = store.get_conversation(conv_id)
                if cur and cur.get("title") in (None, "", "New chat") and text:
                    store.set_title(conv_id, text[:48])
                    await websocket.send_json({"type": "title", "title": text[:48]})
                agent.manager.start(conv_id, text, images, q)
            elif kind == "stop":
                await agent.manager.stop(conv_id)
            elif kind == "ping":
                await websocket.send_json({"type": "pong"})

    send_task = asyncio.create_task(sender())
    recv_task = asyncio.create_task(receiver())
    try:
        await asyncio.wait({send_task, recv_task}, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        send_task.cancel()
        recv_task.cancel()
        agent.manager.detach(conv_id, q)
