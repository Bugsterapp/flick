ALTER TABLE issues ADD COLUMN fingerprint VARCHAR(64);

CREATE INDEX idx_issues_fingerprint ON issues(fingerprint);
CREATE INDEX idx_issues_session_id ON issues(session_id);
