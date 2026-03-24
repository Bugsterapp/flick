BEGIN;

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE SCHEMA IF NOT EXISTS auth;

CREATE TABLE IF NOT EXISTS auth.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE OR REPLACE FUNCTION auth.uid()
RETURNS UUID
LANGUAGE sql
STABLE
AS $func$
    SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid
$func$;

DROP TABLE IF EXISTS insight_reports CASCADE;
DROP TABLE IF EXISTS session_summaries CASCADE;
DROP TABLE IF EXISTS deleted_projects CASCADE;
DROP TABLE IF EXISTS integration_credentials CASCADE;
DROP TABLE IF EXISTS project_credentials CASCADE;
DROP TABLE IF EXISTS analysis_runs CASCADE;
DROP TABLE IF EXISTS pending_issues CASCADE;
DROP TABLE IF EXISTS issues CASCADE;
DROP TABLE IF EXISTS issue_groups CASCADE;
DROP TABLE IF EXISTS integrations CASCADE;
DROP TABLE IF EXISTS projects CASCADE;
DROP TABLE IF EXISTS users CASCADE;

CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    posthog_host VARCHAR(255) NOT NULL DEFAULT 'https://us.posthog.com',
    posthog_project_id VARCHAR(255) NOT NULL,
    review_required BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE TABLE project_credentials (
    project_id UUID PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    posthog_api_key TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE project_access (
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    added_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (project_id, email)
);

CREATE TABLE issue_groups (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    fingerprint VARCHAR(64) NOT NULL,
    type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL DEFAULT 'warning',
    title VARCHAR(500) NOT NULL,
    description TEXT,
    affected_element TEXT,
    first_seen TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    last_seen TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    occurrence_count INT NOT NULL DEFAULT 1,
    session_count INT NOT NULL DEFAULT 1,
    affected_users JSONB NOT NULL DEFAULT '[]'::jsonb,
    sample_session_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    sample_replay_url TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    linear_issue_id VARCHAR(255),
    source VARCHAR(100),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, fingerprint)
);

CREATE TABLE issues (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    group_id UUID REFERENCES issue_groups(id) ON DELETE SET NULL,
    session_id VARCHAR(255) NOT NULL,
    type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL,
    title VARCHAR(500) NOT NULL,
    description TEXT,
    affected_element TEXT,
    user_journey JSONB NOT NULL DEFAULT '[]'::jsonb,
    technical_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    replay_url TEXT,
    replay_embed_token TEXT,
    session_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    linear_issue_id VARCHAR(255),
    fingerprint VARCHAR(64),
    source VARCHAR(100),
    braintrust_trace_id TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE pending_issues (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    session_id VARCHAR(255) NOT NULL,
    type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL,
    title VARCHAR(500) NOT NULL,
    description TEXT,
    affected_element TEXT,
    user_journey JSONB NOT NULL DEFAULT '[]'::jsonb,
    technical_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    replay_url TEXT,
    replay_embed_token TEXT,
    session_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    fingerprint VARCHAR(64),
    source VARCHAR(100),
    recording_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    braintrust_trace_id TEXT,
    review_status VARCHAR(20) NOT NULL DEFAULT 'pending',
    reviewed_at TIMESTAMP WITH TIME ZONE,
    reviewed_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    rejection_reason TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE analysis_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status VARCHAR(20) NOT NULL DEFAULT 'running',
    sessions_total INT NOT NULL DEFAULT 0,
    sessions_processed INT NOT NULL DEFAULT 0,
    issues_found INT NOT NULL DEFAULT 0,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMP WITH TIME ZONE
);

CREATE TABLE integrations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    type VARCHAR(50) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, type)
);

CREATE TABLE integration_credentials (
    project_id UUID NOT NULL,
    type VARCHAR(50) NOT NULL,
    config JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    PRIMARY KEY(project_id, type),
    FOREIGN KEY(project_id, type) REFERENCES integrations(project_id, type) ON DELETE CASCADE
);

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

CREATE TABLE session_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    posthog_event_name VARCHAR(255) NOT NULL,
    property_filters JSONB NOT NULL DEFAULT '{}'::jsonb,
    verification_prompt TEXT NOT NULL,
    window_before_ms INT NOT NULL DEFAULT 60000,
    window_after_ms INT NOT NULL DEFAULT 420000,
    output_categories JSONB,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

