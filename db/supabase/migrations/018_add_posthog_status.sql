BEGIN;

ALTER TABLE projects
    ADD COLUMN IF NOT EXISTS posthog_status TEXT DEFAULT 'ok',
    ADD COLUMN IF NOT EXISTS posthog_status_message TEXT;

COMMIT;
