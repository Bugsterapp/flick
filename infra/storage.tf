# ---------------------------------------------------------------------------
# GCS bucket for session video storage (full recordings + V2 analysis clips)
# ---------------------------------------------------------------------------

resource "google_project_service" "storage_api" {
  service            = "storage.googleapis.com"
  disable_on_destroy = false
}

resource "google_storage_bucket" "session_videos" {
  name     = "${var.project_id}-session-videos"
  location = var.region

  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Auto-delete V2 analysis clips after 90 days to control costs.
  # Full session recordings (prefix "session-videos/") are kept indefinitely.
  lifecycle_rule {
    condition {
      age                = 90
      matches_prefix     = ["session-videos/v2-clips/"]
    }
    action {
      type = "Delete"
    }
  }

  versioning {
    enabled = false
  }

  depends_on = [google_project_service.storage_api]
}

# Cloud Run SA needs read/write access to the bucket
resource "google_storage_bucket_iam_member" "cloud_run_object_admin" {
  bucket = google_storage_bucket.session_videos.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.cloud_run.email}"
}

# Cloud Run SA needs to generate signed URLs (requires service account token creation)
resource "google_project_iam_member" "cloud_run_sa_token_creator" {
  project = var.project_id
  role    = "roles/iam.serviceAccountTokenCreator"
  member  = "serviceAccount:${google_service_account.cloud_run.email}"
}
