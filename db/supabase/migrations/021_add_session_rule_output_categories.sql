-- Add user-defined output categories to session rules
ALTER TABLE session_rules ADD COLUMN output_categories JSONB;
