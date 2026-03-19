ALTER TABLE issues ADD COLUMN IF NOT EXISTS braintrust_trace_id TEXT;
ALTER TABLE pending_issues ADD COLUMN IF NOT EXISTS braintrust_trace_id TEXT;
