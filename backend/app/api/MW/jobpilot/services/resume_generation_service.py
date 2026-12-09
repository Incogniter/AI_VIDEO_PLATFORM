import asyncio
import json
import logging
import re

from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.LLM.schemas import ExtractedJob
from app.api.LLM.resume.tailor import tailor_resume

from app.api.MW.jobpilot.services.resume_pdf_service import (
    generate_resume_pdf,
)

from app.api.MW.jobpilot.service import (
    _delete_object,
    _signed_url,
    _upload_object,
)

from app.api.MW.jobpilot.services.career_service import (
    get_career_profile,
)


logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 10 * 1024 * 1024
STALE_PROCESSING_MINUTES = 20


# =========================================================
# HELPERS
# =========================================================

def _company_slug(company_name: str) -> str:
    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        company_name.strip().lower(),
    ).strip("-")

    return (slug or "company")[:80]


def _build_extracted_job(job_record: dict) -> ExtractedJob:
    """
    Build an ExtractedJob using extracted_data as the fallback.

    Database columns override extracted_data only when they
    contain a non-null value.
    """
    extracted_data = job_record.get("extracted_data")

    if not isinstance(extracted_data, dict):
        extracted_data = {}

    fields = [
        "job_title",
        "company_name",
        "location",
        "employment_type",
        "experience_min",
        "experience_max",
        "salary_min",
        "salary_max",
        "currency",
        "description",
    ]

    payload = dict(extracted_data)

    for field in fields:
        value = job_record.get(field)

        if value is not None:
            payload[field] = value

    return ExtractedJob.model_validate(payload)


def _profile_version_path(
    user_id: str,
    job_id: str,
    company_name: str,
) -> str:
    company_slug = _company_slug(company_name)
    generation_id = uuid4().hex

    return (
        f"Resume/{user_id}/Companies/"
        f"{company_slug}/{job_id}/"
        f"{generation_id}/resume.pdf"
    )


