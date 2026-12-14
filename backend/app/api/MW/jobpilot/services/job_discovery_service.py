import asyncio
import json
import logging
import os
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
ATS_TIMEOUT = 15.0

MAX_RESULTS_PER_QUERY = 30
MAX_QUERIES = 24
MAX_FALLBACK_QUERIES = 24
MAX_CONCURRENT_SEARCHES = 3
MAX_REJECTED_DIAGNOSTICS = 100
MAX_RAW_SAMPLES = 40
MAX_ATS_BOARDS = 15
MAX_ATS_JOBS_PER_BOARD = 300
ATS_BOARD_FETCH_CONCURRENCY = 3

# Optional JSON environment variable:
# JOBPILOT_ATS_BOARDS='{"greenhouse":["company-a"],"lever":["company-b"],"ashby":["company-c"]}'
ATS_BOARD_REGISTRY_ENV = "JOBPILOT_ATS_BOARDS"
ATS_BOARD_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,120}$")

USER_AGENT = "Mozilla/5.0 (compatible; JobPilot/2.0)"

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
    "workday": ["myworkdayjobs.com"],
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

ATS_HOSTS = {
    "greenhouse": {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
    },
    "lever": {"jobs.lever.co"},
    "ashby": {"jobs.ashbyhq.com"},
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

        if parsed.scheme.lower() not in {"http", "https"}:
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

    return "unclassified"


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

    return any(
        segment in allowed_segments and index + 1 < len(segments)
        for index, segment in enumerate(segments)
    )


# =========================================================
# STRICT JOB URL VALIDATION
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

    if source == "linkedin":
        return bool(
            re.search(r"/jobs/view/\d+", path)
            or re.fullmatch(r"/jobs/view/[^/]+", path)
        )

    if source == "naukri":
        return bool(
            re.search(r"/job-listings?[-/]", path)
            or re.search(r"/jobs?/[^/]+", path)
            or re.search(r"/[^/]+-jobs-in-[^/]+", path)
        )

    if source == "indeed":
        return "viewjob" in path and bool(query.get("jk"))

    if source == "wellfound":
        return (
            path.startswith("/jobs/")
            and len(segments) >= 2
            and segments[-1] != "search"
        ) or (
            path.startswith("/role/")
            and len(segments) >= 2
        )

    if source == "instahyre":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "opportunity", "opportunities"},
        )

    if source == "foundit":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "job-detail", "job-details"},
        )

    if source == "glassdoor":
        return "/job-listing/" in path or has_job_detail_after_segment(
            segments,
            {"job", "jobs"},
        )

    if source == "cutshort":
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "role"},
        )

    if source in {"hirist", "iimjobs"}:
        return has_job_detail_after_segment(
            segments,
            {"j", "job", "jobs"},
        ) or bool(re.search(r"/job-[^/]+", path))

    if source in {"shine", "timesjobs"}:
        return has_job_detail_after_segment(
            segments,
            {"job", "jobs", "job-detail"},
        )

    if source == "greenhouse":
        return (
            hostname in ATS_HOSTS["greenhouse"]
            and has_job_detail_after_segment(segments, {"jobs"})
        )

    if source == "lever":
        return hostname == "jobs.lever.co" and len(segments) >= 2

    if source == "ashby":
        return hostname == "jobs.ashbyhq.com" and len(segments) >= 2

    if source == "workday":
        return (
            hostname.endswith("myworkdayjobs.com")
            and has_job_detail_after_segment(segments, {"job"})
        )

    if source == "smartrecruiters":
        return has_job_detail_after_segment(segments, {"job"})

    return False


def is_company_career_url(url: str) -> bool:
    hostname = get_hostname(url)

    if not hostname or identify_job_source(url) != "unclassified":
        return False

    segments = get_path_segments(url)

    if len(segments) < 2:
        return False

    if not has_job_detail_after_segment(segments):
        return False

    blocked = {
        "search",
        "all",
        "list",
        "openings",
        "careers",
        "jobs",
        "positions",
    }

    return segments[-1] not in blocked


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

    if not get_hostname(url):
        return "invalid_or_unsupported_url"

    source = identify_job_source(url)

    if source == "unclassified":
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

    return f"unsupported_{source}_job_url_pattern"


def normalize_url(url: str) -> str:
    if not is_job_listing_url(url):
        raise ValueError("Invalid job listing URL.")

    parsed = urlsplit(url.strip())

    query = [
        (key, value)
        for key, value in parse_qsl(
            parsed.query,
            keep_blank_values=True,
        )
        if key.lower() not in TRACKING_PARAMETERS
    ]

    return urlunsplit((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        parsed.path.rstrip("/"),
        urlencode(query),
        "",
    ))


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

    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
    ):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue

    return None


