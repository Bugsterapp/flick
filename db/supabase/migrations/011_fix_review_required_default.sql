BEGIN;

ALTER TABLE projects
    ALTER COLUMN review_required SET DEFAULT TRUE;

UPDATE projects SET review_required = TRUE WHERE review_required = FALSE;

COMMIT;
