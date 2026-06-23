# Pocket Claude

A **chat app** to your machine's Claude Code — a friendlier sibling to the ttyd terminal,
with a polished **responsive UI that works on phone *and* desktop**. Streaming chat,
collapsible tool cards, cross-device session resume, a compact auto-refreshed project digest,
push notifications, image upload, an **in-app file browser + editor**, **full-text chat
search**, a **per-conversation model picker**, **Markdown export**, and a multi-project
switcher. Runs **fully autonomously** (no approval prompts) behind a catastrophic-command
safety net.

## URLs
- **App:** `https://claude-box.your-tailnet.ts.net:8443` (Funnel :8443 → 127.0.0.1:7682)
- Terminal (unchanged): `https://claude-box.your-tailnet.ts.net` (:443 → 7681)
- Login: password in `../.password` (same as the terminal).

## Architecture
```
phone/PC PWA ──HTTPS──> Funnel :8443 ──> uvicorn 127.0.0.1:7682
  └ WebSocket per turn ──> claude-agent-sdk ──> `claude` CLI (subscription OAuth)
  └ Web Push when backgrounded                  cwd = selected project
SQLite: conversations · messages · session_ids · audit · push subs
```
- **No API key / no token cost** — reuses the CLI's subscription OAuth (`~/.claude/.credentials.json`).
- **Compact context:** a git+filesystem digest (~600-token cap) is injected via the
  `claude_code` system-prompt preset's `append`; Claude reads files on demand, so the
  context window stays lean. Live usage shown in the header ring.

## Look & feel — "Claude Warm" (refreshed 2026-06-18)
A warm-light theme: paper background `#F4EFE7`, coral `#D97757` accent, self-hosted **Fraunces**
(headings/brand) + **Inter** (body) fonts — no external requests. The layout is **fluid via CSS
container queries** (~860px breakpoint): on desktop a persistent sidebar + a centered, readable
chat column; on phone an off-canvas drawer + full-bleed chat. Markdown (headings, lists, links,
copyable code blocks, diffs) is rendered by `web/md.js`. Light theme only; honors
`prefers-reduced-motion`. The service worker (`web/sw.js`, cache `pocket-v8`) precaches the shell
and fonts for offline use.

## Files view
A full-screen **🗂 Files** view (sidebar button) for browsing the machine and editing files
straight from the phone/PC — no chat turn or terminal needed. Browse anywhere (same trust as
the terminal), tap a file to open it, edit text in a plain `<textarea>`, and **Save**. Behavior:
- **Save safety:** each save writes the prior contents to a sibling `<name>.<YYYYMMDD-HHMMSS>.bak`
  **before** overwriting; if the backup write fails, the original is left untouched.
