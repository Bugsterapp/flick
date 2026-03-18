-- Migration: Add soft-delete support and deleted project archival
-- 1. Add deleted_at column to projects for instant soft-delete
-- 2. Create deleted_projects table for JSONB snapshot recovery

ALTER TABLE projects ADD COLUMN deleted_at TIMESTAMPTZ;

CREATE TABLE deleted_projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    original_project_id UUID NOT NULL,
    user_id UUID NOT NULL,
    project_name VARCHAR(255) NOT NULL,
    archived_data JSONB NOT NULL,
    deleted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_by UUID REFERENCES auth.users(id) ON DELETE SET NULL
);

CREATE INDEX idx_deleted_projects_user ON deleted_projects(user_id);
CREATE INDEX idx_deleted_projects_deleted_at ON deleted_projects(deleted_at);
