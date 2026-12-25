#!/usr/bin/env bash
set -euo pipefail

manifest="$PWD/mise.toml"
group=$(basename -- "$PWD")
root=$(cd -- "$PWD/.." && pwd)
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$PATH"
export MISE_GLOBAL_CONFIG_FILE="$manifest"

# Runs in a builder stage only. The runtime image copies the installed tools and
# /opt/devin-tools, then verifies them offline; the real mise is not shipped.
mise trust "$manifest"
mise install

mkdir -p "$root/bin"
if [ "$group" = node ] || [ "$group" = testing ]; then
  mise exec -- corepack enable --install-directory "$root/bin" yarn
  mise exec -- corepack install --global yarn@4.11.0
fi
if [ "$group" = testing ]; then
  # Plain `docker run ... npm ci` needs node on PATH without mise.
  ln -sfn "$(mise where node)" "$root/testing/node"
fi

mise ls --installed --json > installed-tools.json

# The runtime `mise exec` (mise-runtime.sh) applies this environment.
{
  echo "installs=$HOME/.local/share/mise/installs"
  # Later manifest entries take precedence, as with mise (npm:corepack over Node's own).
  printf 'export PATH=%q:"$PATH"\n' "$(mise bin-paths | tac | paste -sd: -)"
  mise env --json | python3.12 -c '
import json, shlex, sys
for name, value in json.load(sys.stdin).items():
    if name != "PATH":
        print(f"export {name}={shlex.quote(value)}")'
} > "$root/env.sh"

# Remove files no build needs, to keep the image small.
installs="$HOME/.local/share/mise/installs"
case "$group" in
  java)
    for home in "$installs"/java/*/; do
      rm -rf "${home}jmods" "${home}lib/src.zip" "${home}man" "${home}demo" "${home}sample"
    done
    ;;
  node|testing)
    for home in "$installs"/node/*/; do
      rm -rf "${home}include" "${home}share" "${home}lib/node_modules/npm/docs" "${home}lib/node_modules/npm/man"
    done
    ;;
  go)
    for home in "$installs"/go/*/; do
      rm -rf "${home}api" "${home}doc" "${home}misc" "${home}test"
      find "${home}src" -type d -name testdata -prune -exec rm -rf {} +
    done
    ;;
esac

# The runtime images copy ~/.local/share/mise; its shims call the real mise.
rm -rf "$HOME/.local/share/mise/downloads" "$HOME/.local/share/mise/shims"
