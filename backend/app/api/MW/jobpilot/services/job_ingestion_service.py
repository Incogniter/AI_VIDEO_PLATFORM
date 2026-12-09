import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.jobpilot.models.job_schemas import (
    JobImportRequest,
)

from app.api.MW.jobpilot.services.job_normalizer import (
    normalize_job_payload,
)

from app.api.MW.jobpilot.services.duplicate_service import (
    find_existing_job,
)

from app.api.MW.jobpilot.services.job_service import (
    attach_job_to_user,
)

logger = logging.getLogger(__name__)


def ingest_job(
    db: Session,
    user_id: str,
    payload: JobImportRequest,
):

    normalized = normalize_job_payload(
        job=payload.job,
        source=payload.source,
        source_url=(
            str(payload.source_url)
            if payload.source_url
            else None
        ),
        external_id=payload.external_id,
        raw_metadata=payload.raw_metadata,
    )

    if not normalized["job_title"]:
        raise HTTPException(
            status_code=422,
            detail="Job title is required.",
        )

    try:
        existing_id = find_existing_job(
            db=db,
            fingerprint=normalized["fingerprint"],
            normalized_url=normalized["normalized_url"],
            source=normalized["source"],
            external_id=normalized["external_id"],
        )

        if existing_id:
            db.execute(
                text("""
                    UPDATE jobpilot.jobs
                    SET
                        last_seen_at = NOW(),
                        updated_at = NOW()
                    WHERE id = :job_id
                """),
                {"job_id": existing_id},
            )

            attach_job_to_user(
                db,
                user_id,
                existing_id,
            )

            db.commit()

            return {
                "created": False,
                "duplicate": True,
                "job_id": existing_id,
            }

        row = db.execute(
            text("""
                INSERT INTO jobpilot.jobs (
                    source,
                    external_id,
                    source_url,
                    normalized_url,
                    fingerprint,
                    job_title,
                    company_name,
                    location,
                    employment_type,
                    experience_min,
                    experience_max,
                    salary_min,
                    salary_max,
                    currency,
                    description,
                    extracted_data,
                    raw_metadata
                )
                VALUES (
                    :source,
                    :external_id,
                    :source_url,
                    :normalized_url,
                    :fingerprint,
                    :job_title,
                    :company_name,
                    :location,
                    :employment_type,
                    :experience_min,
                    :experience_max,
                    :salary_min,
                    :salary_max,
                    :currency,
                    :description,
                    CAST(:extracted_data AS JSONB),
                    CAST(:raw_metadata AS JSONB)
                )
                RETURNING id
            """),
            {
                **normalized,
                "extracted_data": __import__("json").dumps(
                    normalized["extracted_data"]
                ),
                "raw_metadata": __import__("json").dumps(
                    normalized["raw_metadata"]
                ),
            },
        ).mappings().one()

        job_id = str(row["id"])

        attach_job_to_user(
            db,
            user_id,
            job_id,
        )

        db.commit()

        return {
            "created": True,
            "duplicate": False,
            "job_id": job_id,
        }

    except IntegrityError:
        db.rollback()

        # A concurrent ingestion may have inserted the same job.
        existing_id = find_existing_job(
            db=db,
            fingerprint=normalized["fingerprint"],
            normalized_url=normalized["normalized_url"],
            source=normalized["source"],
            external_id=normalized["external_id"],
        )

        if existing_id:
            attach_job_to_user(
                db,
                user_id,
                existing_id,
            )

            db.commit()

            return {
                "created": False,
                "duplicate": True,
                "job_id": existing_id,
            }

        raise HTTPException(
            status_code=409,
            detail="The job conflicts with an existing record.",
        )

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception("JobPilot job ingestion failed")

        raise HTTPException(
            status_code=503,
            detail="Could not save the job.",
        ) from exc