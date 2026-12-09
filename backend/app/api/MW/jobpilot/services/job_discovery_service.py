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
MAX_FALLBACK_QUERIES = 6
MAX_CONCURRENT_SEARCHES = 3
MAX_REJECTED_DIAGNOSTICS = 100

USER_AGENT = "Mozilla/5.0 (compatible; JobPilot/1.0)"


# =========================================================
# JOB SOURCES
# =========================================================

JOB_SOURCE_DOMAINS = {
    "linkedin": ["linkedin.com"],
    "naukri": ["naukri.com"],
    "indeed": ["indeed.com", "indeed.co.in"],
    "wellfound": ["wellfound.com"],
    "instahyre": ["instahyre.com"],
    "foundit": ["foundit.in", "foundit.com", "monster.com"],
    "glassdoor": ["glassdoor.com", "glassdoor.co.in"],
    "cutshort": ["cutshort.io"],
    "hirist": ["hirist.com"],
    "iimjobs": ["iimjobs.com"],
    "shine": ["shine.com"],
    "timesjobs": ["timesjobs.com"],
    "greenhouse": ["greenhouse.io"],
    "lever": ["lever.co"],
    "ashby": ["ashbyhq.com"],
    "workday": ["myworkdayjobs.com", "workday.com"],
    "smartrecruiters": ["smartrecruiters.com"],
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

JOB_PATH_SEGMENTS = {
    "career",
    "careers",
    "job",
    "jobs",
    "opening",
    "openings",
    "position",
    "positions",
    "vacancy",
    "vacancies",
    "job-detail",
    "job-details",
    "job-posting",
    "job-postings",
}

PLATFORM_QUERY_TARGETS = {
    "linkedin": "site:linkedin.com/jobs/view",
    "naukri": "site:naukri.com/job-listings",
    "indeed": "site:indeed.com/viewjob OR site:indeed.co.in/viewjob",
    "wellfound": "site:wellfound.com/jobs",
    "instahyre": "site:instahyre.com/job OR site:instahyre.com/jobs",
    "company_careers": (
        '("careers" OR "job openings" OR "open positions") '
        '("apply" OR "job description")'
    ),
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


def domain_matches(hostname: str, domain: str) -> bool:
    return hostname == domain or hostname.endswith("." + domain)


def identify_job_source(url: str) -> str:
    hostname = get_hostname(url)

    if not hostname:
        return "unknown"

    for source, domains in JOB_SOURCE_DOMAINS.items():
        if any(domain_matches(hostname, domain) for domain in domains):
            return source

    return "company_careers"


def get_path_segments(url: str) -> list[str]:
    try:
        return [
            segment.lower()
            for segment in urlsplit(url).path.split("/")
            if segment
        ]
    except (ValueError, TypeError):
        return []


def has_job_detail_after_segment(
    segments: list[str],
    allowed_segments: set[str] | None = None,
) -> bool:
    allowed_segments = allowed_segments or JOB_PATH_SEGMENTS

    for index, segment in enumerate(segments[:-1]):
        if segment in allowed_segments and segments[index + 1]:
            return True

    return False


# =========================================================
# JOB URL VALIDATION
# =========================================================

def is_known_job_board_url(url: str) -> bool:
    hostname = get_hostname(url)

    if not hostname:
        return False

    parsed = urlsplit(url.strip())
    path = parsed.path.lower().rstrip("/")
    segments = get_path_segments(url)

    query = dict(parse_qsl(parsed.query))
    source = identify_job_source(url)

    if not path and not query:
        return False

    if source == "linkedin":
        return bool(
            re.search(r"/jobs/view/\d+", path)
            or re.fullmatch(r"/jobs/view/[^/]+", path)
        )

    if source == "naukri":
        return (
            bool(re.search(r"/job-listings?[-/]", path))
            or bool(re.search(r"/jobs?/[^/]+", path))
            or bool(re.search(r"/[^/]+-jobs-in-[^/]+", path))
        )

    if source == "indeed":
        return (
            path.endswith("/viewjob") and bool(query.get("jk"))
        ) or (
            bool(query.get("jk")) and "viewjob" in path
        )

    if source == "wellfound":
        return (
            path.startswith("/jobs/")
            and len(segments) >= 2
            and segments[-1] not in {"", "search"}
        ) or (
            path.startswith("/role/")
            and len(segments) >= 2
        )

    if source == "instahyre":
        return (
            has_job_detail_after_segment(
                segments,
                {"job", "jobs", "opportunity", "opportunities"},
            )
            or bool(re.search(r"/job-[^/]+", path))
        )

    if source == "foundit":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "job-detail", "job-details"},
        ) or bool(re.search(r"/job-listing/[^/]+", path))

    if source == "glassdoor":
        return (
            "/job-listing/" in path
            or has_job_detail_after_segment(
                segments,
                {"job", "jobs"},
            )
        )

    if source == "cutshort":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "role"},
        )

    if source in {"hirist", "iimjobs"}:
        return (
            has_job_detail_after_segment(
                segments,
                {"j", "job", "jobs"},
            )
            or bool(re.search(r"/job-[^/]+", path))
        )

    if source == "shine":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "job-detail"},
        )

    if source == "timesjobs":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "job-detail"},
        )

    if source == "greenhouse":
        return (
            "boards.greenhouse.io" in hostname
            and has_job_detail_after_segment(segments, {"jobs"})
        ) or (
            "job-boards.greenhouse.io" in hostname
            and has_job_detail_after_segment(segments, {"jobs"})
        )

    if source == "lever":
        return (
            hostname == "jobs.lever.co"
            and len(segments) >= 2
        ) or (
            "lever.co" in hostname
            and has_job_detail_after_segment(segments, {"jobs"})
        )

    if source == "ashby":
        return (
            hostname == "jobs.ashbyhq.com"
            and len(segments) >= 2
        ) or (
            "ashbyhq.com" in hostname
            and has_job_detail_after_segment(segments, {"job", "jobs"})
        )

    if source == "workday":
        return (
            "myworkdayjobs.com" in hostname
            and has_job_detail_after_segment(segments, {"job"})
        )

    if source == "smartrecruiters":
        return (
            hostname.endswith("smartrecruiters.com")
            and has_job_detail_after_segment(segments, {"job"})
        )

    return False


