import asyncio
import logging
import re

from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import (
    parse_qsl,
    urlencode,
    urlsplit,
    urlunsplit,
)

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
# JOB SOURCES
# =========================================================

JOB_SOURCE_DOMAINS = {
    "linkedin": [
        "linkedin.com",
    ],
    "naukri": [
        "naukri.com",
    ],
    "indeed": [
        "indeed.com",
        "indeed.co.in",
    ],
    "wellfound": [
        "wellfound.com",
    ],
    "instahyre": [
        "instahyre.com",
    ],
    "foundit": [
        "foundit.in",
        "foundit.com",
        "monster.com",
    ],
    "glassdoor": [
        "glassdoor.com",
        "glassdoor.co.in",
    ],
    "cutshort": [
        "cutshort.io",
    ],
    "hirist": [
        "hirist.com",
    ],
    "iimjobs": [
        "iimjobs.com",
    ],
    "shine": [
        "shine.com",
    ],
    "timesjobs": [
        "timesjobs.com",
    ],
    "greenhouse": [
        "greenhouse.io",
    ],
    "lever": [
        "lever.co",
    ],
    "ashby": [
        "ashbyhq.com",
    ],
    "workday": [
        "myworkdayjobs.com",
        "workday.com",
    ],
    "smartrecruiters": [
        "smartrecruiters.com",
    ],
}

TRACKING_PARAMETERS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "referrer",
    "source",
    "trk",
    "trackingid",
    "lipi",
}


# =========================================================
# URL HELPERS
# =========================================================

def get_hostname(url: str) -> str | None:

    try:
        parsed = urlsplit(url.strip())

        hostname = (parsed.hostname or "").lower()

        if not hostname:
            return None

        if parsed.scheme.lower() not in ("http", "https"):
            return None

        if parsed.username or parsed.password:
            return None

        if parsed.port not in (None, 80, 443):
            return None

        return hostname

    except (ValueError, TypeError):
        return None


def domain_matches(
    hostname: str,
    domain: str,
) -> bool:

    return (
        hostname == domain
        or hostname.endswith("." + domain)
    )


def identify_job_source(url: str) -> str:

    hostname = get_hostname(url)

    if not hostname:
        return "unknown"

    for source, domains in JOB_SOURCE_DOMAINS.items():

        if any(
            domain_matches(hostname, domain)
            for domain in domains
        ):
            return source

    return "company_careers"


# =========================================================
# JOB URL VALIDATION
# =========================================================

def is_known_job_board_url(url: str) -> bool:

    hostname = get_hostname(url)

    if not hostname:
        return False

    parsed = urlsplit(url.strip())
    path = parsed.path.lower().rstrip("/")

    query = dict(
        parse_qsl(parsed.query)
    )

    source = identify_job_source(url)

    if source == "linkedin":
        return bool(
            re.fullmatch(
                r"/jobs/view/[^/]+",
                path,
            )
        )

    if source == "naukri":
        return (
            "/job-listings-" in path
            or re.search(r"/jobs/[^/]+", path) is not None
        )

    if source == "indeed":
        return (
            path.endswith("/viewjob")
            and bool(query.get("jk"))
        )

    if source == "wellfound":
        return (
            path.startswith("/jobs/")
            and len(path.split("/")) >= 3
        )

    if source == "instahyre":
        return (
            "/job/" in path
            or "/jobs/" in path
        )

    if source == "foundit":
        return (
            "/job/" in path
            or "/jobs/" in path
            or "/job-detail/" in path
        )

    if source == "glassdoor":
        return (
            "/job-listing/" in path
            or "/job/" in path
        )

    if source == "cutshort":
        return (
            "/job/" in path
            or "/jobs/" in path
        )

    if source == "hirist":
        return (
            "/j/" in path
            or "/job/" in path
        )

    if source == "iimjobs":
        return (
            "/j/" in path
            or "/job/" in path
        )

    if source == "shine":
        return (
            "/job/" in path
            or "/jobs/" in path
        )

    if source == "timesjobs":
        return (
            "/job-detail/" in path
            or "/job/" in path
        )

    if source == "greenhouse":
        return (
            "/jobs/" in path
            and len(path.split("/")) >= 3
        )

    if source == "lever":
        return (
            "/jobs/" in path
            or len(path.split("/")) >= 3
        )

    if source == "ashby":
        return (
            "/jobs/" in path
            and len(path.split("/")) >= 3
        )

    if source == "workday":
        return "/job/" in path

    if source == "smartrecruiters":
        return "/job/" in path

    return False


