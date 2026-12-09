import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.LLM.resume.tailor import tailor_resume
from app.api.LLM.schemas import ExtractedJob

from app.api.MW.jobpilot.services.resume_pdf_service import (
    generate_resume_pdf,
)

from app.api.MW.jobpilot.service import (
    _upload_object,
    _delete_object,
)

logger = logging.getLogger(__name__)


def _safe_company_slug(company_name: str | None) -> str:
    value = (company_name or "company").strip().lower()

    value = re.sub(
        r"[^a-z0-9]+",
        "-",
        value,
    ).strip("-")

    return (value or "company")[:80]


def _serialize(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()

    return str(value)


def _build_extracted_job(job_record: dict) -> ExtractedJob:
    """
    Convert a persisted JobPilot job into the LLM job schema.
    """

    description = job_record.get("description") or ""

    if not description.strip():
        raise HTTPException(
            status_code=422,
            detail="The job does not contain a description.",
        )

    return ExtractedJob(
        job_title=job_record.get("job_title") or "Unknown role",
        company_name=job_record.get("company_name"),
        location=job_record.get("location"),
        employment_type=job_record.get("employment_type"),
        experience_min=job_record.get("experience_min"),
        experience_max=job_record.get("experience_max"),
        salary_min=job_record.get("salary_min"),
        salary_max=job_record.get("salary_max"),
        currency=job_record.get("currency"),
        description=description,
    )


def _validate_tailored_content(
    tailored_content: dict,
    career_profile: dict,
) -> dict:
    """
    Keep AI-generated content constrained to the supported schema.

    Employment history, dates, projects and education remain
    sourced from the Career Profile.
    """

    if not isinstance(tailored_content, dict):
        raise ValueError(
            "Invalid tailored resume content."
        )

    profile_skills = career_profile.get("skills") or []

    if not isinstance(profile_skills, list):
        profile_skills = []

    tools = career_profile.get(
        "tools_and_technologies"
    ) or []

    if isinstance(tools, list):
        profile_skills.extend(tools)

    allowed_skills = {
        str(skill).strip().casefold(): str(skill).strip()
        for skill in profile_skills
        if isinstance(skill, str) and skill.strip()
    }

    requested_skills = tailored_content.get(
        "technical_skills",
        [],
    )

    if not isinstance(requested_skills, list):
        requested_skills = []

    verified_skills = []
    seen = set()

    for skill in requested_skills:
        if not isinstance(skill, str):
            continue

        canonical = allowed_skills.get(
            skill.strip().casefold()
        )

        if not canonical:
            continue

        if canonical.casefold() in seen:
            continue

        verified_skills.append(canonical)
        seen.add(canonical.casefold())

    return {
        "professional_summary": str(
            tailored_content.get("professional_summary") or ""
        ).strip(),

        "technical_skills": verified_skills,

        "experience_bullets": (
            tailored_content.get("experience_bullets") or []
        ),

        "project_bullets": (
            tailored_content.get("project_bullets") or []
        ),

        "certifications": (
            tailored_content.get("certifications") or []
        ),

        "keywords_added": (
            tailored_content.get("keywords_added") or []
        ),

        "changes_summary": (
            tailored_content.get("changes_summary") or []
        ),
    }


def _get_existing_resume(
    db: Session,
    user_id: str,
    job_uuid: str,
):
    return db.execute(
        text("""
            SELECT
                id,
                storage_path,
                status,
                match_score,
                created_at,
                updated_at
            FROM jobpilot.tailored_resumes
            WHERE user_id = :user_id
              AND job_uuid = :job_uuid
              AND status IN ('draft', 'completed')
            ORDER BY updated_at DESC
            LIMIT 1
        """),
        {
            "user_id": user_id,
            "job_uuid": job_uuid,
        },
    ).mappings().first()


async def generate_tailored_resume(
    db: Session,
    user_id: str,
    job_record: dict,
    career_profile: dict,
    match_score: int,
    profile_updated_at,
    force: bool = False,
):
    """
    Generate and persist a tailored resume for an owned job.

    Workflow:
      1. Validate job and candidate data.
      2. Check for an existing tailored resume.
      3. Generate tailored content with Gemini.
      4. Generate an ATS-friendly PDF.
      5. Upload the PDF to private Supabase Storage.
      6. Save tailored resume metadata.
      7. Update user_jobs.tailoring_status.

    The generated resume is saved as a draft.
    """

    if not 0 <= match_score <= 100:
        raise HTTPException(
            status_code=422,
            detail="Invalid job match score.",
        )

    job_uuid = str(
        job_record.get("job_id")
        or job_record.get("id")
        or ""
    )

    if not job_uuid:
        raise HTTPException(
            status_code=422,
            detail="The persisted job ID is missing.",
        )

    if not career_profile:
        raise HTTPException(
            status_code=409,
            detail="Complete your Career Profile first.",
        )

    # Verify ownership before generating anything.
    owned_job = db.execute(
        text("""
            SELECT
                uj.job_id,
                uj.match_score,
                uj.match_profile_updated_at,
                j.job_title,
                j.company_name,
                j.description,
                j.location,
                j.employment_type,
                j.experience_min,
                j.experience_max,
                j.salary_min,
                j.salary_max,
                j.currency
            FROM jobpilot.user_jobs uj
            JOIN jobpilot.jobs j
                ON j.id = uj.job_id
            WHERE uj.user_id = :user_id
              AND uj.job_id = :job_uuid
            LIMIT 1
        """),
        {
            "user_id": user_id,
            "job_uuid": job_uuid,
        },
    ).mappings().first()

    if not owned_job:
        raise HTTPException(
            status_code=404,
            detail="Job not found in your discovered jobs.",
        )

    job_record = dict(owned_job)

    job = _build_extracted_job(job_record)

    existing = _get_existing_resume(
        db,
        user_id,
        job_uuid,
    )

    if existing and not force:
        return {
            "success": True,
            "generated": False,
            "cached": True,
            "message": "A tailored resume already exists for this job.",
            "resume_id": str(existing["id"]),
            "status": existing["status"],
            "match_score": existing["match_score"],
        }

    # --------------------------------------------------
    # Mark tailoring as processing
    # --------------------------------------------------

    try:
        db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET tailoring_status = 'processing',
                    updated_at = NOW()
                WHERE user_id = :user_id
                  AND job_id = :job_uuid
            """),
            {
                "user_id": user_id,
                "job_uuid": job_uuid,
            },
        )

        db.commit()

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not mark resume generation as processing."
        )

        raise HTTPException(
            status_code=503,
            detail="Could not start resume generation.",
        ) from exc

    storage_path = None
    uploaded = False

    try:
        # --------------------------------------------------
        # Generate tailored content
        # --------------------------------------------------

        ai_result = await tailor_resume(
            candidate_profile=career_profile,
            job=job,
        )

        if hasattr(ai_result, "model_dump"):
            ai_content = ai_result.model_dump()

        else:
            ai_content = ai_result

        tailored_content = _validate_tailored_content(
            ai_content,
            career_profile,
        )

        if not tailored_content["professional_summary"]:
            raise ValueError(
                "AI did not generate a professional summary."
            )

        # --------------------------------------------------
        # Generate PDF
        # --------------------------------------------------

        pdf_bytes = generate_resume_pdf(
            career_profile=career_profile,
            tailored_content=tailored_content,
            job=job_record,
        )

        if not pdf_bytes:
            raise RuntimeError(
                "PDF generation returned empty content."
            )

        if len(pdf_bytes) > 10 * 1024 * 1024:
            raise ValueError(
                "Generated resume exceeds the 10 MB limit."
            )

        # --------------------------------------------------
        # Generate unique storage path
        # --------------------------------------------------

        profile_version = _serialize(
            profile_updated_at
        )

        version_hash = hashlib.sha256(
            profile_version.encode("utf-8")
        ).hexdigest()[:12]

        generation_id = str(uuid4())

        company_slug = _safe_company_slug(
            job_record.get("company_name")
        )

        storage_path = (
            f"Resume/{user_id}/Companies/"
            f"{company_slug}/{job_uuid}/"
            f"{version_hash}/{generation_id}.pdf"
        )

        # --------------------------------------------------
        # Upload PDF
        # --------------------------------------------------

        _upload_object(
            storage_path,
            pdf_bytes,
        )

        uploaded = True

        # --------------------------------------------------
        # Persist metadata
        # --------------------------------------------------

        original = db.execute(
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

        changes_summary = tailored_content.get(
            "changes_summary",
            [],
        )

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
                    'draft',
                    :storage_path,
                    :filename,
                    :size_bytes,
                    NOW()
                )
                RETURNING
                    id,
                    company_name,
                    job_id,
                    job_uuid,
                    match_score,
                    status,
                    storage_path,
                    original_filename,
                    size_bytes,
                    created_at
            """),
            {
                "user_id": user_id,
                "original_resume_id": (
                    original["id"] if original else None
                ),
                "company_name": (
                    job_record.get("company_name") or "Unknown"
                ),
                "job_id": job_uuid,
                "job_uuid": job_uuid,
                "match_score": match_score,
                "tailored_content": json.dumps(
                    tailored_content
                ),
                "changes_summary": json.dumps(
                    changes_summary
                ),
                "storage_path": storage_path,
                "filename": (
                    f"{company_slug}-tailored-resume.pdf"
                ),
                "size_bytes": len(pdf_bytes),
            },
        ).mappings().one()

        db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET tailoring_status = 'completed',
                    updated_at = NOW()
                WHERE user_id = :user_id
                  AND job_id = :job_uuid
            """),
            {
                "user_id": user_id,
                "job_uuid": job_uuid,
            },
        )

        db.commit()

        return {
            "success": True,
            "generated": True,
            "cached": False,
            "message": "Tailored resume generated successfully.",
            "resume": {
                "id": str(row["id"]),
                "company_name": row["company_name"],
                "job_id": row["job_id"],
                "job_uuid": str(row["job_uuid"]),
                "match_score": row["match_score"],
                "status": row["status"],
                "storage_path": row["storage_path"],
                "original_filename": row["original_filename"],
                "size_bytes": row["size_bytes"],
                "created_at": _serialize(row["created_at"]),
            },
        }

    except Exception as exc:
        db.rollback()

        if uploaded and storage_path:
            try:
                _delete_object(storage_path)

            except Exception:
                logger.exception(
                    "Could not clean up failed resume upload."
                )

        try:
            db.execute(
                text("""
                    UPDATE jobpilot.user_jobs
                    SET tailoring_status = 'failed',
                        updated_at = NOW()
                    WHERE user_id = :user_id
                      AND job_id = :job_uuid
                """),
                {
                    "user_id": user_id,
                    "job_uuid": job_uuid,
                },
            )

            db.commit()

        except SQLAlchemyError:
            db.rollback()

            logger.exception(
                "Could not update failed tailoring status."
            )

        logger.exception(
            "JobPilot resume generation failed."
        )

        if isinstance(exc, HTTPException):
            raise

        raise HTTPException(
            status_code=500,
            detail="Could not generate the tailored resume.",
        ) from exc