def parse_relative_posting_date(
    text: str,
    reference_date: date | None = None,
) -> date | None:
    if not isinstance(text, str):
        return None

    reference_date = reference_date or datetime.now(
        timezone.utc
    ).date()

    text = re.sub(r"\s+", " ", text.strip())

    match = re.search(
        r"\b(?:posted|published|listed)\s+"
        r"(?:about\s+|over\s+)?"
        r"(?P<count>\d+)\s+"
        r"(?P<unit>minute|hour|day|week|month)s?\s+ago\b",
        text,
        re.I,
    )

    if match:
        count = int(match.group("count"))
        unit = match.group("unit").lower()

        days = {
            "minute": 0,
            "hour": 0,
            "day": count,
            "week": count * 7,
            "month": count * 30,
        }[unit]

        return reference_date - timedelta(days=days)

    if re.search(r"\bposted\s+yesterday\b", text, re.I):
        return reference_date - timedelta(days=1)

    if re.search(r"\bposted\s+today\b", text, re.I):
        return reference_date

    match = re.search(
        r"\b(?:posted|published|listed)\s+(?:on\s+)?"
        r"(?P<date>\d{4}-\d{1,2}-\d{1,2}|"
        r"[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})",
        text,
        re.I,
    )

    return (
        parse_posted_date(match.group("date"))
        if match
        else None
    )


def extract_posted_date(
    result: dict,
) -> tuple[date | None, str | None]:
    fields = (
        "publishedDate",
        "published_date",
        "publication_date",
        "datePublished",
        "date_published",
        "publishedAt",
    )

    for field in fields:
        parsed = parse_posted_date(result.get(field))

        if parsed:
            return parsed, field

    metadata = result.get("metadata")

    if isinstance(metadata, dict):
        for field in fields + ("date",):
            parsed = parse_posted_date(metadata.get(field))

            if parsed:
                return parsed, f"metadata.{field}"

    parsed = parse_relative_posting_date(
        result.get("content") or ""
    )

    if parsed:
        return parsed, "search_snippet"

    return None, None


# =========================================================
# CAREER PROFILE NORMALIZATION
# =========================================================

def profile_values(profile: dict, key: str) -> list[str]:
    values = profile.get(key) or []

    if isinstance(values, str):
        values = [values]

    return list(dict.fromkeys(
        str(value).strip()
        for value in values
        if str(value).strip()
    ))


def safe_query_value(value: str) -> str:
    return re.sub(r'["\n\r]+', " ", value).strip()


# =========================================================
# QUERY GENERATION
# =========================================================

def _profile_role_location_pairs(
    profile: dict,
) -> list[tuple[str, str]]:
    roles = profile_values(profile, "target_roles")

    preferred_locations = profile_values(
        profile,
        "preferred_locations",
    )

    work_modes = {
        value.casefold()
        for value in profile_values(profile, "work_modes")
    }

    if not roles:
        raise HTTPException(
            status_code=409,
            detail=(
                "Add target roles to your Career Profile "
                "before discovering jobs."
            ),
        )

    if not preferred_locations:
        raise HTTPException(
            status_code=409,
            detail=(
                "Add preferred locations to your Career Profile "
                "before discovering jobs."
            ),
        )

    location_terms = []

    for location in preferred_locations:
        normalized = location.casefold()

        if "bengaluru" in normalized or "bangalore" in normalized:
            location_terms.extend([
                "Bengaluru",
                "Bangalore",
            ])

        elif "chennai" in normalized:
            location_terms.append("Chennai")

        elif normalized not in {"remote", "india"}:
            location_terms.append(
                safe_query_value(location)
            )

    if "remote" in work_modes:
        location_terms.append("Remote")

    location_terms = list(dict.fromkeys(
        value for value in location_terms if value
    ))

    if not location_terms:
        raise HTTPException(
            status_code=409,
            detail=(
                "No valid search locations were found "
                "in your Career Profile."
            ),
        )

    # Keep the OR expression unquoted when inserting it into
    # search queries. Quoting the entire expression would make
    # the search engine interpret it as a phrase.
    location_query = "(" + " OR ".join(
        f'"{location}"'
        for location in location_terms
    ) + ")"

    return [
        (
            safe_query_value(role),
            location_query,
        )
        for role in roles
    ]


def build_search_queries(profile: dict) -> list[str]:
    if not isinstance(profile, dict):
        raise HTTPException(
            status_code=409,
            detail="Career Profile is incomplete.",
        )

    combinations = _profile_role_location_pairs(profile)

    # Three core ATS queries per role. This gives each role
    # coverage across Ashby, Lever and Greenhouse.
    strategies = [
        lambda role, location:
            f'site:jobs.ashbyhq.com "{role}" {location}',

        lambda role, location:
            f'site:jobs.lever.co "{role}" {location}',

        lambda role, location:
            f'site:boards.greenhouse.io "{role}" {location}',
    ]

    queries = []

    for role, location in combinations:
        for strategy in strategies:
            queries.append(strategy(role, location))

            if len(queries) >= MAX_QUERIES:
                return list(dict.fromkeys(queries))[:MAX_QUERIES]

    return list(dict.fromkeys(queries))[:MAX_QUERIES]


def build_fallback_queries(profile: dict) -> list[str]:
    if not isinstance(profile, dict):
        return []

    combinations = _profile_role_location_pairs(profile)

    # Three fallback strategies per role. With eight target roles,
    # this produces 24 queries and covers every role.
    strategies = [
        lambda role, location:
            f'site:naukri.com "{role}" {location}',

        lambda role, location:
            f'site:linkedin.com/jobs/view "{role}" {location}',

        lambda role, location:
            f'"{role}" {location} jobs hiring apply India',
    ]

    queries = []

    for role, location in combinations:
        for strategy in strategies:
            queries.append(strategy(role, location))

            if len(queries) >= MAX_FALLBACK_QUERIES:
                return list(dict.fromkeys(queries))[
                    :MAX_FALLBACK_QUERIES
                ]

    return list(dict.fromkeys(queries))[:MAX_FALLBACK_QUERIES]


