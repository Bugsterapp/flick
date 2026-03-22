# Video V2 Pipeline — Production Deployment

## What's new

The V2 pipeline adds video-based UX issue detection:
- Records session replay clips via Playwright
- Uploads clips to Gemini for visual analysis
- Persists clips to GCS for accuracy tracking

## Infrastructure changes

Terraform adds:
- **GCS bucket** (`{project_id}-session-videos`) for video clip storage
- **IAM bindings** for Cloud Run SA: `storage.objectAdmin` on the bucket + `iam.serviceAccountTokenCreator` for signed URLs
- **Cloud Run env vars**: `VIDEO_GCS_BUCKET` and `VIDEO_GCS_PREFIX`
- **Lifecycle rule**: V2 clips (`v2-clips/` prefix) auto-delete after 90 days

No new secrets, no DB migrations, no new service accounts.

## Deployment steps

### 1. Apply Terraform

```bash
cd infra
terraform plan -var-file="terraform.tfvars"
# Review: should show new bucket, 2 IAM bindings, Cloud Run env var changes
terraform apply -var-file="terraform.tfvars"
```

Expected new resources:
- `google_project_service.storage_api`
- `google_storage_bucket.session_videos`
- `google_storage_bucket_iam_member.cloud_run_object_admin`
- `google_project_iam_member.cloud_run_sa_token_creator`

Plus in-place update to `google_cloud_run_v2_service.backend` (new env vars).

### 2. Build and deploy the backend

```bash
# From repo root
./infra/scripts/deploy.sh
```

Or push to `main` to trigger GitHub Actions deploy.

### 3. Verify

```bash
# Check the bucket was created
gsutil ls gs://$(terraform -chdir=infra output -raw video_storage_bucket)/

# Check Cloud Run has the new env vars
gcloud run services describe flick-backend --region=us-central1 --project=flick-490302 \
  --format="yaml(template.containers[0].env)" | grep VIDEO_GCS

# Run a V2 analysis from the UI (select "Video V2" in the detection mode dropdown)
# Then check clips were uploaded
gsutil ls gs://$(terraform -chdir=infra output -raw video_storage_bucket)/session-videos/v2-clips/
```

### 4. Monitor costs

V2 clips are stored under `session-videos/v2-clips/` and auto-deleted after 90 days.
Full session recordings under `session-videos/` are kept indefinitely.

To check storage usage:
```bash
gsutil du -sh gs://$(terraform -chdir=infra output -raw video_storage_bucket)/session-videos/v2-clips/
```

## GCS bucket structure

```
gs://{project_id}-session-videos/
  session-videos/
    {project_id}/{session_id}/          # Full session recordings (existing)
      recording.mp4
      thumbnail.jpg
      metadata.json
    v2-clips/{project_id}/{session_id}/ # V2 analysis clips (new)
      clip_0.mp4
      clip_1.mp4
      ...
```

## Where clips are referenced

V2 clips are stored in the `technical_details` JSONB column of the `issues` table:
```sql
SELECT
  title,
  technical_details->>'video_clip_gcs_path' AS clip_uri,
  technical_details->>'source' AS source
FROM issues
WHERE technical_details->>'video_clip_gcs_path' IS NOT NULL;
```

To generate a signed URL for a clip from the backend:
```python
from app.services.video_storage import generate_v2_clip_signed_url
url = generate_v2_clip_signed_url(project_id, session_id, clip_index=0)
```

## Rollback

To disable V2 without removing infra:
- Stop selecting "Video V2" in the UI (or remove the option from the frontend dropdown)
- The pipeline is only triggered when `detection_mode="video_v2"` — no other paths are affected

To remove the bucket:
```bash
# Empty the bucket first
gsutil -m rm -r gs://{project_id}-session-videos/session-videos/v2-clips/
# Then remove from Terraform
terraform destroy -target=google_storage_bucket.session_videos -var-file="terraform.tfvars"
```
