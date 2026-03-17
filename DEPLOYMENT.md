# Deployment Guide

Backend runs on GCP Cloud Run. Frontend runs on Vercel. Database and auth on Supabase.

## Architecture

```
Frontend (Vercel) --> Cloud Run (API + Worker) --> Supabase (Postgres + Auth)
                            |
                     Cloud Tasks (queue)
                     Cloud Scheduler (cron, paused until paid plans)
```

## Prerequisites

- [gcloud CLI](https://cloud.google.com/sdk/docs/install) installed and authenticated
- [Terraform](https://developer.hashicorp.com/terraform/install) >= 1.5
- [Docker](https://docs.docker.com/get-docker/) installed
- GCP project `flick-490302` with billing enabled

## First-Time Infrastructure Setup

Only needed once. After this, regular deploys use the deploy script or GitHub Actions.

### 1. Authenticate gcloud

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project flick-490302
gcloud auth configure-docker us-central1-docker.pkg.dev
```

### 2. Create Terraform variables

```bash
cd infra
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your actual values
```

### 3. Apply Terraform (creates all GCP resources)

```bash
cd infra
terraform init
terraform apply -var-file="terraform.tfvars"
```

This creates: Cloud Run service, Cloud Tasks queue, Cloud Scheduler job, Artifact Registry,
Secret Manager secrets, service accounts, and IAM bindings.

Note: the first apply will fail on Cloud Run because the Docker image doesn't exist yet.
That's expected -- continue to step 4.

### 4. Build and push the Docker image

```bash
# From the repo root
docker build --platform linux/amd64 \
  -t us-central1-docker.pkg.dev/flick-490302/flick-backend/api:latest \
  ./backend

docker push us-central1-docker.pkg.dev/flick-490302/flick-backend/api:latest
```

### 5. Populate secrets

Each secret needs at least one version before Cloud Run can start.
Grab values from your `backend/.env`:

```bash
echo -n "YOUR_DATABASE_URL" | gcloud secrets versions add DATABASE_URL --data-file=-
echo -n "YOUR_SUPABASE_URL" | gcloud secrets versions add SUPABASE_URL --data-file=-
echo -n "YOUR_SUPABASE_PUBLISHABLE_KEY" | gcloud secrets versions add SUPABASE_PUBLISHABLE_KEY --data-file=-
echo -n "YOUR_GEMINI_API_KEY" | gcloud secrets versions add GEMINI_API_KEY --data-file=-

# For secrets you don't use yet, set a placeholder
for secret in ANTHROPIC_API_KEY BRAINTRUST_API_KEY LINEAR_OAUTH_CLIENT_ID \
  LINEAR_OAUTH_CLIENT_SECRET SLACK_CLIENT_ID SLACK_CLIENT_SECRET \
  POSTHOG_OAUTH_CLIENT_ID POSTHOG_OAUTH_CLIENT_SECRET SENTRY_DSN; do
  echo -n "placeholder" | gcloud secrets versions add $secret --data-file=-
done
```

### 6. Re-apply Terraform

```bash
cd infra
terraform apply -var-file="terraform.tfvars"
```

### 7. Allow unauthenticated access

The org policy blocks `allUsers` via Terraform, so this must be done manually:

1. Go to [Cloud Run > flick-backend > Security](https://console.cloud.google.com/run/detail/us-central1/flick-backend/security?project=flick-490302)
2. Set **Authentication** to "Allow unauthenticated invocations"
3. Save

### 8. Set Cloud Run URL

After the service is created, copy its URL and add it to `terraform.tfvars`:

```bash
terraform output cloud_run_url
# Add to terraform.tfvars: cloud_run_service_url = "https://flick-backend-xxxxx-uc.a.run.app"
terraform apply -var-file="terraform.tfvars"
```

### 9. Update Vercel frontend

Set `NEXT_PUBLIC_API_URL` to the Cloud Run URL in your Vercel project environment variables.

## Local Deploy (from your machine)

For quick deploys without pushing to GitHub:

```bash
# From the repo root
./infra/scripts/deploy.sh              # build + push + deploy
./infra/scripts/deploy.sh --skip-build # redeploy existing image
```

The script:
1. Builds a `linux/amd64` Docker image tagged with the current git SHA
2. Pushes to Artifact Registry
3. Deploys to Cloud Run (zero-downtime rolling update)
4. Verifies the health endpoint

## GitHub Actions (automatic deploy on merge to main)

Pushes to `main` that change files in `backend/` automatically trigger a deploy
via `.github/workflows/deploy-backend.yml`.

### One-time setup for GitHub Actions

#### 1. Apply Terraform to create the CI/CD service account

```bash
cd infra
terraform apply -var-file="terraform.tfvars"
```

This creates the `flick-ci-cd` service account with:
- `roles/run.developer` (deploy new revisions)
- `roles/artifactregistry.writer` (push Docker images)
- `roles/iam.serviceAccountUser` on the Cloud Run SA (act as it during deploy)

#### 2. Create Workload Identity Federation (WIF)

This lets GitHub Actions authenticate to GCP without a service account key:

```bash
# Create the identity pool
gcloud iam workload-identity-pools create "github-pool" \
  --project=flick-490302 \
  --location="global" \
  --display-name="GitHub Actions"

# Create the OIDC provider
gcloud iam workload-identity-pools providers create-oidc "github-provider" \
  --project=flick-490302 \
  --location="global" \
  --workload-identity-pool="github-pool" \
  --display-name="GitHub" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --issuer-uri="https://token.actions.githubusercontent.com"

# Allow the Bugsterapp/flick repo to impersonate the CI/CD service account
gcloud iam service-accounts add-iam-policy-binding \
  flick-ci-cd@flick-490302.iam.gserviceaccount.com \
  --project=flick-490302 \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/137618177245/locations/global/workloadIdentityPools/github-pool/attribute.repository/Bugsterapp/flick"
```

#### 3. Add GitHub repository secrets

Go to [GitHub > Bugsterapp/flick > Settings > Secrets > Actions](https://github.com/Bugsterapp/flick/settings/secrets/actions) and add:

| Secret name | Value |
|---|---|
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | `projects/137618177245/locations/global/workloadIdentityPools/github-pool/providers/github-provider` |
| `GCP_SERVICE_ACCOUNT` | `flick-ci-cd@flick-490302.iam.gserviceaccount.com` |

#### 4. Test it

Push a change to a file in `backend/` on `main`. The GitHub Action will:
1. Authenticate via WIF (no keys stored)
2. Build the Docker image for `linux/amd64`
3. Push to Artifact Registry
4. Deploy to Cloud Run
5. Verify the health endpoint

## Cloud Scheduler

The ongoing session discovery cron (`flick-ongoing-discovery`) is currently **paused**.
It should only be enabled when the paid plans feature is implemented.

```bash
# Resume (when ready)
gcloud scheduler jobs resume flick-ongoing-discovery --location=us-central1 --project=flick-490302

# Pause
gcloud scheduler jobs pause flick-ongoing-discovery --location=us-central1 --project=flick-490302
```

## Useful Commands

```bash
# Health check
curl https://flick-backend-pkduq3mgta-uc.a.run.app/api/health

# View logs
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="flick-backend"' \
  --project=flick-490302 --limit=50 --format="table(timestamp,severity,jsonPayload.message)"

# View only errors
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="flick-backend" AND severity>=ERROR' \
  --project=flick-490302 --limit=20

# Cloud Tasks queue status
gcloud tasks queues describe flick-session-processing --location=us-central1 --project=flick-490302

# Purge all tasks from the queue
gcloud tasks queues purge flick-session-processing --location=us-central1 --project=flick-490302

# List pending tasks
gcloud tasks list --queue=flick-session-processing --location=us-central1 --project=flick-490302

# Cloud Run instance info
gcloud run services describe flick-backend --region=us-central1 --project=flick-490302 \
  --format="yaml(status.traffic,status.conditions)"
```

## GCP Console Links

| Resource | URL |
|---|---|
| Cloud Run logs | [console.cloud.google.com/run/detail/us-central1/flick-backend/logs](https://console.cloud.google.com/run/detail/us-central1/flick-backend/logs?project=flick-490302) |
| Cloud Run metrics | [console.cloud.google.com/run/detail/us-central1/flick-backend/metrics](https://console.cloud.google.com/run/detail/us-central1/flick-backend/metrics?project=flick-490302) |
| Cloud Tasks queue | [console.cloud.google.com/cloudtasks/queue/us-central1/flick-session-processing](https://console.cloud.google.com/cloudtasks/queue/us-central1/flick-session-processing?project=flick-490302) |
| Cloud Scheduler | [console.cloud.google.com/cloudscheduler](https://console.cloud.google.com/cloudscheduler?project=flick-490302) |
| Logs Explorer | [console.cloud.google.com/logs](https://console.cloud.google.com/logs?project=flick-490302) |
| Secret Manager | [console.cloud.google.com/security/secret-manager](https://console.cloud.google.com/security/secret-manager?project=flick-490302) |
