#!/usr/bin/env bash
set -euo pipefail

# ---------------------------------------------------------------------------
# Update a GCP Secret Manager secret value.
#
# Usage:
#   ./infra/scripts/update-secret.sh DATABASE_URL                # prompted for value
#   ./infra/scripts/update-secret.sh DATABASE_URL "new-value"    # inline value
#   ./infra/scripts/update-secret.sh DATABASE_URL --show         # print current value
# ---------------------------------------------------------------------------

PROJECT_ID="flick-490302"

if [ $# -lt 1 ]; then
  echo "Usage: $0 <SECRET_NAME> [new-value | --show]"
  echo ""
  echo "Secrets managed by this project:"
  gcloud secrets list --project="$PROJECT_ID" --format="value(name)" | sort
  exit 1
fi

SECRET_NAME="$1"
shift

if [ "${1:-}" = "--show" ]; then
  echo "==> Current value of $SECRET_NAME:"
  gcloud secrets versions access latest \
    --secret="$SECRET_NAME" \
    --project="$PROJECT_ID"
  echo ""
  exit 0
fi

echo "==> Current value of $SECRET_NAME:"
CURRENT=$(gcloud secrets versions access latest \
  --secret="$SECRET_NAME" \
  --project="$PROJECT_ID" 2>/dev/null || echo "(no existing version)")
echo "    $CURRENT"
echo ""

if [ $# -ge 1 ]; then
  NEW_VALUE="$1"
else
  read -rp "Enter new value: " NEW_VALUE
fi

if [ -z "$NEW_VALUE" ]; then
  echo "Error: value cannot be empty."
  exit 1
fi

if [ "$NEW_VALUE" = "$CURRENT" ]; then
  echo "Value is unchanged — nothing to do."
  exit 0
fi

echo -n "$NEW_VALUE" | gcloud secrets versions add "$SECRET_NAME" \
  --project="$PROJECT_ID" \
  --data-file=-

echo ""
echo "==> Secret '$SECRET_NAME' updated."
echo "    New version created. Cloud Run will pick it up on next deploy."
echo ""
echo "    To force Cloud Run to use it now, redeploy:"
echo "    ./infra/scripts/deploy.sh --skip-build"
