-- Composite indexes for the two hottest list queries:
-- issues filtered by project_id, sorted by created_at DESC
-- session_processing_logs filtered by project_id, sorted by processed_at DESC

CREATE INDEX IF NOT EXISTS idx_issues_project_created
  ON issues (project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_session_logs_project_processed
  ON session_processing_logs (project_id, processed_at DESC);
