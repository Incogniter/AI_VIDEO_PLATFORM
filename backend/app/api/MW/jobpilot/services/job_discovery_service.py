import asyncio
import logging
from datetime import date, datetime, timezone, timedelta
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
from fastapi import HTTPException

logger = logging.getLogger(__name__)

SEARXNG_URL = "http://127.0.0.1:8080"

SEARCH_TIMEOUT = 25.0
MAX_RESULTS_PER_QUERY = 30
MAX_QUERIES = 8
MAX_CONCURRENT_SEARCHES = 3


# =========================================================
# URL VALIDATION AND NORMALIZATION
# =========================================================

def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())

    hostname = (parsed.hostname or "").lower()

    return urlunparse((
        "https",
        hostname,
        parsed.path.rstrip("/"),
        "",
        "",
        "",
    ))


def is_linkedin_job(url: str) -> bool:
    try:
        parsed = urlparse(url)

        hostname = (parsed.hostname or "").lower()

        valid_domain = (
            hostname == "linkedin.com"
            or hostname.endswith(".linkedin.com")
        )

        return (
            valid_domain
            and "/jobs/view/" in parsed.path
        )

    except (ValueError, TypeError):
        return False


# =========================================================
# DATE PARSING
# =========================================================

def parse_posted_date(value: Any) -> date | None:
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    # Some search providers return Unix timestamps.
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(
                value,
                tz=timezone.utc,
            ).date()
        except (ValueError, OverflowError, OSError):
            return None

    value = str(value).strip()

    if not value:
        return None

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date()

    except ValueError:
        pass

    # Support common date-only formats.
    for date_format in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(
                value,
                date_format,
            ).date()

        except ValueError:
            continue

    return None


# =========================================================
# CAREER PROFILE SEARCH QUERIES
# =========================================================

def build_search_queries(profile: dict) -> list[str]:
    roles = profile.get("target_roles") or []
    locations = profile.get("preferred_locations") or []

    if isinstance(roles, str):
        roles = [roles]

    if isinstance(locations, str):
        locations = [locations]

    roles = list(dict.fromkeys(
        str(role).strip()
        for role in roles
        if str(role).strip()
    ))

    locations = list(dict.fromkeys(
        str(location).strip()
        for location in locations
        if str(location).strip()
    ))

    if not roles:
        raise HTTPException(
            status_code=409,
            detail=(
                "Add target roles to your Career Profile "
                "before discovering jobs."
            ),
        )

    if not locations:
        locations = ["India"]

    queries = []

    for role in roles:
        for location in locations:

            queries.append(
                f'site:linkedin.com/jobs/view "{role}" "{location}"'
            )

            if len(queries) >= MAX_QUERIES:
                return queries

    return queries


# =========================================================
# SEARXNG SEARCH
# =========================================================

async def search_searxng(
    client: httpx.AsyncClient,
    query: str,
    semaphore: asyncio.Semaphore,
) -> dict:

    async with semaphore:

        try:
            response = await client.get(
                f"{SEARXNG_URL}/search",
                params={
                    "q": query,
                    "format": "json",
                    "categories": "general",
                    "language": "en",
                    "safesearch": 1,
                },
            )

            response.raise_for_status()

            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError(
                    "SearXNG returned an invalid response."
                )

            results = payload.get("results", [])

            if not isinstance(results, list):
                raise ValueError(
                    "SearXNG returned an invalid results collection."
                )

            return {
                "success": True,
                "query": query,
                "results": results,
                "error": None,
            }

        except httpx.TimeoutException:
            logger.warning(
                "SearXNG search timed out: %s",
                query,
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "error": "Search request timed out.",
            }

        except httpx.HTTPStatusError as exc:
            logger.warning(
                "SearXNG returned HTTP %s for query: %s",
                exc.response.status_code,
                query,
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "error": (
                    f"SearXNG returned HTTP "
                    f"{exc.response.status_code}."
                ),
            }

        except (httpx.HTTPError, ValueError) as exc:
            logger.exception(
                "SearXNG request failed."
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "error": str(exc),
            }


# =========================================================
# RESULT NORMALIZATION
# =========================================================

