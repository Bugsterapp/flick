ALTER TABLE analysis_runs
  ADD COLUMN sessions_with_issues INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN sessions_without_issues INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN groups_created INTEGER NOT NULL DEFAULT 0;
