"""Central configuration + paths for Pocket Claude.

All secrets live in gitignored files under the pocket/ dir and are generated on
first run. Nothing sensitive is ever written into a tracked file.
"""
from __future__ import annotations

import os
from pathlib import Path

# pocket/server/config.py -> pocket/ -> repo root
SERVER_DIR = Path(__file__).resolve().parent
POCKET_DIR = SERVER_DIR.parent
REPO_ROOT = POCKET_DIR.parent
HOME = Path.home()

# --- web / network ---
HOST = "127.0.0.1"
PORT = 7682  # ttyd terminal is on 7681; Funnel maps :8443 -> here
WEB_DIR = POCKET_DIR / "web"

# --- A2A MCP bridge ---
# Optional Host-header allow-list for the /mcp mount (DNS-rebinding protection).
# Comma-separated hostnames in POCKET_A2A_ALLOWED_HOSTS. When SET, Host validation
# is enabled for those hosts plus loopback; when UNSET (default), validation stays
# off so the Tailscale Funnel's public Host keeps working. The bearer token is the
# primary auth boundary regardless. No hostname is committed here (the live Funnel
# endpoint was scrubbed for public release).
A2A_ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get("POCKET_A2A_ALLOWED_HOSTS", "").split(",") if h.strip()
]

# --- persistence ---
DB_PATH = POCKET_DIR / "pocket.db"
SCRATCH_DIR = POCKET_DIR / "scratch"          # uploaded images, gitignored
DEBUG_DUMP_DIR = POCKET_DIR / "debug-dumps"   # debug snapshots, gitignored
SIGNING_KEY_FILE = POCKET_DIR / ".signing.key"  # HMAC cookie key, gitignored
VAPID_FILE = POCKET_DIR / ".vapid.json"        # web-push keys, gitignored
A2A_TOKEN_FILE = POCKET_DIR / ".a2a-token"     # bearer token for the A2A MCP bridge, gitignored

# --- auth ---
PASSWORD_FILE = REPO_ROOT / ".password"        # reuse the terminal's password
COOKIE_NAME = "pocket_session"
COOKIE_MAX_AGE = 30 * 24 * 3600                # 30 days
LOGIN_MAX_FAILS = 8                            # lockout threshold per IP
LOGIN_LOCKOUT_SECONDS = 300                    # 5 min lockout window

# --- projects ---
# Roots scanned for projects (immediate subdirectories become projects).
PROJECT_ROOTS = [HOME / "projects"]
DEFAULT_PROJECT = REPO_ROOT                    # remote-claude itself

# --- claude ---
CLAUDE_CLI = HOME / ".local" / "bin" / "claude"
DIGEST_MAX_CHARS = 2400                        # ~600 tokens hard cap for the digest

# Make sure runtime dirs exist.
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
DEBUG_DUMP_DIR.mkdir(parents=True, exist_ok=True)


def read_password() -> str:
    try:
        return PASSWORD_FILE.read_text().strip()
    except FileNotFoundError:
        return ""
