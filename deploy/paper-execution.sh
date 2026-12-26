#!/usr/bin/env bash
# Offline review only. Production operations require a separate reviewed change.
set -euo pipefail
if [[ $# != 2 || ${1-} != --check-plan || -z ${2-} || ${2-} == -* ]]; then
  echo 'No deployment. Use bash deploy/fixture-smoke.sh for offline acceptance or --check-plan FILE for local review.' >&2
  exit 64
fi
exec python3 -I "$(dirname "$0")/review_plan.py" "$2"
