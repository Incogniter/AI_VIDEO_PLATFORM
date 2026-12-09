import hashlib
import json
import logging
import re

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.MW.jobpilot.services.job_service import (
    attach_job_to_user,
)


logger = logging.getLogger(__name__)

CACHE_TTL_HOURS = 6


# =========================================================
# CACHE KEY
# =========================================================

def build_discovery_cache_key(
    profile: dict,
    profile_updated_at: datetime | None,
    posted_after: date,
    posted_before: date,
) -> str:

    payload = {
        "profile": profile,
        "profile_updated_at": (
            profile_updated_at.isoformat()
            if profile_updated_at
            else None
        ),
        "posted_after": posted_after.isoformat(),
        "posted_before": posted_before.isoformat(),
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


# =========================================================
# CACHE LOOKUP
# =========================================================

def get_cached_discovery(
    db: Session,
    user_id: str,
    cache_key: str,
) -> dict | None:

    run = db.execute(
        text("""
            SELECT
                id,
                posted_after,
                posted_before,
                total_jobs,
                verified_date_matches,
                unverified_date_results,
                diagnostics,
                warnings,
                completed_at

            FROM jobpilot.discovery_runs

            WHERE
                user_id = :user_id
                AND cache_key = :cache_key
                AND status = 'completed'
                AND completed_at >=
                    NOW() - make_interval(hours => :ttl_hours)

            ORDER BY completed_at DESC

            LIMIT 1
        """),
        {
            "user_id": user_id,
            "cache_key": cache_key,
            "ttl_hours": CACHE_TTL_HOURS,
        },
    ).mappings().first()

    if not run:
        return None

    rows = db.execute(
        text("""
            SELECT
                j.id AS job_id,
                j.job_title AS title,
                j.company_name AS company,
                j.location,
                j.description,
                j.source_url AS url,
                j.source,
                j.posted_at,

                rj.date_status,
                rj.date_source,
                rj.discovered_at

            FROM jobpilot.discovery_run_jobs rj

            INNER JOIN jobpilot.jobs j
                ON j.id = rj.job_id

            WHERE
                rj.discovery_run_id = :run_id

            ORDER BY
                rj.result_order ASC
        """),
        {
            "run_id": str(run["id"]),
        },
    ).mappings().all()

    jobs = []

    for row in rows:

        job = dict(row)

        if job.get("posted_at"):
            job["posted_at"] = (
                job["posted_at"].isoformat()
            )

        if job.get("discovered_at"):
            job["discovered_at"] = (
                job["discovered_at"].isoformat()
            )

        jobs.append(job)

    completed_at = run["completed_at"]

    cache_expires_at = None

    if completed_at:
        cache_expires_at = (
            completed_at
            + timedelta(hours=CACHE_TTL_HOURS)
        ).isoformat()

    return {
        "success": True,
        "cached": True,

        "discovery_run_id": str(run["id"]),

        "cache_expires_at": cache_expires_at,

        "total": len(jobs),

        "posted_after": run["posted_after"].isoformat(),
        "posted_before": run["posted_before"].isoformat(),

        "jobs": jobs,

        "verified_date_matches": (
            run["verified_date_matches"]
        ),

        "unverified_date_results": (
            run["unverified_date_results"]
        ),

        "diagnostics": run["diagnostics"] or {},
        "warnings": run["warnings"] or [],
    }


# =========================================================
# LINKEDIN EXTERNAL ID
# =========================================================

def extract_external_id(url: str) -> str | None:

    match = re.search(
        r"/jobs/view/([^/?#]+)",
        url,
        re.IGNORECASE,
    )

    if not match:
        return None

    return match.group(1)


# =========================================================
# CANONICAL JOB PERSISTENCE
# =========================================================

def find_or_create_job(
    db: Session,
    job: dict[str, Any],
) -> str:

    source = job.get("source") or "linkedin"

    url = job.get("url")

    if not url:
        raise ValueError(
            "Discovered job does not contain a URL."
        )

    external_id = extract_external_id(url)

    title = (
        job.get("title") or ""
    ).strip()

    company = job.get("company")
    location = job.get("location")
    description = job.get("description") or ""
    posted_at = job.get("posted_at")

    fingerprint_content = "|".join([
        title.lower(),
        (company or "").lower(),
        (location or "").lower(),
        description[:3000].lower(),
    ])

    fingerprint = hashlib.sha256(
        fingerprint_content.encode("utf-8")
    ).hexdigest()

    # -----------------------------------------------------
    # Find an existing canonical job
    # -----------------------------------------------------

    existing = db.execute(
        text("""
            SELECT id

            FROM jobpilot.jobs

            WHERE
                (
                    normalized_url = :url
                )
                OR
                (
                    :external_id IS NOT NULL
                    AND source = :source
                    AND external_id = :external_id
                )
                OR
                (
                    fingerprint = :fingerprint
                )

            ORDER BY
                CASE
                    WHEN normalized_url = :url
                    THEN 1

                    WHEN
                        :external_id IS NOT NULL
                        AND source = :source
                        AND external_id = :external_id
                    THEN 2

                    ELSE 3
                END

            LIMIT 1
        """),
        {
            "url": url,
            "source": source,
            "external_id": external_id,
            "fingerprint": fingerprint,
        },
    ).mappings().first()

    extracted_data = {
        "job_title": title,
        "company_name": company,
        "location": location,
        "description": description,
        "source": source,
        "source_url": url,
        "posted_at": posted_at,
    }

    raw_metadata = {
        "discovery": {
            "date_status": job.get(
                "date_status",
                "unverified",
            ),
            "date_source": job.get("date_source"),
            "discovered_at": job.get("discovered_at"),
        }
    }

    params = {
        "source": source,
        "external_id": external_id,
        "url": url,
        "fingerprint": fingerprint,
        "title": title,
        "company": company,
        "location": location,
        "description": description,
        "posted_at": posted_at,
        "extracted_data": json.dumps(
            extracted_data,
            default=str,
        ),
        "raw_metadata": json.dumps(
            raw_metadata,
            default=str,
        ),
    }

    # -----------------------------------------------------
    # Update existing job
    # -----------------------------------------------------

    if existing:

        job_id = str(existing["id"])

        db.execute(
            text("""
                UPDATE jobpilot.jobs

                SET
                    job_title = COALESCE(
                        NULLIF(:title, ''),
                        job_title
                    ),

                    company_name = COALESCE(
                        NULLIF(:company, ''),
                        company_name
                    ),

                    location = COALESCE(
                        NULLIF(:location, ''),
                        location
                    ),

                    description = COALESCE(
                        NULLIF(:description, ''),
                        description
                    ),

                    posted_at = COALESCE(
                        CAST(:posted_at AS timestamptz),
                        posted_at
                    ),

                    external_id = COALESCE(
                        external_id,
                        :external_id
                    ),

                    source_url = COALESCE(
                        source_url,
                        :url
                    ),

                    normalized_url = COALESCE(
                        normalized_url,
                        :url
                    ),

                    extracted_data =
                        extracted_data
                        || CAST(:extracted_data AS jsonb),

                    raw_metadata =
                        raw_metadata
                        || CAST(:raw_metadata AS jsonb),

                    last_seen_at = NOW(),
                    updated_at = NOW()

                WHERE id = :job_id
            """),
            {
                **params,
                "job_id": job_id,
            },
        )

    # -----------------------------------------------------
    # Insert new job
    # -----------------------------------------------------

    else:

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
                    description,
                    posted_at,
                    extracted_data,
                    raw_metadata
                )

                VALUES (
                    :source,
                    :external_id,
                    :url,
                    :url,
                    :fingerprint,
                    :title,
                    :company,
                    :location,
                    :description,
                    CAST(:posted_at AS timestamptz),
                    CAST(:extracted_data AS jsonb),
                    CAST(:raw_metadata AS jsonb)
                )

                RETURNING id
            """),
            params,
        ).mappings().one()

        job_id = str(row["id"])

    # -----------------------------------------------------
    # Update or create source reference
    # -----------------------------------------------------

    source_reference = db.execute(
        text("""
            SELECT id

            FROM jobpilot.job_source_references

            WHERE
                source = :source
                AND normalized_url = :url

            ORDER BY last_seen_at DESC

            LIMIT 1
        """),
        {
            "source": source,
            "url": url,
        },
    ).mappings().first()

    if source_reference:

        db.execute(
            text("""
                UPDATE jobpilot.job_source_references

                SET
                    job_id = :job_id,

                    external_id = COALESCE(
                        external_id,
                        :external_id
                    ),

                    source_url = :url,

                    raw_metadata =
                        raw_metadata
                        || CAST(:metadata AS jsonb),

                    last_seen_at = NOW()

                WHERE id = :reference_id
            """),
            {
                "job_id": job_id,
                "external_id": external_id,
                "url": url,
                "metadata": json.dumps(
                    raw_metadata,
                    default=str,
                ),
                "reference_id": str(
                    source_reference["id"]
                ),
            },
        )

    else:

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
                    :url,
                    :url,
                    CAST(:metadata AS jsonb)
                )
            """),
            {
                "job_id": job_id,
                "source": source,
                "external_id": external_id,
                "url": url,
                "metadata": json.dumps(
                    raw_metadata,
                    default=str,
                ),
            },
        )

    return job_id


