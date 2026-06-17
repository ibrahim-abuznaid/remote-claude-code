# Remote Claude Code

Use Claude Code on this machine from any phone or PC, anywhere.

## Connect

1. Open **https://claude-box.tail63be2c.ts.net** in any browser.
2. Log in:  user **ibrahim**, password is in `.password` (run `./status.sh` to print it).
3. At the terminal, type **`claude`**.

The session lives in a `tmux` window named `claude`, so you can disconnect on
your phone and reconnect later on a PC and pick up exactly where you left off.

## How it's wired

| Piece | Role | Auto-starts on boot? |
|-------|------|----------------------|
| `tmux` session `claude` | keeps your Claude Code session alive across reconnects | created on first connect |
| `ttyd` (systemd --user: `ttyd-claude.service`) | serves the terminal as a password-protected web page on `127.0.0.1:7681` | yes (service enabled + user linger) |
| Tailscale **Funnel** | exposes that page at the public `*.ts.net` URL | yes (tailscaled enabled, config persisted) |

Nothing is exposed on your LAN — `ttyd` binds to localhost; only Funnel reaches it.

## Manage it

    ./status.sh    # URL, password, health
    ./stop.sh      # close the public URL + terminal (keeps tmux alive)
    ./start.sh     # reopen after a stop

### Rotate the password
    printf '%s' "$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20)" > .password
    systemctl --user restart ttyd-claude.service

### Logs / debugging
    systemctl --user status ttyd-claude.service
    journalctl --user -u ttyd-claude.service -e
    tailscale funnel status

See **CONTEXT.md** for the full story, every decision, and exact rebuild steps.
