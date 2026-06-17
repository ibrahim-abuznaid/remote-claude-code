"""Compact, LLM-free project digest.

Built purely from git + the filesystem so it's cheap to regenerate. It's a *map*
(orientation), not the territory — Claude Code reads files on demand, so we never
stuff file contents and the context window stays lean. Hard-capped in size.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from . import config

_cache: dict[str, tuple[float, str]] = {}
_TTL = 15.0  # seconds

_STACK_FILES = {
    "package.json": "Node/JS",
    "pnpm-lock.yaml": "pnpm",
    "tsconfig.json": "TypeScript",
    "pyproject.toml": "Python (pyproject)",
    "requirements.txt": "Python (pip)",
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pom.xml": "Java/Maven",
    "build.gradle": "Gradle",
    "Gemfile": "Ruby",
    "composer.json": "PHP",
    "Dockerfile": "Docker",
    "docker-compose.yml": "Docker Compose",
}
_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next",
             "dist", "build", "target", ".cache", ".idea", ".vscode"}


def _git(path: str, *args: str, timeout: float = 4.0) -> str:
    try:
        r = subprocess.run(
            ["git", *args], cwd=path, capture_output=True, text=True, timeout=timeout
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _is_git(path: str) -> bool:
    return bool(_git(path, "rev-parse", "--is-inside-work-tree"))


def _top_tree(path: str, limit: int = 28) -> list[str]:
    entries: list[str] = []
    try:
        names = sorted(os.listdir(path))
    except OSError:
        return entries
    dirs = [n for n in names if os.path.isdir(os.path.join(path, n)) and n not in _SKIP_DIRS and not n.startswith(".")]
    files = [n for n in names if os.path.isfile(os.path.join(path, n)) and not n.startswith(".")]
    for d in dirs[:limit]:
        entries.append(f"{d}/")
    for f in files[: max(0, limit - len(entries))]:
        entries.append(f)
    return entries


def build_digest(project_path: str, force: bool = False) -> str:
    now = time.time()
    if not force and project_path in _cache:
        built, text = _cache[project_path]
        if now - built < _TTL:
            return text

    p = Path(project_path)
    name = p.name or str(p)
    lines: list[str] = []
    lines.append("# PROJECT CONTEXT (auto-generated map — read files for detail)")
    lines.append(f"Project: {name}   Path: {project_path}")

    if _is_git(project_path):
        branch = _git(project_path, "rev-parse", "--abbrev-ref", "HEAD") or "?"
        upstream = _git(project_path, "rev-list", "--left-right", "--count", "@{u}...HEAD")
        ahead_behind = ""
        if upstream and "\t" in upstream:
            behind, ahead = upstream.split("\t")[:2]
            ahead_behind = f"  (ahead {ahead}, behind {behind})"
        lines.append(f"Git branch: {branch}{ahead_behind}")
        log = _git(project_path, "log", "-5", "--oneline", "--no-decorate")
        if log:
            lines.append("Recent commits:")
            for l in log.splitlines()[:5]:
                lines.append(f"  {l}")
        status = _git(project_path, "status", "--short")
        if status:
            sl = status.splitlines()
            lines.append(f"Uncommitted changes ({len(sl)} files):")
            for l in sl[:12]:
                lines.append(f"  {l}")
            if len(sl) > 12:
                lines.append(f"  …and {len(sl) - 12} more")
        else:
            lines.append("Working tree: clean")
    else:
        lines.append("Git: not a repository")

    # stack detection
    stacks = []
    for fname, label in _STACK_FILES.items():
        if (p / fname).exists():
            stacks.append(label)
    if stacks:
        lines.append("Stack: " + ", ".join(sorted(set(stacks))))

    # top-level tree
    tree = _top_tree(project_path)
    if tree:
        lines.append("Top level: " + "  ".join(tree))

    # CLAUDE.md head
    cmd_file = p / "CLAUDE.md"
    if cmd_file.exists():
        try:
            head = cmd_file.read_text(errors="ignore").strip().splitlines()
            snippet = " ".join(l.strip() for l in head[:6] if l.strip())
            lines.append("CLAUDE.md present (loaded as project instructions).")
            if snippet:
                lines.append("  intro: " + snippet[:240])
        except OSError:
            pass

    text = "\n".join(lines)
    if len(text) > config.DIGEST_MAX_CHARS:
        text = text[: config.DIGEST_MAX_CHARS] + "\n…(truncated)"
    _cache[project_path] = (now, text)
    return text


def invalidate(project_path: str | None = None) -> None:
    if project_path is None:
        _cache.clear()
    else:
        _cache.pop(project_path, None)
