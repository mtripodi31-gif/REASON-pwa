#!/usr/bin/env bash
# No listener, public URL, profile reuse, installs or cloud calls.
set -euo pipefail
[[ $# == 0 ]] || exit 64
cd "$(dirname "$0")/.."
[[ -x "${CHROMIUM_PATH:-}" && "$CHROMIUM_PATH" == /* ]] || {
  echo 'Set CHROMIUM_PATH to an installed Chromium executable.' >&2
  exit 64
}
sandbox="$(mktemp -d)"
trap 'rm -rf -- "$sandbox"' EXIT
exec_path="$(command -v python3)"
env -i PATH="$PATH" HOME="$sandbox" TMPDIR="$sandbox" CHROMIUM_PATH="$CHROMIUM_PATH" \
  PYTHONPATH=".:$(python3 -m site --user-site)" PYTHONDONTWRITEBYTECODE=1 "$exec_path" tests/private_fixture.py
bash deploy/fixture-smoke.sh
