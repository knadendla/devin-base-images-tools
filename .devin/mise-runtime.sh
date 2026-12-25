#!/usr/bin/env bash
# Runtime stand-in for mise inside a single-version tool image.
# The real mise (150 MB) installs tools in a builder stage only; this script
# supports the calls images receive at runtime, `mise exec tool@version... -- cmd`
# and `mise which cmd`, and never installs anything.
set -euo pipefail

root=${DEVIN_TOOLS_ROOT:-/opt/devin-tools}
# Written at build time from `mise bin-paths` and `mise env`.
# shellcheck source=/dev/null
. "$root/env.sh"

installed() {
  local spec=$1 tool version directory
  tool=${spec%@*}
  version=${spec##*@}
  # A scoped npm package without a version: "npm:@scope/name".
  if [ "$tool" = "$spec" ] || [ -z "${tool#*:}" ] || [[ $version == */* ]]; then
    tool=$spec version=""
  fi
  directory=${tool/:/-}
  directory=${directory//@/}
  directory=${directory//\//-}
  if [ ! -d "$installs/$directory" ] || { [ -n "$version" ] && [ ! -e "$installs/$directory/$version" ]; }; then
    echo "mise: $spec is not installed in this image, and tools are never installed at runtime" >&2
    exit 1
  fi
}

case "${1:-}" in
  exec | x)
    shift
    while [ "$#" -gt 0 ] && [ "$1" != -- ]; do
      case "$1" in
        -*) ;;
        *) installed "$1" ;;
      esac
      shift
    done
    [ "${1:-}" = -- ] && shift
    [ "$#" -gt 0 ] || { echo "mise: provide -- followed by a command" >&2; exit 2; }
    exec "$@"
    ;;
  which)
    command -v "${2:?usage: mise which <command>}"
    ;;
  ls)
    cat "$root"/*/installed-tools.json
    ;;
  --version | version)
    echo "devin-tools runtime (tools preinstalled at build time)"
    ;;
  *)
    echo "mise: only 'exec', 'which' and 'ls' are available in this image" >&2
    exit 2
    ;;
esac
