BEGIN;

CREATE TABLE session_processing_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    session_id VARCHAR(255) NOT NULL,
    status VARCHAR(20) NOT NULL,
    issues_found INT NOT NULL DEFAULT 0,
    error_message TEXT,
    session_start_time TIMESTAMP WITH TIME ZONE,
    session_end_time TIMESTAMP WITH TIME ZONE,
    session_duration NUMERIC,
    session_url TEXT,
    replay_url TEXT,
    processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    processing_duration_ms INT,
    detection_source VARCHAR(50),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_session_processing_logs_project_created
    ON session_processing_logs(project_id, created_at DESC);
CREATE INDEX idx_session_processing_logs_run_id
    ON session_processing_logs(run_id);
CREATE INDEX idx_session_processing_logs_session_id
    ON session_processing_logs(session_id);
CREATE INDEX idx_session_processing_logs_status
    ON session_processing_logs(status);

ALTER TABLE session_processing_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS session_processing_logs_owner_policy ON session_processing_logs;
CREATE POLICY session_processing_logs_owner_policy
ON session_processing_logs
FOR ALL
USING (
    EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = session_processing_logs.project_id
          AND projects.user_id = auth.uid()
    )
)
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = session_processing_logs.project_id
          AND projects.user_id = auth.uid()
    )
);

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE session_processing_logs TO authenticated;

COMMIT;
