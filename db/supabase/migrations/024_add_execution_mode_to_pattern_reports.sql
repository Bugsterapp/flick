-- Migration to add execution_mode to session_pattern_reports

ALTER TABLE session_pattern_reports
ADD COLUMN execution_mode VARCHAR(50) NOT NULL DEFAULT 'event_summary';
