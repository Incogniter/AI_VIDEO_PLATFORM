import hashlib
import re
from urllib.parse import (
    parse_qsl,
    urlencode,
    urlsplit,
    urlunsplit,
)

from app.api.LLM.schemas import ExtractedJob


TRACKING_PARAMETERS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "trk",
    "trackingid",
    "ref",
    "refid",
}


def normalize_text(value: str | None) -> str:
    if not value:
        return ""

    value = value.lower().strip()
    value = re.sub(r"\s+", " ", value)

    return value


def normalize_url(url: str | None) -> str | None:
    if not url:
        return None

    try:
        parts = urlsplit(url.strip())

        scheme = parts.scheme.lower() or "https"
        hostname = (parts.hostname or "").lower()

        if not hostname:
            return None

        port = parts.port

        netloc = hostname

        if port and not (
            (scheme == "https" and port == 443)
            or (scheme == "http" and port == 80)
        ):
            netloc = f"{hostname}:{port}"

        path = parts.path.rstrip("/") or "/"

        query_items = [
            (key, value)
            for key, value in parse_qsl(
                parts.query,
                keep_blank_values=True,
            )
            if key.lower() not in TRACKING_PARAMETERS
        ]

        query = urlencode(sorted(query_items))

        return urlunsplit(
            (
                scheme,
                netloc,
                path,
                query,
                "",
            )
        )

    except ValueError:
        return None


def create_job_fingerprint(
    job: ExtractedJob,
    normalized_url: str | None = None,
) -> str:
    """
    Generate a canonical fingerprint independent of the job board URL.
    """

    identity = "|".join(
        [
            normalize_text(job.job_title),
            normalize_text(job.company_name),
            normalize_text(job.location),
            normalize_text(job.employment_type),
            normalize_text(job.description)[:3000],
        ]
    )

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()
def normalize_job_payload(
    job: ExtractedJob,
    source: str,
    source_url: str | None,
    external_id: str | None,
    raw_metadata: dict,
) -> dict:

    normalized_url = normalize_url(source_url)

    fingerprint = create_job_fingerprint(
        job,
        normalized_url,
    )

    return {
        "source": source,
        "external_id": external_id,
        "source_url": source_url,
        "normalized_url": normalized_url,
        "fingerprint": fingerprint,

        "job_title": job.job_title.strip(),
        "company_name": (
            job.company_name.strip()
            if job.company_name
            else None
        ),
        "location": job.location,
        "employment_type": job.employment_type,

        "experience_min": job.experience_min,
        "experience_max": job.experience_max,

        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "currency": job.currency,

        "description": job.description,

        "extracted_data": job.model_dump(
            mode="json",
        ),

        "raw_metadata": raw_metadata or {},
    }