def _serialize_resume(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "company_name": row["company_name"],
        "job_id": row.get("job_id"),
        "job_uuid": (
            str(row["job_uuid"])
            if row.get("job_uuid")
            else None
        ),
        "match_score": row.get("match_score"),
        "tailored_content": row.get("tailored_content"),
        "changes_summary": row.get("changes_summary"),
        "status": row["status"],
        "storage_path": row["storage_path"],
        "original_filename": row["original_filename"],
        "size_bytes": row["size_bytes"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _mark_tailoring_failed(
    db: Session,
    user_id: str,
    job_id: str,
) -> None:
    try:
        db.rollback()

        db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET
                    tailoring_status = 'failed',
                    updated_at = NOW()
                WHERE
                    user_id = :user_id
                    AND job_id = :job_id
            """),
            {
                "user_id": user_id,
                "job_id": job_id,
            },
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.exception(
            "Could not update failed resume generation status."
        )


# =========================================================
# RESUME GENERATION
# =========================================================

async def generate_tailored_resume(
    db: Session,
    user_id: str,
    job_id: str,
    match_threshold: int = 70,
    force: bool = False,
) -> dict:
    """
    Generate a job-specific resume.

    Requirements:
    - User must own the discovered job.
    - Job must have a current matching result.
    - Match must meet the configured threshold.
    - Career Profile must exist.
    - Concurrent generation for the same job is prevented.

    Existing generated resumes are reused when the Career
    Profile version has not changed, unless force=True.
    """

    try:
        job_id = str(UUID(job_id))
        user_id = str(UUID(user_id))

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid user or job ID.",
        ) from exc

    claimed = False
    uploaded_path = None
    old_storage_path = None

    # True only after the new resume metadata and job status
    # have been successfully committed to the database.
    metadata_committed = False

    # -----------------------------------------------------
    # 1. Lock the user's job and verify ownership
    # -----------------------------------------------------

    try:
        job_record = db.execute(
            text("""
                SELECT
                    j.*,

                    uj.match_score,
                    uj.match_result,
                    uj.match_profile_updated_at,
                    uj.tailoring_status,
                    uj.updated_at AS user_job_updated_at,

                    (
                        uj.tailoring_status = 'processing'
                        AND uj.updated_at >
                            NOW() - make_interval(
                                mins => :stale_minutes
                            )
                    ) AS processing_is_recent

                FROM jobpilot.jobs j

                INNER JOIN jobpilot.user_jobs uj
                    ON uj.job_id = j.id

                WHERE
                    j.id = :job_id
                    AND uj.user_id = :user_id

                FOR UPDATE OF uj
            """),
            {
                "job_id": job_id,
                "user_id": user_id,
                "stale_minutes": STALE_PROCESSING_MINUTES,
            },
        ).mappings().first()

        if not job_record:
            raise HTTPException(
                status_code=404,
                detail="Job not found in your discovered jobs.",
            )

        job_record = dict(job_record)

        # -------------------------------------------------
        # 2. Retrieve the saved Career Profile
        # -------------------------------------------------

        career_record = get_career_profile(
            db,
            user_id,
        )

        if not career_record:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Complete your Career Profile "
                    "before generating a tailored resume."
                ),
            )

        career_profile = career_record.get("profile")
        profile_updated_at = career_record.get("updated_at")

        if (
            not isinstance(career_profile, dict)
            or not career_profile
            or not profile_updated_at
        ):
            raise HTTPException(
                status_code=409,
                detail="Your Career Profile is incomplete.",
            )

        # -------------------------------------------------
        # 3. Validate the matching result
        # -------------------------------------------------

        match_result = job_record.get("match_result")

        if not isinstance(match_result, dict) or not match_result:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Run job matching before generating "
                    "a tailored resume."
                ),
            )

        match_score = job_record.get("match_score")

        if match_score is None:
            raise HTTPException(
                status_code=409,
                detail="Job matching has not been completed.",
            )

        match_score = int(match_score)

        if (
            job_record.get("match_profile_updated_at")
            != profile_updated_at
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Your Career Profile has changed since "
                    "the last job match. Recalculate the "
                    "job match before tailoring your resume."
                ),
            )

        recommendation = match_result.get("recommendation")

        eligible = (
            match_score >= match_threshold
            and recommendation in (
                "strong_match",
                "good_match",
            )
        )

        if not eligible:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This job does not meet the resume "
                    f"tailoring threshold of {match_threshold}."
                ),
            )

        # -------------------------------------------------
        # 4. Check for an existing tailored resume
        # -------------------------------------------------

        existing = db.execute(
            text("""
                SELECT *
                FROM jobpilot.tailored_resumes
                WHERE
                    user_id = :user_id
                    AND job_uuid = :job_id
                LIMIT 1
            """),
            {
                "user_id": user_id,
                "job_id": job_id,
            },
        ).mappings().first()

        if existing:
            existing = dict(existing)

            old_storage_path = existing.get("storage_path")

            is_current = (
                existing.get("career_profile_updated_at")
                == profile_updated_at
            )

            if (
                not force
                and is_current
                and existing.get("status") in (
                    "draft",
                    "completed",
                )
            ):
                db.commit()

                result = _serialize_resume(existing)

                result["signed_url"] = await asyncio.to_thread(
                    _signed_url,
                    result["storage_path"],
                )

                result["cached"] = True

                return result

        # -------------------------------------------------
        # 5. Prevent concurrent generation
        # -------------------------------------------------

        if (
            job_record.get("processing_is_recent")
            and job_record.get("tailoring_status") == "processing"
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Resume generation is already running "
                    "for this job."
                ),
            )

        db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET
                    tailoring_status = 'processing',
                    updated_at = NOW()
                WHERE
                    user_id = :user_id
                    AND job_id = :job_id
            """),
            {
                "user_id": user_id,
                "job_id": job_id,
            },
        )

        db.commit()

        claimed = True

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not initialize resume generation."
        )

        raise HTTPException(
            status_code=503,
            detail="Could not initialize resume generation.",
        ) from exc

    # =====================================================
    # AI AND PDF GENERATION
    # =====================================================

    try:

        # -------------------------------------------------
        # 6. Validate job data
        # -------------------------------------------------

        extracted_job = _build_extracted_job(job_record)

        if not extracted_job.description:
            raise HTTPException(
                status_code=422,
                detail=(
                    "The job description is missing. "
                    "Import a job with its complete description."
                ),
            )

        # -------------------------------------------------
        # 7. Generate tailored content with Gemini
        # -------------------------------------------------

        tailored_content = await tailor_resume(
            candidate_profile=career_profile,
            job=extracted_job,
        )

        tailored_data = tailored_content.model_dump(
            mode="json",
        )

        # -------------------------------------------------
        # 8. Generate PDF
        # -------------------------------------------------

        company_name = (
            job_record.get("company_name")
            or "Unknown Company"
        )

        pdf_bytes = await asyncio.to_thread(
            generate_resume_pdf,
            career_profile,
            tailored_data,
            {
                "job_title": job_record.get("job_title"),
                "company_name": company_name,
            },
        )

        if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
            raise ValueError(
                "Generated resume is not a valid PDF."
            )

        if len(pdf_bytes) > MAX_PDF_BYTES:
            raise ValueError(
                "Generated resume exceeds the 10 MB limit."
            )

        # -------------------------------------------------
        # 9. Upload PDF to private Supabase Storage
        # -------------------------------------------------

        storage_path = _profile_version_path(
            user_id,
            job_id,
            company_name,
        )

        await asyncio.to_thread(
            _upload_object,
            storage_path,
            pdf_bytes,
        )

        uploaded_path = storage_path

        # -------------------------------------------------
        # 10. Prepare metadata
        # -------------------------------------------------

        changes_summary = tailored_data.get(
            "changes_summary",
            [],
        )

        if not isinstance(changes_summary, list):
            changes_summary = []

        # Lock and verify the Career Profile version before
        # writing the generated resume metadata.

        current_profile = db.execute(
            text("""
                SELECT updated_at
                FROM jobpilot.career_profiles
                WHERE user_id = :user_id
                FOR SHARE
            """),
            {
                "user_id": user_id,
            },
        ).mappings().first()

        if (
            not current_profile
            or current_profile["updated_at"] != profile_updated_at
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Your Career Profile changed while the "
                    "resume was being generated. Please retry."
                ),
            )

        original_resume = db.execute(
            text("""
                SELECT id
                FROM jobpilot.resumes
                WHERE user_id = :user_id
                LIMIT 1
            """),
            {
                "user_id": user_id,
            },
        ).mappings().first()

        original_resume_id = (
            original_resume["id"]
            if original_resume
            else None
        )

        # -------------------------------------------------
        # 11. Insert or update tailored resume
        # -------------------------------------------------

        row = db.execute(
            text("""
                INSERT INTO jobpilot.tailored_resumes (
                    user_id,
                    original_resume_id,
                    company_name,
                    job_id,
                    job_uuid,
                    match_score,
                    tailored_content,
                    changes_summary,
                    career_profile_updated_at,
                    status,
                    storage_path,
                    original_filename,
                    size_bytes,
                    updated_at
                )
                VALUES (
                    :user_id,
                    :original_resume_id,
                    :company_name,
                    :job_id,
                    :job_uuid,
                    :match_score,
                    CAST(:tailored_content AS JSONB),
                    CAST(:changes_summary AS JSONB),
                    :profile_updated_at,
                    'draft',
                    :storage_path,
                    :filename,
                    :size_bytes,
                    NOW()
                )

                ON CONFLICT (user_id, job_uuid)
                WHERE job_uuid IS NOT NULL

                DO UPDATE SET
                    original_resume_id = EXCLUDED.original_resume_id,
                    company_name = EXCLUDED.company_name,
                    job_id = EXCLUDED.job_id,
                    match_score = EXCLUDED.match_score,
                    tailored_content = EXCLUDED.tailored_content,
                    changes_summary = EXCLUDED.changes_summary,
                    career_profile_updated_at =
                        EXCLUDED.career_profile_updated_at,
                    status = 'draft',
                    storage_path = EXCLUDED.storage_path,
                    original_filename = EXCLUDED.original_filename,
                    size_bytes = EXCLUDED.size_bytes,
                    updated_at = NOW()

                RETURNING *
            """),
            {
                "user_id": user_id,
                "original_resume_id": original_resume_id,
                "company_name": company_name,
                "job_id": job_id,
                "job_uuid": job_id,
                "match_score": match_score,
                "tailored_content": json.dumps(tailored_data),
                "changes_summary": json.dumps(changes_summary),
                "profile_updated_at": profile_updated_at,
                "storage_path": storage_path,
                "filename": "tailored-resume.pdf",
                "size_bytes": len(pdf_bytes),
            },
        ).mappings().one()

        # -------------------------------------------------
        # 12. Update job generation status
        # -------------------------------------------------

        db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET
                    tailoring_status = 'completed',
                    updated_at = NOW()
                WHERE
                    user_id = :user_id
                    AND job_id = :job_id
            """),
            {
                "user_id": user_id,
                "job_id": job_id,
            },
        )

        db.commit()

        # IMPORTANT:
        # From this point onward, the database references
        # the newly uploaded PDF. Do not delete it or mark
        # the job as failed if a later operation fails.
        metadata_committed = True

        # -------------------------------------------------
        # 13. Remove previous PDF after successful update
        # -------------------------------------------------

        if (
            old_storage_path
            and old_storage_path != storage_path
        ):
            try:
                await asyncio.to_thread(
                    _delete_object,
                    old_storage_path,
                )

            except Exception:
                logger.exception(
                    "Old tailored resume cleanup failed: %s",
                    old_storage_path,
                )

        # -------------------------------------------------
        # 14. Return generated resume
        # -------------------------------------------------

        result = _serialize_resume(dict(row))

        result["signed_url"] = await asyncio.to_thread(
            _signed_url,
            storage_path,
        )

        result["cached"] = False

        return result

    except Exception:
        logger.exception(
            "Tailored resume generation failed for job %s",
            job_id,
        )

        db.rollback()

        # Delete the newly uploaded PDF only when the
        # database transaction did not successfully commit.
        #
        # If metadata_committed is True, the database already
        # references this PDF and it must remain in storage.

        if uploaded_path and not metadata_committed:
            try:
                await asyncio.to_thread(
                    _delete_object,
                    uploaded_path,
                )

            except Exception:
                logger.exception(
                    "Failed to clean up generated PDF: %s",
                    uploaded_path,
                )

        # Do not overwrite the completed status if the
        # database commit already succeeded.

        if claimed and not metadata_committed:
            _mark_tailoring_failed(
                db,
                user_id,
                job_id,
            )

        raise