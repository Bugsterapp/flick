#!/usr/bin/env bash
set -euo pipefail

# ---------------------------------------------------------------------------
# Local deploy script for the Bugster backend to GCP Cloud Run
#
# Deploys the same Docker image to two Cloud Run services:
#   - flick-backend (API)   — user-facing, always on
#   - flick-worker  (Worker) — background processing, scale-to-zero
#
# Usage:
#   ./infra/scripts/deploy.sh              # deploy latest code
#   ./infra/scripts/deploy.sh --skip-build # re-deploy existing image
# ---------------------------------------------------------------------------

PROJECT_ID="flick-490302"
REGION="us-central1"
API_SERVICE="flick-backend"
WORKER_SERVICE="flick-worker"
REPO="$REGION-docker.pkg.dev/$PROJECT_ID/flick-backend/api"
TAG=$(git rev-parse --short HEAD 2>/dev/null || echo "latest")
IMAGE="$REPO:$TAG"
IMAGE_LATEST="$REPO:latest"
SKIP_BUILD=false

for arg in "$@"; do
  case $arg in
    --skip-build) SKIP_BUILD=true ;;
  esac
done

echo "==> Deploy config"
echo "    Project:  $PROJECT_ID"
echo "    Region:   $REGION"
echo "    API:      $API_SERVICE"
echo "    Worker:   $WORKER_SERVICE"
echo "    Image:    $IMAGE"
echo ""

# Step 1: Build (shared image)
if [ "$SKIP_BUILD" = false ]; then
  echo "==> Building Docker image (linux/amd64)..."
  docker build \
    --platform linux/amd64 \
    -t "$IMAGE" \
    -t "$IMAGE_LATEST" \
    ./backend

  echo "==> Pushing to Artifact Registry..."
  docker push "$IMAGE"
  docker push "$IMAGE_LATEST"
else
  echo "==> Skipping build (--skip-build)"
fi

# Step 2: Deploy both services
# Public access (allUsers IAM binding) is managed by Terraform, not here.
echo "==> Deploying API service ($API_SERVICE)..."
gcloud run deploy "$API_SERVICE" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --image="$IMAGE" \
  --quiet

echo "==> Deploying Worker service ($WORKER_SERVICE)..."
gcloud run deploy "$WORKER_SERVICE" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --image="$IMAGE" \
  --quiet

# Step 3: Verify
API_URL=$(gcloud run services describe "$API_SERVICE" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --format="value(status.url)")

WORKER_URL=$(gcloud run services describe "$WORKER_SERVICE" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --format="value(status.url)")

echo ""
echo "==> Deployed successfully!"
echo "    API URL:    $API_URL"
echo "    Worker URL: $WORKER_URL"
echo "    Verifying health..."

HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$API_URL/api/health/live" || true)
if [ "$HTTP_STATUS" = "200" ]; then
  echo "    API health check: OK (200)"
else
  echo "    API health check: FAILED (HTTP $HTTP_STATUS)"
  echo "    Check logs: gcloud run services logs read $API_SERVICE --region=$REGION --limit=50"
  exit 1
fi

echo "==> Warming up Worker service..."
WORKER_HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token --audiences="$WORKER_URL")" \
  "$WORKER_URL/api/health/live" || true)
if [ "$WORKER_HTTP_STATUS" = "200" ]; then
  echo "    Worker health check: OK (200)"
else
  echo "    Worker health check: FAILED (HTTP $WORKER_HTTP_STATUS)"
  echo "    Check logs: gcloud run services logs read $WORKER_SERVICE --region=$REGION --limit=50"
  exit 1
fi
