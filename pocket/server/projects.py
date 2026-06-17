"""Project discovery for the multi-project switcher.

Immediate subdirectories of each configured root become selectable projects.
Extra roots can be added at runtime (persisted in settings).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import config, store

_ROOTS_KEY = "project_roots"
_PINNED_KEY = "pinned_projects"
_SKIP_BROWSE = {"node_modules", ".git", "__pycache__", ".venv", "venv", ".cache", ".npm"}


def get_pinned() -> list[str]:
    stored = store.get_setting(_PINNED_KEY)
    return [r for r in stored.split("\n") if r.strip()] if stored else []


def pin(path: str) -> None:
    p = Path(path).expanduser().resolve()
    if not p.is_dir():
        return
    pinned = get_pinned()
    if str(p) not in pinned:
        pinned.append(str(p))
        store.set_setting(_PINNED_KEY, "\n".join(pinned))


def unpin(path: str) -> None:
    p = str(Path(path).expanduser().resolve())
    pinned = [x for x in get_pinned() if x != p]
    store.set_setting(_PINNED_KEY, "\n".join(pinned))


def browse(path: str | None = None) -> dict:
    """List immediate subdirectories for the folder picker."""
    try:
        base = (Path(path).expanduser() if path else Path.home()).resolve()
    except Exception:
        base = Path.home()
    if not base.is_dir():
        base = Path.home()
    dirs = []
    try:
        for name in sorted(os.listdir(base), key=str.lower):
            if name.startswith(".") or name in _SKIP_BROWSE:
                continue
            p = base / name
            if p.is_dir():
                dirs.append({"name": name, "path": str(p), "is_git": (p / ".git").exists()})
    except OSError:
        pass
    parent = str(base.parent) if base != base.parent else None
    return {"path": str(base), "parent": parent, "dirs": dirs}


def get_roots() -> list[Path]:
    stored = store.get_setting(_ROOTS_KEY)
    roots = [Path(r) for r in stored.split("\n") if r.strip()] if stored else []
    for r in config.PROJECT_ROOTS:
        if r not in roots:
            roots.append(r)
    return [r for r in roots if r.exists()]


def add_root(path: str) -> None:
    p = Path(path).expanduser().resolve()
    roots = [str(r) for r in get_roots()]
    if str(p) not in roots and p.is_dir():
        roots.append(str(p))
        store.set_setting(_ROOTS_KEY, "\n".join(roots))


def _branch(path: Path) -> str | None:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=path, capture_output=True, text=True, timeout=3,
        )
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:
        return None


def _entry(path: Path) -> dict:
    branch = _branch(path)
    return {
        "name": path.name,
        "path": str(path),
        "is_git": branch is not None,
        "branch": branch,
    }


def list_projects() -> list[dict]:
    seen: dict[str, dict] = {}
    # Always offer the remote-claude project itself first.
    default = Path(config.DEFAULT_PROJECT).resolve()
    seen[str(default)] = _entry(default)
    # Folders the user explicitly picked via the folder browser.
    for ps in get_pinned():
        p = Path(ps)
        if p.is_dir():
            rp = p.resolve()
            seen.setdefault(str(rp), _entry(rp))
    for root in get_roots():
        try:
            for name in sorted(os.listdir(root)):
                p = (root / name)
                if p.is_dir() and not name.startswith("."):
                    rp = p.resolve()
                    if str(rp) not in seen:
                        seen[str(rp)] = _entry(rp)
        except OSError:
            continue
    return list(seen.values())


def is_allowed(path: str) -> bool:
    """Any existing directory is selectable. The endpoint already requires
    auth, and the agent runs with full autonomy, so there's no additional
    boundary to enforce here beyond 'it's a real directory'."""
    try:
        return Path(path).resolve().is_dir()
    except Exception:
        return False