- **Edit-only:** you can overwrite existing files but not create/rename/delete them (a save to a
  missing path is a 404). Every save is recorded in the **audit log** as `pocket.file_save`
  (path · bytes · backup — never the file's contents).
- **Read limits:** files >1 MB and binary files are read-only (binary/large show a Download link;
  images preview inline). Served by `server/files.py` over `/api/files/{list,read,save,raw}`.

## Search · Model picker · Export
Three quality-of-life features layered on top of the chat:
- **🔍 Search chats** (drawer button) — full-text search across **every** conversation's
  messages. Case-insensitive substring match (LIKE metacharacters `%`/`_` are escaped, so they
  match literally); results show the chat title, a highlighted snippet around the hit, project
  and relative time; tap a result to jump straight into that conversation. Backed by
  `store.search_messages` over `GET /api/search?q=…`.
- **🧠 Model picker** (topbar pill) — pick the model **per conversation**: *Default* (account
  default), *Opus*, *Sonnet*, or *Haiku* — e.g. Haiku for quick lookups, Opus for hard problems.
  The choice is persisted on the conversation (a nullable `model` column, added by an idempotent
  migration in `store.init`) and passed straight to the Agent SDK's `ClaudeAgentOptions(model=…)`
  on the next turn. `POST /api/conversations/{id}/model` (allow-listed; `null` resets to default).
- **⬇️ Export chat** (drawer button) — download the current conversation as a clean, self-contained
  **Markdown** file (title, project, model, then each turn with the assistant's text and a compact
  "Tools used" list — never the raw tool output). `GET /api/conversations/{id}/export` streams it
  as a `text/markdown` attachment; rendered by `server/export.py`.

## Agent-to-Agent (A2A) — remote MCP bridge

Other Claude instances (a laptop CLI, an Agent-SDK script, a peer box) can delegate work
here through **8 MCP tools** exposed at `/mcp` over the existing Funnel — no new port,
no new service. Sessions appear in the Pocket sidebar with a **🔗 A2A badge** and are
watchable/interruptible live from the app.

**Auth:** a single bearer token in gitignored `pocket/.a2a-token` (auto-generated on first
run, mode 600). A missing or wrong token gets **401** before any MCP handshake. Safety
net (`safety.py`) and audit log apply to all A2A runs.

**One-time remote setup:**
```bash
claude mcp add --transport http claude-box \
  https://claude-box.your-tailnet.ts.net:8443/mcp \
  --header "Authorization: Bearer <token from pocket/.a2a-token>"
```

**Tools:** `ask` (one-call delegate, bounded wait), `open_session`, `send`, `poll`,
`get_transcript`, `list_sessions`, `list_projects`, `stop`.

Full story in `CONTEXT.md` → "Agent-to-Agent (A2A)" section.

## Manage
```bash
systemctl --user status  claude-pocket.service   # health
systemctl --user restart claude-pocket.service   # after code changes (no auto-reload)
systemctl --user stop    claude-pocket.service   # turn off (keeps DB)
journalctl --user -u claude-pocket.service -f    # logs
tailscale funnel status                          # confirm :8443 is published
sudo tailscale funnel --bg --https=8443 7682     # (re)publish the public edge
sudo tailscale funnel --https=8443 off           # unpublish (terminal :443 unaffected)
```

## Files
| Path | Purpose |
|------|---------|
| `server/app.py` | FastAPI: auth, REST, WebSocket, static routes (incl. `/fonts` mount + `/md.js`, `/api/files/*`) |
| `server/agent.py` | drives claude-agent-sdk; RunManager (decoupled runs + push) |
| `server/digest.py` | compact LLM-free project digest |
| `server/files.py` | Files-view backend: list dir, read/write file, raw bytes; save writes a timestamped `.bak` then overwrites (audited) |
| `server/export.py` | Renders a conversation to clean Markdown for the Export button |
| `server/safety.py` | catastrophic-command denylist (the only block) |
| `server/store.py` | SQLite persistence |
| `server/auth.py` · `push.py` · `projects.py` · `config.py` | login, web-push, discovery, config |
| `server/a2a_mcp.py` | FastMCP app (8 tools) + BearerGate ASGI middleware; mounted at `/mcp` |
| `server/a2a_service.py` | deep A2A module: open/send/poll/ask/stop/list over RunManager + store |
| `server/a2a_auth.py` | bearer-token load/generate/verify (`pocket/.a2a-token`, mode 600) |
| `web/` | vanilla-JS PWA (no build step): *Claude Warm* theme, responsive container-query layout, `md.js` markdown renderer, full-screen **Files view** (browse/edit/save), self-hosted `fonts/` |
| `run-pocket.sh` · `claude-pocket.service` | launcher + systemd user unit |
| `gen_icons.py` | regenerate PWA icons (stdlib only) |

## Security notes
The login password is the only gate to full machine control over a public endpoint — note
the Files view adds direct file **read/write** over that same gate (mitigated by the
`.bak`-before-overwrite safety net, the no-create rule, and audit logging of every save).
Mitigations baked in: catastrophic-command denylist + per-tool **audit log** + login
**lockout** + **stop/kill** switch. Secrets (`.signing.key`, `.vapid.json`, `pocket.db`,
`.password`) are gitignored. To rotate, stop the service, delete `.signing.key` (logs
everyone out) and/or change `../.password`, restart.

## Install from scratch
```bash
cd pocket && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cp claude-pocket.service ~/.config/systemd/user/ && systemctl --user daemon-reload
systemctl --user enable --now claude-pocket.service && loginctl enable-linger ibrahim
sudo tailscale funnel --bg --https=8443 7682
```
