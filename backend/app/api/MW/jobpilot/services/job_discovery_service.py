import asyncio
import logging
import re

from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import HTTPException


logger = logging.getLogger(__name__)

SEARXNG_URL = "http://127.0.0.1:8080"

SEARCH_TIMEOUT = 25.0
MAX_RESULTS_PER_QUERY = 30
MAX_QUERIES = 8
MAX_CONCURRENT_SEARCHES = 3

USER_AGENT = "Mozilla/5.0 (compatible; JobPilot/1.0)"


# =========================================================
# URL VALIDATION
# =========================================================

def is_linkedin_domain(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False

    try:
        parsed = urlsplit(url.strip())
        hostname = (parsed.hostname or "").lower()

        return (
            parsed.scheme.lower() in ("http", "https")
            and (
                hostname == "linkedin.com"
                or hostname.endswith(".linkedin.com")
            )
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 80, 443)
        )

    except (ValueError, TypeError):
        return False


def is_linkedin_job(url: str) -> bool:
    if not is_linkedin_domain(url):
        return False

    try:
        parsed = urlsplit(url.strip())

        return bool(
            re.fullmatch(
                r"/jobs/view/[^/]+/?",
                parsed.path,
            )
        )

    except (ValueError, TypeError):
        return False


def normalize_url(url: str) -> str:
    if not is_linkedin_job(url):
        raise ValueError("Invalid LinkedIn job URL.")

    parsed = urlsplit(url.strip())

    return urlunsplit(
        (
            "https",
            "www.linkedin.com",
            parsed.path.rstrip("/"),
            "",
            "",
        )
    )


# =========================================================
# DATE PARSING
# =========================================================

def parse_posted_date(value: Any) -> date | None:
    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if isinstance(value, (int, float)):
        try:
            timestamp = float(value)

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

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date()

    except ValueError:
        pass

    formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
    )

    for date_format in formats:
        try:
            return datetime.strptime(
                value,
                date_format,
            ).date()

        except ValueError:
            continue

    return None


def parse_relative_posting_date(
    text: str,
    reference_date: date | None = None,
) -> date | None:

    if not isinstance(text, str) or not text.strip():
        return None

    reference_date = reference_date or datetime.now(
        timezone.utc
    ).date()

    normalized = re.sub(
        r"\s+",
        " ",
        text.strip(),
    )

    relative_match = re.search(
        r"\b(?:posted|published|listed)\s+"
        r"(?:about\s+|over\s+)?"
        r"(?P<count>\d+)\s+"
        r"(?P<unit>minute|hour|day|week)s?\s+ago\b",
        normalized,
        re.IGNORECASE,
    )

    if relative_match:
        count = int(relative_match.group("count"))
        unit = relative_match.group("unit").lower()

        if unit in ("minute", "hour"):
            days = 0
        elif unit == "day":
            days = count
        elif unit == "week":
            days = count * 7
        else:
            return None

        return reference_date - timedelta(days=days)

    if re.search(
        r"\b(?:posted|published|listed)\s+yesterday\b",
        normalized,
        re.IGNORECASE,
    ):
        return reference_date - timedelta(days=1)

    if re.search(
        r"\b(?:posted|published|listed)\s+today\b",
        normalized,
        re.IGNORECASE,
    ):
        return reference_date

    explicit_match = re.search(
        r"\b(?:posted|published|listed)\s+"
        r"(?:on\s+)?"
        r"(?P<date>"
        r"\d{4}-\d{1,2}-\d{1,2}"
        r"|"
        r"[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}"
        r")",
        normalized,
        re.IGNORECASE,
    )

    if explicit_match:
        return parse_posted_date(
            explicit_match.group("date")
        )

    return None


def extract_posted_date(
    result: dict,
) -> tuple[date | None, str | None]:

    structured_fields = (
        "publishedDate",
        "published_date",
        "publication_date",
        "datePublished",
        "date_published",
    )

    for field in structured_fields:
        published_date = parse_posted_date(
            result.get(field)
        )

        if published_date:
            return published_date, field

    metadata = result.get("metadata")

    if isinstance(metadata, dict):
        for field in (
            "publishedDate",
            "published_date",
            "datePublished",
            "date",
        ):
            published_date = parse_posted_date(
                metadata.get(field)
            )

            if published_date:
                return published_date, f"metadata.{field}"

    snippet = result.get("content") or ""

    published_date = parse_relative_posting_date(
        snippet
    )

    if published_date:
        return published_date, "search_snippet"

    return None, None


# =========================================================
# CAREER PROFILE SEARCH QUERIES
# =========================================================

