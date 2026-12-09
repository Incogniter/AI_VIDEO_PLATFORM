import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def attach_job_to_user(
    db: Session,
    user_id: str,
    job_id: str,
):
    db.execute(
        text("""
            INSERT INTO jobpilot.user_jobs (
                user_id,
                job_id
            )
            VALUES (
                :user_id,
                :job_id
            )
            ON CONFLICT (user_id, job_id)
            DO UPDATE SET
                updated_at = NOW()
        """),
        {
            "user_id": user_id,
            "job_id": job_id,
        },
    )


def get_job_by_id(
    db: Session,
    user_id: str,
    job_id: str,
):
    try:
        row = db.execute(
            text("""
                SELECT
                    j.*,
                    uj.status,
                    uj.is_saved,
                    uj.is_hidden,
                    uj.match_score,
                    uj.match_result,
                    uj.match_profile_updated_at,
                    uj.tailoring_status,
                    uj.created_at AS user_job_created_at,
                    uj.updated_at AS user_job_updated_at

                FROM jobpilot.jobs j

                INNER JOIN jobpilot.user_jobs uj
                    ON uj.job_id = j.id

                WHERE
                    j.id = :job_id
                    AND uj.user_id = :user_id

                LIMIT 1
            """),
            {
                "job_id": job_id,
                "user_id": user_id,
            },
        ).mappings().first()

        return dict(row) if row else None

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("JobPilot job retrieval failed.")

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve the job.",
        ) from exc


def update_user_job(
    db: Session,
    user_id: str,
    job_id: str,
    status: str | None = None,
    is_saved: bool | None = None,
    is_hidden: bool | None = None,
):
    try:
        existing = get_job_by_id(
            db,
            user_id,
            job_id,
        )

        if not existing:
            raise HTTPException(
                status_code=404,
                detail="Job not found.",
            )

        db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET
                    status = COALESCE(:status, status),
                    is_saved = COALESCE(:is_saved, is_saved),
                    is_hidden = COALESCE(:is_hidden, is_hidden),
                    updated_at = NOW()
                WHERE
                    user_id = :user_id
                    AND job_id = :job_id
            """),
            {
                "user_id": user_id,
                "job_id": job_id,
                "status": status,
                "is_saved": is_saved,
                "is_hidden": is_hidden,
            },
        )

        db.commit()

        return get_job_by_id(
            db,
            user_id,
            job_id,
        )

    except HTTPException:
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("JobPilot job update failed.")

        raise HTTPException(
            status_code=503,
            detail="Could not update the job.",
        ) from exc


def list_user_jobs(
    db: Session,
    user_id: str,
    limit: int = 30,
    offset: int = 0,
    saved_only: bool = False,
):
    try:
        rows = db.execute(
            text("""
                SELECT
                    j.id,
                    j.source,
                    j.source_url,
                    j.job_title,
                    j.company_name,
                    j.location,
                    j.employment_type,
                    j.experience_min,
                    j.experience_max,
                    j.salary_min,
                    j.salary_max,
                    j.currency,
                    j.posted_at,
                    j.created_at,

                    uj.status,
                    uj.is_saved,
                    uj.is_hidden,
                    uj.match_score,
                    uj.match_result,
                    uj.match_profile_updated_at,
                    uj.tailoring_status,
                    uj.created_at AS user_job_created_at

                FROM jobpilot.jobs j

                INNER JOIN jobpilot.user_jobs uj
                    ON uj.job_id = j.id

                WHERE
                    uj.user_id = :user_id
                    AND uj.is_hidden = FALSE
                    AND (
                        :saved_only = FALSE
                        OR uj.is_saved = TRUE
                    )

                ORDER BY
                    uj.created_at DESC

                LIMIT :limit
                OFFSET :offset
            """),
            {
                "user_id": user_id,
                "saved_only": saved_only,
                "limit": limit,
                "offset": offset,
            },
        ).mappings().all()

        total = db.execute(
            text("""
                SELECT COUNT(*)
                FROM jobpilot.user_jobs
                WHERE
                    user_id = :user_id
                    AND is_hidden = FALSE
                    AND (
                        :saved_only = FALSE
                        OR is_saved = TRUE
                    )
            """),
            {
                "user_id": user_id,
                "saved_only": saved_only,
            },
        ).scalar_one()

        return {
            "total": total,
            "jobs": [dict(row) for row in rows],
        }

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("JobPilot job listing failed.")

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve jobs.",
        ) from exc