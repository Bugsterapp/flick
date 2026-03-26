-- Link pattern reports to a specific research agent (session rule).
-- The unique partial index guarantees at most one report per agent.

ALTER TABLE session_pattern_reports
  ADD COLUMN session_rule_id UUID REFERENCES session_rules(id) ON DELETE SET NULL;

CREATE UNIQUE INDEX uq_pattern_reports_session_rule
  ON session_pattern_reports (session_rule_id)
  WHERE session_rule_id IS NOT NULL;
