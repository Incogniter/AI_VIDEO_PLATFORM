import logging
from pathlib import Path
from urllib.parse import quote

import httpx

from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET
from app.core.config import get_settings


logger = logging.getLogger(__name__)

STORAGE_TIMEOUT_SECONDS = 120.0


# ---------------------------------------------------------
# SUPABASE STORAGE CONFIGURATION
# ---------------------------------------------------------

def get_storage_headers() -> dict[str, str]:

    settings = get_settings()
    key = settings.SUPABASE_SERVICE_ROLE_KEY

    if not key:
        raise RuntimeError(
            "Supabase service-role key is not configured."
        )

    headers = {
        "apikey": key,
    }

    # Legacy service_role keys are JWTs.
    # New sb_secret_ keys are not JWTs.
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"

    return headers


def get_storage_base_url() -> str:

    settings = get_settings()

    if not settings.SUPABASE_URL:
        raise RuntimeError(
            "Supabase URL is not configured."
        )

    return settings.SUPABASE_URL.rstrip("/")


def get_storage_object_url(storage_path: str) -> str:

    bucket = quote(VIDEO_STORAGE_BUCKET, safe="")
    object_path = quote(storage_path, safe="/")

    return (
        f"{get_storage_base_url()}/storage/v1/object/"
        f"{bucket}/{object_path}"
    )


def get_storage_remove_url() -> str:

    bucket = quote(VIDEO_STORAGE_BUCKET, safe="")

    return (
        f"{get_storage_base_url()}/storage/v1/object/"
        f"{bucket}"
    )


# ---------------------------------------------------------
# CONTENT TYPES
# ---------------------------------------------------------

def get_content_type(file_path: Path) -> str:

    suffix = file_path.suffix.lower()

    content_types = {
        ".m3u8": "application/vnd.apple.mpegurl",
        ".ts": "video/mp2t",
    }

    content_type = content_types.get(suffix)

    if not content_type:
        raise ValueError(
            f"Unsupported HLS file type: {suffix}"
        )

    return content_type


# ---------------------------------------------------------
# UPLOAD SINGLE HLS FILE
# ---------------------------------------------------------

def upload_hls_file(
    local_file: Path,
    storage_path: str,
) -> None:

    if not local_file.exists() or not local_file.is_file():
        raise FileNotFoundError(
            f"HLS file not found: {local_file}"
        )

    content_type = get_content_type(local_file)
    storage_url = get_storage_object_url(storage_path)

    headers = {
        **get_storage_headers(),
        "Content-Type": content_type,
        "x-upsert": "false",
    }

    try:

        with local_file.open("rb") as file:

            response = httpx.post(
                storage_url,
                headers=headers,
                content=file,
                timeout=STORAGE_TIMEOUT_SECONDS,
            )

        response.raise_for_status()

        logger.info(
            "Uploaded HLS file: %s",
            storage_path,
        )

    except httpx.HTTPError:

        logger.exception(
            "HLS upload failed: %s",
            storage_path,
        )

        raise


# ---------------------------------------------------------
# UPLOAD COMPLETE HLS DIRECTORY
# ---------------------------------------------------------

def upload_hls_directory(
    local_directory: Path,
    user_id: str,
    video_id: str,
    attempt_number: int,
) -> dict[str, object]:

    if not local_directory.exists():
        raise FileNotFoundError(
            f"HLS directory not found: {local_directory}"
        )

    master_playlist = local_directory / "master.m3u8"

    if not master_playlist.exists():
        raise FileNotFoundError(
            "Master HLS playlist was not generated."
        )

    if attempt_number < 1:
        raise ValueError(
            "Attempt number must be greater than zero."
        )

    # Every attempt gets its own storage directory.
    storage_prefix = (
        f"videos/{user_id}/{video_id}/"
        f"hls/attempt_{attempt_number}"
    )

    files = sorted(
        path
        for path in local_directory.rglob("*")
        if path.is_file()
    )

    if not files:
        raise ValueError(
            "No HLS files were found for upload."
        )

    uploaded_files = []

    for local_file in files:

        relative_path = (
            local_file
            .relative_to(local_directory)
            .as_posix()
        )

        storage_path = (
            f"{storage_prefix}/{relative_path}"
        )

        upload_hls_file(
            local_file=local_file,
            storage_path=storage_path,
        )

        uploaded_files.append(storage_path)

    master_storage_path = (
        f"{storage_prefix}/master.m3u8"
    )

    logger.info(
        "HLS upload completed: video_id=%s attempt=%s files=%s",
        video_id,
        attempt_number,
        len(uploaded_files),
    )

    return {
        "master_playlist_path": master_storage_path,
        "uploaded_files": uploaded_files,
        "file_count": len(uploaded_files),
        "storage_prefix": storage_prefix,
        "attempt_number": attempt_number,
    }


# ---------------------------------------------------------
# DELETE PARTIAL HLS OUTPUT
# ---------------------------------------------------------

def delete_hls_directory(
    user_id: str,
    video_id: str,
    attempt_number: int,
) -> None:

    storage_prefix = (
        f"videos/{user_id}/{video_id}/"
        f"hls/attempt_{attempt_number}"
    )

    url = get_storage_remove_url()

    headers = {
        **get_storage_headers(),
        "Content-Type": "application/json",
    }

    payload = {
        "prefixes": [
            storage_prefix,
        ],
    }

    try:

        response = httpx.request(
            "DELETE",
            url,
            headers=headers,
            json=payload,
            timeout=STORAGE_TIMEOUT_SECONDS,
        )

        response.raise_for_status()

        logger.info(
            "Deleted HLS processing artifacts: video_id=%s attempt=%s",
            video_id,
            attempt_number,
        )

    except httpx.HTTPError:

        logger.exception(
            "Could not delete HLS artifacts: video_id=%s attempt=%s",
            video_id,
            attempt_number,
        )

        raise