# =========================================================
# SEARXNG
# =========================================================

async def search_searxng(
    client: httpx.AsyncClient,
    query: str,
    semaphore: asyncio.Semaphore,
    engines: str | None = None,
) -> dict:
    async with semaphore:
        mode = "engine_specific" if engines else "normal"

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
                raise ValueError("Invalid SearXNG response.")

            results = payload.get("results", [])

            if not isinstance(results, list):
                raise ValueError(
                    "Invalid SearXNG results collection."
                )

            engines_found = sorted({
                str(item.get("engine"))
                for item in results
                if isinstance(item, dict) and item.get("engine")
            })

            unresponsive = payload.get(
                "unresponsive_engines",
                [],
            )

            return {
                "success": True,
                "query": query,
                "results": results,
                "number_of_results": payload.get(
                    "number_of_results"
                ),
                "result_engines": engines_found,
                "unresponsive_engines": (
                    unresponsive
                    if isinstance(unresponsive, list)
                    else []
                ),
                "error": None,
                "search_mode": mode,
                "requested_engine": engines,
            }

        except httpx.TimeoutException:
            error = "Search request timed out."

        except httpx.HTTPStatusError as exc:
            error = (
                f"SearXNG returned HTTP "
                f"{exc.response.status_code}."
            )

        except (httpx.HTTPError, ValueError) as exc:
            error = str(exc)

        logger.warning(
            "SearXNG failed: query=%s engine=%s error=%s",
            query,
            engines,
            error,
        )

        return {
            "success": False,
            "query": query,
            "results": [],
            "number_of_results": None,
            "result_engines": [],
            "unresponsive_engines": [],
            "error": error,
            "search_mode": mode,
            "requested_engine": engines,
        }


# =========================================================
# ATS BOARD DISCOVERY
# =========================================================

def extract_ats_board(url: str) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()

        parts = [
            part
            for part in parsed.path.split("/")
            if part
        ]

        if host in ATS_HOSTS["greenhouse"]:
            # Standard:
            # /{board_token}/jobs/{job_id}
            #
            # Alternative:
            # /jobs/{board_token}/{job_id}
            if parts:
                token = (
                    parts[1]
                    if len(parts) >= 2 and parts[0] == "jobs"
                    else parts[0]
                )

                if ATS_BOARD_TOKEN_PATTERN.fullmatch(token):
                    return "greenhouse", token

        if host == "jobs.lever.co" and parts:
            token = parts[0]

            if ATS_BOARD_TOKEN_PATTERN.fullmatch(token):
                return "lever", token

        if host == "jobs.ashbyhq.com" and parts:
            token = parts[0]

            if ATS_BOARD_TOKEN_PATTERN.fullmatch(token):
                return "ashby", token

    except (ValueError, TypeError):
        return None

    return None


def load_configured_ats_boards() -> tuple[
    set[tuple[str, str]],
    list[str],
]:
    """
    Read explicitly configured public ATS board identifiers.

    Example:
    JOBPILOT_ATS_BOARDS='{
        "greenhouse": ["company-a"],
        "lever": ["company-b"],
        "ashby": ["company-c"]
    }'

    This deliberately does not guess board names or crawl
    company websites.
    """
    raw = os.getenv(
        ATS_BOARD_REGISTRY_ENV,
        "",
    ).strip()

    if not raw:
        return set(), []

    try:
        payload = json.loads(raw)

    except json.JSONDecodeError as exc:
        return set(), [
            f"{ATS_BOARD_REGISTRY_ENV} is not valid JSON: {exc}"
        ]

    if not isinstance(payload, dict):
        return set(), [
            f"{ATS_BOARD_REGISTRY_ENV} must be a JSON object."
        ]

    boards: set[tuple[str, str]] = set()
    errors: list[str] = []

    supported = {
        "greenhouse",
        "lever",
        "ashby",
    }

    for provider, tokens in payload.items():
        provider = str(provider).strip().lower()

        if provider not in supported:
            errors.append(
                f"Unsupported ATS provider in registry: {provider}"
            )
            continue

        if isinstance(tokens, str):
            tokens = [tokens]

        if not isinstance(tokens, list):
            errors.append(
                f"Board list for {provider} must be an array."
            )
            continue

        for token in tokens:
            if not isinstance(token, str):
                continue

            token = token.strip()

            if not ATS_BOARD_TOKEN_PATTERN.fullmatch(token):
                errors.append(
                    f"Ignored invalid {provider} board token: "
                    f"{token[:80]}"
                )
                continue

            boards.add((provider, token))

    return boards, errors


# =========================================================
# PROFILE MATCHING
# =========================================================

