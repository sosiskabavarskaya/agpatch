#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) == 0 ]]; then echo 'Run as your normal user, without sudo.' >&2; exit 1; fi
command -v python3 >/dev/null
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) and sys.platform == "linux" else "Requires Linux and Python 3.10+")'
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
install -d "$HOME/.local/bin"
if [[ -L "$HOME/.local/bin/agpatch" || ( -e "$HOME/.local/bin/agpatch" && ! -f "$HOME/.local/bin/agpatch" ) ]]; then
  echo 'Refusing to replace a symlink or non-regular destination.' >&2; exit 1
fi
temporary=$(mktemp "$HOME/.local/bin/.agpatch.XXXXXX")
trap 'rm -f -- "$temporary"' EXIT
install -m 0755 "$root/patch.py" "$temporary"
mv -fT -- "$temporary" "$HOME/.local/bin/agpatch"
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
  echo 'Add this to ~/.bashrc (or your shell configuration):'
  echo 'export PATH="$HOME/.local/bin:$PATH"'
fi
"$HOME/.local/bin/agpatch" --version
