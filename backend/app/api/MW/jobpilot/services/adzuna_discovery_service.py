import html
import logging
import os
import re
from typing import Any

import httpx

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.api.LLM.schemas import ExtractedJob

from app.api.MW.jobpilot.models.job_schemas import (
    JobImportRequest,
)

from app.api.MW.jobpilot.services.job_ingestion_service import (
    ingest_job,
)

logger = logging.getLogger(__name__)

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api"

REQUEST_TIMEOUT = httpx.Timeout(
    15.0,
    connect=5.0,
)

MAX_PAGE_SIZE = 50


def clean_description(value: str | None) -> str | None:

    if not value:
        return None

    value = re.sub(
        r"<[^>]+>",
        " ",
        value,
    )

    value = html.unescape(value)

    value = re.sub(
        r"\s+",
        " ",
        value,
    ).strip()

    if not value:
        return None

    return (
        value[:12000]
        + " [Adzuna listing snippet. "
        "Open the original posting for the complete description.]"
    )


def convert_employment_type(
    item: dict[str, Any],
) -> str | None:

    contract_type = (
        item.get("contract_type") or ""
    ).strip()

    contract_time = (
        item.get("contract_time") or ""
    ).strip()

    value = " ".join(
        part
        for part in (
            contract_type,
            contract_time,
        )
        if part
    )

    return value or None


def convert_job(
    item: dict[str, Any],
) -> ExtractedJob | None:

    title = (
        item.get("title") or ""
    ).strip()

    if not title:
        return None

    company = item.get("company") or {}
    location = item.get("location") or {}

    salary_min = item.get("salary_min")
    salary_max = item.get("salary_max")

    try:
        salary_min = (
            float(salary_min)
            if salary_min is not None
            else None
        )
    except (TypeError, ValueError):
        salary_min = None

    try:
        salary_max = (
            float(salary_max)
            if salary_max is not None
            else None
        )
    except (TypeError, ValueError):
        salary_max = None

    if (
        salary_min is not None
        and salary_max is not None
        and salary_min > salary_max
    ):
        salary_min, salary_max = (
            salary_max,
            salary_min,
        )

    return ExtractedJob(
        job_title=title[:500],

        company_name=(
            company.get("display_name")
            or None
        ),

        location=(
            location.get("display_name")
            or None
        ),

        employment_type=convert_employment_type(
            item
        ),

        salary_min=salary_min,
        salary_max=salary_max,

        currency="INR",

        description=clean_description(
            item.get("description")
        ),
    )


def matches_work_mode(
    item: dict[str, Any],
    work_mode: str,
) -> bool:

    if work_mode == "any":
        return True

    location = item.get("location") or {}

    searchable = " ".join(
        str(value or "")
        for value in (
            item.get("title"),
            item.get("description"),
            location.get("display_name"),
        )
    ).lower()

    if work_mode == "remote":

        return any(
            term in searchable
            for term in (
                "remote",
                "work from home",
                "wfh",
            )
        )

    if work_mode == "hybrid":

        return "hybrid" in searchable

    if work_mode == "onsite":

        return any(
            term in searchable
            for term in (
                "on-site",
                "onsite",
                "office based",
            )
        )

    return True


def get_provider_error(
    response: httpx.Response,
) -> HTTPException:

    if response.status_code in (401, 403):

        return HTTPException(
            status_code=502,
            detail=(
                "Adzuna rejected the configured "
                "API credentials."
            ),
        )

    if response.status_code == 429:

        return HTTPException(
            status_code=429,
            detail=(
                "Adzuna rate limit reached. "
                "Please try again later."
            ),
        )

    if response.status_code >= 500:

        return HTTPException(
            status_code=502,
            detail=(
                "Adzuna is temporarily unavailable."
            ),
        )

    return HTTPException(
        status_code=502,
        detail=(
            "The job discovery provider "
            "could not complete the request."
        ),
    )


