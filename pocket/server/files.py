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
