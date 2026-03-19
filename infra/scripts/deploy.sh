#!/usr/bin/env bash
set -euo pipefail

# ---------------------------------------------------------------------------
# Local deploy script for the Bugster backend to GCP Cloud Run
#
# Usage:
#   ./infra/scripts/deploy.sh              # deploy latest code
#   ./infra/scripts/deploy.sh --skip-build # re-deploy existing image
# ---------------------------------------------------------------------------

PROJECT_ID="flick-490302"
REGION="us-central1"
SERVICE_NAME="flick-backend"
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
echo "    Service:  $SERVICE_NAME"
echo "    Image:    $IMAGE"
echo ""

# Step 1: Build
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

# Step 2: Deploy (zero-downtime rolling update)
# Public access (allUsers IAM binding) is managed by Terraform, not here.
echo "==> Deploying to Cloud Run..."
gcloud run deploy "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --image="$IMAGE" \
  --quiet

# Step 3: Verify
URL=$(gcloud run services describe "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --format="value(status.url)")

echo ""
echo "==> Deployed successfully!"
echo "    URL: $URL"
echo "    Verifying health..."

HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$URL/api/health" || true)
if [ "$HTTP_STATUS" = "200" ]; then
  echo "    Health check: OK (200)"
else
  echo "    Health check: FAILED (HTTP $HTTP_STATUS)"
  echo "    Check logs: gcloud run services logs read $SERVICE_NAME --region=$REGION --limit=50"
  exit 1
fi
