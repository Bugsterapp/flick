-- Custom session rules: user-defined rules to analyze specific sessions
-- matching PostHog events with a custom verification prompt.

CREATE TABLE session_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    posthog_event_name VARCHAR(255) NOT NULL,
    property_filters JSONB NOT NULL DEFAULT '{}'::jsonb,
    verification_prompt TEXT NOT NULL,
    window_before_ms INT NOT NULL DEFAULT 60000,
    window_after_ms INT NOT NULL DEFAULT 420000,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_session_rules_project_id ON session_rules(project_id);
CREATE INDEX idx_session_rules_project_active ON session_rules(project_id, active) WHERE active = TRUE;

ALTER TABLE session_rules ENABLE ROW LEVEL SECURITY;

CREATE POLICY session_rules_access_policy ON session_rules
FOR ALL
USING (has_project_access(project_id))
WITH CHECK (has_project_access(project_id));
