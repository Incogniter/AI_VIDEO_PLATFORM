import logging
from pathlib import Path
from urllib.parse import quote
import time
from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)
import httpx
from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET
from app.core.config import get_settings


logger = logging.getLogger(__name__)

STORAGE_TIMEOUT_SECONDS = 120.0
STORAGE_LIST_PAGE_SIZE = 100
STORAGE_DELETE_BATCH_SIZE = 1000
STORAGE_UPLOAD_WORKERS = 3
STORAGE_UPLOAD_RETRIES = 3
STORAGE_RETRY_DELAY_SECONDS = 2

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


def get_storage_list_url() -> str:

    bucket = quote(VIDEO_STORAGE_BUCKET, safe="")

    return (
        f"{get_storage_base_url()}/storage/v1/object/list/"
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
    client: httpx.Client | None = None,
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

    last_error = None

    for attempt in range(1, STORAGE_UPLOAD_RETRIES + 1):

        try:

            if client is None:

                with httpx.Client(
                    timeout=STORAGE_TIMEOUT_SECONDS
                ) as temporary_client:

                    with local_file.open("rb") as file:

                        response = temporary_client.post(
                            storage_url,
                            headers=headers,
                            content=file,
                        )

                        response.raise_for_status()

            else:

                with local_file.open("rb") as file:

                    response = client.post(
                        storage_url,
                        headers=headers,
                        content=file,
                    )

                    response.raise_for_status()

            logger.info(
                "Uploaded HLS file: path=%s size=%s attempt=%s",
                storage_path,
                local_file.stat().st_size,
                attempt,
            )

            return

        except httpx.HTTPStatusError as exc:

            last_error = exc

            # A duplicate object should not be silently treated
            # as a successful upload.
            if exc.response.status_code in (400, 401, 403, 404):
                raise

            logger.warning(
                "HLS upload HTTP failure: path=%s attempt=%s",
                storage_path,
                attempt,
            )

        except httpx.HTTPError as exc:

            last_error = exc

            logger.warning(
                "HLS upload network failure: path=%s attempt=%s",
                storage_path,
                attempt,
            )

        if attempt < STORAGE_UPLOAD_RETRIES:
            time.sleep(
                STORAGE_RETRY_DELAY_SECONDS * attempt
            )

    raise RuntimeError(
        f"HLS upload failed after retries: {storage_path}"
    ) from last_error
# ---------------------------------------------------------
# UPLOAD COMPLETE HLS DIRECTORY
# ---------------------------------------------------------
def upload_hls_directory(
    local_directory: Path,
    user_id: str,
    video_id: str,
    attempt_number: int,
) -> dict[str, object]:

    if not local_directory.exists() or not local_directory.is_dir():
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

    upload_jobs = []

    for local_file in files:

        relative_path = (
            local_file
            .relative_to(local_directory)
            .as_posix()
        )

        storage_path = (
            f"{storage_prefix}/{relative_path}"
        )

        upload_jobs.append(
            (local_file, storage_path)
        )

    uploaded_files = []
    started_at = time.monotonic()

    try:

        with httpx.Client(
            timeout=STORAGE_TIMEOUT_SECONDS,
            limits=httpx.Limits(
                max_connections=STORAGE_UPLOAD_WORKERS,
                max_keepalive_connections=STORAGE_UPLOAD_WORKERS,
            ),
        ) as client:

            with ThreadPoolExecutor(
                max_workers=STORAGE_UPLOAD_WORKERS,
                thread_name_prefix="hls-upload",
            ) as executor:

                futures = {
                    executor.submit(
                        upload_hls_file,
                        local_file,
                        storage_path,
                        client,
                    ): storage_path
                    for local_file, storage_path in upload_jobs
                }

                for future in as_completed(futures):

                    storage_path = futures[future]

                    try:

                        future.result()

                        uploaded_files.append(storage_path)

                    except Exception:

                        logger.exception(
                            "HLS upload worker failed: %s",
                            storage_path,
                        )

                        # Exiting the executor waits for active
                        # uploads to finish before cleanup begins.
                        for pending in futures:
                            if not pending.done():
                                pending.cancel()

                        raise

    except Exception:

        logger.exception(
            "HLS directory upload failed: video_id=%s attempt=%s",
            video_id,
            attempt_number,
        )

        raise

    master_storage_path = (
        f"{storage_prefix}/master.m3u8"
    )

    elapsed = time.monotonic() - started_at

    logger.info(
        "HLS storage upload completed: video_id=%s "
        "attempt=%s files=%s duration=%.2fs",
        video_id,
        attempt_number,
        len(uploaded_files),
        elapsed,
    )

    return {
        "master_playlist_path": master_storage_path,
        "uploaded_files": uploaded_files,
        "file_count": len(uploaded_files),
        "storage_prefix": storage_prefix,
        "attempt_number": attempt_number,
        "upload_seconds": round(elapsed, 2),
    }
# ---------------------------------------------------------
# LIST STORAGE OBJECTS
# ---------------------------------------------------------

def list_storage_objects(
    prefix: str,
) -> list[str]:
    """
    Recursively list all actual file paths under a Storage prefix.

    Supabase Storage list API returns both files and folders.
    Folder entries have id=None.
    Actual file entries have an object id.

    Pagination is handled using limit and offset.
    """

    if not prefix:
        raise ValueError(
            "Storage prefix cannot be empty."
        )

    normalized_prefix = prefix.strip("/")

    if not normalized_prefix:
        raise ValueError(
            "Invalid Storage prefix."
        )

    headers = {
        **get_storage_headers(),
        "Content-Type": "application/json",
    }

    url = get_storage_list_url()

    pending_prefixes = [normalized_prefix]

    discovered_files = []

    discovered_folders = set()

    with httpx.Client(
        timeout=STORAGE_TIMEOUT_SECONDS,
    ) as client:

        while pending_prefixes:

            current_prefix = pending_prefixes.pop()

            offset = 0

            while True:

                payload = {
                    "prefix": current_prefix,
                    "limit": STORAGE_LIST_PAGE_SIZE,
                    "offset": offset,
                    "sortBy": {
                        "column": "name",
                        "order": "asc",
                    },
                }

                response = client.post(
                    url,
                    headers=headers,
                    json=payload,
                )

                response.raise_for_status()

                items = response.json()

                if not isinstance(items, list):
                    raise RuntimeError(
                        "Unexpected Supabase Storage list response."
                    )

                for item in items:

                    name = item.get("name")

                    if not name:
                        continue

                    # Storage listing returns names relative
                    # to the requested prefix.
                    object_path = (
                        f"{current_prefix}/{name}"
                    )

                    object_id = item.get("id")

                    # Actual files have an object ID.
                    if object_id is not None:

                        discovered_files.append(object_path)

                    else:

                        # Folder entries have id=None.
                        # Recursively inspect their contents.
                        if object_path not in discovered_folders:

                            discovered_folders.add(object_path)

                            pending_prefixes.append(
                                object_path
                            )

                if len(items) < STORAGE_LIST_PAGE_SIZE:
                    break

                offset += STORAGE_LIST_PAGE_SIZE

    # Remove duplicates while preserving order.
    unique_files = list(dict.fromkeys(discovered_files))

    logger.info(
        "Storage listing completed: prefix=%s files=%s",
        normalized_prefix,
        len(unique_files),
    )

    return unique_files


# ---------------------------------------------------------
# DELETE STORAGE OBJECTS IN BATCHES
# ---------------------------------------------------------

def delete_storage_objects(
    storage_paths: list[str],
) -> int:
    """
    Delete exact Storage object paths.

    Supabase supports deleting up to 1000 objects per request.
    """

    if not storage_paths:
        return 0

    url = get_storage_remove_url()

    headers = {
        **get_storage_headers(),
        "Content-Type": "application/json",
    }

    deleted_count = 0

    with httpx.Client(
        timeout=STORAGE_TIMEOUT_SECONDS,
    ) as client:

        for start in range(
            0,
            len(storage_paths),
            STORAGE_DELETE_BATCH_SIZE,
        ):

            batch = storage_paths[
                start:start + STORAGE_DELETE_BATCH_SIZE
            ]

            response = client.request(
                "DELETE",
                url,
                headers=headers,
                json={
                    "prefixes": batch,
                },
            )

            response.raise_for_status()

            deleted_count += len(batch)

            logger.info(
                "Deleted Storage batch: %s/%s",
                deleted_count,
                len(storage_paths),
            )

    return deleted_count


# ---------------------------------------------------------
# DELETE PARTIAL HLS OUTPUT
# ---------------------------------------------------------

def delete_hls_directory(
    user_id: str,
    video_id: str,
    attempt_number: int,
) -> None:
    """
    Delete all HLS files belonging to one processing attempt.

    Flow:
        1. Build the exact attempt prefix.
        2. List every object recursively.
        3. Delete actual object paths in batches.
    """

    if attempt_number < 1:
        raise ValueError(
            "Attempt number must be greater than zero."
        )

    storage_prefix = (
        f"videos/{user_id}/{video_id}/"
        f"hls/attempt_{attempt_number}"
    )

    try:

        storage_paths = list_storage_objects(
            storage_prefix
        )

        if not storage_paths:

            logger.info(
                "No HLS artifacts found for cleanup: "
                "video_id=%s attempt=%s",
                video_id,
                attempt_number,
            )

            return

        deleted_count = delete_storage_objects(
            storage_paths
        )

        logger.info(
            "HLS cleanup completed: video_id=%s "
            "attempt=%s deleted=%s",
            video_id,
            attempt_number,
            deleted_count,
        )

    except httpx.HTTPError:

        logger.exception(
            "Storage API error during HLS cleanup: "
            "video_id=%s attempt=%s",
            video_id,
            attempt_number,
        )

        raise

    except Exception:

        logger.exception(
            "HLS cleanup failed: video_id=%s attempt=%s",
            video_id,
            attempt_number,
        )

        raise
