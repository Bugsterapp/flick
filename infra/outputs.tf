output "cloud_run_url" {
  description = "URL of the deployed Cloud Run backend service"
  value       = google_cloud_run_v2_service.backend.uri
}

output "cloud_run_worker_url" {
  description = "URL of the deployed Cloud Run worker service"
  value       = google_cloud_run_v2_service.worker.uri
}

output "cloud_tasks_queue" {
  description = "Fully-qualified Cloud Tasks queue name"
  value       = google_cloud_tasks_queue.session_processing.id
}

output "artifact_registry" {
  description = "Docker image registry path"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/flick-backend"
}

output "cloud_run_service_account" {
  description = "Cloud Run service account email"
  value       = google_service_account.cloud_run.email
}

output "task_invoker_service_account" {
  description = "Task invoker service account email"
  value       = google_service_account.task_invoker.email
}

output "ci_cd_service_account" {
  description = "CI/CD service account email (for GitHub Actions)"
  value       = google_service_account.ci_cd.email
}

output "video_storage_bucket" {
  description = "GCS bucket for session video storage"
  value       = google_storage_bucket.session_videos.name
}

output "monitoring_dashboard_url" {
  description = "Direct link to the GCP Monitoring dashboard"
  value       = "https://console.cloud.google.com/monitoring/dashboards/builder/${google_monitoring_dashboard.flick.id}?project=${var.project_id}"
}

output "uptime_check_id" {
  description = "Uptime check ID for the health endpoint"
  value       = google_monitoring_uptime_check_config.health.uptime_check_id
}
