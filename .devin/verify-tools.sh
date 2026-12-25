#!/usr/bin/env bash
# Runs every tool pinned in an image's mise.toml without installing anything.
#   bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/<group>/mise.toml
# Each image holds one version per tool, so the [tools] table maps a tool to a
# single quoted version; lists are rejected.
set -euo pipefail

manifest=${1:?usage: verify-tools.sh /opt/devin-tools/<group>/mise.toml}
group=$(basename -- "$(dirname -- "$manifest")")
export MISE_AUTO_INSTALL=false MISE_GLOBAL_CONFIG_FILE="$manifest"

fail() {
  echo "verify-tools: $*" >&2
  exit 1
}

# Runs a command with the tool selected; prints its output, fails if it fails.
run() {
  local output
  if ! output=$("$@" 2>&1); then
    printf '%s\n' "$output" >&2
    fail "failed: $*"
  fi
  printf '%s' "$output"
}

check() {
  local tool=$1 version=$2 requested output
  local -a command
  case "$tool" in
    java) command=(java -version) ;;
    node) command=(node --version) ;;
    go) command=(go version) ;;
    maven) command=(mvn --version) ;;
    npm:corepack) command=(corepack --version) ;;
    npm:@playwright/test) command=(playwright --version) ;;
    jq) command=(jq --version) ;;
    python) command=(python --version) ;;
    dotnet) command=(dotnet --version) ;;
    awscli) command=(aws --version) ;;
    terraform) command=(terraform version) ;;
    helm) command=(helm version --short) ;;
    kubectl) command=(kubectl version --client=true --output=json) ;;
    *) fail "no check defined for $tool" ;;
  esac
  output=$(run mise exec "$tool@$version" -- "${command[@]}")
  requested=${version##*-}
  if ! grep -Eq "(^|[^0-9])${requested//./\\.}([^0-9]|$)" <<< "$output"; then
    fail "$tool@$version: unexpected output: $output"
  fi
  echo "ok: $tool@$version"

  case "$tool" in
    node)
      output=$(run mise exec "node@$version" -- npm --version)
      [[ $output =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "unexpected npm version for Node $version: $output"
      echo "ok: npm@$output on node@$version"
      output=$(run mise exec "node@$version" -- corepack yarn --version)
      [ "$output" = 4.11.0 ] || fail "unexpected yarn version for Node $version: $output"
      echo "ok: yarn@$output on node@$version"
      ;;
    java)
      run mise exec "java@$version" -- javac -version >/dev/null
      ;;
  esac
}

section=""
checked=0
while IFS= read -r line || [ -n "$line" ]; do
  line=${line%%#*}
  [[ $line =~ ^[[:space:]]*$ ]] && continue
  if [[ $line =~ ^[[:space:]]*\[([^]]+)\][[:space:]]*$ ]]; then
    section=${BASH_REMATCH[1]}
    continue
  fi
  [ "$section" = tools ] || continue
  if [[ $line =~ ^[[:space:]]*\"?([^\"=[:space:]]+)\"?[[:space:]]*=[[:space:]]*\"([^\"]+)\"[[:space:]]*$ ]]; then
    check "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
    checked=$((checked + 1))
  else
    fail "unsupported [tools] entry (one quoted version per tool): $line"
  fi
done < "$manifest"
[ "$checked" -gt 0 ] || fail "no tools listed in $manifest"

if [ "$group" = testing ]; then
  run mise exec -- node "$(dirname -- "$manifest")/smoke.cjs"
  echo
fi
