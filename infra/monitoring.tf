# ---------------------------------------------------------------------------
# Notification channel
# ---------------------------------------------------------------------------

resource "google_monitoring_notification_channel" "email" {
  display_name = "Bugster Admin Email"
  type         = "email"
  labels = {
    email_address = var.notification_email
  }

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}

# ---------------------------------------------------------------------------
# Uptime check – verifies /api/health/live every 300 seconds
# ---------------------------------------------------------------------------

resource "google_monitoring_uptime_check_config" "health" {
  display_name = "flick-backend-health"
  timeout      = "30s"
  period       = "300s"

  http_check {
    path         = "/api/health/live"
    port         = 443
    use_ssl      = true
    request_method = "GET"
    accepted_response_status_codes {
      status_class = "STATUS_CLASS_2XX"
    }
  }

  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = replace(google_cloud_run_v2_service.backend.uri, "https://", "")
    }
  }

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}

# ---------------------------------------------------------------------------
# Log-based metrics
# ---------------------------------------------------------------------------

resource "google_logging_metric" "replay_processing_errors" {
  name   = "flick/replay_processing_errors"
  filter = <<-EOT
    resource.type="cloud_run_revision"
    resource.labels.service_name="flick-backend"
    severity>=ERROR
    textPayload=~"Failed to process session|discover_and_enqueue failed|Analysis failed|Error processing recording"
    OR jsonPayload.message=~"Failed to process session|discover_and_enqueue failed|Analysis failed|Error processing recording"
  EOT

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
    display_name = "Replay Processing Errors"
  }

  depends_on = [google_project_service.apis["logging.googleapis.com"]]
}

resource "google_logging_metric" "api_5xx_errors" {
  name   = "flick/api_5xx_errors"
  filter = <<-EOT
    resource.type="cloud_run_revision"
    resource.labels.service_name="flick-backend"
    httpRequest.status>=500
  EOT

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
    display_name = "API 5xx Errors"
  }

  depends_on = [google_project_service.apis["logging.googleapis.com"]]
}

# ---------------------------------------------------------------------------
# Alert policies
# ---------------------------------------------------------------------------

