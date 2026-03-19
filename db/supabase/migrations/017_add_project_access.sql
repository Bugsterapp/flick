BEGIN;

CREATE TABLE IF NOT EXISTS project_access (
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    added_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (project_id, email)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_project_access_project_email
    ON project_access (project_id, lower(email));
CREATE UNIQUE INDEX IF NOT EXISTS idx_project_access_project_user
    ON project_access (project_id, user_id)
    WHERE user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_project_access_user_id
    ON project_access (user_id);
CREATE INDEX IF NOT EXISTS idx_project_access_email
    ON project_access (lower(email));

ALTER TABLE project_access ENABLE ROW LEVEL SECURITY;

CREATE POLICY project_access_read_policy ON project_access
FOR SELECT
USING (has_project_access(project_id));

CREATE POLICY project_access_write_policy ON project_access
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

DROP POLICY IF EXISTS session_processing_logs_owner_policy ON session_processing_logs;
CREATE POLICY session_processing_logs_owner_policy
ON session_processing_logs
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS detector_run_metrics_owner_policy ON detector_run_metrics;
CREATE POLICY detector_run_metrics_owner_policy
ON detector_run_metrics
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS "Users can manage their project context" ON project_context;
CREATE POLICY "Users can manage their project context"
    ON project_context FOR ALL
    USING (has_project_access(project_id))
    WITH CHECK (has_project_access(project_id));

DROP POLICY IF EXISTS "Users can manage their feedback rules" ON feedback_rules;
CREATE POLICY "Users can manage their feedback rules"
    ON feedback_rules FOR ALL
    USING (has_project_access(project_id))
    WITH CHECK (has_project_access(project_id));

COMMIT;
