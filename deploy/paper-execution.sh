#!/usr/bin/env bash
# Build and deploy the PAPER-only API plus one persistent e2-small worker.
set -euo pipefail
cd "$(dirname "$0")/.."
REASON_PROJECT='reason-512120'
REASON_REGION='us-central1'
REASON_ZONE='us-central1-a'
REASON_REPOSITORY='reason'
REASON_BUILD_SHA="$(git rev-parse HEAD)"
REASON_IMAGE_TAG="$REASON_REGION-docker.pkg.dev/$REASON_PROJECT/$REASON_REPOSITORY/reason:$REASON_BUILD_SHA"
REASON_API="reason-api@$REASON_PROJECT.iam.gserviceaccount.com"
REASON_WORKER="reason-worker@$REASON_PROJECT.iam.gserviceaccount.com"

if [ ! -f deploy/runtime.env.yaml ]; then
  printf 'Missing deploy/runtime.env.yaml. Run deploy/cloud-foundation.sh first.\n' >&2
  exit 1
fi
# Older connect-paper releases set the account ID on Cloud Run without updating
# the ignored local runtime file. Recover that non-secret binding automatically.
if ! grep -q '^REASON_ACCOUNT_ID:' deploy/runtime.env.yaml; then
  REASON_EXISTING="$(gcloud run services describe reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --format=json 2>/dev/null | jq -r '.spec.template.spec.containers[0].env[]? | select(.name=="REASON_ACCOUNT_ID") | .value' | head -n 1)"
  if [[ "$REASON_EXISTING" =~ ^[a-fA-F0-9-]{36}$ ]]; then
    printf 'REASON_ACCOUNT_ID: "%s"\n' "$REASON_EXISTING" >> deploy/runtime.env.yaml
  else
    printf 'Missing paper account binding. Run deploy/connect-paper.sh first.\n' >&2
    exit 1
  fi