resource "google_monitoring_alert_policy" "high_error_rate" {
  display_name = "Bugster – High 5xx Error Rate"
  combiner     = "OR"

  conditions {
    display_name = "Cloud Run 5xx error rate > 5%"
    condition_threshold {
      filter = <<-EOT
        resource.type = "cloud_run_revision"
        AND resource.labels.service_name = "flick-backend"
        AND metric.type = "run.googleapis.com/request_count"
        AND metric.labels.response_code_class = "5xx"
      EOT
      comparison      = "COMPARISON_GT"
      threshold_value = 5
      duration        = "300s"
      aggregations {
        alignment_period   = "300s"
        per_series_aligner = "ALIGN_RATE"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.email.name]
  alert_strategy {
    auto_close = "1800s"
  }

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}

resource "google_monitoring_alert_policy" "high_latency" {
  display_name = "Bugster – High API Latency (p95 > 10s)"
  combiner     = "OR"

  conditions {
    display_name = "Cloud Run p95 latency > 10s"
    condition_threshold {
      filter = <<-EOT
        resource.type = "cloud_run_revision"
        AND resource.labels.service_name = "flick-backend"
        AND metric.type = "run.googleapis.com/request_latencies"
        AND metric.labels.response_code_class != "5xx"
      EOT
      comparison      = "COMPARISON_GT"
      threshold_value = 10000
      duration        = "600s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_PERCENTILE_95"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.email.name]
  alert_strategy {
    auto_close = "3600s"
  }

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}

resource "google_monitoring_alert_policy" "uptime_failure" {
  display_name = "Bugster – Health Check Failed"
  combiner     = "OR"

  conditions {
    display_name = "Health check fails"
    condition_threshold {
      filter = <<-EOT
        resource.type = "uptime_url"
        AND metric.type = "monitoring.googleapis.com/uptime_check/check_passed"
        AND metric.labels.check_id = "${google_monitoring_uptime_check_config.health.uptime_check_id}"
      EOT
      comparison      = "COMPARISON_LT"
      threshold_value = 1
      duration        = "600s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_COUNT_FALSE"
        group_by_fields      = ["resource.label.host"]
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.email.name]
  alert_strategy {
    auto_close = "1800s"
  }

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}

resource "google_monitoring_alert_policy" "queue_backlog" {
  display_name = "Bugster – Cloud Tasks Queue Backlog"
  combiner     = "OR"

  conditions {
    display_name = "Pending tasks > 100 for 10 min"
    condition_threshold {
      filter = <<-EOT
        resource.type = "cloud_tasks_queue"
        AND resource.labels.queue_id = "flick-session-processing"
        AND metric.type = "cloudtasks.googleapis.com/queue/depth"
      EOT
      comparison      = "COMPARISON_GT"
      threshold_value = 100
      duration        = "600s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MEAN"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.email.name]
  alert_strategy {
    auto_close = "1800s"
  }

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}

resource "google_logging_metric" "scheduler_failures" {
  name   = "flick/scheduler_failures"
  filter = <<-EOT
    resource.type="cloud_scheduler_job"
    resource.labels.job_id="flick-ongoing-discovery"
    severity>=ERROR
  EOT

  metric_descriptor {
    metric_kind  = "DELTA"
    value_type   = "INT64"
    unit         = "1"
    display_name = "Scheduler Job Failures"
  }

  depends_on = [google_project_service.apis["logging.googleapis.com"]]
}

resource "google_monitoring_alert_policy" "scheduler_failure" {
  display_name = "Bugster – Scheduler Job Failed"
  combiner     = "OR"

  conditions {
    display_name = "Scheduler error logs detected"
    condition_threshold {
      filter = <<-EOT
        resource.type = "cloud_scheduler_job"
        AND metric.type = "logging.googleapis.com/user/flick/scheduler_failures"
      EOT
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period   = "900s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.email.name]
  alert_strategy {
    auto_close = "1800s"
  }

  depends_on = [
    google_project_service.apis["monitoring.googleapis.com"],
    google_logging_metric.scheduler_failures,
  ]
}

# ---------------------------------------------------------------------------
# Monitoring dashboard
# ---------------------------------------------------------------------------

resource "google_monitoring_dashboard" "flick" {
  dashboard_json = jsonencode({
    displayName = "Bugster Infrastructure"
    mosaicLayout = {
      columns = 12
      tiles = concat(
        # ── Section header: Cloud Run ──
        [{
          width  = 12
          height = 1
          widget = {
            title = ""
            text = {
              content = "## Cloud Run — flick-backend (API)"
              format  = "MARKDOWN"
            }
          }
        }],

        # Row 1: Request count by response code
        [{
          xPos   = 0
          yPos   = 1
          width  = 4
          height = 4
          widget = {
            title = "Request Count by Response Code"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/request_count\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_RATE"
                      groupByFields    = ["metric.labels.response_code_class"]
                      crossSeriesReducer = "REDUCE_SUM"
                    }
                  }
                }
                plotType = "STACKED_BAR"
              }]
            }
          }
        }],

        # Row 1: Request latency percentiles
        [{
          xPos   = 4
          yPos   = 1
          width  = 4
          height = 4
          widget = {
            title = "Request Latency (p50 / p95 / p99)"
            xyChart = {
              dataSets = [
                {
                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/request_latencies\""
                      aggregation = {
                        alignmentPeriod  = "60s"
                        perSeriesAligner = "ALIGN_PERCENTILE_50"
                      }
                    }
                  }
                  plotType   = "LINE"
                  legendTemplate = "p50"
                },
                {
                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/request_latencies\""
                      aggregation = {
                        alignmentPeriod  = "60s"
                        perSeriesAligner = "ALIGN_PERCENTILE_95"
                      }
                    }
                  }
                  plotType   = "LINE"
                  legendTemplate = "p95"
                },
                {
                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/request_latencies\""
                      aggregation = {
                        alignmentPeriod  = "60s"
                        perSeriesAligner = "ALIGN_PERCENTILE_99"
                      }
                    }
                  }
                  plotType   = "LINE"
                  legendTemplate = "p99"
                },
              ]
            }
          }
        }],

        # Row 1: Instance count
        [{
          xPos   = 8
          yPos   = 1
          width  = 4
          height = 4
          widget = {
            title = "Active Instances"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/container/instance_count\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_MEAN"
                      crossSeriesReducer = "REDUCE_SUM"
                      groupByFields    = ["metric.labels.state"]
                    }
                  }
                }
                plotType = "STACKED_AREA"
              }]
            }
          }
        }],

        # Row 2: CPU utilization
        [{
          xPos   = 0
          yPos   = 5
          width  = 4
          height = 4
          widget = {
            title = "CPU Utilization"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/container/cpu/utilizations\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_95"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # Row 2: Memory utilization
        [{
          xPos   = 4
          yPos   = 5
          width  = 4
          height = 4
          widget = {
            title = "Memory Utilization"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/container/memory/utilizations\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_95"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # Row 2: Startup latency
        [{
          xPos   = 8
          yPos   = 5
          width  = 4
          height = 4
          widget = {
            title = "Container Startup Latency"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND metric.type = \"run.googleapis.com/container/startup_latencies\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_99"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # ── Section header: Cloud Run Worker ──
        [{
          yPos   = 9
          width  = 12
          height = 1
          widget = {
            title = ""
            text = {
              content = "## Cloud Run — flick-worker (Processing)"
              format  = "MARKDOWN"
            }
          }
        }],

        # Worker Row 1: Request count by response code
        [{
          xPos   = 0
          yPos   = 10
          width  = 4
          height = 4
          widget = {
            title = "Worker Request Count by Response Code"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/request_count\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_RATE"
                      groupByFields    = ["metric.labels.response_code_class"]
                      crossSeriesReducer = "REDUCE_SUM"
                    }
                  }
                }
                plotType = "STACKED_BAR"
              }]
            }
          }
        }],

        # Worker Row 1: Request latency percentiles
        [{
          xPos   = 4
          yPos   = 10
          width  = 4
          height = 4
          widget = {
            title = "Worker Request Latency (p50 / p95 / p99)"
            xyChart = {
              dataSets = [
                {
                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/request_latencies\""
                      aggregation = {
                        alignmentPeriod  = "60s"
                        perSeriesAligner = "ALIGN_PERCENTILE_50"
                      }
                    }
                  }
                  plotType   = "LINE"
                  legendTemplate = "p50"
                },
                {
                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/request_latencies\""
                      aggregation = {
                        alignmentPeriod  = "60s"
                        perSeriesAligner = "ALIGN_PERCENTILE_95"
                      }
                    }
                  }
                  plotType   = "LINE"
                  legendTemplate = "p95"
                },
                {
                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/request_latencies\""
                      aggregation = {
                        alignmentPeriod  = "60s"
                        perSeriesAligner = "ALIGN_PERCENTILE_99"
                      }
                    }
                  }
                  plotType   = "LINE"
                  legendTemplate = "p99"
                },
              ]
            }
          }
        }],

        # Worker Row 1: Instance count
        [{
          xPos   = 8
          yPos   = 10
          width  = 4
          height = 4
          widget = {
            title = "Worker Active Instances"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/container/instance_count\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_MEAN"
                      crossSeriesReducer = "REDUCE_SUM"
                      groupByFields    = ["metric.labels.state"]
                    }
                  }
                }
                plotType = "STACKED_AREA"
              }]
            }
          }
        }],

        # Worker Row 2: CPU utilization
        [{
          xPos   = 0
          yPos   = 14
          width  = 4
          height = 4
          widget = {
            title = "Worker CPU Utilization"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/container/cpu/utilizations\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_95"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # Worker Row 2: Memory utilization
        [{
          xPos   = 4
          yPos   = 14
          width  = 4
          height = 4
          widget = {
            title = "Worker Memory Utilization"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/container/memory/utilizations\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_95"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # Worker Row 2: Startup latency
        [{
          xPos   = 8
          yPos   = 14
          width  = 4
          height = 4
          widget = {
            title = "Worker Container Startup Latency"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND metric.type = \"run.googleapis.com/container/startup_latencies\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_99"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # ── Section header: Cloud Tasks ──
        [{
          yPos   = 18
          width  = 12
          height = 1
          widget = {
            title = ""
            text = {
              content = "## Cloud Tasks — flick-session-processing"
              format  = "MARKDOWN"
            }
          }
        }],

        # Row 3: Queue depth
        [{
          xPos   = 0
          yPos   = 19
          width  = 4
          height = 4
          widget = {
            title = "Queue Depth (Pending Tasks)"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_tasks_queue\" AND resource.labels.queue_id = \"flick-session-processing\" AND metric.type = \"cloudtasks.googleapis.com/queue/depth\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_MEAN"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # Row 3: Task attempts
        [{
          xPos   = 4
          yPos   = 19
          width  = 4
          height = 4
          widget = {
            title = "Task Attempts (success / failure)"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_tasks_queue\" AND resource.labels.queue_id = \"flick-session-processing\" AND metric.type = \"cloudtasks.googleapis.com/queue/task_attempt_count\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_RATE"
                      groupByFields    = ["metric.labels.response_code"]
                      crossSeriesReducer = "REDUCE_SUM"
                    }
                  }
                }
                plotType = "STACKED_BAR"
              }]
            }
          }
        }],

        # Row 3: Task dispatch latency
        [{
          xPos   = 8
          yPos   = 19
          width  = 4
          height = 4
          widget = {
            title = "Task Dispatch Latency"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_tasks_queue\" AND resource.labels.queue_id = \"flick-session-processing\" AND metric.type = \"cloudtasks.googleapis.com/queue/task_attempt_delays\""
                    aggregation = {
                      alignmentPeriod  = "60s"
                      perSeriesAligner = "ALIGN_PERCENTILE_95"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # ── Section header: Cloud Scheduler ──
        [{
          yPos   = 23
          width  = 12
          height = 1
          widget = {
            title = ""
            text = {
              content = "## Cloud Scheduler — flick-ongoing-discovery"
              format  = "MARKDOWN"
            }
          }
        }],

        # Row 4: Scheduler execution status
        [{
          xPos   = 0
          yPos   = 24
          width  = 6
          height = 4
          widget = {
            title = "Scheduler Job Attempts"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_scheduler_job\" AND resource.labels.job_id = \"flick-ongoing-discovery\" AND metric.type = \"cloudscheduler.googleapis.com/job/attempt_count\""
                    aggregation = {
                      alignmentPeriod  = "900s"
                      perSeriesAligner = "ALIGN_SUM"
                      groupByFields    = ["metric.labels.status"]
                      crossSeriesReducer = "REDUCE_SUM"
                    }
                  }
                }
                plotType = "STACKED_BAR"
              }]
            }
          }
        }],

        # Row 4: Scheduler execution latency
        [{
          xPos   = 6
          yPos   = 24
          width  = 6
          height = 4
          widget = {
            title = "Scheduler Execution Latency"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_scheduler_job\" AND resource.labels.job_id = \"flick-ongoing-discovery\" AND metric.type = \"cloudscheduler.googleapis.com/job/attempt_latencies\""
                    aggregation = {
                      alignmentPeriod  = "900s"
                      perSeriesAligner = "ALIGN_PERCENTILE_95"
                    }
                  }
                }
                plotType = "LINE"
              }]
            }
          }
        }],

        # ── Section header: Logs ──
        [{
          yPos   = 28
          width  = 12
          height = 1
          widget = {
            title = ""
            text = {
              content = "## Application Logs"
              format  = "MARKDOWN"
            }
          }
        }],

        # Row 5: Error logs from Cloud Run
        [{
          xPos   = 0
          yPos   = 29
          width  = 6
          height = 6
          widget = {
            title = "API Error Logs"
            logsPanel = {
              filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-backend\" AND severity >= ERROR"
              resourceNames = ["projects/${var.project_id}"]
            }
          }
        }],

        # Row 5: Worker error logs
        [{
          xPos   = 0
          yPos   = 35
          width  = 6
          height = 6
          widget = {
            title = "Worker Error Logs"
            logsPanel = {
              filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"flick-worker\" AND severity >= ERROR"
              resourceNames = ["projects/${var.project_id}"]
            }
          }
        }],

        # Row 5: Custom metric – replay processing errors
        [{
          xPos   = 6
          yPos   = 29
          width  = 6
          height = 6
          widget = {
            title = "Replay Processing Errors"
            xyChart = {
              dataSets = [{
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "resource.type = \"cloud_run_revision\" AND metric.type = \"logging.googleapis.com/user/flick/replay_processing_errors\""
                    aggregation = {
                      alignmentPeriod  = "300s"
                      perSeriesAligner = "ALIGN_SUM"
                    }
                  }
                }
                plotType = "STACKED_BAR"
              }]
            }
          }
        }],
      )
    }
  })

  depends_on = [google_project_service.apis["monitoring.googleapis.com"]]
}
