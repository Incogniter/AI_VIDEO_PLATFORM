BEGIN;

-- Store the Career Profile version used for generation.
ALTER TABLE jobpilot.tailored_resumes
ADD COLUMN IF NOT EXISTS career_profile_updated_at TIMESTAMPTZ;

-- One generated resume per user per job.
-- Older manually uploaded resumes with NULL job_uuid remain unaffected.
CREATE UNIQUE INDEX IF NOT EXISTS
    idx_jobpilot_tailored_resumes_user_job
ON jobpilot.tailored_resumes(user_id, job_uuid)
WHERE job_uuid IS NOT NULL;

-- Helpful for retrieving a user's generated resumes.
CREATE INDEX IF NOT EXISTS
    idx_jobpilot_tailored_resumes_user_created
ON jobpilot.tailored_resumes(user_id, created_at DESC);

COMMIT;