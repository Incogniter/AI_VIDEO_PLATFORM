import json
import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.jobpilot.models.career_schemas import CareerProfile


logger = logging.getLogger(__name__)


def get_career_profile(
    db: Session,
    user_id: str,
):
    try:
        row = db.execute(
            text("""
                SELECT
                    id,
                    profile_data,
                    created_at,
                    updated_at
                FROM jobpilot.career_profiles
                WHERE user_id = :user_id
                LIMIT 1
            """),
            {
                "user_id": user_id,
            },
        ).mappings().first()

        if not row:
            return None

        return {
            "id": str(row["id"]),
            "profile": row["profile_data"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve JobPilot career profile."
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve career profile.",
        ) from exc


def save_career_profile(
    db: Session,
    user_id: str,
    profile: CareerProfile,
):
    profile_data = profile.model_dump(
        mode="json",
        exclude_none=False,
    )

    try:
        row = db.execute(
            text("""
                INSERT INTO jobpilot.career_profiles (
                    user_id,
                    profile_data
                )
                VALUES (
                    :user_id,
                    CAST(:profile_data AS JSONB)
                )

                ON CONFLICT (user_id)
                DO UPDATE SET
                    profile_data = EXCLUDED.profile_data,
                    updated_at = NOW()

                RETURNING
                    id,
                    profile_data,
                    created_at,
                    updated_at
            """),
            {
                "user_id": user_id,
                "profile_data": json.dumps(profile_data),
            },
        ).mappings().one()

        db.commit()

        return {
            "id": str(row["id"]),
            "profile": row["profile_data"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not save JobPilot career profile."
        )

        raise HTTPException(
            status_code=503,
            detail="Could not save career profile.",
        ) from exc