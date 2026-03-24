-- Composite indexes for event-analysis list queries (filter + sort).
-- Mirrors the pattern from migration 012 for issues/session_processing_logs.
-- Without these, Postgres must load all rows for a project and sort in memory
-- before applying LIMIT on the 3 hottest dashboard queries.

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_event_session_summaries_project_created
  ON event_session_summaries (project_id, created_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_session_pattern_reports_project_created
  ON session_pattern_reports (project_id, created_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_analysis_runs_project_started
  ON analysis_runs (project_id, started_at DESC);