ALTER TABLE analysis_runs ADD COLUMN triggered_rule_id UUID REFERENCES session_rules(id) ON DELETE SET NULL;

-- Event-based session summaries (separate from video-centric session_summaries)
CREATE TABLE event_session_summaries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES analysis_runs(id) ON DELETE SET NULL,
    session_id VARCHAR(255) NOT NULL,
    summary JSONB NOT NULL,
    url_mapping JSONB,
    event_ids_mapping JSONB,
    model_used VARCHAR(100),
    video_validated BOOLEAN NOT NULL DEFAULT false,
    event_count INT NOT NULL DEFAULT 0,
    session_metadata JSONB,
    replay_url TEXT,
    replay_embed_token VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, session_id)
);

-- Cross-session pattern reports from event pipeline
CREATE TABLE session_pattern_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES analysis_runs(id) ON DELETE SET NULL,
    title VARCHAR(500) NOT NULL DEFAULT 'Pattern Report',
    session_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    patterns JSONB NOT NULL,
    sessions_analyzed INT NOT NULL DEFAULT 0,
    sessions_succeeded INT NOT NULL DEFAULT 0,
    model_used VARCHAR(100),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE deleted_projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    original_project_id UUID NOT NULL,
    user_id UUID NOT NULL,
    project_name VARCHAR(255) NOT NULL,
    archived_data JSONB NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    deleted_by UUID REFERENCES auth.users(id) ON DELETE SET NULL
);

CREATE INDEX idx_projects_user_id ON projects(user_id);
CREATE UNIQUE INDEX idx_project_access_project_email ON project_access (project_id, lower(email));
CREATE UNIQUE INDEX idx_project_access_project_user ON project_access (project_id, user_id) WHERE user_id IS NOT NULL;
CREATE INDEX idx_project_access_user_id ON project_access(user_id);
CREATE INDEX idx_project_access_email ON project_access(lower(email));
CREATE INDEX idx_deleted_projects_user ON deleted_projects(user_id);
CREATE INDEX idx_deleted_projects_deleted_at ON deleted_projects(deleted_at);
CREATE INDEX idx_issue_groups_project_id ON issue_groups(project_id);
CREATE INDEX idx_issue_groups_project_severity ON issue_groups(project_id, severity);
CREATE INDEX idx_issue_groups_project_last_seen ON issue_groups(project_id, last_seen DESC);
CREATE INDEX idx_issue_groups_status ON issue_groups(status);
CREATE INDEX idx_issue_groups_fingerprint ON issue_groups(fingerprint);
CREATE INDEX idx_issues_project_id ON issues(project_id);
CREATE INDEX idx_issues_group_id ON issues(group_id);
CREATE INDEX idx_issues_severity ON issues(severity);
CREATE INDEX idx_issues_type ON issues(type);
CREATE INDEX idx_issues_status ON issues(status);
CREATE INDEX idx_issues_created_at ON issues(created_at DESC);
CREATE INDEX idx_issues_fingerprint ON issues(fingerprint);
CREATE INDEX idx_issues_source ON issues(source);
CREATE INDEX idx_issues_session_id ON issues(session_id);
CREATE INDEX idx_issues_project_created ON issues(project_id, created_at DESC);
CREATE INDEX idx_pending_issues_project_id ON pending_issues(project_id);
CREATE INDEX idx_pending_issues_review_status ON pending_issues(project_id, review_status);
CREATE INDEX idx_pending_issues_created_at ON pending_issues(created_at DESC);
CREATE INDEX idx_analysis_runs_project_id ON analysis_runs(project_id);
CREATE INDEX idx_integrations_project_id ON integrations(project_id);

CREATE INDEX idx_session_rules_project_id ON session_rules(project_id);
CREATE INDEX idx_session_rules_project_active ON session_rules(project_id, active) WHERE active = TRUE;

CREATE INDEX idx_event_session_summaries_project ON event_session_summaries(project_id);
CREATE INDEX idx_event_session_summaries_session ON event_session_summaries(session_id);
CREATE INDEX idx_event_session_summaries_run ON event_session_summaries(run_id);
CREATE INDEX idx_session_pattern_reports_project ON session_pattern_reports(project_id);
CREATE INDEX idx_session_pattern_reports_run ON session_pattern_reports(run_id);

