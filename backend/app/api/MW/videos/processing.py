import logging
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

import httpx

from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET
from app.core.config import get_settings


logger = logging.getLogger(__name__)

PROCESSING_TIMEOUT_SECONDS = 180


def get_storage_headers() -> dict[str, str]:
    settings = get_settings()
    key = settings.SUPABASE_SERVICE_ROLE_KEY

    headers = {"apikey": key}

    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"

    return headers


def get_storage_object_url(path: str) -> str:
    settings = get_settings()

    bucket = quote(VIDEO_STORAGE_BUCKET, safe="")
    object_path = quote(path, safe="/")

    return (
        f"{settings.SUPABASE_URL}/storage/v1/object/"
        f"{bucket}/{object_path}"
    )


def download_video(
    storage_path: str,
    destination: Path,
) -> None:
    url = get_storage_object_url(storage_path)

    with httpx.Client(timeout=60.0) as client:
        with client.stream(
            "GET",
            url,
            headers=get_storage_headers(),
        ) as response:
            response.raise_for_status()

            with destination.open("wb") as file:
                for chunk in response.iter_bytes(1024 * 1024):
                    file.write(chunk)


def upload_thumbnail(
    thumbnail_path: str,
    thumbnail_file: Path,
) -> None:
    url = get_storage_object_url(thumbnail_path)

    response = httpx.post(
        url,
        headers={
            **get_storage_headers(),
            "Content-Type": "image/jpeg",
            "x-upsert": "true",
        },
        content=thumbnail_file.read_bytes(),
        timeout=60.0,
    )

    response.raise_for_status()


def extract_video_duration(input_path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(input_path),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )

    duration = float(result.stdout.strip())

    if duration <= 0:
        raise ValueError("Invalid video duration.")

    return duration


def extract_thumbnail(
    input_path: Path,
    thumbnail_file: Path,
    duration: float,
) -> None:
    seek_seconds = min(2.0, duration * 0.1)

    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            str(seek_seconds),
            "-i",
            str(input_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=640:-2",
            "-q:v",
            "3",
            "-y",
            str(thumbnail_file),
        ],
        capture_output=True,
        text=True,
        timeout=PROCESSING_TIMEOUT_SECONDS,
    )

    if (
        result.returncode == 0
        and thumbnail_file.exists()
        and thumbnail_file.stat().st_size > 0
    ):
        return

    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=640:-2",
            "-q:v",
            "3",
            "-y",
            str(thumbnail_file),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=PROCESSING_TIMEOUT_SECONDS,
    )

    if (
        not thumbnail_file.exists()
        or thumbnail_file.stat().st_size == 0
    ):
        raise RuntimeError("Thumbnail extraction failed.")


def process_video(video: dict) -> tuple[str, float]:
    """
    Process exactly one claimed video attempt.

    This function does not:
    - Claim jobs.
    - Increment attempts.
    - Schedule retries.
    - Change database statuses.

    Those responsibilities belong to video_worker.py.
    """

    settings = get_settings()

    if (
        not settings.SUPABASE_URL
        or not settings.SUPABASE_SERVICE_ROLE_KEY
    ):
        raise RuntimeError(
            "Video processing is not configured."
        )

    video_id = str(video["video_id"])
    user_id = str(video["user_id"])
    storage_path = video["storage_path"]

    expected_prefix = f"videos/{user_id}/{video_id}/"

    if not storage_path.startswith(expected_prefix):
        raise ValueError("Invalid video storage path.")

    thumbnail_path = (
        f"videos/{user_id}/{video_id}/thumbnail.jpg"
    )

    with tempfile.TemporaryDirectory(
        prefix="synapse-video-"
    ) as temp_dir:

        temp_root = Path(temp_dir)

        extension = Path(storage_path).suffix or ".mp4"

        input_path = temp_root / f"original{extension}"
        thumbnail_file = temp_root / "thumbnail.jpg"

        download_video(storage_path, input_path)

        duration = extract_video_duration(input_path)

        extract_thumbnail(
            input_path,
            thumbnail_file,
            duration,
        )

        if (
            not thumbnail_file.exists()
            or thumbnail_file.stat().st_size == 0
        ):
            raise RuntimeError(
                "Thumbnail extraction failed."
            )

        upload_thumbnail(
            thumbnail_path,
            thumbnail_file,
        )

    logger.info(
        "Video processing operations completed: %s",
        video_id,
    )

    return thumbnail_path, duration