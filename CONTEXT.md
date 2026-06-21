# CONTEXT — Remote access to Claude Code

Full record of what this project is, why it's built the way it is, and how to
rebuild or change it. Written 2026-06-16.

## Goal

Let Ibrahim talk to Claude Code running on his home machine from anywhere —
phone or another (Windows) PC — through a web browser.

## The machine

- Native **Ubuntu 24.04.4** desktop. Host `ibrahim-B550M-DS3H`.
- LAN IP `192.168.100.113`, behind a home router (no public IP, no port-forwarding).
- `claude` CLI v2.1.178 at `~/.local/bin/claude`.
- `sudo` requires a password (provided interactively when needed).

## Final architecture (permanent, reboot-safe)

```
phone / PC browser
      │  HTTPS
      ▼
https://claude-box.your-tailnet.ts.net      ← Tailscale Funnel (public edge)
      │  proxies to
      ▼
127.0.0.1:7681                            ← ttyd (password-protected, localhost-only)
      │  runs
      ▼
tmux session "claude"  →  you type `claude`   (persists across disconnects)
```

- **Public URL:** `https://claude-box.your-tailnet.ts.net`
  - Tailscale node `claude-box`, tailnet `your-tailnet.ts.net`, account `your-account@`.
- **Login:** user `ibrahim`, password in `./.password` (20 random chars). `ttyd` HTTP basic-auth.
- **ttyd** runs as a systemd **user** service `ttyd-claude.service` (see `ttyd-claude.service`
  here for a reference copy; the live unit is at `~/.config/systemd/user/ttyd-claude.service`).
  It execs `run-ttyd.sh`, binds `127.0.0.1:7681` only, `-W` (writable), attaches to
  `tmux new -A -s claude`. `Restart=always`.
- **Tailscale Funnel** publishes port 7681 (`tailscale funnel --bg 7681`). The serve config is
  stored by `tailscaled` and restored on restart.
- **Reboot safety:** `tailscaled` is enabled; `ttyd-claude.service` is enabled and user
  **linger** is on (`loginctl enable-linger ibrahim`), so the user service starts at boot
  without anyone logging in.

## Why these choices

- **Browser web-terminal** (over SSH/Tailscale-SSH): wanted to reach it from any device with
  just a browser, no client app to install on the phone.
- **Tailscale Funnel** for the permanent URL (over a Cloudflare named tunnel): Cloudflare named
  tunnels need a domain you own + add to Cloudflare. Ibrahim has no domain and didn't want to
  buy one ("just something random and free"), and **declined** using `activepieces.com`.
  Funnel gives a free, fixed `*.ts.net` URL with no domain and no warning page.
- An earlier **cloudflared quick tunnel** was used first for testing — it gave a *random* URL
  that changes on every restart, so it was dropped for the permanent setup. The `cloudflared`
  binary is still at `~/.local/bin/cloudflared` but is **unused**.

## Files in this folder

| File | Purpose |
|------|---------|
| `run-ttyd.sh` | wrapper the systemd service runs; reads `.password`, launches ttyd→tmux |
| `start.sh` / `stop.sh` | turn remote access on/off (tmux session is preserved either way) |
| `status.sh` | print URL, login, and health |
| `.password` | the login password (chmod 600) — keep private |
| `ttyd-claude.service` | reference copy of the systemd user unit |
| `README.md` | short usage guide |
| `CLAUDE.md` | context for Claude Code sessions opened in this folder |

## Gotcha that was fixed

The apt `ttyd` package auto-enabled a **system** `ttyd.service` that runs an *unauthenticated*
login terminal on **all** network interfaces (LAN-exposed). It was disabled with
`sudo systemctl disable --now ttyd`. Do not re-enable it. Our terminal is the *user* service
`ttyd-claude.service`, which is localhost-only + password-protected.

## Rebuild from scratch (if ever needed)

1. `sudo apt install -y tmux ttyd` ; `sudo systemctl disable --now ttyd`
2. Install Tailscale, `sudo tailscale up`, enable HTTPS Certificates + Funnel in the admin console.
3. Put this folder back, generate `.password`, install `~/.config/systemd/user/ttyd-claude.service`
   pointing `ExecStart` at this folder's `run-ttyd.sh`.
