"""Bearer-token auth for the A2A (agent-to-agent) MCP bridge.

This is a SEPARATE path from the cookie-based Pocket login (`auth.py`): the MCP
endpoint is driven by other agents that present `Authorization: Bearer <token>`,
not a browser with a session cookie. A single shared secret token lives in a
gitignored file (`config.A2A_TOKEN_FILE`, mode 600), auto-generated on first use
so it's never committed and never invented by hand. Comparison is constant-time.
"""
from __future__ import annotations

import hmac
import os
import secrets
from typing import Optional

from . import config

_token: Optional[str] = None


def load_token() -> str:
    """Return the shared bearer token, generating + persisting it on first run.

    Cached after the first load so concurrent requests don't re-read the file.
    """
    global _token
    if _token is None:
        if config.A2A_TOKEN_FILE.exists():
            _token = config.A2A_TOKEN_FILE.read_text().strip()
        if not _token:
            # token_urlsafe(32) -> 43 chars of URL-safe secret material.
            _token = secrets.token_urlsafe(32)
            config.A2A_TOKEN_FILE.write_text(_token)
            os.chmod(config.A2A_TOKEN_FILE, 0o600)
    return _token


def verify(token: Optional[str]) -> bool:
    """Constant-time check of a presented token against the live one."""
    if not token:
        return False
    return hmac.compare_digest(token, load_token())
