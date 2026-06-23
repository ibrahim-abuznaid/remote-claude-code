# Project: Remote access to Claude Code

This folder sets up + documents browser-based remote access to Claude Code running on this
home Ubuntu 24.04 desktop, reachable from any phone/PC. **Read `CONTEXT.md` for the full story.**

## Quick facts
- Public URL: `https://claude-box.your-tailnet.ts.net` (Tailscale Funnel). Login user `ibrahim`,
  password in `./.password`. Connect → type `claude`.
- Web terminal = `ttyd` systemd **user** service `ttyd-claude.service` → `run-ttyd.sh` →
  `ttyd` on `127.0.0.1:7681` → `tmux new -A -s claude`. Enabled + linger on (boots automatically).
- Public edge = `tailscale funnel --bg 7681`. `tailscaled` enabled; funnel config persisted.
- Manage: `./status.sh`, `./stop.sh`, `./start.sh`.

### Pocket Claude (chat app) — `pocket/`
- A mobile **chat** front-end to Claude Code, running **alongside** the terminal. URL:
  `https://claude-box.your-tailnet.ts.net:8443` (Funnel :8443 → `127.0.0.1:7682`). Same password.
- Python/FastAPI (`pocket/.venv`, **no Node**) driving `claude-agent-sdk` (subscription OAuth, no
  API key). Service: `claude-pocket.service` (systemd **user**, enabled + linger). No auto-reload —
  after code edits run `systemctl --user restart claude-pocket.service`.
- Full autonomy (`bypassPermissions`); only `pocket/server/safety.py` blocks catastrophic cmds.
- Full story: `CONTEXT.md` (Pocket Claude section) + `pocket/README-pocket.md`.
- **A2A MCP bridge:** `https://claude-box.your-tailnet.ts.net:8443/mcp` (same Funnel). Bearer
  token in gitignored `pocket/.a2a-token` (auto-generated). Deploy = restart (no new port/unit).

## Working notes for Claude
- `sudo` needs a password on this box; ask Ibrahim for it, then feed non-interactively:
  `printf '<pass>\n' | sudo -S ...` (multi-step root work: `printf '<pass>\n' | sudo -S bash -c '...'`).
- Bash tool calls that hit the network or `sudo` need `dangerouslyDisableSandbox: true` here.
- Do NOT re-enable the system `ttyd.service` (apt's version is unauthenticated + LAN-exposed).
- Do NOT use `activepieces.com` for any domain/tunnel — Ibrahim declined it.
- `~/.local/bin/cloudflared` is leftover from an earlier temporary tunnel and is unused.