def normalize_result(result: dict) -> dict | None:

    if not isinstance(result, dict):
        return None

    url = result.get("url")

    if not isinstance(url, str):
        return None

    if not is_linkedin_job(url):
        return None

    title = result.get("title") or ""

    if not isinstance(title, str) or not title.strip():
        return None

    published_date = parse_posted_date(
        result.get("publishedDate")
    )

    normalized_url = normalize_url(url)

    return {
        "title": title.strip(),
        "company": None,
        "location": None,
        "description": result.get("content") or "",
        "url": normalized_url,
        "source": "linkedin",
        "posted_at": (
            published_date.isoformat()
            if published_date
            else None
        ),
        "discovered_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# =========================================================
# JOB DISCOVERY
# =========================================================

async def discover_jobs(
    profile: dict,
    posted_after: date,
    posted_before: date,
) -> dict:

    if posted_after > posted_before:
        raise HTTPException(
            status_code=422,
            detail="Start date cannot be after end date.",
        )

    if posted_before > date.today():
        raise HTTPException(
            status_code=422,
            detail="End date cannot be in the future.",
        )

    queries = build_search_queries(profile)

    semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_SEARCHES
    )

    successful_queries = 0
    failed_queries = []

    results_by_url = {}

    linkedin_results = 0
    missing_dates = 0
    outside_date_range = 0
    invalid_results = 0

    async with httpx.AsyncClient(
        timeout=SEARCH_TIMEOUT,
        follow_redirects=True,
        headers={
            "User-Agent": (
                "Mozilla/5.0 "
                "(compatible; JobPilot/1.0)"
            )
        },
    ) as client:

        search_responses = await asyncio.gather(
            *[
                search_searxng(
                    client,
                    query,
                    semaphore,
                )
                for query in queries
            ]
        )

    # Process all query results.
    for search_response in search_responses:

        if not search_response["success"]:
            failed_queries.append({
                "query": search_response["query"],
                "error": search_response["error"],
            })
            continue

        successful_queries += 1

        for raw_result in search_response["results"][
            :MAX_RESULTS_PER_QUERY
        ]:

            job = normalize_result(raw_result)

            if not job:
                invalid_results += 1
                continue

            linkedin_results += 1

            url = job["url"]

            if url in results_by_url:
                continue

            posted_at = parse_posted_date(
                job["posted_at"]
            )

            # Strict date filtering.
            # Never invent a publication date.
            if posted_at is None:
                missing_dates += 1
                continue

            if not (
                posted_after
                <= posted_at
                <= posted_before
            ):
                outside_date_range += 1
                continue

            results_by_url[url] = job

    # If every query failed, report an actual search error.
    if successful_queries == 0:
        logger.error(
            "All SearXNG queries failed. Failed queries: %s",
            len(failed_queries),
        )

        raise HTTPException(
            status_code=502,
            detail={
                "message": (
                    "Job discovery is temporarily unavailable. "
                    "All search requests failed."
                ),
                "failed_queries": len(failed_queries),
            },
        )

    jobs = list(results_by_url.values())

    jobs.sort(
        key=lambda job: job["posted_at"],
        reverse=True,
    )

    warnings = []

    if failed_queries:
        warnings.append(
            "Some search queries failed. Results may be incomplete."
        )

    if missing_dates:
        warnings.append(
            "Some LinkedIn results did not contain publication dates "
            "and were excluded from the date-filtered results."
        )

    if not jobs and missing_dates:
        warnings.append(
            "Search results were found, but none had a verifiable "
            "publication date within the requested range."
        )

    if not linkedin_results:
        warnings.append(
            "No matching LinkedIn job URLs were returned by the "
            "search engine."
        )

    return {
        "success": True,
        "total": len(jobs),
        "posted_after": posted_after.isoformat(),
        "posted_before": posted_before.isoformat(),

        "jobs": jobs,

        "diagnostics": {
            "queries_attempted": len(queries),
            "queries_succeeded": successful_queries,
            "queries_failed": len(failed_queries),

            "linkedin_results_found": linkedin_results,
            "jobs_returned": len(jobs),

            "missing_publication_dates": missing_dates,
            "outside_date_range": outside_date_range,
            "invalid_results": invalid_results,

            "failed_queries": failed_queries,
        },

        "warnings": warnings,
    }