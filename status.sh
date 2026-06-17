#!/usr/bin/env bash
# Show the URL, login, and health of the remote-access setup.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DNS="$(tailscale status --json 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))" 2>/dev/null)"
echo "URL        : https://${DNS:-<tailscale-down>}"
echo "Login      : ibrahim / $(cat "$DIR/.password" 2>/dev/null)"
echo
echo "web term   : $(systemctl --user is-active ttyd-claude.service) (enabled=$(systemctl --user is-enabled ttyd-claude.service 2>/dev/null))"
echo "tailscaled : $(systemctl is-active tailscaled) (enabled=$(systemctl is-enabled tailscaled 2>/dev/null))"
echo "linger     : $(loginctl show-user "$USER" 2>/dev/null | sed -n 's/Linger=//p')"
echo
tailscale funnel status 2>&1 | head -10
