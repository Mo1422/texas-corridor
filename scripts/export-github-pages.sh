#!/bin/bash
# Build a static site for https://mo1422.github.io/texas-corridor/
# The password gate and login page need a server, so they are left out of this copy.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
hold="$(mktemp -d)"
cleanup() {
  if [[ -d "$hold/api" ]]; then
    mkdir -p "$root/app"
    mv "$hold/api" "$root/app/api"
  fi
  if [[ -d "$hold/login" ]]; then
    mkdir -p "$root/app"
    mv "$hold/login" "$root/app/login"
  fi
  if [[ -f "$hold/proxy.ts" ]]; then
    mv "$hold/proxy.ts" "$root/proxy.ts"
  fi
}
trap cleanup EXIT
mv "$root/app/api" "$hold/api"
mv "$root/app/login" "$hold/login"
mv "$root/proxy.ts" "$hold/proxy.ts"
cd "$root"
export GITHUB_PAGES=1
npx next build
