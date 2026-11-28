#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) == 0 ]]; then echo 'Run as your normal user, without sudo.' >&2; exit 1; fi
rm -f -- "$HOME/.local/bin/agpatch"
echo 'CLI removed. Binaries and backups are unchanged; restore before uninstalling if desired.'
