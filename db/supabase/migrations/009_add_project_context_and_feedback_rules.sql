-- Migration: Add project_context and feedback_rules tables for Memory / Custom Context feature

-- Product context: stores a description of the product being monitored
CREATE TABLE IF NOT EXISTS project_context (
    project_id UUID PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    product_description TEXT,
    updated_at TIMESTAMPTZ DEFAULT now(),
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Feedback rules: learned patterns from user feedback to suppress/boost future findings
CREATE TABLE IF NOT EXISTS feedback_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    rule_type VARCHAR(30) NOT NULL CHECK (rule_type IN ('suppress', 'deprioritize', 'boost')),
    signal VARCHAR(100) NOT NULL,
    url_pattern TEXT,
    element_pattern TEXT,
    source_feedback VARCHAR(30) NOT NULL,
    source_group_id UUID REFERENCES issue_groups(id) ON DELETE SET NULL,
    feedback_note TEXT,
    match_count INTEGER NOT NULL DEFAULT 0,
    active BOOLEAN NOT NULL DEFAULT true,
    updated_at TIMESTAMPTZ DEFAULT now(),
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_feedback_rules_project ON feedback_rules(project_id);
CREATE INDEX idx_feedback_rules_project_active ON feedback_rules(project_id, active) WHERE active = true;
CREATE INDEX idx_feedback_rules_signal ON feedback_rules(project_id, signal) WHERE active = true;

-- Enable RLS
ALTER TABLE project_context ENABLE ROW LEVEL SECURITY;
ALTER TABLE feedback_rules ENABLE ROW LEVEL SECURITY;

-- RLS policies: allow access through the project ownership chain
CREATE POLICY "Users can manage their project context"
    ON project_context FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

CREATE POLICY "Users can manage their feedback rules"
    ON feedback_rules FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));
