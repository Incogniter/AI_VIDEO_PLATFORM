CREATE SCHEMA IF NOT EXISTS jobpilot;

-- =========================================================
-- NORMALIZED JOBS
-- =========================================================

CREATE TABLE IF NOT EXISTS jobpilot.jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    source VARCHAR(40) NOT NULL,
    external_id VARCHAR(255),

    source_url TEXT,
    normalized_url TEXT,

    fingerprint VARCHAR(64) NOT NULL UNIQUE,

    job_title VARCHAR(300) NOT NULL,
    company_name VARCHAR(300),
    location VARCHAR(500),

    employment_type VARCHAR(100),

    experience_min NUMERIC(5, 2),
    experience_max NUMERIC(5, 2),

    salary_min NUMERIC(14, 2),
    salary_max NUMERIC(14, 2),
    currency VARCHAR(10),

    description TEXT,

    extracted_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    posted_at TIMESTAMPTZ,

    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT jobs_experience_range_check
        CHECK (
            experience_min IS NULL
            OR experience_max IS NULL
            OR experience_min <= experience_max
        ),

    CONSTRAINT jobs_salary_range_check
        CHECK (
            salary_min IS NULL
            OR salary_max IS NULL
            OR salary_min <= salary_max
        )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_jobpilot_jobs_source_external
ON jobpilot.jobs(source, external_id)
WHERE external_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_jobpilot_jobs_normalized_url
ON jobpilot.jobs(normalized_url)
WHERE normalized_url IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_jobpilot_jobs_company
ON jobpilot.jobs(company_name);

CREATE INDEX IF NOT EXISTS idx_jobpilot_jobs_title
ON jobpilot.jobs(job_title);

CREATE INDEX IF NOT EXISTS idx_jobpilot_jobs_created
ON jobpilot.jobs(created_at DESC);


-- =========================================================
-- USER JOB RELATIONSHIPS
-- =========================================================

CREATE TABLE IF NOT EXISTS jobpilot.user_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,

    job_id UUID NOT NULL
        REFERENCES jobpilot.jobs(id) ON DELETE CASCADE,

    status VARCHAR(30) NOT NULL DEFAULT 'discovered',

    is_saved BOOLEAN NOT NULL DEFAULT FALSE,
    is_hidden BOOLEAN NOT NULL DEFAULT FALSE,

    match_score INTEGER,

    match_result JSONB NOT NULL DEFAULT '{}'::jsonb,

    match_profile_updated_at TIMESTAMPTZ,
    tailoring_status VARCHAR(30) NOT NULL DEFAULT 'not_started',

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT user_jobs_status_check
        CHECK (
            status IN (
                'discovered',
                'saved',
                'applied',
                'interviewing',
                'rejected',
                'offered',
                'archived'
            )
        ),

    CONSTRAINT user_jobs_tailoring_status_check
        CHECK (
            tailoring_status IN (
                'not_started',
                'pending',
                'processing',
                'completed',
                'failed'
            )
        ),

    CONSTRAINT user_jobs_match_score_check
        CHECK (
            match_score IS NULL
            OR match_score BETWEEN 0 AND 100
        ),

    CONSTRAINT user_jobs_unique_user_job
        UNIQUE(user_id, job_id)
);

CREATE INDEX IF NOT EXISTS idx_jobpilot_user_jobs_user
ON jobpilot.user_jobs(user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_jobpilot_user_jobs_saved
ON jobpilot.user_jobs(user_id, is_saved);

CREATE INDEX IF NOT EXISTS idx_jobpilot_user_jobs_status
ON jobpilot.user_jobs(user_id, status);

CREATE INDEX IF NOT EXISTS idx_jobpilot_user_jobs_job
ON jobpilot.user_jobs(job_id);


-- =========================================================
-- ACCESS
-- =========================================================

REVOKE ALL ON jobpilot.jobs
FROM PUBLIC, anon, authenticated;

REVOKE ALL ON jobpilot.user_jobs
FROM PUBLIC, anon, authenticated;

-- Grant access to the actual backend database role separately.
-- Do not grant broad access to anon or authenticated.