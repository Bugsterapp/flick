BEGIN;

-- GIN index for fast JSONB containment (@>) queries on affected_users
CREATE INDEX IF NOT EXISTS idx_issue_groups_affected_users
ON issue_groups USING GIN (affected_users);

-- RPC function: returns distinct user labels for a given project
CREATE OR REPLACE FUNCTION get_affected_users(p_project_id UUID)
RETURNS TABLE(user_label TEXT) AS $$
  SELECT DISTINCT jsonb_array_elements_text(affected_users) AS user_label
  FROM issue_groups
  WHERE project_id = p_project_id
    AND affected_users != '[]'::jsonb
  ORDER BY user_label;
$$ LANGUAGE sql STABLE SECURITY DEFINER;

GRANT EXECUTE ON FUNCTION get_affected_users(UUID) TO authenticated;

COMMIT;