def is_company_career_url(url: str) -> bool:
    hostname = get_hostname(url)

    if not hostname:
        return False

    source = identify_job_source(url)

    if source != "company_careers":
        return False

    segments = get_path_segments(url)

    if len(segments) < 2:
        return False

    if not has_job_detail_after_segment(segments):
        return False

    # Avoid accepting common search, listing and landing pages.
    last_segment = segments[-1]

    if last_segment in {
        "search",
        "all",
        "list",
        "openings",
        "careers",
        "jobs",
        "positions",
    }:
        return False

    return True


def is_job_listing_url(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False

    if not get_hostname(url):
        return False

    return (
        is_known_job_board_url(url)
        or is_company_career_url(url)
    )


def get_url_rejection_reason(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        return "missing_url"

    hostname = get_hostname(url)

    if not hostname:
        return "invalid_or_unsupported_url"

    source = identify_job_source(url)

    if source == "company_careers":
        segments = get_path_segments(url)

        if not segments:
            return "missing_path"

        if not has_job_detail_after_segment(segments):
            return "no_job_detail_path"

        return "unsupported_company_career_pattern"

    if source == "indeed":
        query = dict(parse_qsl(urlsplit(url).query))
        if not query.get("jk"):
            return "missing_indeed_job_key"

    if source == "linkedin":
        return "not_an_individual_linkedin_job_posting"

    if source == "naukri":
        return "not_a_supported_naukri_job_detail_url"

    if source == "wellfound":
        return "not_an_individual_wellfound_job_posting"

    if source == "instahyre":
        return "not_an_individual_instahyre_job_posting"

    return f"unsupported_{source}_job_url_pattern"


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
            return datetime.strptime(value, date_format).date()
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

    normalized = re.sub(r"\s+", " ", text.strip())

    relative_match = re.search(
        r"\b(?:posted|published|listed)\s+"
        r"(?:about\s+|over\s+)?"
        r"(?P<count>\d+)\s+"
        r"(?P<unit>minute|hour|day|week|month)s?\s+ago\b",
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
        elif unit == "month":
            days = count * 30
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
        return parse_posted_date(explicit_match.group("date"))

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
        published_date = parse_posted_date(result.get(field))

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
            published_date = parse_posted_date(metadata.get(field))

            if published_date:
                return published_date, f"metadata.{field}"

    snippet = result.get("content") or ""

    published_date = parse_relative_posting_date(snippet)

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

    # Prioritize individual job-posting pages.
    for role in roles:
        safe_role = role.replace('"', " ").strip()

        if not safe_role:
            continue

        for location in locations:
            safe_location = location.replace('"', " ").strip()

            if not safe_location:
                continue

            queries.extend([
                (
                    f'"{safe_role}" "{safe_location}" '
                    '"apply now" "job description"'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    '("job opening" OR "job posting")'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    f'{PLATFORM_QUERY_TARGETS["naukri"]}'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    f'{PLATFORM_QUERY_TARGETS["indeed"]}'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    f'{PLATFORM_QUERY_TARGETS["wellfound"]}'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    f'{PLATFORM_QUERY_TARGETS["instahyre"]}'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    f'{PLATFORM_QUERY_TARGETS["linkedin"]}'
                ),
                (
                    f'"{safe_role}" "{safe_location}" '
                    f'{PLATFORM_QUERY_TARGETS["company_careers"]}'
                ),
            ])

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


def build_fallback_queries(profile: dict) -> list[str]:
    roles = profile.get("target_roles") or []
    locations = profile.get("preferred_locations") or []

    if isinstance(roles, str):
        roles = [roles]

    if isinstance(locations, str):
        locations = [locations]

    if not locations:
        locations = ["India"]

    queries = []

    for role in roles:
        role = str(role).replace('"', " ").strip()

        if not role:
            continue

        for location in locations:
            location = str(location).replace('"', " ").strip()

            if not location:
                continue

            queries.extend([
                f'site:linkedin.com/jobs/view "{role}" "{location}"',
                f'site:naukri.com/job-listings "{role}" "{location}"',
                f'site:indeed.co.in/viewjob "{role}" "{location}"',
                f'site:wellfound.com/jobs "{role}" "{location}"',
                f'site:instahyre.com/job "{role}" "{location}"',
                (
                    f'"{role}" "{location}" '
                    '("careers" OR "job opening") '
                    '("apply" OR "job description")'
                ),
            ])

            if len(queries) >= MAX_FALLBACK_QUERIES:
                break

        if len(queries) >= MAX_FALLBACK_QUERIES:
            break

    return list(dict.fromkeys(queries))[:MAX_FALLBACK_QUERIES]


# =========================================================
# SEARXNG SEARCH
# =========================================================

async def search_searxng(
    client: httpx.AsyncClient,
    query: str,
    semaphore: asyncio.Semaphore,
    engines: str | None = None,
) -> dict:
    async with semaphore:
        try:
            params = {
                "q": query,
                "format": "json",
                "categories": "general",
                "language": "en",
                "safesearch": 0,
            }

            if engines:
                params["engines"] = engines

            response = await client.get(
                f"{SEARXNG_URL}/search",
                params=params,
            )

            response.raise_for_status()

            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError("SearXNG returned an invalid response.")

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

            return {
                "success": True,
                "query": query,
                "results": results,
                "number_of_results": payload.get("number_of_results"),
                "result_engines": sorted(result_engines),
                "unresponsive_engines": unresponsive_engines,
                "error": None,
                "search_mode": "engine_specific" if engines else "normal",
            }

        except httpx.TimeoutException:
            logger.warning("SearXNG search timed out: %s", query)

            return {
                "success": False,
                "query": query,
                "results": [],
                "number_of_results": None,
                "result_engines": [],
                "unresponsive_engines": [],
                "error": "Search request timed out.",
                "search_mode": "engine_specific" if engines else "normal",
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
                "error": f"SearXNG returned HTTP {exc.response.status_code}.",
                "search_mode": "engine_specific" if engines else "normal",
            }

        except (httpx.HTTPError, ValueError) as exc:
            logger.exception("SearXNG request failed: %s", query)

            return {
                "success": False,
                "query": query,
                "results": [],
                "number_of_results": None,
                "result_engines": [],
                "unresponsive_engines": [],
                "error": str(exc),
                "search_mode": "engine_specific" if engines else "normal",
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

    return {
        "title": title.strip(),
        "company": extract_company_name(result),
        "location": extract_location(result),
        "description": description.strip(),
        "url": normalized_url,
        "source": identify_job_source(url),
        "posted_at": posted_date.isoformat() if posted_date else None,
        "date_status": "verified" if posted_date else "unverified",
        "date_source": date_source,
        "discovered_at": datetime.now(timezone.utc).isoformat(),
    }


# =========================================================
# DIAGNOSTICS HELPERS
# =========================================================

def extract_engine_name(engine: Any) -> str | None:
    if isinstance(engine, str):
        return engine.strip() or None

    if isinstance(engine, dict):
        name = engine.get("name") or engine.get("engine")

        if isinstance(name, str):
            return name.strip() or None

    if isinstance(engine, (list, tuple)) and engine:
        return extract_engine_name(engine[0])

    return None


def add_rejected_result(
    rejected_results: list,
    rejection_reasons: dict,
    result: Any,
    reason: str,
    query: str,
) -> None:
    rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1

    if len(rejected_results) >= MAX_REJECTED_DIAGNOSTICS:
        return

    if not isinstance(result, dict):
        rejected_results.append({
            "title": None,
            "url": None,
            "source": "unknown",
            "reason": reason,
            "query": query,
        })
        return

    url = result.get("url")

    rejected_results.append({
        "title": result.get("title"),
        "url": url if isinstance(url, str) else None,
        "source": identify_job_source(url) if isinstance(url, str) else "unknown",
        "reason": reason,
        "query": query,
    })


def collect_engine_diagnostics(
    search_response: dict,
    responsive_engines: set,
    unresponsive_engines: set,
) -> None:
    for engine in search_response.get("result_engines", []):
        name = extract_engine_name(engine)

        if name:
            responsive_engines.add(name)

    for engine in search_response.get("unresponsive_engines", []):
        name = extract_engine_name(engine)

        if name:
            unresponsive_engines.add(name)


# =========================================================
# RESULT PROCESSING
# =========================================================

def process_search_responses(
    search_responses: list[dict],
    posted_after: date,
    posted_before: date,
    results_by_url: dict,
    diagnostics: dict,
) -> None:
    for search_response in search_responses:
        if not search_response["success"]:
            diagnostics["failed_queries"].append({
                "query": search_response["query"],
                "error": search_response["error"],
                "search_mode": search_response.get("search_mode"),
            })

            diagnostics["query_diagnostics"].append({
                "query": search_response["query"],
                "success": False,
                "raw_results": 0,
                "job_listing_urls": 0,
                "accepted": 0,
                "search_mode": search_response.get("search_mode"),
            })
            continue

        diagnostics["queries_succeeded"] += 1

        raw_results = search_response["results"][:MAX_RESULTS_PER_QUERY]
        diagnostics["raw_results_found"] += len(raw_results)

        collect_engine_diagnostics(
            search_response,
            diagnostics["responsive_engines"],
            diagnostics["unresponsive_engines"],
        )

        query_job_urls = 0
        query_accepted = 0

        for raw_result in raw_results:
            if not isinstance(raw_result, dict):
                diagnostics["invalid_structure_results"] += 1

                add_rejected_result(
                    diagnostics["rejected_results"],
                    diagnostics["rejection_reasons"],
                    raw_result,
                    "invalid_result_structure",
                    search_response["query"],
                )
                continue

            url = raw_result.get("url")

            if not isinstance(url, str) or not url.strip():
                diagnostics["missing_url_results"] += 1

                add_rejected_result(
                    diagnostics["rejected_results"],
                    diagnostics["rejection_reasons"],
                    raw_result,
                    "missing_url",
                    search_response["query"],
                )
                continue

            if not is_job_listing_url(url):
                diagnostics["non_job_results"] += 1

                reason = get_url_rejection_reason(url)

                add_rejected_result(
                    diagnostics["rejected_results"],
                    diagnostics["rejection_reasons"],
                    raw_result,
                    reason,
                    search_response["query"],
                )
                continue

            query_job_urls += 1

            title = raw_result.get("title")

            if not isinstance(title, str) or not title.strip():
                diagnostics["missing_title_results"] += 1

                add_rejected_result(
                    diagnostics["rejected_results"],
                    diagnostics["rejection_reasons"],
                    raw_result,
                    "missing_title",
                    search_response["query"],
                )
                continue

            job = normalize_result(raw_result)

            if not job:
                diagnostics["invalid_structure_results"] += 1

                add_rejected_result(
                    diagnostics["rejected_results"],
                    diagnostics["rejection_reasons"],
                    raw_result,
                    "normalization_failed",
                    search_response["query"],
                )
                continue

            normalized_url = job["url"]
            source = job["source"]

            if source == "linkedin":
                diagnostics["linkedin_domain_results"] += 1
                diagnostics["linkedin_job_urls_found"] += 1
                diagnostics["linkedin_results_found"] += 1

            if normalized_url in results_by_url:
                diagnostics["duplicate_results"] += 1
                continue

            posted_at = parse_posted_date(job["posted_at"])

            if posted_at is None:
                job["date_status"] = "unverified"
                diagnostics["unverified_date_results"] += 1

            elif not (posted_after <= posted_at <= posted_before):
                diagnostics["outside_date_range"] += 1

                add_rejected_result(
                    diagnostics["rejected_results"],
                    diagnostics["rejection_reasons"],
                    raw_result,
                    "verified_publication_date_outside_requested_range",
                    search_response["query"],
                )
                continue

            else:
                job["date_status"] = "verified"
                diagnostics["verified_date_matches"] += 1

            results_by_url[normalized_url] = job

            diagnostics["accepted_by_source"][source] = (
                diagnostics["accepted_by_source"].get(source, 0) + 1
            )

            query_accepted += 1

        diagnostics["query_diagnostics"].append({
            "query": search_response["query"],
            "success": True,
            "raw_results": len(raw_results),
            "job_listing_urls": query_job_urls,
            "accepted": query_accepted,
            "number_of_results": search_response.get("number_of_results"),
            "search_mode": search_response.get("search_mode"),
            "responsive_engines": search_response.get("result_engines", []),
        })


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

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_SEARCHES)

    diagnostics = {
        "queries_attempted": 0,
        "queries_succeeded": 0,
        "queries_failed": 0,
        "raw_results_found": 0,
        "linkedin_domain_results": 0,
        "linkedin_job_urls_found": 0,
        "linkedin_results_found": 0,
        "jobs_returned": 0,
        "accepted_by_source": {},
        "verified_date_matches": 0,
        "unverified_date_results": 0,
        "missing_publication_dates": 0,
        "outside_date_range": 0,
        "missing_url_results": 0,
        "non_job_results": 0,
        "non_linkedin_results": 0,
        "non_job_linkedin_results": 0,
        "missing_title_results": 0,
        "invalid_structure_results": 0,
        "duplicate_results": 0,
        "invalid_results": 0,
        "responsive_engines": set(),
        "unresponsive_engines": set(),
        "failed_queries": [],
        "query_diagnostics": [],
        "rejected_results": [],
        "rejected_results_count": 0,
        "rejection_reasons": {},
        "fallback_searches_attempted": 0,
        "fallback_searches_succeeded": 0,
    }

    results_by_url = {}
    fallback_searches_used = False

    async with httpx.AsyncClient(
        timeout=SEARCH_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:

        # -------------------------------------------------
        # Primary targeted searches
        # -------------------------------------------------

        diagnostics["queries_attempted"] += len(queries)

        primary_responses = await asyncio.gather(*[
            search_searxng(client, query, semaphore)
            for query in queries
        ])

        process_search_responses(
            primary_responses,
            posted_after,
            posted_before,
            results_by_url,
            diagnostics,
        )

        # -------------------------------------------------
        # Fallback strategy
        #
        # If primary queries returned no valid jobs, use
        # targeted Bing-only searches. This avoids relying
        # on engines currently timing out or rate-limiting.
        # -------------------------------------------------

        if not results_by_url:
            fallback_searches_used = True
            fallback_queries = build_fallback_queries(profile)

            diagnostics["fallback_searches_attempted"] = len(
                fallback_queries
            )
            diagnostics["queries_attempted"] += len(fallback_queries)

            fallback_responses = await asyncio.gather(*[
                search_searxng(
                    client,
                    query,
                    semaphore,
                    engines="bing",
                )
                for query in fallback_queries
            ])

            before_success = diagnostics["queries_succeeded"]

            process_search_responses(
                fallback_responses,
                posted_after,
                posted_before,
                results_by_url,
                diagnostics,
            )

            diagnostics["fallback_searches_succeeded"] = (
                diagnostics["queries_succeeded"] - before_success
            )

    # -----------------------------------------------------
    # Final diagnostics
    # -----------------------------------------------------

    diagnostics["queries_failed"] = len(diagnostics["failed_queries"])
    diagnostics["missing_publication_dates"] = (
        diagnostics["unverified_date_results"]
    )

    diagnostics["non_linkedin_results"] = (
        diagnostics["non_job_results"]
    )

    diagnostics["invalid_results"] = (
        diagnostics["missing_url_results"]
        + diagnostics["non_job_results"]
        + diagnostics["missing_title_results"]
        + diagnostics["invalid_structure_results"]
        + diagnostics["outside_date_range"]
    )

    diagnostics["rejected_results_count"] = sum(
        diagnostics["rejection_reasons"].values()
    )

    diagnostics["responsive_engines"] = sorted(
        diagnostics["responsive_engines"]
    )

    diagnostics["unresponsive_engines"] = sorted(
        diagnostics["unresponsive_engines"]
    )

    successful_queries = diagnostics["queries_succeeded"]

    if successful_queries == 0:
        raise HTTPException(
            status_code=502,
            detail={
                "message": (
                    "Job discovery is temporarily unavailable. "
                    "All search requests failed."
                ),
                "failed_queries": diagnostics["failed_queries"],
                "diagnostics": diagnostics,
            },
        )

    # -----------------------------------------------------
    # Sort jobs
    # -----------------------------------------------------

    jobs = list(results_by_url.values())

    verified_jobs = [
        job for job in jobs
        if job["date_status"] == "verified"
    ]

    unverified_jobs = [
        job for job in jobs
        if job["date_status"] == "unverified"
    ]

    verified_jobs.sort(
        key=lambda job: job["posted_at"],
        reverse=True,
    )

    jobs = verified_jobs + unverified_jobs

    diagnostics["jobs_returned"] = len(jobs)

    # -----------------------------------------------------
    # Warnings
    # -----------------------------------------------------

    warnings = []

    if diagnostics["queries_failed"]:
        warnings.append(
            "Some search queries failed. Results may be incomplete."
        )

    if diagnostics["unresponsive_engines"]:
        warnings.append(
            "Some SearXNG search engines did not respond. "
            "Results may be incomplete."
        )

    if fallback_searches_used:
        warnings.append(
            "The primary search returned no valid job postings. "
            "A targeted Bing fallback search was attempted."
        )

    if not jobs and diagnostics["raw_results_found"]:
        warnings.append(
            "Search results were found, but none passed job URL "
            "validation. Review rejected_results and rejection_reasons."
        )

    if diagnostics["unverified_date_results"]:
        warnings.append(
            "Some jobs did not include a verifiable publication date. "
            "They are included but are not confirmed to fall within "
            "your selected date range."
        )

    if diagnostics["outside_date_range"]:
        warnings.append(
            "Some results with verified publication dates were "
            "excluded because they fell outside your selected range."
        )

    # -----------------------------------------------------
    # Logging
    # -----------------------------------------------------

    logger.info(
        (
            "JobPilot discovery: attempted=%s succeeded=%s failed=%s "
            "raw=%s returned=%s sources=%s rejected=%s "
            "fallback=%s engines=%s"
        ),
        diagnostics["queries_attempted"],
        diagnostics["queries_succeeded"],
        diagnostics["queries_failed"],
        diagnostics["raw_results_found"],
        len(jobs),
        diagnostics["accepted_by_source"],
        diagnostics["rejection_reasons"],
        fallback_searches_used,
        diagnostics["responsive_engines"],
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
        "verified_date_matches": diagnostics["verified_date_matches"],
        "unverified_date_results": diagnostics["unverified_date_results"],
        "connectivity_probe": None,
        "diagnostics": diagnostics,
        "warnings": warnings,
    }
