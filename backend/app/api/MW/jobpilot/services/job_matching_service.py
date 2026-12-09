import json
import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def save_job_match(
    db: Session,
    user_id: str,
    job_id: str,
    match_result: dict,
    profile_updated_at,
):
    """
    Persist a matching result and the Career Profile version
    used to calculate it.
    """

    try:
        row = db.execute(
            text("""
                UPDATE jobpilot.user_jobs
                SET
                    match_score = :match_score,
                    match_result = CAST(:match_result AS JSONB),
                    match_profile_updated_at = :profile_updated_at,
                    updated_at = NOW()
                WHERE
                    user_id = :user_id
                    AND job_id = :job_id
                RETURNING
                    job_id,
                    match_score,
                    match_result,
                    match_profile_updated_at,
                    updated_at
            """),
            {
                "user_id": user_id,
                "job_id": job_id,
                "match_score": match_result["match_score"],
                "match_result": json.dumps(match_result),
                "profile_updated_at": profile_updated_at,
            },
        ).mappings().first()

        if not row:
            db.rollback()
            raise HTTPException(
                status_code=404,
                detail="Job not found in your discovered jobs.",
            )

        db.commit()
        return dict(row)

    except HTTPException:
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Could not save JobPilot match result.")

        raise HTTPException(
            status_code=503,
            detail="Could not save job matching results.",
        ) from exc