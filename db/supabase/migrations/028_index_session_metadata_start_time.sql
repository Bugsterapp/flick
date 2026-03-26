-- Index on the PostHog session start_time inside session_metadata JSONB
-- Used for time-range filtering on real session time instead of processing time.
-- Uses text comparison (ISO 8601 sorts lexicographically).
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ess_session_start_time
    ON event_session_summaries (
        project_id,
        (session_metadata ->> 'start_time')
    );
