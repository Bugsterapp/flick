BEGIN;

CREATE TABLE issue_groups (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    fingerprint VARCHAR(64) NOT NULL,
    type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL DEFAULT 'medium',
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

CREATE INDEX idx_issue_groups_project_id ON issue_groups(project_id);
CREATE INDEX idx_issue_groups_project_severity ON issue_groups(project_id, severity);
CREATE INDEX idx_issue_groups_project_last_seen ON issue_groups(project_id, last_seen DESC);
CREATE INDEX idx_issue_groups_status ON issue_groups(status);
CREATE INDEX idx_issue_groups_fingerprint ON issue_groups(fingerprint);

ALTER TABLE issues ADD COLUMN group_id UUID REFERENCES issue_groups(id) ON DELETE SET NULL;
CREATE INDEX idx_issues_group_id ON issues(group_id);

-- RLS
ALTER TABLE issue_groups ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS issue_groups_owner_policy ON issue_groups;
CREATE POLICY issue_groups_owner_policy
ON issue_groups
FOR ALL
USING (
    current_user = 'uxmonitor'
    OR EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = issue_groups.project_id
          AND projects.user_id = auth.uid()
    )
)
WITH CHECK (
    current_user = 'uxmonitor'
    OR EXISTS (
        SELECT 1
        FROM projects
        WHERE projects.id = issue_groups.project_id
          AND projects.user_id = auth.uid()
    )
);

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE issue_groups TO authenticated;

-- Backfill: create groups from existing issues that have fingerprints
INSERT INTO issue_groups (
    id, project_id, fingerprint, type, severity, title, description,
    affected_element, first_seen, last_seen, occurrence_count, session_count,
    affected_users, sample_session_ids, sample_replay_url, status, linear_issue_id,
    source, created_at
)
SELECT
    gen_random_uuid(),
    project_id,
    fingerprint,
    (array_agg(type ORDER BY created_at ASC))[1],
    (array_agg(severity ORDER BY
        CASE severity
            WHEN 'critical' THEN 1
            WHEN 'high' THEN 2
            WHEN 'medium' THEN 3
            WHEN 'low' THEN 4
        END
    ))[1],
    (array_agg(title ORDER BY created_at ASC))[1],
    (array_agg(description ORDER BY created_at ASC))[1],
    (array_agg(affected_element ORDER BY created_at ASC))[1],
    MIN(created_at),
    MAX(created_at),
    COUNT(*)::int,
    COUNT(DISTINCT session_id)::int,
    '[]'::jsonb,
    (SELECT jsonb_agg(s) FROM (
        SELECT DISTINCT session_id AS s
        FROM issues i2
        WHERE i2.project_id = issues.project_id
          AND i2.fingerprint = issues.fingerprint
        ORDER BY s
        LIMIT 10
    ) sub),
    (array_agg(replay_url ORDER BY created_at DESC))[1],
    CASE WHEN bool_or(status = 'open') THEN 'open' ELSE 'resolved' END,
    (array_agg(linear_issue_id ORDER BY created_at DESC) FILTER (WHERE linear_issue_id IS NOT NULL))[1],
    (array_agg(source ORDER BY created_at ASC))[1],
    MIN(created_at)
FROM issues
WHERE fingerprint IS NOT NULL
GROUP BY project_id, fingerprint;

-- Link existing issues to their groups
UPDATE issues
SET group_id = ig.id
FROM issue_groups ig
WHERE issues.project_id = ig.project_id
  AND issues.fingerprint = ig.fingerprint
  AND issues.fingerprint IS NOT NULL;

COMMIT;