def build_search_queries(profile: dict) -> list[str]:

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

    # Build role/location combinations first.
    combinations = []

    for role in roles:
        for location in locations:
            safe_role = role.replace('"', " ").strip()
            safe_location = location.replace('"', " ").strip()

            if safe_role and safe_location:
                combinations.append(
                    (safe_role, safe_location)
                )

    if not combinations:
        raise HTTPException(
            status_code=409,
            detail="No valid search queries could be generated.",
        )

    queries = []

    # Alternate between targeted and broader queries.
    # This prevents all searches from depending on
    # Google's/Bing's interpretation of a site restriction.

    for role, location in combinations:

        queries.append(
            f'site:linkedin.com/jobs/view "{role}" "{location}"'
        )

        if len(queries) >= MAX_QUERIES:
            break

        queries.append(
            f'"{role}" "{location}" LinkedIn jobs'
        )

        if len(queries) >= MAX_QUERIES:
            break

    return list(dict.fromkeys(queries))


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
                "number_of_results": payload.get(
                    "number_of_results"
                ),
                "engines": payload.get("engines", []),
                "unresponsive_engines": payload.get(
                    "unresponsive_engines",
                    [],
                ),
                "error": None,
            }

        except httpx.TimeoutException:
            logger.warning(
                "SearXNG search timed out."
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "number_of_results": None,
                "engines": [],
                "unresponsive_engines": [],
                "error": "Search request timed out.",
            }

        except httpx.HTTPStatusError as exc:
            logger.warning(
                "SearXNG HTTP error: %s",
                exc.response.status_code,
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "number_of_results": None,
                "engines": [],
                "unresponsive_engines": [],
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
                "number_of_results": None,
                "engines": [],
                "unresponsive_engines": [],
                "error": str(exc),
            }


# =========================================================
# RESULT NORMALIZATION
# =========================================================

def normalize_result(result: dict) -> dict | None:

    if not isinstance(result, dict):
        return None

    url = result.get("url")

    if not isinstance(url, str) or not is_linkedin_job(url):
        return None

    title = result.get("title") or ""

    if not isinstance(title, str) or not title.strip():
        return None

    try:
        normalized_url = normalize_url(url)

    except ValueError:
        return None

    posted_date, date_source = extract_posted_date(result)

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
            posted_date.isoformat()
            if posted_date
            else None
        ),
        "date_status": (
            "verified"
            if posted_date
            else "unverified"
        ),
        "date_source": date_source,
        "discovered_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# =========================================================
# SEARCH ENGINE DIAGNOSTICS
# =========================================================

