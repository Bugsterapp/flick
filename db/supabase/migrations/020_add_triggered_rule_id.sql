-- Add triggered_rule_id to analysis_runs for manual rule triggers
ALTER TABLE analysis_runs ADD COLUMN triggered_rule_id UUID REFERENCES session_rules(id) ON DELETE SET NULL;
