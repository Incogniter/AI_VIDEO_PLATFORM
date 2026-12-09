import asyncio
import logging
import re

from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import HTTPException


logger = logging.getLogger(__name__)


# =========================================================
# CONFIGURATION
# =========================================================

SEARXNG_URL = "http://127.0.0.1:8080"

SEARCH_TIMEOUT = 25.0

MAX_RESULTS_PER_QUERY = 30
MAX_QUERIES = 8
MAX_CONCURRENT_SEARCHES = 3

USER_AGENT = (
    "Mozilla/5.0 "
    "(compatible; JobPilot/1.0)"
)


# =========================================================
# URL VALIDATION AND NORMALIZATION
# =========================================================

def is_linkedin_job(url: str) -> bool:
    """
    Accept only genuine LinkedIn job-detail URLs.

    Reject:
    - Other domains
    - Deceptive LinkedIn-like domains
    - LinkedIn search pages
    - LinkedIn company pages
    - LinkedIn collection pages
    - Unsupported URL schemes
    """

    if not isinstance(url, str) or not url.strip():
        return False

    try:
        parsed = urlsplit(url.strip())

        hostname = (parsed.hostname or "").lower()

        valid_domain = (
            hostname == "linkedin.com"
            or hostname.endswith(".linkedin.com")
        )

        if not valid_domain:
            return False

        if parsed.scheme.lower() not in ("http", "https"):
            return False

        if parsed.username or parsed.password:
            return False

        if parsed.port not in (None, 80, 443):
            return False

        # Only actual job-detail pages.
        return bool(
            re.fullmatch(
                r"/jobs/view/[^/]+/?",
                parsed.path,
            )
        )

    except (ValueError, TypeError):
        return False


def normalize_url(url: str) -> str:
    """
    Normalize LinkedIn URLs for deduplication.

    Tracking parameters and fragments are removed.
    """

    if not is_linkedin_job(url):
        raise ValueError("Invalid LinkedIn job URL.")

    parsed = urlsplit(url.strip())

    hostname = (parsed.hostname or "").lower()

    # Use a consistent hostname for deduplication.
    if hostname.endswith(".linkedin.com"):
        hostname = "www.linkedin.com"

    path = parsed.path.rstrip("/")

    return urlunsplit(
        (
            "https",
            hostname,
            path,
            "",
            "",
        )
    )


# =========================================================
# DATE PARSING
# =========================================================

def parse_posted_date(value: Any) -> date | None:
    """
    Parse supported publication date formats.

    Supported:
    - datetime
    - date
    - Unix timestamps in seconds
    - ISO date/datetime
    - Common date-only formats

    Unknown dates are never fabricated.
    """

    if value is None:
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        try:
            timestamp = float(value)

            # Handle millisecond timestamps.
            if abs(timestamp) > 100_000_000_000:
                timestamp /= 1000

            return datetime.fromtimestamp(
                timestamp,
                tz=timezone.utc,
            ).date()

        except (ValueError, OverflowError, OSError):
            return None

    value = str(value).strip()

    if not value:
        return None

    # ISO datetime and date.
    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        return parsed.date()

    except ValueError:
        pass

    # Common date-only formats.
    supported_formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%b %d, %Y",
        "%B %d, %Y",
    )

    for date_format in supported_formats:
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
    """
    Generate LinkedIn job searches from the saved Career Profile.
    """

    if not isinstance(profile, dict):
        raise HTTPException(
            status_code=409,
            detail="Career Profile is incomplete.",
        )

    roles = profile.get("target_roles") or []

    locations = profile.get("preferred_locations") or []

    if isinstance(roles, str):
        roles = [roles]

    if isinstance(locations, str):
        locations = [locations]

    roles = list(
        dict.fromkeys(
            str(role).strip()
            for role in roles
            if str(role).strip()
        )
    )

    locations = list(
        dict.fromkeys(
            str(location).strip()
            for location in locations
            if str(location).strip()
        )
    )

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

            # Prevent quotation marks in profile values
            # from breaking the intended query structure.
            safe_role = role.replace('"', " ").strip()
            safe_location = location.replace('"', " ").strip()

            if not safe_role or not safe_location:
                continue

            queries.append(
                f'site:linkedin.com/jobs/view '
                f'"{safe_role}" "{safe_location}"'
            )

            if len(queries) >= MAX_QUERIES:
                return queries

    if not queries:
        raise HTTPException(
            status_code=409,
            detail="No valid search queries could be generated.",
        )

    return queries


