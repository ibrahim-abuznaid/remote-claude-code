"""Catastrophic-command safety net.

The PreToolUse hook calls evaluate(); it returns (blocked, reason). With full
autonomy + a public endpoint, this is the ONLY gate that ever blocks a tool —
and only for irreversible, machine-destroying, or credential-exfil actions, so
normal work is never interrupted (no approval prompts).
"""
from __future__ import annotations

import re
import shlex

# Top-level system dirs whose recursive removal would brick the box.
_SYSTEM_DIRS = re.compile(
    r"^/(bin|boot|dev|etc|home|lib|lib64|proc|root|run|sbin|sys|usr|var|opt|srv)(/\*?)?$"
)
# Literal targets that are catastrophic to rm -rf.
_CRIT_TARGETS = {
    "/", "/*", "*", ".", "./", "/.", "..", "~", "~/", "~/*",
    "$HOME", "${HOME}", "$HOME/", "$HOME/*",
    "/home", "/home/", "/home/ibrahim", "/home/ibrahim/", "/home/ibrahim/*",
}

# Disk-destroying / unrecoverable command signatures.
_DISK_PATTERNS = [
    re.compile(r"\bdd\b[^\n]*\bof=/dev/", re.I),
    re.compile(r"\bmkfs(\.\w+)?\b", re.I),
    re.compile(r"\bwipefs\b", re.I),
    re.compile(r"\bshred\b[^\n]*\s/dev/", re.I),
    re.compile(r">\s*/dev/(sd|nvme|vd|hd)\w*", re.I),
    re.compile(r"\bfdisk\b[^\n]*\s/dev/", re.I),
]
_FORKBOMB = re.compile(r":\s*\(\s*\)\s*\{.*\|\s*:.*&\s*\}\s*;\s*:")
# OAuth credential file — reading it is account-token exfil.
_CREDS = re.compile(r"\.claude/\.credentials\.json")


def _rm_targets_dangerous(cmd: str) -> bool:
    try:
        tokens = shlex.split(cmd, comments=False, posix=True)
    except ValueError:
        tokens = cmd.split()
    i = 0
    while i < len(tokens):
        if tokens[i] in ("rm", "/bin/rm", "/usr/bin/rm"):
            recursive = force = False
            targets: list[str] = []
            j = i + 1
            while j < len(tokens):
                tok = tokens[j]
                if tok in (";", "&&", "||", "|", "&"):
                    break
                if tok.startswith("-") and not tok.startswith("--"):
                    if "r" in tok or "R" in tok:
                        recursive = True
                    if "f" in tok:
                        force = True
                elif tok in ("--recursive",):
                    recursive = True
                elif tok in ("--force",):
                    force = True
                elif not tok.startswith("-"):
                    targets.append(tok)
                j += 1
            if recursive:  # force optional — recursive rm of a system root is enough
                for t in targets:
                    t2 = t.rstrip("/") or "/"
                    if t in _CRIT_TARGETS or t2 in _CRIT_TARGETS or _SYSTEM_DIRS.match(t):
                        return True
            i = j
        else:
            i += 1
    return False


def evaluate(tool_name: str, tool_input: dict) -> tuple[bool, str]:
    """Return (blocked, reason). Only blocks catastrophic / exfil actions."""
    name = (tool_name or "").lower()

    # Credential exfil via any tool that names the OAuth creds file.
    blob = " ".join(str(v) for v in (tool_input or {}).values())
    if _CREDS.search(blob):
        return True, "Blocked: access to Claude OAuth credentials (~/.claude/.credentials.json)."

    if name == "bash":
        cmd = str((tool_input or {}).get("command", ""))
        if _FORKBOMB.search(cmd):
            return True, "Blocked: fork bomb."
        for pat in _DISK_PATTERNS:
            if pat.search(cmd):
                return True, "Blocked: raw disk-destroying command."
        if _rm_targets_dangerous(cmd):
            return True, "Blocked: recursive delete of a system/home root directory."

    return False, ""
