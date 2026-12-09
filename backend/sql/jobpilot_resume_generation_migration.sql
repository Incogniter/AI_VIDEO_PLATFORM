BEGIN;

ALTER TABLE jobpilot.tailored_resumes
ADD COLUMN IF NOT EXISTS career_profile_updated_at TIMESTAMPTZ;

CREATE UNIQUE INDEX IF NOT EXISTS
    jobpilot_tailored_resumes_user_job_unique
ON jobpilot.tailored_resumes (user_id, job_uuid)
WHERE job_uuid IS NOT NULL;

COMMIT;