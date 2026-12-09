import json
import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.jobpilot.models.job_schemas import JobImportRequest
from app.api.MW.jobpilot.services.job_normalizer import normalize_job_payload
from app.api.MW.jobpilot.services.duplicate_service import find_existing_job
from app.api.MW.jobpilot.services.job_service import attach_job_to_user

logger = logging.getLogger(__name__)


def save_source_reference(
    db: Session,
    job_id: str,
    normalized: dict,
):
    """
    Preserve each source independently from the canonical job.
    """

    db.execute(
        text("""
            INSERT INTO jobpilot.job_source_references (
                job_id,
                source,
                external_id,
                source_url,
                normalized_url,
                raw_metadata
            )
            VALUES (
                :job_id,
                :source,
                :external_id,
                :source_url,
                :normalized_url,
                CAST(:raw_metadata AS JSONB)
            )
            ON CONFLICT DO NOTHING
        """),
        {
            "job_id": job_id,
            "source": normalized["source"],
            "external_id": normalized["external_id"],
            "source_url": normalized["source_url"],
            "normalized_url": normalized["normalized_url"],
            "raw_metadata": json.dumps(
                normalized["raw_metadata"]
            ),
        },
    )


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

            save_source_reference(
                db,
                existing_id,
                normalized,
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
                "extracted_data": json.dumps(
                    normalized["extracted_data"]
                ),
                "raw_metadata": json.dumps(
                    normalized["raw_metadata"]
                ),
            },
        ).mappings().one()

        job_id = str(row["id"])

        save_source_reference(
            db,
            job_id,
            normalized,
        )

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

        # Another request may have inserted the same job.
        existing_id = find_existing_job(
            db=db,
            fingerprint=normalized["fingerprint"],
            normalized_url=normalized["normalized_url"],
            source=normalized["source"],
            external_id=normalized["external_id"],
        )

        if existing_id:
            save_source_reference(
                db,
                existing_id,
                normalized,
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

        raise HTTPException(
            status_code=409,
            detail="The job conflicts with an existing record.",
        )

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception("JobPilot job ingestion failed.")

        raise HTTPException(
            status_code=503,
            detail="Could not save the job.",
        ) from exc