# =========================================================
# PERSIST DISCOVERY RUN
# =========================================================

def persist_discovery_run(
    db: Session,
    user_id: str,
    profile_updated_at: datetime | None,
    posted_after: date,
    posted_before: date,
    cache_key: str,
    result: dict,
) -> dict:

    try:

        # Serialize concurrent searches for the same user/cache.
        # This prevents duplicate simultaneous cache entries.
        db.execute(
            text("""
                SELECT pg_advisory_xact_lock(
                    hashtextextended(:lock_key, 0)
                )
            """),
            {
                "lock_key": f"{user_id}:{cache_key}",
            },
        )

        # Another request may have completed the same search
        # while this request was searching SearXNG.
        cached = get_cached_discovery(
            db,
            user_id,
            cache_key,
        )

        if cached:
            db.rollback()
            return cached

        run = db.execute(
            text("""
                INSERT INTO jobpilot.discovery_runs (
                    user_id,
                    cache_key,
                    profile_updated_at,
                    posted_after,
                    posted_before,
                    status
                )

                VALUES (
                    :user_id,
                    :cache_key,
                    :profile_updated_at,
                    :posted_after,
                    :posted_before,
                    'running'
                )

                RETURNING id
            """),
            {
                "user_id": user_id,
                "cache_key": cache_key,
                "profile_updated_at": profile_updated_at,
                "posted_after": posted_after,
                "posted_before": posted_before,
            },
        ).mappings().one()

        run_id = str(run["id"])

        jobs = result.get("jobs", [])

        for index, job in enumerate(jobs):

            job_id = find_or_create_job(
                db,
                job,
            )

            # Attach the job without resetting the user's
            # existing saved/applied/hidden/matching state.
            attach_job_to_user(
                db,
                user_id,
                job_id,
            )

            db.execute(
                text("""
                    INSERT INTO jobpilot.discovery_run_jobs (
                        discovery_run_id,
                        job_id,
                        result_order,
                        date_status,
                        date_source,
                        discovered_at
                    )

                    VALUES (
                        :run_id,
                        :job_id,
                        :result_order,
                        :date_status,
                        :date_source,
                        COALESCE(
                            CAST(:discovered_at AS timestamptz),
                            NOW()
                        )
                    )

                    ON CONFLICT (
                        discovery_run_id,
                        job_id
                    )

                    DO UPDATE SET
                        result_order = EXCLUDED.result_order,
                        date_status = EXCLUDED.date_status,
                        date_source = EXCLUDED.date_source,
                        discovered_at = EXCLUDED.discovered_at
                """),
                {
                    "run_id": run_id,
                    "job_id": job_id,
                    "result_order": index,
                    "date_status": (
                        job.get("date_status")
                        if job.get("date_status")
                        in ("verified", "unverified")
                        else "unverified"
                    ),
                    "date_source": job.get("date_source"),
                    "discovered_at": job.get(
                        "discovered_at"
                    ),
                },
            )

        diagnostics = result.get("diagnostics") or {}
        warnings = result.get("warnings") or []

        verified = int(
            result.get("verified_date_matches", 0)
        )

        unverified = int(
            result.get("unverified_date_results", 0)
        )

        db.execute(
            text("""
                UPDATE jobpilot.discovery_runs

                SET
                    status = 'completed',

                    total_jobs = :total,

                    verified_date_matches = :verified,

                    unverified_date_results = :unverified,

                    diagnostics = CAST(
                        :diagnostics AS jsonb
                    ),

                    warnings = CAST(
                        :warnings AS jsonb
                    ),

                    completed_at = NOW()

                WHERE id = :run_id
            """),
            {
                "run_id": run_id,
                "total": len(jobs),
                "verified": verified,
                "unverified": unverified,
                "diagnostics": json.dumps(
                    diagnostics,
                    default=str,
                ),
                "warnings": json.dumps(
                    warnings,
                    default=str,
                ),
            },
        )

        db.commit()

        completed_at = datetime.now(timezone.utc)

        result["cached"] = False
        result["discovery_run_id"] = run_id

        result["cache_expires_at"] = (
            completed_at
            + timedelta(hours=CACHE_TTL_HOURS)
        ).isoformat()

        return result

    except Exception:

        db.rollback()

        logger.exception(
            "JobPilot discovery persistence failed."
        )

        raise