fi
REASON_ACCOUNT="$(sed -n 's/^REASON_ACCOUNT_ID:[[:space:]]*"\{0,1\}\([^"[:space:]]*\)"\{0,1\}$/\1/p' deploy/runtime.env.yaml)"
if [[ ! "$REASON_ACCOUNT" =~ ^[a-fA-F0-9-]{36}$ ]]; then
  printf 'The local REASON_ACCOUNT_ID is invalid. Run deploy/connect-paper.sh again.\n' >&2
  exit 1
fi
read -r -p 'Confirm the old Mac REASON process cannot restart. Type STOPPED: ' REASON_CONFIRM
if [ "$REASON_CONFIRM" != 'STOPPED' ]; then printf 'Stopped before enabling a second account controller.\n' >&2; exit 1; fi

gcloud config set project "$REASON_PROJECT" >/dev/null
gcloud services enable compute.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com run.googleapis.com firestore.googleapis.com secretmanager.googleapis.com --project="$REASON_PROJECT"
if ! gcloud artifacts repositories describe "$REASON_REPOSITORY" --location="$REASON_REGION" --project="$REASON_PROJECT" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REASON_REPOSITORY" --repository-format=docker --location="$REASON_REGION" --project="$REASON_PROJECT" --description='REASON paper images'
fi
if ! gcloud iam service-accounts describe "$REASON_WORKER" --project="$REASON_PROJECT" >/dev/null 2>&1; then
  gcloud iam service-accounts create reason-worker --project="$REASON_PROJECT" --display-name='REASON paper execution worker'
fi
for REASON_ROLE in roles/datastore.user roles/artifactregistry.reader roles/logging.logWriter roles/monitoring.metricWriter; do
  gcloud projects add-iam-policy-binding "$REASON_PROJECT" --member="serviceAccount:$REASON_WORKER" --role="$REASON_ROLE" --condition=None --quiet >/dev/null
done
for REASON_SECRET in alpaca-paper-key alpaca-paper-secret; do
  gcloud secrets add-iam-policy-binding "$REASON_SECRET" --project="$REASON_PROJECT" --member="serviceAccount:$REASON_WORKER" --role=roles/secretmanager.secretAccessor --condition=None --quiet >/dev/null
done

gcloud builds submit --project="$REASON_PROJECT" --tag="$REASON_IMAGE_TAG" .
REASON_IMAGE="$(gcloud artifacts docker images describe "$REASON_IMAGE_TAG" --project="$REASON_PROJECT" --format='value(image_summary.fully_qualified_digest)')"
if [[ "$REASON_IMAGE" != *@sha256:* ]]; then printf 'Could not resolve immutable image digest.\n' >&2; exit 1; fi
REASON_RUNTIME="$(mktemp)"
REASON_STARTUP="$(mktemp)"
trap 'rm -f "$REASON_RUNTIME" "$REASON_STARTUP"' EXIT
grep -v '^REASON_BUILD_SHA:' deploy/runtime.env.yaml > "$REASON_RUNTIME"
printf 'REASON_BUILD_SHA: "%s"\n' "$REASON_BUILD_SHA" >> "$REASON_RUNTIME"
REASON_PREVIOUS_REVISION="$(gcloud run services describe reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --format=json | jq -r '.status.traffic[]? | select(.percent==100) | .revisionName' | head -n 1)"
REASON_CANDIDATE_TAG="candidate-$(git rev-parse --short=12 HEAD)"
gcloud run deploy reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --image="$REASON_IMAGE" \
  --service-account="$REASON_API" --env-vars-file="$REASON_RUNTIME" \
  --update-secrets=ALPACA_PAPER_KEY=alpaca-paper-key:latest,ALPACA_PAPER_SECRET=alpaca-paper-secret:latest \
  --no-invoker-iam-check --min-instances=0 --max-instances=2 --memory=512Mi --cpu=1 --timeout=60 \
  --no-traffic --tag="$REASON_CANDIDATE_TAG" --quiet
REASON_NEW_REVISION="$(gcloud run services describe reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --format='value(status.latestCreatedRevisionName)')"
REASON_CANDIDATE_URL="$(gcloud run services describe reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --format=json | jq -r --arg tag "$REASON_CANDIDATE_TAG" '.status.traffic[]? | select(.tag==$tag) | .url' | head -n 1)"
if [ -z "$REASON_CANDIDATE_URL" ]; then printf 'Candidate URL was not created; production traffic was unchanged.\n' >&2; exit 1; fi
curl --fail --silent --show-error "$REASON_CANDIDATE_URL/healthz" | grep -q 'reason.paper-protocol.v1' ||
  { printf 'Candidate health/protocol check failed; production traffic was unchanged.\n' >&2; exit 1; }
gcloud run services update-traffic reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --to-revisions="$REASON_NEW_REVISION=100" --quiet

sed -e "s|__IMAGE__|$REASON_IMAGE|g" -e "s|__PROJECT__|$REASON_PROJECT|g" -e "s|__ACCOUNT__|$REASON_ACCOUNT|g" -e "s|__BUILD_SHA__|$REASON_BUILD_SHA|g" > "$REASON_STARTUP" <<'WORKER'
#!/bin/bash
set -eu
docker-credential-gcr configure-docker --registries=us-central1-docker.pkg.dev
docker pull __IMAGE__
docker rm -f reason-worker >/dev/null 2>&1 || true
docker run -d --restart=always --name=reason-worker \
  -e GOOGLE_CLOUD_PROJECT=__PROJECT__ \
  -e REASON_ACCOUNT_ID=__ACCOUNT__ \
  -e REASON_EXECUTION_ENABLED=true \
  -e REASON_MARKET_DATA_FEED=iex \
  -e REASON_BUILD_SHA=__BUILD_SHA__ \
  __IMAGE__ python -m reason.paper
WORKER

if gcloud compute instances describe reason-worker-1 --zone="$REASON_ZONE" --project="$REASON_PROJECT" >/dev/null 2>&1; then
  gcloud compute instances add-metadata reason-worker-1 --zone="$REASON_ZONE" --project="$REASON_PROJECT" --metadata-from-file=startup-script="$REASON_STARTUP"
  gcloud compute instances reset reason-worker-1 --zone="$REASON_ZONE" --project="$REASON_PROJECT"
else
  gcloud compute instances create reason-worker-1 --project="$REASON_PROJECT" --zone="$REASON_ZONE" \
    --machine-type=e2-small --boot-disk-size=20GB --image-family=cos-stable --image-project=cos-cloud \
    --service-account="$REASON_WORKER" --scopes=cloud-platform --metadata-from-file=startup-script="$REASON_STARTUP"
fi

REASON_URL="$(gcloud run services describe reason-api --project="$REASON_PROJECT" --region="$REASON_REGION" --format='value(status.url)')"
python3 deploy/configure_firebase.py "$REASON_URL"
curl --fail --silent --show-error "$REASON_URL/health"
printf '\nREASON image %s deployed. Open: %s\nThe worker starts with new entries paused until a valid Trade Card is activated or Resume is pressed.\n' "$REASON_IMAGE" "$REASON_URL"
if [ -n "$REASON_PREVIOUS_REVISION" ]; then printf 'Rollback API: gcloud run services update-traffic reason-api --project=%s --region=%s --to-revisions=%s=100\n' "$REASON_PROJECT" "$REASON_REGION" "$REASON_PREVIOUS_REVISION"; fi
