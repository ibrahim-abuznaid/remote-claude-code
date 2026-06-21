"""Render a conversation to a clean, self-contained Markdown document."""
from __future__ import annotations

import json
import re
from datetime import datetime

from . import store

_SUMMARY_CAP = 200
_SLUG_CAP = 40


def _slug(title: str) -> str:
    """Filesystem-safe slug: lowercase, non-alnum -> '-', collapse repeats,
    strip, cap length. Falls back to 'chat' for empty/garbage titles."""
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower())
    s = re.sub(r"-+", "-", s).strip("-")[:_SLUG_CAP].strip("-")
    return s or "chat"


def _tool_line(ev: dict) -> str:
    """Compact one-liner for a tool_use event, mirroring the UI's toolSummary."""
    name = ev.get("name") or "tool"
    inp = ev.get("input") or {}
    if name == "Bash":
        summary = inp.get("command", "")
    elif name in ("Read", "Edit", "Write", "MultiEdit"):
        summary = inp.get("file_path", "")
    elif name in ("Grep", "Glob"):
        summary = inp.get("pattern", "")
    elif name == "TodoWrite":
        summary = "update todos"
    else:
        try:
            summary = json.dumps(inp)
        except (TypeError, ValueError):
            summary = str(inp)
    summary = " ".join(str(summary).split())[:_SUMMARY_CAP]
    return f"- **{name}** `{summary}`"


def conversation_markdown(conv_id: int) -> tuple[str, str] | None:
    """Render a conversation to (filename, markdown_text), or None if missing."""
    conv = store.get_conversation(conv_id)
    if not conv:
        return None
    messages = store.get_messages(conv_id)

    title = conv.get("title") or "New chat"
    filename = f"{_slug(title)}-{conv_id}.md"

    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Project:** {conv.get('project_path', '')}",
        f"- **Exported:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- **Model:** {conv.get('model') or 'default'}",
        f"- **Messages:** {len(messages)}",
        "",
        "---",
        "",
    ]

    for msg in messages:
        role = msg.get("role")
        content = (msg.get("content") or "").strip()
        meta = msg.get("meta") or {}

        if role == "user":
            lines.append("## 🧑 You")
            lines.append("")
            if content:
                lines.append(content)
                lines.append("")
            images = meta.get("images") or []
            if images:
                lines.append(f"_attached {len(images)} image(s)_")
                lines.append("")
        else:
            lines.append("## 🤖 Claude")
            lines.append("")
            if content:
                lines.append(content)
                lines.append("")
            events = meta.get("events") or []
            # error tool_use_ids, so a tool call can be flagged ⚠️ error
            errored = {
                e.get("tool_use_id")
                for e in events
                if e.get("type") == "tool_result" and e.get("is_error")
            }
            tool_uses = [e for e in events if e.get("type") == "tool_use"]
            compacted = any(e.get("type") == "compact" for e in events)
            if tool_uses:
                lines.append("**Tools used:**")
                for e in tool_uses:
                    line = _tool_line(e)
                    if e.get("id") in errored:
                        line += " ⚠️ error"
                    lines.append(line)
                lines.append("")
            if compacted:
                lines.append("_context auto-compacted_")
                lines.append("")

        lines.append("---")
        lines.append("")

    text = "\n".join(lines).rstrip() + "\n"
    return filename, text
