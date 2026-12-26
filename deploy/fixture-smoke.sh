#!/usr/bin/env bash
# Local FastAPI TestClient only. No listening port or cloud configuration.
set -euo pipefail
[[ $# == 0 ]] || { echo 'Fixture smoke accepts no arguments.' >&2; exit 64; }
cd "$(dirname "$0")/.."
printf 'OFFLINE FIXTURE ONLY. No promotion or execution.\n'
exec env -i PATH="$PATH" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -m pytest -q -p no:cacheprovider tests/test_overnight.py
