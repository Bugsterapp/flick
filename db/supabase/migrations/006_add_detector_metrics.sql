BEGIN;

CREATE TABLE detector_run_metrics (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    session_id VARCHAR(255) NOT NULL,
    detector_name TEXT NOT NULL,
    findings_raw_count INT NOT NULL DEFAULT 0,
    findings_deduped_count INT NOT NULL DEFAULT 0,
    signals JSONB NOT NULL DEFAULT '{}',
    severity_counts JSONB NOT NULL DEFAULT '{}',
    execution_time_ms INT,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_detector_metrics_project ON detector_run_metrics(project_id);
CREATE INDEX idx_detector_metrics_run ON detector_run_metrics(run_id);
CREATE INDEX idx_detector_metrics_detector ON detector_run_metrics(detector_name);
CREATE INDEX idx_detector_metrics_project_created ON detector_run_metrics(project_id, created_at DESC);

ALTER TABLE detector_run_metrics ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS detector_run_metrics_owner_policy ON detector_run_metrics;
CREATE POLICY detector_run_metrics_owner_policy
ON detector_run_metrics
FOR ALL
USING (
    EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = detector_run_metrics.project_id
          AND projects.user_id = auth.uid()
    )
)
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = detector_run_metrics.project_id
          AND projects.user_id = auth.uid()
    )
);

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE detector_run_metrics TO authenticated;

COMMIT;