async def search_adzuna_jobs(
    db: Session,
    user_id: str,
    query: str,
    location: str | None = None,
    page: int = 1,
    per_page: int = 20,
    days_old: int = 30,
    employment_type: str = "any",
    work_mode: str = "any",
) -> dict:

    app_id = os.getenv(
        "ADZUNA_APP_ID",
        "",
    ).strip()

    app_key = os.getenv(
        "ADZUNA_APP_KEY",
        "",
    ).strip()

    country = os.getenv(
        "ADZUNA_COUNTRY",
        "in",
    ).strip().lower()

    if not app_id or not app_key:

        raise HTTPException(
            status_code=503,
            detail=(
                "Job discovery is not configured. "
                "Add ADZUNA_APP_ID and ADZUNA_APP_KEY."
            ),
        )

    if not re.fullmatch(
        r"[a-z]{2}",
        country,
    ):

        raise HTTPException(
            status_code=500,
            detail="Invalid ADZUNA_COUNTRY.",
        )

    params = {
        "app_id": app_id,
        "app_key": app_key,
        "results_per_page": min(
            max(per_page, 1),
            MAX_PAGE_SIZE,
        ),
        "what": query.strip(),
        "max_days_old": days_old,
        "sort_by": "date",
        "content-type": "application/json",
    }

    if location:
        params["where"] = location.strip()[:120]

    if employment_type == "full_time":
        params["full_time"] = 1

    elif employment_type == "part_time":
        params["part_time"] = 1

    elif employment_type == "permanent":
        params["permanent"] = 1

    elif employment_type == "contract":
        params["contract"] = 1

    url = (
        f"{ADZUNA_BASE_URL}/jobs/"
        f"{country}/search/{page}"
    )

    try:

        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:

            response = await client.get(
                url,
                params=params,
                headers={
                    "Accept": "application/json",
                },
            )

    except httpx.TimeoutException as exc:

        raise HTTPException(
            status_code=504,
            detail="Adzuna search timed out.",
        ) from exc

    except httpx.HTTPError as exc:

        logger.exception(
            "Adzuna connection failed."
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to Adzuna.",
        ) from exc

    if response.is_error:
        raise get_provider_error(response)

    try:

        payload = response.json()

    except ValueError as exc:

        raise HTTPException(
            status_code=502,
            detail="Adzuna returned invalid JSON.",
        ) from exc

    provider_results = payload.get(
        "results",
        [],
    )

    if not isinstance(
        provider_results,
        list,
    ):

        raise HTTPException(
            status_code=502,
            detail="Unexpected Adzuna response.",
        )

    imported = 0
    duplicates = 0
    skipped = 0

    results = []

    for item in provider_results:

        if not isinstance(item, dict):
            skipped += 1
            continue

        if not matches_work_mode(
            item,
            work_mode,
        ):
            skipped += 1
            continue

        job = convert_job(item)

        external_id = str(
            item.get("id") or ""
        ).strip()

        source_url = item.get(
            "redirect_url"
        )

        if (
            not job
            or not external_id
            or not source_url
        ):
            skipped += 1
            continue

        raw_metadata = {
            "provider": "adzuna",
            "provider_job_id": external_id,
            "created": item.get("created"),
            "category": item.get("category"),
            "salary_is_predicted": item.get(
                "salary_is_predicted"
            ),
            "description_partial": True,
            "attribution": "Adzuna",
        }

        import_request = JobImportRequest(
            source="adzuna",
            external_id=external_id,
            source_url=source_url,
            job=job,
            raw_metadata=raw_metadata,
        )

        outcome = ingest_job(
            db=db,
            user_id=user_id,
            payload=import_request,
        )

        if outcome.get("duplicate"):
            duplicates += 1
        else:
            imported += 1

        results.append({
            "job_id": outcome["job_id"],
            "created": outcome.get("created", False),
            "duplicate": outcome.get("duplicate", False),
            "title": job.job_title,
            "company": job.company_name,
            "location": job.location,
            "source_url": source_url,
            "posted_at": item.get("created"),
            "salary_min": job.salary_min,
            "salary_max": job.salary_max,
            "currency": job.currency,
            "description_partial": True,
        })

    return {
        "provider": "adzuna",
        "country": country,
        "query": query.strip(),
        "location": location,
        "total_available": int(
            payload.get("count") or 0
        ),
        "page": page,
        "per_page": min(
            max(per_page, 1),
            MAX_PAGE_SIZE,
        ),
        "imported": imported,
        "duplicates": duplicates,
        "skipped": skipped,
        "jobs": results,
        "attribution": (
            "Job listings provided by Adzuna."
        ),
    }