4. `systemctl --user enable --now ttyd-claude.service` ; `loginctl enable-linger ibrahim`
5. `sudo tailscale funnel --bg 7681`

## Security

The URL + password grant full shell access to this machine. Keep the password private; rotate
it with the steps in `README.md`. The public edge is HTTPS via Tailscale; ttyd never listens on
the LAN. Tailscale only relays while this machine is powered on and online.

## Pocket Claude — the chat app (added 2026-06-16)

A second, **chat-style** way to reach Claude Code (the terminal above is unchanged). Works on
**phone and desktop**: streaming bubbles, collapsible tool cards, cross-device session resume, a
compact project digest, push notifications, image upload, an in-app **file browser + editor**,
**full-text chat search**, a **per-conversation model picker**, **Markdown export**, and a
multi-project switcher. Lives in `pocket/` — see `pocket/README-pocket.md` for full detail.

```
phone/PC browser (installable PWA)
      │  HTTPS
      ▼
https://claude-box.your-tailnet.ts.net:8443   ← Tailscale Funnel 2nd port (terminal stays on :443)
      │  proxies to
      ▼
127.0.0.1:7682                              ← FastAPI/uvicorn, systemd user svc `claude-pocket.service`
      │  WebSocket per turn  + Web Push
      ▼
claude-agent-sdk → `claude` CLI (subscription OAuth, no API key)  cwd = selected project
```

- **Auth/cost:** reuses the CLI's subscription login — no API key, no per-token cost.
- **Runtime:** Python 3.12 venv at `pocket/.venv` (no Node). Idle ~50–80 MB; a turn spawns the
  same `claude` CLI the terminal uses.
- **Autonomy:** `permission_mode=bypassPermissions` (no prompts). The only block is the
  catastrophic-command **safety net** (`pocket/server/safety.py`): recursive deletes of system/
  home roots, raw disk wipes, fork bombs, and reads of `~/.claude/.credentials.json`. Every tool
  call is recorded in an in-app **audit log**; there's a **stop/kill** switch and login lockout.
- **Compact context:** `pocket/server/digest.py` builds a git+filesystem map (~600-token cap),
  injected via the `claude_code` preset's `append`. Files are read on demand → window stays lean.
- **Power features** (added 2026-06-21, all auth-gated): a full-screen **Files view** (browse the
  box, edit + save text with a `.bak`-before-overwrite safety net — `server/files.py`); **🔍 chat
  search** across every conversation (`store.search_messages` → `GET /api/search`, LIKE
  metacharacters escaped so they match literally); a **🧠 per-conversation model picker**
  (Default/Opus/Sonnet/Haiku, persisted via a nullable `model` column added by an idempotent
  `store.init` migration and passed to `ClaudeAgentOptions(model=…)` — `POST /api/conversations/
  {id}/model`); and **⬇️ Markdown export** of a conversation (`server/export.py` →
  `GET /api/conversations/{id}/export`, tool calls summarized, raw tool output never dumped).
- **Reboot-safe:** `claude-pocket.service` is enabled, linger is on. The Funnel :8443 config is
  persisted by `tailscaled` (set with `sudo tailscale funnel --bg --https=8443 7682`).
- **Manage:** `systemctl --user {status,restart,stop} claude-pocket.service`;
  `journalctl --user -u claude-pocket.service -f`. Restart after code edits (no auto-reload).
- **Secrets** (gitignored): `pocket/.signing.key` (cookie HMAC), `pocket/.vapid.json` (web-push),
  `pocket/pocket.db`, plus the shared `.password`.
- **Front-end — "Claude Warm" UI (refreshed 2026-06-18):** a warm-light theme (paper `#F4EFE7`,
  coral `#D97757` accent) with self-hosted **Fraunces** + **Inter** fonts (no external requests).
  The layout is **fluid via CSS container queries** (~860px breakpoint): desktop = persistent
  sidebar + centered chat column; phone = off-canvas drawer + full-bleed chat. Vanilla HTML/CSS/JS
  PWA in `pocket/web/` (`index.html`, `styles.css`, `app.js`, `md.js` markdown renderer, `fonts/`,
  `sw.js` cache `pocket-v8`), served by explicit FastAPI routes incl. a `/fonts` mount + `/md.js`.
  Light theme only; respects `prefers-reduced-motion`.
