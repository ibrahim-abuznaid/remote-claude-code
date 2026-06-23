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

## Agent-to-Agent (A2A) — remote MCP bridge (added 2026-06-23)

A **remote MCP server** that lets another Claude instance delegate work to the Claude Code
running on this box. Register it once from any Claude Code CLI, Agent-SDK script, or peer
machine and its tools appear in every future session — no copy-pasting context, no re-setup.

### Architecture

The MCP server is **mounted in-process** inside the existing Pocket app as a
`FastMCP` Streamable-HTTP app at `/mcp`. It shares the `RunManager`, the SQLite store,
the `safety.py` hook, and the audit log with Pocket — no separate process, no new port,
no new Funnel config. Requests arrive via the **existing** Tailscale Funnel at
`:8443/mcp`.

```
remote Claude (laptop / script / peer box)
      │  HTTPS  Authorization: Bearer <token>
      ▼
https://claude-box.your-tailnet.ts.net:8443/mcp   ← same Funnel as Pocket
      │  BearerGate middleware (401 before any MCP handshake)
      ▼
FastMCP Streamable-HTTP  (stateless_http=True, mounted at /mcp)
      │  thin tool adapters
      ▼
a2a_service  →  RunManager  →  claude-agent-sdk  →  `claude` CLI
               store (SQLite)   safety.py + audit log
```

`stateless_http=True` means the MCP layer keeps no per-connection session state: each
request is self-contained, so callers don't hold a sticky MCP session. Multi-turn
*conversation* state lives in the `store` (keyed by `session_id`), not in the HTTP layer —
which is why a run survives a dropped connection and any caller with the token can resume it.

### Auth — shared bearer token

A single secret bearer token lives in **`pocket/.a2a-token`** (gitignored, mode 600,
auto-generated on first run — you never invent or commit it). The `BearerGate` ASGI
middleware validates it with constant-time comparison and returns **401** for any
missing or wrong token **before** any MCP handshake or tool execution starts.

**Optional host allowlist:** set `POCKET_A2A_ALLOWED_HOSTS` to a comma-separated list
of hostnames to enable DNS-rebinding protection on the `/mcp` mount. When unset
(default), Host-header validation is disabled so the Tailscale Funnel's public hostname
works without committing it. The bearer token is the primary auth boundary either way.

### Remote setup (one-time, copy-paste)

Read the token once:
```bash
cat pocket/.a2a-token
```

Register from the remote Claude Code CLI:
```bash
claude mcp add --transport http claude-box \
  https://claude-box.your-tailnet.ts.net:8443/mcp \
  --header "Authorization: Bearer <token from pocket/.a2a-token>"
```

### The 8-tool MCP surface

| Tool | Signature | What it does |
|------|-----------|-------------|
| `ask` | `ask(task, project?, model?, wait_seconds=60)` | One-call delegate: opens a session, sends the task, polls up to `wait_seconds` (clamped to 120 s). Returns `{session_id, status, reply}` if done in time, `{session_id, status:"running"}` if not — caller can `poll` to completion. |
| `open_session` | `open_session(project?, title?, model?)` | Open a multi-turn session; returns `{session_id}`. |
| `send` | `send(session_id, text)` | Start a turn in the background; returns `{status:"running"}` immediately, or `{status:"busy", session_id}` if a turn is already active (the prompt is not dropped — poll/await the active turn, then re-send). |
| `poll` | `poll(session_id, since?)` | Read incremental progress via a cursor. Returns `{status, new_text, new_events, done, cursor}`. Pass the previous `cursor` as `since` to avoid duplicates. |
| `get_transcript` | `get_transcript(session_id)` | Full ordered message history: `{messages:[...]}`. |
| `list_sessions` | `list_sessions()` | All A2A sessions for this token: `{sessions:[{id, title, project, status, updated_at}]}`. |
| `list_projects` | `list_projects()` | Discovered project folders: `{projects:[...], default}`. Pass a path from here to `open_session`/`ask`. |
| `stop` | `stop(session_id)` | Interrupt an active turn. Returns `{stopped: true/false}` (no error if already idle). |

### Sessions as conversations

A2A sessions are ordinary `source='a2a'` conversations in the same SQLite store as
Pocket chats. They appear in the Pocket sidebar with a **🔗 A2A badge** so they're
distinguishable from your own chats. You can open one in Pocket, watch the run stream
live, and send your own message to intervene — exactly like a Pocket session, because
it is one.

### Safety and audit reuse

A2A runs pass through the **same** `safety.py` catastrophic-command denylist and
`store.add_audit` log as Pocket runs. The `RunManager`'s `_MAX_CONCURRENT=3` budget is
shared; no separate limiter is needed. A completed A2A run fires the existing push
notification (the run has no WebSocket subscribers, so the push triggers automatically).

### Deploying / verifying

**Deploy** (after any code change):
```bash
systemctl --user restart claude-pocket.service
```
No new unit, no new Funnel port — restart is the entire deploy.

**Smoke checks** (run by the operator after deploy — issue 010 HITL):
- MCP `initialize` POST to `/mcp` with a valid bearer token → 200 + valid JSON
- Same POST with a bad or absent token → **401**
- Asset routes (`/`, `/app.js`, `/styles.css`, `/sw.js`) still return 200

The in-process integration tests (`pocket/tests/`) already prove the 200/401 + MCP
handshake behavior; the live restart + curl smoke is the operator's gate (issue 010).

### Phase-2 deferrals (out of scope for v1)

- **Outbound / `delegate`:** this box reaching out to other agents; an agent registry.
- **Claude.ai web OAuth connector:** the v1 bearer token already serves Claude Code CLI,
  Agent-SDK scripts, and peer boxes.
- **Per-caller tokens / revocation:** v1 is a single shared token.
- **Stricter remote sandbox:** project allowlist / read-only tools for remote callers
  beyond the standard safety net.
- **MCP streaming / progress notifications:** v1 uses polling.
- **MCP resources / prompts:** v1 ships tools only.
