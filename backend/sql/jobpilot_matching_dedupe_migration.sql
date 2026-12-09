BEGIN;

CREATE SCHEMA IF NOT EXISTS jobpilot;

-- Profile version used by the last successful job match.
ALTER TABLE jobpilot.user_jobs
ADD COLUMN IF NOT EXISTS match_profile_updated_at TIMESTAMPTZ;

-- Preserve multiple source URLs for one canonical job.
CREATE TABLE IF NOT EXISTS jobpilot.job_source_references (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    job_id UUID NOT NULL
        REFERENCES jobpilot.jobs(id)
        ON DELETE CASCADE,

    source VARCHAR(40) NOT NULL,
    external_id VARCHAR(255),

    source_url TEXT,
    normalized_url TEXT,

    raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT job_source_references_source_check
    CHECK (
        source IN (
            'manual',
            'linkedin',
            'naukri',
            'gmail',
            'authorized_api'
        )
    )
);

-- One external ID per source.
CREATE UNIQUE INDEX IF NOT EXISTS
idx_jobpilot_source_ref_external
ON jobpilot.job_source_references (
    source,
    external_id
)
WHERE external_id IS NOT NULL;

-- One normalized URL per source.
CREATE UNIQUE INDEX IF NOT EXISTS
idx_jobpilot_source_ref_url
ON jobpilot.job_source_references (
    source,
    normalized_url
)
WHERE normalized_url IS NOT NULL;

CREATE INDEX IF NOT EXISTS
idx_jobpilot_source_ref_job
ON jobpilot.job_source_references(job_id);

-- RLS and backend-only access.
ALTER TABLE jobpilot.job_source_references
ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON jobpilot.job_source_references
FROM PUBLIC, anon, authenticated;

GRANT USAGE ON SCHEMA jobpilot TO service_role;

GRANT ALL PRIVILEGES ON TABLE
jobpilot.job_source_references
TO service_role;

COMMIT;