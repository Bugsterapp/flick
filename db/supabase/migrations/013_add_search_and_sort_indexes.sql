-- Enable trigram extension for fuzzy search
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- GIN trigram index on title for fast ILIKE and similarity() queries
CREATE INDEX IF NOT EXISTS idx_issue_groups_title_trgm
  ON issue_groups USING gin (title gin_trgm_ops);

-- Composite partial index for the default "Open" view hot path
CREATE INDEX IF NOT EXISTS idx_issue_groups_project_status_feedback_last_seen
  ON issue_groups (project_id, status, last_seen DESC)
  WHERE feedback IS NULL OR feedback NOT IN ('false_positive', 'not_relevant');

-- Functional index for sort-by-users-count (avoids runtime jsonb_array_length)
CREATE INDEX IF NOT EXISTS idx_issue_groups_project_users_count
  ON issue_groups (project_id, (jsonb_array_length(COALESCE(affected_users, '[]'::jsonb))) DESC, last_seen DESC);