def is_company_career_url(url: str) -> bool:

    hostname = get_hostname(url)

    if not hostname:
        return False

    parsed = urlsplit(url.strip())

    path = parsed.path.lower()

    segments = [
        segment
        for segment in path.split("/")
        if segment
    ]

    if not segments:
        return False

    job_path_patterns = (
        r"^careers?$",
        r"^jobs?$",
        r"^openings?$",
        r"^positions?$",
        r"^vacancies$",
        r"^job-details?$",
        r"^job-postings?$",
    )

    for segment in segments:

        if any(
            re.fullmatch(pattern, segment)
            for pattern in job_path_patterns
        ):

            # Reject general career landing pages.
            if len(segments) >= 2:
                return True

    return False


def is_job_listing_url(url: str) -> bool:

    if not isinstance(url, str) or not url.strip():
        return False

    if not get_hostname(url):
        return False

    if is_known_job_board_url(url):
        return True

    return is_company_career_url(url)


def normalize_url(url: str) -> str:

    if not is_job_listing_url(url):
        raise ValueError("Invalid job listing URL.")

    parsed = urlsplit(url.strip())

    query_parameters = [
        (key, value)
        for key, value in parse_qsl(
            parsed.query,
            keep_blank_values=True,
        )
        if key.lower() not in TRACKING_PARAMETERS
    ]

    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            urlencode(query_parameters),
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

    queries = []

    for role in roles:

        safe_role = role.replace('"', " ").strip()

        if not safe_role:
            continue

        for location in locations:

            safe_location = location.replace(
                '"',
                " ",
            ).strip()

            if not safe_location:
                continue

            # Broad search across job platforms.
            queries.append(
                f'"{safe_role}" "{safe_location}" jobs hiring'
            )

            if len(queries) >= MAX_QUERIES:
                break

            # Explicitly include major job boards and company careers.
            queries.append(
                f'"{safe_role}" "{safe_location}" '
                "jobs Naukri Indeed Wellfound Instahyre "
                "company careers"
            )

            if len(queries) >= MAX_QUERIES:
                break

        if len(queries) >= MAX_QUERIES:
            break

    queries = list(dict.fromkeys(queries))

    if not queries:

        raise HTTPException(
            status_code=409,
            detail="No valid search queries could be generated.",
        )

    return queries[:MAX_QUERIES]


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
                    "safesearch": 0,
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

            result_engines = set()

            for result in results:

                if not isinstance(result, dict):
                    continue

                engine = result.get("engine")

                if isinstance(engine, str) and engine.strip():
                    result_engines.add(engine.strip())

            unresponsive_engines = payload.get(
                "unresponsive_engines",
                [],
            )

            if not isinstance(unresponsive_engines, list):
                unresponsive_engines = []

            logger.info(
                (
                    "SearXNG query completed: "
                    "query=%r results=%s engines=%s unresponsive=%s"
                ),
                query,
                len(results),
                sorted(result_engines),
                unresponsive_engines,
            )

            return {
                "success": True,
                "query": query,
                "results": results,
                "number_of_results": payload.get(
                    "number_of_results"
                ),
                "result_engines": sorted(result_engines),
                "unresponsive_engines": unresponsive_engines,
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
                "number_of_results": None,
                "result_engines": [],
                "unresponsive_engines": [],
                "error": "Search request timed out.",
            }

        except httpx.HTTPStatusError as exc:

            logger.warning(
                "SearXNG HTTP error: status=%s query=%s",
                exc.response.status_code,
                query,
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "number_of_results": None,
                "result_engines": [],
                "unresponsive_engines": [],
                "error": (
                    f"SearXNG returned HTTP "
                    f"{exc.response.status_code}."
                ),
            }

        except (httpx.HTTPError, ValueError) as exc:

            logger.exception(
                "SearXNG request failed: %s",
                query,
            )

            return {
                "success": False,
                "query": query,
                "results": [],
                "number_of_results": None,
                "result_engines": [],
                "unresponsive_engines": [],
                "error": str(exc),
            }


