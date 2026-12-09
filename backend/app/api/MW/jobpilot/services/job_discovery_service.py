import logging
import re
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
from fastapi import HTTPException

logger = logging.getLogger(__name__)

SEARXNG_URL = "http://127.0.0.1:8080"

SEARCH_TIMEOUT = 20.0
MAX_RESULTS_PER_QUERY = 30
MAX_QUERIES = 8


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())

    return urlunparse((
        parsed.scheme or "https",
        parsed.netloc.lower().replace("www.", ""),
        parsed.path.rstrip("/"),
        "",
        "",
        "",
    ))


def is_linkedin_job(url: str) -> bool:
    parsed = urlparse(url)

    hostname = parsed.netloc.lower()

    return (
        hostname.endswith("linkedin.com")
        and (
            "/jobs/view/" in parsed.path
            or "/jobs/collections/" in parsed.path
        )
    )


def parse_posted_date(value: Any) -> date | None:
    if not value:
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    try:
        parsed = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        return parsed.date()

    except (ValueError, TypeError):
        return None


def build_search_queries(profile: dict) -> list[str]:
    roles = profile.get("target_roles") or []
    locations = profile.get("preferred_locations") or []

    if isinstance(roles, str):
        roles = [roles]

    if isinstance(locations, str):
        locations = [locations]

    roles = [str(x).strip() for x in roles if str(x).strip()]
    locations = [
        str(x).strip()
        for x in locations
        if str(x).strip()
    ]

    if not roles:
        raise HTTPException(
            status_code=409,
            detail="Add target roles to your Career Profile first.",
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


async def search_searxng(
    client: httpx.AsyncClient,
    query: str,
) -> list[dict]:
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

        return payload.get("results", [])

    except (httpx.HTTPError, ValueError):
        logger.exception("SearXNG search failed.")
        return []


def normalize_result(
    result: dict,
) -> dict | None:
    url = result.get("url")

    if not url or not is_linkedin_job(url):
        return None

    title = result.get("title") or ""

    if not title.strip():
        return None

    parsed_url = normalize_url(url)

    published_date = parse_posted_date(
        result.get("publishedDate")
    )

    return {
        "title": title.strip(),
        "company": None,
        "location": None,
        "description": result.get("content") or "",
        "url": parsed_url,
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

    results_by_url = {}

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

        for query in queries:
            results = await search_searxng(
                client,
                query,
            )

            for raw_result in results[:MAX_RESULTS_PER_QUERY]:
                job = normalize_result(raw_result)

                if not job:
                    continue

                url = job["url"]

                if url in results_by_url:
                    continue

                posted_at = parse_posted_date(
                    job["posted_at"]
                )

                # Strict date filtering:
                # Unknown dates are excluded.
                if posted_at is None:
                    continue

                if not (
                    posted_after
                    <= posted_at
                    <= posted_before
                ):
                    continue

                results_by_url[url] = job

    jobs = list(results_by_url.values())

    jobs.sort(
        key=lambda job: job["posted_at"],
        reverse=True,
    )

    return {
        "success": True,
        "total": len(jobs),
        "posted_after": posted_after.isoformat(),
        "posted_before": posted_before.isoformat(),
        "jobs": jobs,
    }