resource "google_cloud_tasks_queue" "session_processing" {
  name     = "flick-session-processing"
  location = var.region

  rate_limits {
    max_dispatches_per_second = 25
    max_concurrent_dispatches = 20
  }

  retry_config {
    max_attempts  = 4
    min_backoff   = "10s"
    max_backoff   = "300s"
    max_doublings = 3
  }

  depends_on = [google_project_service.apis["cloudtasks.googleapis.com"]]
}

# ---------------------------------------------------------------------------
# Cloud Scheduler: trigger ongoing session discovery every 15 minutes
# ---------------------------------------------------------------------------

resource "google_cloud_scheduler_job" "ongoing_discovery" {
  name     = "flick-ongoing-discovery"
  schedule = "*/15 * * * *"
  time_zone = "UTC"

  http_target {
    uri         = "${google_cloud_run_v2_service.backend.uri}/internal/discover-new-sessions"
    http_method = "POST"
    body        = base64encode("{}")
    headers     = { "Content-Type" = "application/json" }

    oidc_token {
      service_account_email = google_service_account.task_invoker.email
      audience              = google_cloud_run_v2_service.backend.uri
    }
  }

  depends_on = [google_project_service.apis["cloudscheduler.googleapis.com"]]
}