def extract_engine_name(engine: Any) -> str | None:

    if isinstance(engine, str):
        return engine

    if isinstance(engine, dict):
        name = engine.get("name")

        if isinstance(name, str):
            return name

    return None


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

    queries = build_search_queries(profile)

    semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_SEARCHES
    )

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
    # Diagnostics
    # -----------------------------------------------------

    successful_queries = 0
    failed_queries = []

    total_raw_results = 0
    linkedin_domain_results = 0
    linkedin_job_url_results = 0

    missing_url_results = 0
    non_linkedin_results = 0
    non_job_linkedin_results = 0
    missing_title_results = 0
    invalid_structure_results = 0

    verified_date_matches = 0
    unverified_date_results = 0
    outside_date_range = 0

    results_by_url = {}

    responsive_engines = set()
    unresponsive_engines = set()

    query_diagnostics = []

    # -----------------------------------------------------
    # Process search responses
    # -----------------------------------------------------

    for search_response in search_responses:

        if not search_response["success"]:

            failed_queries.append({
                "query": search_response["query"],
                "error": search_response["error"],
            })

            query_diagnostics.append({
                "query": search_response["query"],
                "success": False,
                "raw_results": 0,
                "linkedin_job_urls": 0,
                "accepted": 0,
            })

            continue

        successful_queries += 1

        raw_results = search_response["results"][
            :MAX_RESULTS_PER_QUERY
        ]

        total_raw_results += len(raw_results)

        for engine in search_response.get("engines", []):
            name = extract_engine_name(engine)

            if name:
                responsive_engines.add(name)

        for engine in search_response.get(
            "unresponsive_engines",
            [],
        ):
            name = extract_engine_name(engine)

            if name:
                unresponsive_engines.add(name)

        query_linkedin_urls = 0
        query_accepted = 0

        for raw_result in raw_results:

            if not isinstance(raw_result, dict):
                invalid_structure_results += 1
                continue

            url = raw_result.get("url")

            if not isinstance(url, str) or not url.strip():
                missing_url_results += 1
                continue

            if not is_linkedin_domain(url):
                non_linkedin_results += 1
                continue

            linkedin_domain_results += 1

            if not is_linkedin_job(url):
                non_job_linkedin_results += 1
                continue

            linkedin_job_url_results += 1
            query_linkedin_urls += 1

            title = raw_result.get("title")

            if not isinstance(title, str) or not title.strip():
                missing_title_results += 1
                continue

            try:
                normalized_url = normalize_url(url)

            except ValueError:
                continue

            # Deduplicate before counting accepted jobs.
            if normalized_url in results_by_url:
                continue

            job = normalize_result(raw_result)

            if not job:
                continue

            posted_at = parse_posted_date(
                job["posted_at"]
            )

            # Unknown publication date:
            # Preserve the result but do not claim it
            # belongs to the selected date range.

            if posted_at is None:
                unverified_date_results += 1
                results_by_url[normalized_url] = job
                query_accepted += 1
                continue

            # Verified publication date:
            # Strictly enforce the selected date range.

            if not (
                posted_after
                <= posted_at
                <= posted_before
            ):
                outside_date_range += 1
                continue

            verified_date_matches += 1
            results_by_url[normalized_url] = job
            query_accepted += 1

        query_diagnostics.append({
            "query": search_response["query"],
            "success": True,
            "raw_results": len(raw_results),
            "linkedin_job_urls": query_linkedin_urls,
            "accepted": query_accepted,
            "number_of_results": search_response.get(
                "number_of_results"
            ),
        })

    # -----------------------------------------------------
    # All searches failed
    # -----------------------------------------------------

    if successful_queries == 0:
        logger.error(
            "All SearXNG searches failed."
        )

        raise HTTPException(
            status_code=502,
            detail={
                "message": (
                    "Job discovery is temporarily unavailable. "
                    "All search requests failed."
                ),
                "failed_queries": failed_queries,
            },
        )

    # -----------------------------------------------------
    # Sort results
    # -----------------------------------------------------

    jobs = list(results_by_url.values())

    jobs.sort(
        key=lambda job: (
            job["posted_at"] is None,
            job["posted_at"] or "",
        ),
    )

    # Newest verified publication dates first.
    verified_jobs = [
        job for job in jobs
        if job["posted_at"] is not None
    ]

    unverified_jobs = [
        job for job in jobs
        if job["posted_at"] is None
    ]

    verified_jobs.sort(
        key=lambda job: job["posted_at"],
        reverse=True,
    )

    jobs = verified_jobs + unverified_jobs

    # -----------------------------------------------------
    # Warnings
    # -----------------------------------------------------

    warnings = []

    if failed_queries:
        warnings.append(
            "Some search queries failed. Results may be incomplete."
        )

    if unresponsive_engines:
        warnings.append(
            "Some SearXNG search engines did not respond. "
            "Results may be incomplete."
        )

    if total_raw_results == 0:
        warnings.append(
            "SearXNG returned no raw search results. "
            "This is a search-engine availability or query issue, "
            "not a publication-date filtering issue."
        )

    elif linkedin_job_url_results == 0:
        warnings.append(
            "SearXNG returned results, but none contained a valid "
            "LinkedIn job posting URL."
        )

    if unverified_date_results:
        warnings.append(
            "Some LinkedIn jobs did not include a verifiable "
            "publication date. They are shown separately and "
            "are not confirmed to fall within your selected range."
        )

    if outside_date_range:
        warnings.append(
            "Some results with verified publication dates were "
            "excluded because they fell outside your selected range."
        )

    if not jobs:
        warnings.append(
            "No matching LinkedIn job results were found."
        )

    # -----------------------------------------------------
    # Logging
    # -----------------------------------------------------

    logger.info(
        (
            "JobPilot discovery: attempted=%s succeeded=%s "
            "raw=%s linkedin_domains=%s linkedin_job_urls=%s "
            "returned=%s unresponsive_engines=%s"
        ),
        len(queries),
        successful_queries,
        total_raw_results,
        linkedin_domain_results,
        linkedin_job_url_results,
        len(jobs),
        len(unresponsive_engines),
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

        "verified_date_matches": verified_date_matches,
        "unverified_date_results": unverified_date_results,

        "diagnostics": {
            "queries_attempted": len(queries),
            "queries_succeeded": successful_queries,
            "queries_failed": len(failed_queries),

            "raw_results_found": total_raw_results,
            "linkedin_domain_results": linkedin_domain_results,
            "linkedin_job_urls_found": linkedin_job_url_results,

            "linkedin_results_found": linkedin_job_url_results,
            "jobs_returned": len(jobs),

            "verified_date_matches": verified_date_matches,
            "unverified_date_results": unverified_date_results,
            "missing_publication_dates": unverified_date_results,

            "outside_date_range": outside_date_range,

            "missing_url_results": missing_url_results,
            "non_linkedin_results": non_linkedin_results,
            "non_job_linkedin_results": non_job_linkedin_results,
            "missing_title_results": missing_title_results,
            "invalid_structure_results": invalid_structure_results,

            "invalid_results": (
                missing_url_results
                + non_linkedin_results
                + non_job_linkedin_results
                + missing_title_results
                + invalid_structure_results
            ),

            "responsive_engines": sorted(responsive_engines),
            "unresponsive_engines": sorted(unresponsive_engines),

            "failed_queries": failed_queries,
            "query_diagnostics": query_diagnostics,
        },

        "warnings": warnings,
    }