# =========================================================
# SEARXNG SEARCH
# =========================================================

async def search_searxng(
    client: httpx.AsyncClient,
    query: str,
    semaphore: asyncio.Semaphore,
) -> dict:
    """
    Execute one SearXNG search.

    Returns a structured response so that one failed query
    does not discard successful results from other queries.
    """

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
    """
    Convert a SearXNG result into the JobPilot public
    discovery response format.

    Company and location are not fabricated when the
    search result does not provide structured values.
    """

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

    try:
        normalized_url = normalize_url(url)

    except ValueError:
        return None

    published_date = parse_posted_date(
        result.get("publishedDate")
    )

    description = result.get("content") or ""

    if not isinstance(description, str):
        description = ""

    return {
        "title": title.strip(),
        "company": None,
        "location": None,
        "description": description.strip(),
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
    """
    Discover public LinkedIn job postings through SearXNG.

    Results are:
    - Generated from the saved Career Profile.
    - Restricted to LinkedIn job-detail URLs.
    - Deduplicated.
    - Filtered using the requested date range.
    - Returned only when publication dates are available.

    Jobs without verifiable publication dates are excluded.
    """

    # -----------------------------------------------------
    # Validate date range
    # -----------------------------------------------------

    if posted_after > posted_before:
        raise HTTPException(
            status_code=422,
            detail="Start date cannot be after end date.",
        )

    # -----------------------------------------------------
    # Build search queries
    # -----------------------------------------------------

    queries = build_search_queries(profile)

    semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_SEARCHES
    )

    # -----------------------------------------------------
    # Execute searches concurrently
    # -----------------------------------------------------

    async with httpx.AsyncClient(
        timeout=SEARCH_TIMEOUT,
        follow_redirects=True,
        headers={
            "User-Agent": USER_AGENT,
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

    # -----------------------------------------------------
    # Initialize diagnostics
    # -----------------------------------------------------

    successful_queries = 0

    failed_queries = []

    results_by_url = {}

    seen_urls = set()

    linkedin_results = 0
    missing_dates = 0
    outside_date_range = 0
    invalid_results = 0

    # -----------------------------------------------------
    # Process search responses
    # -----------------------------------------------------

    for search_response in search_responses:

        if not search_response["success"]:

            failed_queries.append({
                "query": search_response["query"],
                "error": search_response["error"],
            })

            continue

        successful_queries += 1

        raw_results = search_response["results"][
            :MAX_RESULTS_PER_QUERY
        ]

        for raw_result in raw_results:

            job = normalize_result(raw_result)

            if not job:
                invalid_results += 1
                continue

            url = job["url"]

            # Count each distinct LinkedIn URL only once.
            if url in seen_urls:
                continue

            seen_urls.add(url)

            linkedin_results += 1

            posted_at = parse_posted_date(
                job["posted_at"]
            )

            # -------------------------------------------------
            # Strict date filtering
            # -------------------------------------------------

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

    # -----------------------------------------------------
    # Handle total search failure
    # -----------------------------------------------------

    if successful_queries == 0:

        logger.error(
            "All SearXNG queries failed. "
            "Failed queries: %s",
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

    # -----------------------------------------------------
    # Sort results
    # -----------------------------------------------------

    jobs = list(results_by_url.values())

    jobs.sort(
        key=lambda job: job["posted_at"],
        reverse=True,
    )

    # -----------------------------------------------------
    # Generate warnings
    # -----------------------------------------------------

    warnings = []

    if failed_queries:
        warnings.append(
            "Some search queries failed. Results may be incomplete."
        )

    if missing_dates:
        warnings.append(
            "Some LinkedIn results did not contain publication "
            "dates and were excluded from the date-filtered results."
        )

    if not jobs and missing_dates:
        warnings.append(
            "Search results were found, but none had a verifiable "
            "publication date within the requested range."
        )

    if not linkedin_results:
        warnings.append(
            "No matching LinkedIn job URLs were returned "
            "by the search engine."
        )

    # -----------------------------------------------------
    # Response
    # -----------------------------------------------------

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