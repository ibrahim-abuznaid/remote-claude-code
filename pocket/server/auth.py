"""Password login + HMAC-signed session cookies + per-IP login lockout.

The public Funnel edge means app-level auth is the only thing between the
internet and full machine control, so: constant-time password compare, signed
HttpOnly cookies, and a simple lockout after repeated failures.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from typing import Optional

from . import config

_secret: Optional[bytes] = None
# ip -> (fail_count, window_started_at)
_fails: dict[str, tuple[int, float]] = {}


def _signing_key() -> bytes:
    global _secret
    if _secret is None:
        if config.SIGNING_KEY_FILE.exists():
            _secret = config.SIGNING_KEY_FILE.read_bytes()
        else:
            _secret = secrets.token_bytes(32)
            config.SIGNING_KEY_FILE.write_bytes(_secret)
            os.chmod(config.SIGNING_KEY_FILE, 0o600)
    return _secret


def check_password(provided: str) -> bool:
    real = config.read_password()
    if not real:
        return False
    return hmac.compare_digest(provided.encode(), real.encode())


def _sign(msg: bytes) -> str:
    return hmac.new(_signing_key(), msg, hashlib.sha256).hexdigest()


def issue_cookie() -> str:
    """token = base64url(issued_at) . hex_hmac"""
    iat = str(int(time.time())).encode()
    body = base64.urlsafe_b64encode(iat).rstrip(b"=").decode()
    return f"{body}.{_sign(body.encode())}"


def verify_cookie(value: Optional[str]) -> bool:
    if not value or "." not in value:
        return False
    body, sig = value.rsplit(".", 1)
    if not hmac.compare_digest(sig, _sign(body.encode())):
        return False
    try:
        pad = "=" * (-len(body) % 4)
        iat = int(base64.urlsafe_b64decode(body + pad))
    except Exception:
        return False
    return (time.time() - iat) <= config.COOKIE_MAX_AGE


# --- lockout ---

def is_locked(ip: str) -> bool:
    rec = _fails.get(ip)
    if not rec:
        return False
    count, started = rec
    if time.time() - started > config.LOGIN_LOCKOUT_SECONDS:
        _fails.pop(ip, None)
        return False
    return count >= config.LOGIN_MAX_FAILS


def record_fail(ip: str) -> None:
    count, started = _fails.get(ip, (0, time.time()))
    if time.time() - started > config.LOGIN_LOCKOUT_SECONDS:
        count, started = 0, time.time()
    _fails[ip] = (count + 1, started)


def clear_fails(ip: str) -> None:
    _fails.pop(ip, None)
