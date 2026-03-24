variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region for all resources"
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Environment name (production, staging)"
  type        = string
  default     = "production"
}

variable "frontend_url" {
  description = "Frontend URL (Vercel deployment)"
  type        = string
}

variable "llm_provider" {
  description = "LLM provider to use (gemini or anthropic)"
  type        = string
  default     = "gemini"
}

variable "cloud_run_service_url" {
  description = "Cloud Run service URL (set after first deploy, leave empty for initial apply)"
  type        = string
  default     = ""
}

variable "cloud_run_worker_url" {
  description = "Cloud Run worker service URL (set after first deploy, leave empty for initial apply)"
  type        = string
  default     = ""
}

variable "notification_email" {
  description = "Email address for monitoring alert notifications"
  type        = string
}
