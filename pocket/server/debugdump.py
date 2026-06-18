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
