#!/usr/bin/env bash
# Turn remote access OFF (closes the public URL + the web terminal).
# Your Claude Code work in the tmux 'claude' session stays alive.
sudo tailscale funnel --https=443 off 2>/dev/null && echo "Funnel       : off"
systemctl --user stop ttyd-claude.service && echo "web terminal : stopped"
echo "tmux session 'claude' kept alive. Reconnect later with start.sh."
