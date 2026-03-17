ALTER TABLE issue_groups ADD COLUMN feedback VARCHAR(30);
ALTER TABLE issue_groups ADD COLUMN feedback_note TEXT;
CREATE INDEX idx_issue_groups_feedback ON issue_groups(feedback) WHERE feedback IS NOT NULL;
