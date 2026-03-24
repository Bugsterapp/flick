-- Event-based session summaries: per-session LLM summary from the event pipeline
-- (separate from the video-centric session_summaries table).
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

CREATE INDEX idx_event_session_summaries_project ON event_session_summaries(project_id);
CREATE INDEX idx_event_session_summaries_session ON event_session_summaries(session_id);
CREATE INDEX idx_event_session_summaries_run ON event_session_summaries(run_id);

-- Cross-session pattern reports from the event pipeline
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

CREATE INDEX idx_session_pattern_reports_project ON session_pattern_reports(project_id);
CREATE INDEX idx_session_pattern_reports_run ON session_pattern_reports(run_id);

-- RLS policies
ALTER TABLE event_session_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE session_pattern_reports ENABLE ROW LEVEL SECURITY;

CREATE POLICY event_session_summaries_access_policy ON event_session_summaries
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

CREATE POLICY session_pattern_reports_access_policy ON session_pattern_reports
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));