def job_matches_profile(
    title: str,
    location: str,
    profile: dict,
) -> bool:
    if not isinstance(title, str) or not title.strip():
        return False

    if not isinstance(profile, dict):
        return False

    roles = profile_values(
        profile,
        "target_roles",
    )

    preferred_locations = profile_values(
        profile,
        "preferred_locations",
    )

    work_modes = {
        value.casefold()
        for value in profile_values(profile, "work_modes")
    }

    if not roles or not preferred_locations:
        return False

    title_lower = title.casefold()
    location_lower = (location or "").casefold().strip()

    if not location_lower:
        return False

    # -----------------------------------------------------
    # ROLE MATCHING
    # -----------------------------------------------------

    role_patterns = [
        r"\bfull[\s-]?stack\b",
        r"\bfullstack\b",
        r"\bback[\s-]?end\b",
        r"\bbackend\b",
        r"\bpython\b",
        r"\bfastapi\b",
        r"\bgen[\s-]?ai\b",
        r"\bgenerative\s+ai\b",
        r"\bllm\b",
        r"\bai\s+application\b",
        r"\bai\s+(?:software\s+)?engineer\b",
        r"\bnode\.?js\b",
        r"\bnodejs\b",
    ]

    generic_terms = {
        "engineer",
        "developer",
        "software",
        "application",
        "senior",
        "junior",
        "lead",
        "principal",
        "full",
        "stack",
    }

    role_match = False

    for role in roles:
        normalized_role = role.casefold().strip()

        matching_patterns = [
            pattern
            for pattern in role_patterns
            if re.search(pattern, normalized_role)
        ]

        if matching_patterns:
            if any(
                re.search(pattern, title_lower)
                for pattern in matching_patterns
            ):
                role_match = True
                break

            continue

        # Fallback for custom roles not covered by known patterns.
        meaningful_terms = [
            token
            for token in re.findall(
                r"[a-zA-Z0-9.+#]+",
                normalized_role,
            )
            if len(token) > 2
            and token not in generic_terms
        ]

        if any(
            re.search(
                rf"(?<![a-zA-Z0-9])"
                rf"{re.escape(token)}"
                rf"(?![a-zA-Z0-9])",
                title_lower,
            )
            for token in meaningful_terms
        ):
            role_match = True
            break

    if not role_match:
        return False

    # -----------------------------------------------------
    # REMOTE LOCATION MATCHING
    # -----------------------------------------------------

    remote_allowed = "remote" in work_modes

    is_remote = any(
        term in location_lower
        for term in (
            "remote",
            "work from home",
            "distributed",
        )
    )

    if is_remote:
        if not remote_allowed:
            return False

        foreign_remote_locations = [
            "united states",
            "usa",
            "u.s.",
            "canada",
            "united kingdom",
            "uk",
            "europe",
            "australia",
            "singapore",
            "germany",
            "france",
            "netherlands",
            "ireland",
            "poland",
            "switzerland",
            "north america",
            "south america",
            "emea",
        ]

        if any(
            country in location_lower
            for country in foreign_remote_locations
        ):
            return False

        accepted_remote_locations = [
            "india",
            "worldwide",
            "global",
            "anywhere",
            "remote",
            "work from home",
            "distributed",
        ]

        return any(
            value in location_lower
            for value in accepted_remote_locations
        )

    # -----------------------------------------------------
    # PHYSICAL LOCATION MATCHING
    # -----------------------------------------------------

    accepted_locations = []

    for location_value in preferred_locations:
        normalized = location_value.casefold()

        if (
            "bengaluru" in normalized
            or "bangalore" in normalized
        ):
            accepted_locations.extend([
                "bengaluru",
                "bangalore",
            ])

        elif "chennai" in normalized:
            accepted_locations.append("chennai")

        elif normalized not in {"remote", "india"}:
            accepted_locations.append(normalized)

    return any(
        value in location_lower
        for value in accepted_locations
    )


# =========================================================
# ATS API FETCHING
# =========================================================

async def fetch_ats_board(
    client: httpx.AsyncClient,
    provider: str,
    board: str,
) -> list[dict]:
    try:
        if provider == "greenhouse":
            url = (
                "https://boards-api.greenhouse.io/v1/boards/"
                f"{board}/jobs"
            )

            params = {
                "content": "true",
            }

        elif provider == "lever":
            url = f"https://api.lever.co/v0/postings/{board}"

            params = {
                "mode": "json",
            }

        elif provider == "ashby":
            url = (
                "https://api.ashbyhq.com/posting-api/job-board/"
                f"{board}"
            )

            params = {
                "includeCompensation": "true",
            }

        else:
            return []

        response = await client.get(
            url,
            params=params,
            timeout=ATS_TIMEOUT,
        )

        response.raise_for_status()

        data = response.json()

        if provider == "greenhouse":
            jobs = (
                data.get("jobs", [])
                if isinstance(data, dict)
                else []
            )

        elif provider == "lever":
            jobs = data if isinstance(data, list) else []

        else:
            jobs = (
                data.get("jobs", [])
                if isinstance(data, dict)
                else []
            )

        return (
            jobs[:MAX_ATS_JOBS_PER_BOARD]
            if isinstance(jobs, list)
            else []
        )

    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(
            "ATS board request failed: provider=%s board=%s error=%s",
            provider,
            board,
            exc,
        )

        return []


# =========================================================
# ATS JOB NORMALIZATION
# =========================================================

