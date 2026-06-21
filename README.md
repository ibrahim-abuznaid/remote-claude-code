# Remote Claude Code

> Run [Claude Code](https://claude.com/claude-code) on your own machine and reach it from **any phone or PC, anywhere** — through a password-protected **web terminal** *and* a polished **mobile chat app**. Both are tunneled over [Tailscale Funnel](https://tailscale.com/kb/1223/funnel); nothing is exposed on your LAN. No cloud server, no API keys, **no per-token cost** — it reuses the Claude CLI's own subscription login.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![PWA](https://img.shields.io/badge/Frontend-Vanilla_JS_PWA-F7DF1E?logo=javascript&logoColor=black)
![Tests](https://img.shields.io/badge/tests-59_passing-3FB950)
![License](https://img.shields.io/badge/license-MIT-blue)

---

## Why this exists

I wanted to drive Claude Code on my home desktop from my phone on the couch, or from a Windows laptop at a café — with no port-forwarding, no public IP, no app to install, and no extra API bill. The result is two complementary front-ends over one persistent Claude Code session, reachable at a stable `*.ts.net` URL.

## Two ways in

### 1 · Web terminal
The real terminal, in a browser tab. `ttyd` serves a password-protected web terminal bound to `127.0.0.1`, attached to a long-lived `tmux` session — so you can disconnect on your phone and resume on a PC mid-task. Runs as a `systemd --user` service, enabled with linger so it survives reboots.

### 2 · Pocket Claude — a mobile chat PWA
A friendlier, chat-style client built specifically for this project (`pocket/`). An installable Progressive Web App with a responsive UI that works on phone *and* desktop:

- 💬 **Streaming chat** with collapsible, color-coded **tool cards** (Bash/Edit/Read/…)
- 🔄 **Cross-device session resume** — a run keeps going even if your phone locks; rejoin from anywhere
- 🗺 **Compact project digest** auto-injected as context (a git+filesystem map, ~600-token cap) so the window stays lean
- 🔔 **Web Push** notifications when a backgrounded task finishes
- 🖼 **Image upload** into a turn
- 🗂 **In-app file browser + editor** (edit & save files from your phone, with a `.bak`-before-overwrite safety net)
- 🔍 **Full-text search** across every conversation
- 🧠 **Per-conversation model picker** — Default / Opus / Sonnet / Haiku (Haiku for quick lookups, Opus for hard problems)
- ⬇️ **Markdown export** of any conversation
- 📁 **Multi-project switcher**

It runs **fully autonomously** (`bypassPermissions` — no approval prompts) behind a defense-in-depth safety net: a catastrophic-command denylist, a per-tool audit log, login lockout, and a stop/kill switch.

## Architecture

```
                      phone / PC browser  (installable PWA or plain terminal)
                                 │  HTTPS
                                 ▼
          ┌──────────────────  Tailscale Funnel  ──────────────────┐
          │  claude-box.your-tailnet.ts.net   (no LAN exposure)      │
          └────────────┬──────────────────────────┬────────────────┘
                  :443  │                    :8443  │
                        ▼                           ▼
              127.0.0.1:7681                 127.0.0.1:7682
              ttyd ──► tmux "claude"         FastAPI / uvicorn  (claude-pocket.service)
                        │                           │  WebSocket per turn  +  Web Push
                        │                           ▼
                        └──────────►  claude-agent-sdk ──► `claude` CLI
                                      (subscription OAuth — no API key)
                                      cwd = selected project
```

Both edges drive the **same** Claude CLI and subscription, so there's a single source of truth and zero token cost.

## Built with AI — *engineered*, not vibe-coded

This project was built with Claude Code, and it's also a record of **disciplined AI-assisted development**. Every non-trivial feature followed the same loop:

> **brainstorm → written design spec → phased implementation plan → issue-tracked tasks → test-driven implementation → independent subagent code review → docs**

The artifacts are committed so the process is auditable, not hidden:

| Where | What |
|-------|------|
| [`docs/superpowers/specs/`](docs/superpowers/specs/) | Design specs written **before** any code (debug-snapshot, UI refresh, Files view) |
| [`docs/superpowers/plans/`](docs/superpowers/plans/) | Phased implementation plans — tracer-bullet vertical slices, checkbox tasks |
| [`plans/`](plans/) · [`issues/`](issues/) | The UI-refresh plan and its issue breakdown (foundation → feel → chrome → QA) |
| [`pocket/tests/`](pocket/tests/) | The TDD test suite — **59 tests**, written test-first |
| [`.remember/`](.remember/) | The session **handoff journal** that carried context across multi-day work |

See **[`docs/ai-workflow.md`](docs/ai-workflow.md)** for the full methodology, including how features were fanned out to subagents and adversarially reviewed.

> A concrete example: the search / model-picker / export trio was built by three TDD subagents (one per feature), reviewed by a separate code-review agent — whose one finding (escape SQL `LIKE` wildcards) was applied with a regression test — then verified end-to-end against the live service, including a real Haiku run driven through the WebSocket.

## Tech stack

- **Backend:** Python 3.12 · [FastAPI](https://fastapi.tiangolo.com/) + Uvicorn · WebSockets · SQLite (WAL) · [`claude-agent-sdk`](https://github.com/anthropics/claude-agent-sdk-python) · `pywebpush` (VAPID)
- **Frontend:** vanilla HTML/CSS/JS **PWA — no build step, no framework** · service worker (offline shell + push) · a hand-rolled Markdown renderer · self-hosted Fraunces + Inter fonts (zero external requests) · fluid layout via **CSS container queries**
- **Infra:** `ttyd` + `tmux` · `systemd --user` services with linger · Tailscale Funnel
- **Quality:** `pytest` (59 tests) · spec-first design · subagent code review

No Node toolchain anywhere — the PWA ships the exact files it serves.

## Security model

The public URL + a single password are the only thing between the internet and a shell on the machine, so security is layered deliberately:

- **No LAN exposure** — both services bind to `127.0.0.1`; only Tailscale Funnel reaches them, over HTTPS.
- **Auth** — HMAC-signed `HttpOnly` session cookies, constant-time password compare, per-IP **login lockout**.
- **Catastrophic-command safety net** ([`pocket/server/safety.py`](pocket/server/safety.py)) — the only thing that ever blocks a tool: recursive deletes of system/home roots, raw disk wipes (`dd`/`mkfs`/`wipefs`), fork bombs, and reads of the OAuth credentials file.
- **Audit log** — every tool call (allow/deny) is recorded; file saves are audited (path + bytes + backup, never contents).
- **Secrets stay out of git** — password, cookie-signing key, VAPID keys, and the SQLite DB are all gitignored and generated on first run.

> **Note:** the public hostname in these docs (`claude-box.your-tailnet.ts.net`) is a **placeholder** — the real endpoint isn't published here on purpose.

## Run it from scratch

**Web terminal**
```bash
sudo apt install -y tmux ttyd && sudo systemctl disable --now ttyd   # disable apt's LAN-exposed unit
# install Tailscale, `sudo tailscale up`, enable HTTPS + Funnel in the admin console
printf '%s' "$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20)" > .password
cp ttyd-claude.service ~/.config/systemd/user/ && systemctl --user daemon-reload
systemctl --user enable --now ttyd-claude.service && loginctl enable-linger "$USER"
sudo tailscale funnel --bg 7681
```

**Pocket Claude**
```bash
cd pocket && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cp claude-pocket.service ~/.config/systemd/user/ && systemctl --user daemon-reload
systemctl --user enable --now claude-pocket.service
sudo tailscale funnel --bg --https=8443 7682
./.venv/bin/python -m pytest -q     # 59 tests
```

Day-to-day management lives in `./status.sh`, `./start.sh`, `./stop.sh`. Full rebuild notes and every design decision are in **[`CONTEXT.md`](CONTEXT.md)**.

## Repo map

```
.                       web-terminal scripts + systemd units (run-ttyd.sh, start/stop/status.sh)
├─ pocket/              Pocket Claude — the chat PWA
│  ├─ server/           FastAPI app, agent driver, safety net, SQLite store, digest, files, export
│  ├─ web/              vanilla-JS PWA (no build): app.js, md.js, styles.css, sw.js, fonts/
│  └─ tests/            pytest suite (59)
├─ docs/                AI-assisted-development artifacts (specs, plans) + ai-workflow.md
├─ plans/  issues/      planning + issue tracking for the UI refresh
├─ CONTEXT.md           the full story: every decision, rebuild steps
└─ .remember/           session handoff journal
```

## License

[MIT](LICENSE) © Ibrahim Abuznaid
