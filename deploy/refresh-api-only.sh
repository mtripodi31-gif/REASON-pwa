#!/usr/bin/env bash
# Deploy only REASON's Cloud Run frontend/API. No VM or broker worker changes.
set -euo pipefail
cd "$(dirname "$0")/.."
PROJECT=reason-512120
REGION=us-central1
SERVICE=reason-api
gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" >/dev/null ||
  { echo "Existing REASON API is missing; stop rather than creating a misconfigured service." >&2; exit 1; }
BUILD_SHA="$(git rev-parse HEAD)"
IMAGE_TAG="$REGION-docker.pkg.dev/$PROJECT/reason/reason:$BUILD_SHA"
echo "Building $IMAGE_TAG"
gcloud builds submit --project="$PROJECT" --tag="$IMAGE_TAG" .
IMAGE="$(gcloud artifacts docker images describe "$IMAGE_TAG" --project="$PROJECT" --format='value(image_summary.fully_qualified_digest)')"
[[ "$IMAGE" == *@sha256:* ]] || { echo 'Could not resolve immutable image digest.' >&2; exit 1; }
PREVIOUS_REVISION="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format=json | jq -r '.status.traffic[]? | select(.percent==100) | .revisionName' | head -n 1)"
CANDIDATE_TAG="candidate-$(git rev-parse --short=12 HEAD)"
echo "Deploying API image only. Existing service environment, secrets and identity are retained."
gcloud run deploy "$SERVICE" --project="$PROJECT" --region="$REGION" --image="$IMAGE" \
  --update-env-vars="REASON_BUILD_SHA=$BUILD_SHA" --no-traffic --tag="$CANDIDATE_TAG" --quiet
NEW_REVISION="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format='value(status.latestCreatedRevisionName)')"
CANDIDATE_URL="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format=json | jq -r --arg tag "$CANDIDATE_TAG" '.status.traffic[]? | select(.tag==$tag) | .url' | head -n 1)"
if [ -z "$CANDIDATE_URL" ]; then echo 'Candidate URL was not created; production traffic was unchanged.' >&2; exit 1; fi
curl --fail --silent --show-error "$CANDIDATE_URL/healthz" | grep -q 'reason.paper-protocol.v1' ||
  { echo 'Candidate health/protocol check failed; production traffic was unchanged.' >&2; exit 1; }
gcloud run services update-traffic "$SERVICE" --project="$PROJECT" --region="$REGION" --to-revisions="$NEW_REVISION=100" --quiet
URL="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format='value(status.url)')"
python3 deploy/configure_firebase.py "$URL"
curl --fail --silent --show-error "$URL/health"
printf '\nAPI image %s deployed: %s\nThe paper worker VM was NOT restarted or changed; verify the protocol-mismatch alert before using controls.\n' "$IMAGE" "$URL"
if [ -n "$PREVIOUS_REVISION" ]; then printf 'Rollback API: gcloud run services update-traffic %s --project=%s --region=%s --to-revisions=%s=100\n' "$SERVICE" "$PROJECT" "$REGION" "$PREVIOUS_REVISION"; fi
