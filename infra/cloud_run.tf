resource "google_cloud_run_v2_service" "backend" {
  name     = "flick-backend"
  location = var.region

  template {
    service_account = google_service_account.cloud_run.email

    scaling {
      min_instance_count = 1
      max_instance_count = 10
    }

    max_instance_request_concurrency = 10
    timeout                          = "3600s"

    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/flick-backend/api:latest"

      ports {
        container_port = 8000
      }

      resources {
        limits = {
          cpu    = "4"
          memory = "8Gi"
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
        name  = "ENABLE_HEURISTIC_USER_JOURNEY"
        value = "true"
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
      env {
        name  = "CLOUD_RUN_SERVICE_URL"
        value = var.cloud_run_service_url
      }
      env {
        name  = "SAVE_DEBUG_FRAMES"
        value = "false"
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

      # OAuth redirect URIs derived from frontend URL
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

# IAM: allow unauthenticated public access to the API
resource "google_cloud_run_v2_service_iam_member" "public_access" {
  name     = google_cloud_run_v2_service.backend.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# IAM: allow task invoker SA to call Cloud Run
resource "google_cloud_run_v2_service_iam_member" "task_invoker" {
  name     = google_cloud_run_v2_service.backend.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.task_invoker.email}"
}


# NOTE: CLOUD_RUN_SERVICE_URL creates a chicken-and-egg: the URL isn't known
# until the service is created. After the first `terraform apply`:
#   1. Copy the cloud_run_url output
#   2. Set cloud_run_service_url in terraform.tfvars
#   3. Run `terraform apply` again
