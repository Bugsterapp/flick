-- Migrate severity: high/medium -> warning, low -> info
-- Migrate type: old granular types -> new 6 categories

BEGIN;

-- issues table
UPDATE issues SET severity = CASE
    WHEN severity = 'high' THEN 'warning'
    WHEN severity = 'medium' THEN 'warning'
    WHEN severity = 'low' THEN 'info'
    ELSE severity
END
WHERE severity IN ('high', 'medium', 'low');

UPDATE issues SET type = CASE
    WHEN type IN ('error_state', 'broken_element', 'api_failure') THEN 'broken_flow'
    WHEN type IN ('dead_click', 'navigation_confusion', 'visual_glitch') THEN 'ux_confusion'
    WHEN type = 'slow_page' THEN 'performance_block'
    WHEN type = 'silent_failure' THEN 'silent_failure'
    WHEN type = 'form_abandonment' THEN 'abandoned_journey'
    WHEN type = 'rage_click' THEN 'repeated_friction'
    ELSE type
END
WHERE type IN ('error_state', 'broken_element', 'api_failure', 'dead_click',
               'navigation_confusion', 'visual_glitch', 'slow_page', 'silent_failure',
               'form_abandonment', 'rage_click');

-- issue_groups table
UPDATE issue_groups SET severity = CASE
    WHEN severity = 'high' THEN 'warning'
    WHEN severity = 'medium' THEN 'warning'
    WHEN severity = 'low' THEN 'info'
    ELSE severity
END
WHERE severity IN ('high', 'medium', 'low');

UPDATE issue_groups SET type = CASE
    WHEN type IN ('error_state', 'broken_element', 'api_failure') THEN 'broken_flow'
    WHEN type IN ('dead_click', 'navigation_confusion', 'visual_glitch') THEN 'ux_confusion'
    WHEN type = 'slow_page' THEN 'performance_block'
    WHEN type = 'silent_failure' THEN 'silent_failure'
    WHEN type = 'form_abandonment' THEN 'abandoned_journey'
    WHEN type = 'rage_click' THEN 'repeated_friction'
    ELSE type
END
WHERE type IN ('error_state', 'broken_element', 'api_failure', 'dead_click',
               'navigation_confusion', 'visual_glitch', 'slow_page', 'silent_failure',
               'form_abandonment', 'rage_click');

-- pending_issues table
UPDATE pending_issues SET severity = CASE
    WHEN severity = 'high' THEN 'warning'
    WHEN severity = 'medium' THEN 'warning'
    WHEN severity = 'low' THEN 'info'
    ELSE severity
END
WHERE severity IN ('high', 'medium', 'low');

UPDATE pending_issues SET type = CASE
    WHEN type IN ('error_state', 'broken_element', 'api_failure') THEN 'broken_flow'
    WHEN type IN ('dead_click', 'navigation_confusion', 'visual_glitch') THEN 'ux_confusion'
    WHEN type = 'slow_page' THEN 'performance_block'
    WHEN type = 'silent_failure' THEN 'silent_failure'
    WHEN type = 'form_abandonment' THEN 'abandoned_journey'
    WHEN type = 'rage_click' THEN 'repeated_friction'
    ELSE type
END
WHERE type IN ('error_state', 'broken_element', 'api_failure', 'dead_click',
               'navigation_confusion', 'visual_glitch', 'slow_page', 'silent_failure',
               'form_abandonment', 'rage_click');

-- Update default severity for issue_groups
ALTER TABLE issue_groups ALTER COLUMN severity SET DEFAULT 'warning';

COMMIT;
