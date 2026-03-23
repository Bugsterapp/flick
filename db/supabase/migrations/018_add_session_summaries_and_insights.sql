-- Session summaries: one row per analyzed session, storing the Gemini summary
-- and structured data for aggregation into insights.
CREATE TABLE session_summaries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    session_id VARCHAR(255) NOT NULL,
    summary_text TEXT NOT NULL,
    pages_visited JSONB NOT NULL DEFAULT '[]'::jsonb,
    friction_points JSONB NOT NULL DEFAULT '[]'::jsonb,
    drop_off_page TEXT,
    drop_off_reason TEXT,
    user_sentiment VARCHAR(20),
    session_outcome VARCHAR(20),
    session_duration NUMERIC,
    distinct_id TEXT,
    replay_url TEXT,
    issues_found INT NOT NULL DEFAULT 0,
    session_date DATE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, session_id)
);

CREATE INDEX idx_session_summaries_project_id ON session_summaries(project_id);
CREATE INDEX idx_session_summaries_project_date ON session_summaries(project_id, session_date DESC);
CREATE INDEX idx_session_summaries_drop_off ON session_summaries(project_id, drop_off_page) WHERE drop_off_page IS NOT NULL;
CREATE INDEX idx_session_summaries_sentiment ON session_summaries(project_id, user_sentiment);

-- Pre-computed insight reports: daily and weekly aggregations.
CREATE TABLE insight_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    period_type VARCHAR(10) NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    headline_narrative TEXT NOT NULL,
    top_friction_points JSONB NOT NULL DEFAULT '[]'::jsonb,
    drop_off_highlights JSONB NOT NULL DEFAULT '[]'::jsonb,
    critical_issues JSONB NOT NULL DEFAULT '[]'::jsonb,
    session_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    sessions_analyzed INT NOT NULL DEFAULT 0,
    issues_found INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE,
    UNIQUE(project_id, period_type, period_start)
);

CREATE INDEX idx_insight_reports_project_period ON insight_reports(project_id, period_type, period_start DESC);

ALTER TABLE session_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE insight_reports ENABLE ROW LEVEL SECURITY;

CREATE POLICY session_summaries_access_policy ON session_summaries
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

CREATE POLICY insight_reports_access_policy ON insight_reports
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));