# =========================================================
# RESULT EXTRACTION
# =========================================================

def extract_company_name(result: dict) -> str | None:

    metadata = result.get("metadata")

    if isinstance(metadata, dict):

        for field in (
            "company",
            "company_name",
            "organization",
            "employer",
        ):

            value = metadata.get(field)

            if isinstance(value, str) and value.strip():
                return value.strip()

    title = result.get("title") or ""

    if isinstance(title, str):

        match = re.search(
            r"\s+(?:at|@)\s+(.+?)(?:\s+\|\s+|\s+-\s+LinkedIn)?$",
            title,
            re.IGNORECASE,
        )

        if match:
            return match.group(1).strip()

    return None


def extract_location(result: dict) -> str | None:

    metadata = result.get("metadata")

    if isinstance(metadata, dict):

        for field in (
            "location",
            "job_location",
            "work_location",
        ):

            value = metadata.get(field)

            if isinstance(value, str) and value.strip():
                return value.strip()

    return None


def normalize_result(result: dict) -> dict | None:

    if not isinstance(result, dict):
        return None

    url = result.get("url")

    if not isinstance(url, str) or not is_job_listing_url(url):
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

    source = identify_job_source(url)

    return {
        "title": title.strip(),
        "company": extract_company_name(result),
        "location": extract_location(result),
        "description": description.strip(),
        "url": normalized_url,
        "source": source,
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
        return engine.strip() or None

    if isinstance(engine, dict):

        name = (
            engine.get("name")
            or engine.get("engine")
        )

        if isinstance(name, str):
            return name.strip() or None

    if isinstance(engine, (list, tuple)) and engine:

        first = engine[0]

        if isinstance(first, str):
            return first.strip() or None

        if isinstance(first, dict):
            return extract_engine_name(first)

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

        connectivity_probe = None

        has_results = any(
            response["results"]
            for response in search_responses
            if response["success"]
        )

        if not has_results:

            connectivity_probe = await search_searxng(
                client,
                "software engineer jobs India",
                semaphore,
            )

    # -----------------------------------------------------
    # Diagnostics
    # -----------------------------------------------------

    successful_queries = 0
    failed_queries = []

    total_raw_results = 0
    accepted_by_source = {}

    linkedin_domain_results = 0
    linkedin_job_url_results = 0

    missing_url_results = 0
    non_job_results = 0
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
    # Process search results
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
                "job_listing_urls": 0,
                "accepted": 0,
            })

            continue

        successful_queries += 1

        raw_results = search_response["results"][
            :MAX_RESULTS_PER_QUERY
        ]

        total_raw_results += len(raw_results)

        for engine in search_response.get(
            "result_engines",
            [],
        ):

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

        query_job_urls = 0
        query_accepted = 0

        for raw_result in raw_results:

            if not isinstance(raw_result, dict):

                invalid_structure_results += 1
                continue

            url = raw_result.get("url")

            if not isinstance(url, str) or not url.strip():

                missing_url_results += 1
                continue

            if not is_job_listing_url(url):

                non_job_results += 1
                continue

            query_job_urls += 1

            source = identify_job_source(url)

            if source == "linkedin":
                linkedin_domain_results += 1

            title = raw_result.get("title")

            if not isinstance(title, str) or not title.strip():

                missing_title_results += 1
                continue

            job = normalize_result(raw_result)

            if not job:
                continue

            normalized_url = job["url"]

            if source == "linkedin":
                linkedin_job_url_results += 1

            # Avoid duplicates across search queries.
            if normalized_url in results_by_url:
                continue

            posted_at = parse_posted_date(
                job["posted_at"]
            )

            if posted_at is None:

                unverified_date_results += 1

                results_by_url[normalized_url] = job

                accepted_by_source[source] = (
                    accepted_by_source.get(source, 0) + 1
                )

                query_accepted += 1

                continue

            if not (
                posted_after
                <= posted_at
                <= posted_before
            ):

                outside_date_range += 1
                continue

            verified_date_matches += 1

            results_by_url[normalized_url] = job

            accepted_by_source[source] = (
                accepted_by_source.get(source, 0) + 1
            )

            query_accepted += 1

        query_diagnostics.append({
            "query": search_response["query"],
            "success": True,
            "raw_results": len(raw_results),
            "job_listing_urls": query_job_urls,
            "accepted": query_accepted,
            "number_of_results": search_response.get(
                "number_of_results"
            ),
        })

    # -----------------------------------------------------
    # Generic probe diagnostics
    # -----------------------------------------------------

    if connectivity_probe is not None:

        for engine in connectivity_probe.get(
            "result_engines",
            [],
        ):

            name = extract_engine_name(engine)

            if name:
                responsive_engines.add(name)

        for engine in connectivity_probe.get(
            "unresponsive_engines",
            [],
        ):

            name = extract_engine_name(engine)

            if name:
                unresponsive_engines.add(name)

    # -----------------------------------------------------
    # All queries failed
    # -----------------------------------------------------

    if successful_queries == 0:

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
    # Sort jobs
    # -----------------------------------------------------

    jobs = list(results_by_url.values())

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
            "SearXNG returned no results. "
            "Check upstream search engine availability."
        )

    elif not jobs:

        warnings.append(
            "Search results were found, but none passed job-listing "
            "URL validation. Review the search results and URL patterns."
        )

    if unverified_date_results:

        warnings.append(
            "Some jobs did not include a verifiable publication date. "
            "They are included but are not confirmed to fall within "
            "your selected date range."
        )

    if outside_date_range:

        warnings.append(
            "Some results with verified publication dates were "
            "excluded because they fell outside your selected range."
        )

    # -----------------------------------------------------
    # Connectivity probe
    # -----------------------------------------------------

    connectivity_probe_diagnostics = None

    if connectivity_probe is not None:

        connectivity_probe_diagnostics = {
            "success": connectivity_probe["success"],
            "raw_results": len(
                connectivity_probe["results"]
            ),
            "result_engines": (
                connectivity_probe["result_engines"]
            ),
            "unresponsive_engines": [
                name
                for name in (
                    extract_engine_name(engine)
                    for engine in connectivity_probe[
                        "unresponsive_engines"
                    ]
                )
                if name
            ],
            "error": connectivity_probe["error"],
        }

    # -----------------------------------------------------
    # Logging
    # -----------------------------------------------------

    logger.info(
        (
            "JobPilot multi-source discovery: "
            "attempted=%s succeeded=%s failed=%s "
            "raw=%s returned=%s sources=%s "
            "responsive_engines=%s unresponsive_engines=%s"
        ),
        len(queries),
        successful_queries,
        len(failed_queries),
        total_raw_results,
        len(jobs),
        accepted_by_source,
        sorted(responsive_engines),
        sorted(unresponsive_engines),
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

        "connectivity_probe": connectivity_probe_diagnostics,

        "diagnostics": {
            "queries_attempted": len(queries),
            "queries_succeeded": successful_queries,
            "queries_failed": len(failed_queries),

            "raw_results_found": total_raw_results,

            "linkedin_domain_results": linkedin_domain_results,
            "linkedin_job_urls_found": linkedin_job_url_results,
            "linkedin_results_found": linkedin_job_url_results,

            "jobs_returned": len(jobs),

            "accepted_by_source": accepted_by_source,

            "verified_date_matches": verified_date_matches,
            "unverified_date_results": unverified_date_results,
            "missing_publication_dates": unverified_date_results,

            "outside_date_range": outside_date_range,

            "missing_url_results": missing_url_results,
            "non_job_results": non_job_results,

            # Kept for backward compatibility with existing diagnostics.
            "non_linkedin_results": non_job_results,
            "non_job_linkedin_results": 0,

            "missing_title_results": missing_title_results,
            "invalid_structure_results": invalid_structure_results,

            "invalid_results": (
                missing_url_results
                + non_job_results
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