def normalize_ats_job(
    provider: str,
    item: dict,
) -> dict | None:
    """
    Normalize job records returned by Greenhouse, Lever and Ashby.
    """

    if not isinstance(item, dict):
        return None

    company = None

    # -----------------------------------------------------
    # GREENHOUSE
    # -----------------------------------------------------

    if provider == "greenhouse":
        title = item.get("title")
        url = item.get("absolute_url")

        location_data = item.get("location") or {}

        location = (
            location_data.get("name")
            if isinstance(location_data, dict)
            else location_data
        )

        company_data = (
            item.get("company_name")
            or item.get("company")
        )

        if isinstance(company_data, dict):
            company = (
                company_data.get("name")
                or company_data.get("company_name")
            )

        elif isinstance(company_data, str):
            company = company_data

        # updated_at is not a reliable original publication date.
        posted = (
            item.get("published_at")
            or item.get("first_published_at")
        )

        description = (
            item.get("content")
            or item.get("description")
            or ""
        )

    # -----------------------------------------------------
    # LEVER
    # -----------------------------------------------------

    elif provider == "lever":
        title = item.get("text")
        url = item.get("hostedUrl")

        categories = item.get("categories") or {}

        location = (
            categories.get("location")
            if isinstance(categories, dict)
            else None
        )

        company_data = (
            item.get("company")
            or item.get("companyName")
            or item.get("company_name")
        )

        if isinstance(company_data, dict):
            company = (
                company_data.get("name")
                or company_data.get("companyName")
            )

        elif isinstance(company_data, str):
            company = company_data

        posted = item.get("createdAt")

        description = (
            item.get("descriptionPlain")
            or item.get("description")
            or ""
        )

    # -----------------------------------------------------
    # ASHBY
    # -----------------------------------------------------

    elif provider == "ashby":
        title = item.get("title")

        url = (
            item.get("jobUrl")
            or item.get("applyUrl")
            or item.get("job_url")
        )

        location = (
            item.get("location")
            or item.get("locationName")
        )

        company_data = (
            item.get("companyName")
            or item.get("company")
            or item.get("company_name")
        )

        if isinstance(company_data, dict):
            company = (
                company_data.get("name")
                or company_data.get("companyName")
            )

        elif isinstance(company_data, str):
            company = company_data

        posted = (
            item.get("publishedAt")
            or item.get("published_at")
        )

        description = (
            item.get("descriptionPlain")
            or item.get("description")
            or item.get("descriptionHtml")
            or ""
        )

    else:
        return None

    # -----------------------------------------------------
    # VALIDATION
    # -----------------------------------------------------

    if not isinstance(title, str) or not title.strip():
        return None

    if not isinstance(url, str) or not url.strip():
        return None

    # Do not accept arbitrary URLs from an ATS API response.
    # The URL must belong to the expected provider and pass
    # the same individual-job URL validation as search results.
    if identify_job_source(url) != provider:
        return None

    try:
        normalized_url = normalize_url(url)

    except ValueError:
        return None

    # -----------------------------------------------------
    # NORMALIZATION
    # -----------------------------------------------------

    parsed_date = parse_posted_date(posted)

    if isinstance(description, (dict, list)):
        description = json.dumps(
            description,
            ensure_ascii=False,
        )

    normalized_description = re.sub(
        r"<[^>]+>",
        " ",
        str(description),
    )

    normalized_description = re.sub(
        r"\s+",
        " ",
        normalized_description,
    ).strip()[:5000]

    normalized_company = (
        str(company).strip()
        if company and str(company).strip()
        else None
    )

    normalized_location = (
        str(location).strip()
        if location and str(location).strip()
        else None
    )

    return {
        "title": title.strip(),
        "company": normalized_company,
        "location": normalized_location,
        "description": normalized_description,
        "url": normalized_url,
        "source": provider,
        "posted_at": (
            parsed_date.isoformat()
            if parsed_date
            else None
        ),
        "date_status": (
            "verified"
            if parsed_date
            else "unverified"
        ),
        "date_source": (
            "ats_api"
            if parsed_date
            else None
        ),
        "discovered_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# =========================================================
# ATS DISCOVERY
# =========================================================

async def discover_ats_jobs(
    client: httpx.AsyncClient,
    search_responses: list[dict],
    profile: dict,
    posted_after: date,
    posted_before: date,
) -> tuple[list[dict], dict]:
    discovered_boards: set[tuple[str, str]] = set()

    for response in search_responses:
        for result in response.get("results", []):
            if not isinstance(result, dict):
                continue

            url = result.get("url")

            if isinstance(url, str):
                board = extract_ats_board(url)

                if board:
                    discovered_boards.add(board)

    configured_boards, registry_errors = (
        load_configured_ats_boards()
    )

    boards = discovered_boards | configured_boards

    boards = set(sorted(boards)[:MAX_ATS_BOARDS])

    diagnostics = {
        "ats_boards_discovered": len(discovered_boards),
        "ats_boards_configured": len(configured_boards),
        "ats_boards_attempted": 0,
        "ats_boards_succeeded": 0,
        "ats_jobs_retrieved": 0,
        "ats_jobs_matching_profile": 0,
        "ats_registry_errors": registry_errors,
    }

    if not boards:
        return [], diagnostics

    semaphore = asyncio.Semaphore(
        ATS_BOARD_FETCH_CONCURRENCY
    )

    async def fetch_one(
        provider: str,
        board: str,
    ):
        async with semaphore:
            jobs = await fetch_ats_board(
                client,
                provider,
                board,
            )

            return provider, board, jobs

    responses = await asyncio.gather(*[
        fetch_one(provider, board)
        for provider, board in sorted(boards)
    ])

    output = []

    for provider, board, items in responses:
        diagnostics["ats_boards_attempted"] += 1

        if items:
            diagnostics["ats_boards_succeeded"] += 1

        diagnostics["ats_jobs_retrieved"] += len(items)

        for item in items:
            if not isinstance(item, dict):
                continue

            job = normalize_ats_job(
                provider,
                item,
            )

            if not job:
                continue

            if not job_matches_profile(
                job["title"],
                job.get("location") or "",
                profile,
            ):
                continue

            diagnostics["ats_jobs_matching_profile"] += 1

            # Unknown publication dates are retained but marked
            # unverified. Known dates must be within the requested range.
            posted = parse_posted_date(
                job["posted_at"]
            )

            if posted is not None and not (
                posted_after <= posted <= posted_before
            ):
                continue

            output.append(job)

    return output, diagnostics


# =========================================================
# SEARCH RESULT NORMALIZATION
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
            re.I,
        )

        if match:
            return match.group(1).strip()

    return None


