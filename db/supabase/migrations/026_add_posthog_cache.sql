-- Cache table for PostHog API responses (e.g. total session counts)
CREATE TABLE IF NOT EXISTS posthog_cache (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id  UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    cache_key   VARCHAR(100) NOT NULL,
    value_json  JSONB NOT NULL DEFAULT '{}',
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_posthog_cache_project_key UNIQUE (project_id, cache_key)
);

CREATE INDEX idx_posthog_cache_project ON posthog_cache(project_id);

-- RLS
ALTER TABLE posthog_cache ENABLE ROW LEVEL SECURITY;

CREATE POLICY "posthog_cache_project_access"
    ON posthog_cache
    FOR ALL
    USING (has_project_access(project_id));
