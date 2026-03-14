ALTER TABLE issues ADD COLUMN source VARCHAR(100);

CREATE INDEX idx_issues_source ON issues(source);

-- Backfill existing rows from technical_details JSONB
UPDATE issues
SET source = CASE
    WHEN technical_details->>'source' = 'heuristic' THEN 'heuristic:' || type
    WHEN technical_details->>'source' = 'llm' THEN 'llm_analyzer'
    ELSE 'unknown'
END
WHERE source IS NULL;
