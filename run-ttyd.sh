#!/usr/bin/env bash
# Launched by the ttyd-claude systemd user service.
# Serves a writable, password-protected terminal on 127.0.0.1:7681,
# attached to the persistent tmux session 'claude'. Location-independent.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$HOME/.local/bin:$PATH"
PASS="$(cat "$DIR/.password")"
exec /usr/bin/ttyd -p 7681 -i 127.0.0.1 -c "ibrahim:$PASS" -W \
  /usr/bin/tmux new -A -s claude
