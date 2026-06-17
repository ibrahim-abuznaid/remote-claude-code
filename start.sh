#!/usr/bin/env bash
# Turn the permanent remote terminal ON.
# (Normally unnecessary — both pieces auto-start on boot. Use only after stop.sh.)
set -uo pipefail
systemctl --user start ttyd-claude.service && echo "web terminal : started"
echo "Funnel       : bringing up..."
sudo tailscale funnel --bg 7681 >/dev/null 2>&1
tailscale funnel status 2>&1 | grep -oE 'https://[^ ]+' | head -1