def extract_location(result: dict) -> str | None:
    metadata = result.get("metadata")

    fields = (
        "location",
        "job_location",
        "work_location",
        "jobLocation",
    )

    if isinstance(metadata, dict):
        for field in fields:
            value = metadata.get(field)

            if isinstance(value, str) and value.strip():
                return value.strip()

    for field in fields:
        value = result.get(field)

        if isinstance(value, str) and value.strip():
            return value.strip()

    text = " ".join([
        str(result.get("title") or ""),
        str(result.get("content") or ""),
    ])

    patterns = [
        r"(?i)\blocation\s*:\s*([^|;\n]+)",
        r"(?i)\bbased in\s+([^|;\n]+)",
        r"(?i)\b(?:Bengaluru|Bangalore|Chennai)\b",
        r"(?i)\bremote(?:\s*[-–,]\s*India)?\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)

        if match:
            value = (
                match.group(1)
                if match.lastindex
                else match.group(0)
            )

            return value.strip(" ,.-")

    return None


def normalize_result(result: dict) -> dict | None:
    if not isinstance(result, dict):
        return None

    url = result.get("url")
    title = result.get("title")

    if not isinstance(url, str) or not is_job_listing_url(url):
        return None

    if not isinstance(title, str) or not title.strip():
        return None

    try:
        normalized_url = normalize_url(url)

    except ValueError:
        return None

    posted, date_source = extract_posted_date(result)

    description = result.get("content") or ""

    return {
        "title": title.strip(),
        "company": extract_company_name(result),
        "location": extract_location(result),
        "description": str(description).strip(),
        "url": normalized_url,
        "source": identify_job_source(url),
        "posted_at": (
            posted.isoformat()
            if posted
            else None
        ),
        "date_status": (
            "verified"
            if posted
            else "unverified"
        ),
        "date_source": date_source,
        "discovered_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# =========================================================
# DIAGNOSTICS HELPERS
# =========================================================

def add_rejected_result(
    diagnostics: dict,
    result: Any,
    reason: str,
    query: str,
) -> None:
    reasons = diagnostics["rejection_reasons"]

    reasons[reason] = reasons.get(reason, 0) + 1

    if (
        len(diagnostics["rejected_results"])
        >= MAX_REJECTED_DIAGNOSTICS
    ):
        return

    if not isinstance(result, dict):
        result = {}

    url = result.get("url")

    diagnostics["rejected_results"].append({
        "title": result.get("title"),
        "url": url if isinstance(url, str) else None,
        "source": (
            identify_job_source(url)
            if isinstance(url, str)
            else "unknown"
        ),
        "reason": reason,
        "query": query,
    })


def add_raw_sample(
    diagnostics: dict,
    result: dict,
    query: str,
) -> None:
    if (
        len(diagnostics["raw_result_samples"])
        >= MAX_RAW_SAMPLES
    ):
        return

    url = result.get("url")

    diagnostics["raw_result_samples"].append({
        "title": str(result.get("title") or "")[:250],
        "url": str(url or "")[:1000],
        "engine": result.get("engine"),
        "query": query,
        "source": (
            identify_job_source(url)
            if isinstance(url, str)
            else "unknown"
        ),
    })


def collect_engine_diagnostics(
    response: dict,
    diagnostics: dict,
) -> None:
    diagnostics["responsive_engines"].update(
        response.get("result_engines", [])
    )

    for engine in response.get("unresponsive_engines", []):
        if isinstance(engine, str):
            diagnostics["unresponsive_engines"].add(engine)

        elif isinstance(engine, dict):
            name = (
                engine.get("name")
                or engine.get("engine")
            )

            if name:
                diagnostics["unresponsive_engines"].add(
                    str(name)
                )


# =========================================================
# SEARCH RESPONSE PROCESSING
# =========================================================

def process_search_responses(
    responses: list[dict],
    posted_after: date,
    posted_before: date,
    results_by_url: dict,
    diagnostics: dict,
    profile: dict,
    is_fallback: bool = False,
) -> None:
    for response in responses:
        query = response.get("query", "")
        mode = response.get("search_mode")

        if not response.get("success"):
            diagnostics["failed_queries"].append({
                "query": query,
                "error": response.get("error"),
                "search_mode": mode,
            })

            diagnostics["query_diagnostics"].append({
                "query": query,
                "success": False,
                "raw_results": 0,
                "job_listing_urls": 0,
                "accepted": 0,
                "search_mode": mode,
                "requested_engine": response.get(
                    "requested_engine"
                ),
            })

            continue

        diagnostics["queries_succeeded"] += 1

        raw_results = response.get("results") or []

        if not isinstance(raw_results, list):
            raw_results = []

        raw = raw_results[:MAX_RESULTS_PER_QUERY]

        diagnostics["raw_results_found"] += len(raw)

        if is_fallback:
            diagnostics["fallback_engine_requests_succeeded"] += 1
            diagnostics["fallback_requests_succeeded"] += 1

            if raw:
                diagnostics["fallback_requests_with_results"] += 1

        collect_engine_diagnostics(
            response,
            diagnostics,
        )

        valid_urls = 0
        accepted = 0

        for item in raw:
            if not isinstance(item, dict):
                diagnostics["invalid_structure_results"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    "invalid_result_structure",
                    query,
                )

                continue

            add_raw_sample(
                diagnostics,
                item,
                query,
            )

            url = item.get("url")

            if not isinstance(url, str) or not url.strip():
                diagnostics["missing_url_results"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    "missing_url",
                    query,
                )

                continue

            title = item.get("title")

            if not isinstance(title, str) or not title.strip():
                diagnostics["missing_title_results"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    "missing_title",
                    query,
                )

                continue

            if not is_job_listing_url(url):
                diagnostics["non_job_results"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    get_url_rejection_reason(url),
                    query,
                )

                continue

            valid_urls += 1

            job = normalize_result(item)

            if not job:
                diagnostics["invalid_structure_results"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    "normalization_failed",
                    query,
                )

                continue

            if not job_matches_profile(
                job["title"],
                job.get("location") or "",
                profile,
            ):
                diagnostics["profile_mismatch_results"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    "profile_role_or_location_mismatch",
                    query,
                )

                continue

            normalized_url = job["url"]

            if normalized_url in results_by_url:
                diagnostics["duplicate_results"] += 1
                continue

            posted = parse_posted_date(
                job["posted_at"]
            )

            if posted is None:
                diagnostics["unverified_date_results"] += 1

            elif not (
                posted_after <= posted <= posted_before
            ):
                diagnostics["outside_date_range"] += 1

                add_rejected_result(
                    diagnostics,
                    item,
                    "verified_publication_date_outside_requested_range",
                    query,
                )

                continue

            else:
                diagnostics["verified_date_matches"] += 1

            results_by_url[normalized_url] = job

            source = job["source"]

            diagnostics["accepted_by_source"][source] = (
                diagnostics["accepted_by_source"].get(
                    source,
                    0,
                ) + 1
            )

            accepted += 1

        if is_fallback and valid_urls:
            diagnostics[
                "fallback_requests_with_valid_job_urls"
            ] += 1

        if is_fallback and accepted:
            diagnostics[
                "fallback_requests_with_relevant_jobs"
            ] += 1

        diagnostics["query_diagnostics"].append({
            "query": query,
            "success": True,
            "raw_results": len(raw),
            "job_listing_urls": valid_urls,
            "accepted": accepted,
            "number_of_results": response.get(
                "number_of_results"
            ),
            "search_mode": mode,
            "requested_engine": response.get(
                "requested_engine"
            ),
            "responsive_engines": response.get(
                "result_engines",
                [],
            ),
        })


# =========================================================
# DIAGNOSTICS INITIALIZATION
# =========================================================

def create_diagnostics() -> dict:
    return {
        "queries_attempted": 0,
        "queries_succeeded": 0,
        "queries_failed": 0,

        "profile_mismatch_results": 0,
        "raw_results_found": 0,
        "jobs_returned": 0,

        "accepted_by_source": {},

        "verified_date_matches": 0,
        "unverified_date_results": 0,
        "missing_publication_dates": 0,
        "outside_date_range": 0,

        "missing_url_results": 0,
        "non_job_results": 0,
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
        "raw_result_samples": [],

        "fallback_searches_attempted": 0,
        "fallback_searches_succeeded": 0,

        "fallback_engine_requests_attempted": 0,
        "fallback_engine_requests_succeeded": 0,

        "fallback_requests_succeeded": 0,
        "fallback_requests_with_results": 0,
        "fallback_requests_with_valid_job_urls": 0,
        "fallback_requests_with_relevant_jobs": 0,

        "ats_boards_discovered": 0,
        "ats_boards_configured": 0,
        "ats_registry_errors": [],
        "ats_boards_attempted": 0,
        "ats_boards_succeeded": 0,
        "ats_jobs_retrieved": 0,
        "ats_jobs_matching_profile": 0,
    }


def finalize_diagnostics(diagnostics: dict) -> None:
    diagnostics["queries_failed"] = len(
        diagnostics["failed_queries"]
    )

    diagnostics["missing_publication_dates"] = (
        diagnostics["unverified_date_results"]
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


# =========================================================
# DISCOVERY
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
    fallback_queries = build_fallback_queries(profile)

    semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_SEARCHES
    )

    diagnostics = create_diagnostics()
    results_by_url = {}

    async with httpx.AsyncClient(
        timeout=SEARCH_TIMEOUT,
        follow_redirects=True,
        headers={
            "User-Agent": USER_AGENT,
        },
    ) as client:

        # -------------------------------------------------
        # 1. PRIMARY MULTI-ENGINE SEARCH
        # -------------------------------------------------

        diagnostics["queries_attempted"] += len(queries)

        primary = await asyncio.gather(*[
            search_searxng(
                client,
                query,
                semaphore,
            )
            for query in queries
        ])

        # Process the actual primary responses.
        process_search_responses(
            primary,
            posted_after,
            posted_before,
            results_by_url,
            diagnostics,
            profile=profile,
            is_fallback=False,
        )

        # -------------------------------------------------
        # 2. ATS BOARD DISCOVERY
        # -------------------------------------------------

        ats_jobs, ats_diagnostics = await discover_ats_jobs(
            client,
            primary,
            profile,
            posted_after,
            posted_before,
        )

        diagnostics.update(ats_diagnostics)

        for job in ats_jobs:
            try:
                key = normalize_url(job["url"])

            except ValueError:
                key = job["url"]

            if key in results_by_url:
                diagnostics["duplicate_results"] += 1
                continue

            posted = parse_posted_date(
                job["posted_at"]
            )

            if posted is None:
                diagnostics["unverified_date_results"] += 1

            elif not (
                posted_after <= posted <= posted_before
            ):
                diagnostics["outside_date_range"] += 1
                continue

            else:
                diagnostics["verified_date_matches"] += 1

            results_by_url[key] = job

            source = job["source"]

            diagnostics["accepted_by_source"][source] = (
                diagnostics["accepted_by_source"].get(
                    source,
                    0,
                ) + 1
            )

        # -------------------------------------------------
        # 3. FALLBACK SEARCH
        # -------------------------------------------------

        # Fallback runs only when primary search and ATS
        # discovery produced no usable jobs.
        fallback_used = not results_by_url

        if fallback_used and fallback_queries:
            fallback_engines = (
                "bing",
                "brave",
                "duckduckgo",
            )

            fallback_tasks = [
                (query, engine)
                for query in fallback_queries
                for engine in fallback_engines
            ]

            diagnostics["fallback_searches_attempted"] = (
                len(fallback_queries)
            )

            diagnostics["fallback_engine_requests_attempted"] = (
                len(fallback_tasks)
            )

            diagnostics["queries_attempted"] += len(
                fallback_tasks
            )

            fallback = await asyncio.gather(*[
                search_searxng(
                    client,
                    query,
                    semaphore,
                    engines=engine,
                )
                for query, engine in fallback_tasks
            ])

            # Count distinct fallback queries for which at least
            # one requested engine returned a successful response.
            successful_fallback_queries = {
                response.get("query")
                for response in fallback
                if response.get("success")
            }

            diagnostics["fallback_searches_succeeded"] = len(
                successful_fallback_queries
            )

            # Process the fallback responses, not the primary ones.
            process_search_responses(
                fallback,
                posted_after,
                posted_before,
                results_by_url,
                diagnostics,
                profile=profile,
                is_fallback=True,
            )

    # -----------------------------------------------------
    # 4. FINALIZE DIAGNOSTICS
    # -----------------------------------------------------

    finalize_diagnostics(diagnostics)

    if diagnostics["queries_succeeded"] == 0:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "All JobPilot search requests failed.",
                "failed_queries": diagnostics["failed_queries"],
                "diagnostics": diagnostics,
            },
        )

    # -----------------------------------------------------
    # 5. SORT RESULTS
    # -----------------------------------------------------

    jobs = list(results_by_url.values())

    verified = [
        job
        for job in jobs
        if job["date_status"] == "verified"
    ]

    unverified = [
        job
        for job in jobs
        if job["date_status"] == "unverified"
    ]

    verified.sort(
        key=lambda job: job["posted_at"],
        reverse=True,
    )

    jobs = verified + unverified

    diagnostics["jobs_returned"] = len(jobs)

    # -----------------------------------------------------
    # 6. WARNINGS
    # -----------------------------------------------------

    warnings = []

    if diagnostics["queries_failed"]:
        warnings.append(
            "Some search requests failed. Results may be incomplete."
        )

    if diagnostics["unresponsive_engines"]:
        warnings.append(
            "Some search engines did not respond."
        )

    if fallback_used:
        warnings.append(
            "Primary search produced no validated jobs. "
            "Fallback requests were attempted independently "
            "across the configured SearXNG engines."
        )

    if not jobs and diagnostics["raw_results_found"]:
        warnings.append(
            "Search returned pages, but none passed strict "
            "job URL and profile validation."
        )

    if diagnostics["unverified_date_results"]:
        warnings.append(
            "Some jobs have no verifiable publication date and "
            "are not confirmed to fall within the requested date range."
        )

    if diagnostics["outside_date_range"]:
        warnings.append(
            "Some jobs were excluded because their verified "
            "publication dates fell outside the requested range."
        )

    # -----------------------------------------------------
    # 7. LOGGING
    # -----------------------------------------------------

    logger.info(
        "JobPilot: attempted=%s succeeded=%s raw=%s jobs=%s "
        "sources=%s engines=%s fallback=%s",
        diagnostics["queries_attempted"],
        diagnostics["queries_succeeded"],
        diagnostics["raw_results_found"],
        len(jobs),
        diagnostics["accepted_by_source"],
        diagnostics["responsive_engines"],
        fallback_used,
    )

    # -----------------------------------------------------
    # 8. RESPONSE
    # -----------------------------------------------------

    return {
        "success": True,
        "total": len(jobs),
        "posted_after": posted_after.isoformat(),
        "posted_before": posted_before.isoformat(),
        "jobs": jobs,
        "verified_date_matches": (
            diagnostics["verified_date_matches"]
        ),
        "unverified_date_results": (
            diagnostics["unverified_date_results"]
        ),
        "connectivity_probe": None,
        "diagnostics": diagnostics,
        "warnings": warnings,
    }