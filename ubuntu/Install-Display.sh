#!/usr/bin/env bash
# Run from a terminal as the display desktop account, never with sudo.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ ${EUID} -eq 0 ]]; then
  echo 'Run without sudo / sudoを付けずに実行してください。'; exit 1
fi
exec python3 setup-display.py "$@"