CREATE INDEX idx_session_summaries_project_id ON session_summaries(project_id);
CREATE INDEX idx_session_summaries_project_date ON session_summaries(project_id, session_date DESC);
CREATE INDEX idx_session_summaries_drop_off ON session_summaries(project_id, drop_off_page) WHERE drop_off_page IS NOT NULL;
CREATE INDEX idx_session_summaries_sentiment ON session_summaries(project_id, user_sentiment);
CREATE INDEX idx_insight_reports_project_period ON insight_reports(project_id, period_type, period_start DESC);

-- Search & sort indexes (migration 013)
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX idx_issue_groups_title_trgm ON issue_groups USING gin (title gin_trgm_ops);
CREATE INDEX idx_issue_groups_project_status_feedback_last_seen ON issue_groups (project_id, status, last_seen DESC) WHERE feedback IS NULL OR feedback NOT IN ('false_positive', 'not_relevant');
CREATE INDEX idx_issue_groups_project_users_count ON issue_groups (project_id, (jsonb_array_length(COALESCE(affected_users, '[]'::jsonb))) DESC, last_seen DESC);

ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE issue_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE issues ENABLE ROW LEVEL SECURITY;
ALTER TABLE pending_issues ENABLE ROW LEVEL SECURITY;
ALTER TABLE analysis_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE integrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE integration_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE event_session_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE session_pattern_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE session_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE insight_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE session_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_access ENABLE ROW LEVEL SECURITY;

CREATE POLICY session_rules_access_policy ON session_rules
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

CREATE POLICY session_summaries_access_policy ON session_summaries
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

CREATE POLICY insight_reports_access_policy ON insight_reports
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

CREATE POLICY event_session_summaries_access_policy ON event_session_summaries
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

CREATE POLICY session_pattern_reports_access_policy ON session_pattern_reports
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

INSERT INTO project_access (project_id, email, user_id, added_by)
SELECT
    projects.id,
    lower(trim(auth.users.email)),
    projects.user_id,
    projects.user_id
FROM projects
JOIN auth.users
    ON auth.users.id = projects.user_id
WHERE auth.users.email IS NOT NULL
ON CONFLICT (project_id, email) DO UPDATE
SET user_id = EXCLUDED.user_id;

CREATE OR REPLACE FUNCTION has_project_access(p_project_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, auth
AS $$
    SELECT
        current_user = 'uxmonitor'
        OR EXISTS (
            SELECT 1
            FROM project_access
            WHERE project_access.project_id = p_project_id
              AND project_access.user_id = auth.uid()
        );
$$;

GRANT EXECUTE ON FUNCTION has_project_access(UUID) TO authenticated;

CREATE POLICY project_access_read_policy ON project_access
FOR SELECT
USING (has_project_access(project_id));

CREATE POLICY project_access_write_policy ON project_access
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS projects_owner_policy ON projects;
CREATE POLICY projects_owner_policy
ON projects
FOR ALL
USING (has_project_access(id))
WITH CHECK (auth.uid() = user_id OR has_project_access(id));

DROP POLICY IF EXISTS issue_groups_owner_policy ON issue_groups;
CREATE POLICY issue_groups_owner_policy
ON issue_groups
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS issues_owner_policy ON issues;
CREATE POLICY issues_owner_policy
ON issues
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS pending_issues_owner_policy ON pending_issues;
CREATE POLICY pending_issues_owner_policy
ON pending_issues
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS analysis_runs_owner_policy ON analysis_runs;
CREATE POLICY analysis_runs_owner_policy
ON analysis_runs
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS integrations_owner_policy ON integrations;
CREATE POLICY integrations_owner_policy
ON integrations
FOR SELECT
USING (has_project_access(project_id));

DROP POLICY IF EXISTS project_credentials_deny_policy ON project_credentials;
CREATE POLICY project_credentials_deny_policy
ON project_credentials
FOR ALL
USING (current_user = 'uxmonitor')
WITH CHECK (current_user = 'uxmonitor');

DROP POLICY IF EXISTS integration_credentials_deny_policy ON integration_credentials;
CREATE POLICY integration_credentials_deny_policy
ON integration_credentials
FOR ALL
USING (current_user = 'uxmonitor')
WITH CHECK (current_user = 'uxmonitor');

COMMIT;
