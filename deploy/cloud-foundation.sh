#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 || ${1-} != --owner-reviewed-production-cloud-foundation ]]; then
  echo 'Production configuration only. Review docs/PRODUCTION_CHECKLIST.md first.' >&2
  exit 64
fi
shift
cd "$(dirname "$0")/.."
REASON_PROJECT='reason-512120'
REASON_REGION='us-central1'
printf 'Configuring production infrastructure to %s. This command does not start the trading worker.\n' "$REASON_PROJECT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com secretmanager.googleapis.com identitytoolkit.googleapis.com firebase.googleapis.com firebaserules.googleapis.com --project="$REASON_PROJECT"
# Confirm dedicated project and pre-created database/identity rather than touching Direct Line.
gcloud firestore databases describe --database='(default)' --project="$REASON_PROJECT" --format='value(locationId)'
gcloud iam service-accounts describe "reason-api@$REASON_PROJECT.iam.gserviceaccount.com" --project="$REASON_PROJECT" --format='value(email)'
python3 deploy/configure_firebase.py --owner-reviewed-production-firebase
# Auth revocation checks need user-read permission, separate from database access.
gcloud projects add-iam-policy-binding "$REASON_PROJECT" --member="serviceAccount:reason-api@$REASON_PROJECT.iam.gserviceaccount.com" --role=roles/firebaseauth.viewer --condition=None --quiet >/dev/null
# Dedicated build identity has build permissions but no broker secrets.
if ! gcloud iam service-accounts describe "reason-build@$REASON_PROJECT.iam.gserviceaccount.com" --project="$REASON_PROJECT" >/dev/null 2>&1; then
  gcloud iam service-accounts create reason-build --project="$REASON_PROJECT" --display-name='REASON image builder'
fi
gcloud projects add-iam-policy-binding "$REASON_PROJECT" --member="serviceAccount:reason-build@$REASON_PROJECT.iam.gserviceaccount.com" --role=roles/run.builder --condition=None --quiet >/dev/null
echo 'Production infrastructure configuration finished. API release is separate.'
