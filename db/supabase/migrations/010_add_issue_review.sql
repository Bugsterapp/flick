BEGIN;

-- Per-project toggle for issue review backoffice
ALTER TABLE projects
    ADD COLUMN review_required BOOLEAN NOT NULL DEFAULT FALSE;

-- Staging table for issues pending review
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
    review_status VARCHAR(20) NOT NULL DEFAULT 'pending',
    reviewed_at TIMESTAMP WITH TIME ZONE,
    reviewed_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    rejection_reason TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_pending_issues_project_id ON pending_issues(project_id);
CREATE INDEX idx_pending_issues_review_status ON pending_issues(project_id, review_status);
CREATE INDEX idx_pending_issues_created_at ON pending_issues(created_at DESC);

ALTER TABLE pending_issues ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pending_issues_owner_policy ON pending_issues;
CREATE POLICY pending_issues_owner_policy
ON pending_issues
FOR ALL
USING (
    current_user = 'uxmonitor'
    OR EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = pending_issues.project_id
          AND projects.user_id = auth.uid()
    )
)
WITH CHECK (
    current_user = 'uxmonitor'
    OR EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = pending_issues.project_id
          AND projects.user_id = auth.uid()
    )
);

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE pending_issues TO authenticated;

COMMIT;
