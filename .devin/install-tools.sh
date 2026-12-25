#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
manifest="$PWD/mise.toml"
group=$(basename -- "$PWD")
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$PATH"
export MISE_GLOBAL_CONFIG_FILE="$manifest"

# Called inside one image target during its build, never at container startup.
mise trust "$manifest"
mise install
mkdir -p "$HOME/.config/mise/conf.d"
cp "$manifest" "$HOME/.config/mise/conf.d/devin-$group.toml"
mise reshim

if [ "$group" = node ] || [ "$group" = testing ]; then
  mise exec -- corepack enable --install-directory "$HOME/.local/bin" yarn
  mise exec -- corepack install --global yarn@4.11.0
fi

mise ls --installed --json > installed-tools.json
python3.12 "$script_dir/verify_tools.py" "$manifest"
