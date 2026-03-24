# ---------------------------------------------------------------------------
# Cloud Run: Worker service for background processing (Cloud Tasks / Scheduler)
#
# Same Docker image as the API service but configured for heavy workloads:
#   - 4 vCPU, 16 GB (Playwright/Chromium + video recording)
#   - Scale to zero when idle, up to 8 instances under load
#   - Low concurrency (3) to prevent OOM from concurrent video tasks
#   - No public access — only Cloud Tasks and Cloud Scheduler can invoke
# ---------------------------------------------------------------------------

resource "google_cloud_run_v2_service" "worker" {
  name     = "flick-worker"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_INTERNAL_ONLY"

  template {
    service_account = google_service_account.cloud_run.email

    scaling {
      min_instance_count = 0
      max_instance_count = 8
    }

    max_instance_request_concurrency = 3
    timeout                          = "3600s"

    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/flick-backend/api:latest"

      ports {
        container_port = 8000
      }

      resources {
        limits = {
          cpu    = "4"
          memory = "16Gi"
        }
        cpu_idle          = false
        startup_cpu_boost = true
      }

      # --- Plain env vars ---
      env {
        name  = "LLM_PROVIDER"
        value = var.llm_provider
      }
      env {
        name  = "MAX_SESSIONS_PER_ANALYSIS"
        value = "500"
      }
      env {
        name  = "FRONTEND_URL"
        value = var.frontend_url
      }
      env {
        name  = "CORS_ALLOW_ORIGINS"
        value = var.frontend_url
      }
      env {
        name  = "SENTRY_ENVIRONMENT"
        value = var.environment
      }
      env {
        name  = "GCP_PROJECT_ID"
        value = var.project_id
      }
      env {
        name  = "CLOUD_TASKS_QUEUE"
        value = google_cloud_tasks_queue.session_processing.id
      }
      env {
        name  = "POSTHOG_OAUTH_HOST"
        value = "https://us.posthog.com"
      }
      # CLOUD_RUN_SERVICE_URL = worker's own URL for OIDC token verification
      env {
        name  = "CLOUD_RUN_SERVICE_URL"
        value = var.cloud_run_worker_url
      }
      # CLOUD_RUN_WORKER_URL = same as above (tasks enqueued by worker target itself)
      env {
        name  = "CLOUD_RUN_WORKER_URL"
        value = var.cloud_run_worker_url
      }
      env {
        name  = "SLACK_AUTO_NOTIFY_ENABLED"
        value = "false"
      }

      # Video storage
      env {
        name  = "VIDEO_GCS_BUCKET"
        value = google_storage_bucket.session_videos.name
      }
      env {
        name  = "VIDEO_GCS_PREFIX"
        value = "session-videos"
      }

      # OAuth redirect URIs (needed by PostHog client in replay_processor)
      env {
        name  = "LINEAR_OAUTH_REDIRECT_URI"
        value = "${var.frontend_url}/auth/linear/callback"
      }
      env {
        name  = "SLACK_OAUTH_REDIRECT_URI"
        value = "${var.frontend_url}/auth/slack/callback"
      }
      env {
        name  = "POSTHOG_OAUTH_REDIRECT_URI"
        value = "${var.frontend_url}/auth/posthog/callback"
      }

      startup_probe {
        http_get {
          path = "/api/health/live"
          port = 8000
        }
        initial_delay_seconds = 10
        period_seconds        = 10
        failure_threshold     = 5
        timeout_seconds       = 5
      }

      liveness_probe {
        http_get {
          path = "/api/health/live"
          port = 8000
        }
        period_seconds    = 30
        failure_threshold = 3
        timeout_seconds   = 5
      }

      # --- Secrets from Secret Manager ---
      dynamic "env" {
        for_each = local.secret_ids
        content {
          name = env.value
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.app_secrets[env.value].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.apis["run.googleapis.com"],
    google_secret_manager_secret_iam_member.cloud_run_access,
  ]

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
    ]
  }
}

# IAM: allow task invoker SA to call the worker
resource "google_cloud_run_v2_service_iam_member" "worker_task_invoker" {
  name     = google_cloud_run_v2_service.worker.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.task_invoker.email}"
}
