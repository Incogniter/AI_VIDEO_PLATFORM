import logging
import subprocess
import tempfile
import time

from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import httpx

from sqlalchemy import text

from app.api.MW.videos.cleanup import (
    cleanup_processing_artifacts,
)
from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET
from app.core.config import get_settings
from app.db.session import SessionLocal


logger = logging.getLogger(__name__)


MAX_PROCESSING_ATTEMPTS = 3

RETRY_DELAYS_SECONDS = [5, 15]

PROCESSING_TIMEOUT_SECONDS = 180


def get_storage_headers() -> dict[str, str]:
    settings = get_settings()
    key = settings.SUPABASE_SERVICE_ROLE_KEY

    headers = {
        "apikey": key,
    }

    # Legacy service_role keys are JWTs.
    # New sb_secret_ keys are not JWTs.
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

    # Fallback: extract the first frame.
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


def process_video(video_id: str) -> None:
    """
    Process a completed video upload.

    Processing steps:
        1. Claim the uploaded video.
        2. Increment the outbox attempt counter.
        3. Download the original video.
        4. Extract video duration.
        5. Generate a thumbnail.
        6. Upload the thumbnail.
        7. Update video metadata.
        8. Mark the outbox event as processed.

    Retry policy:
        Attempt 1 -> Retry after 5 seconds.
        Attempt 2 -> Retry after 15 seconds.
        Attempt 3 -> Mark as failed.
    """

    parsed_video_id = UUID(video_id)

    settings = get_settings()

    if (
        not settings.SUPABASE_URL
        or not settings.SUPABASE_SERVICE_ROLE_KEY
    ):
        logger.error(
            "Video processing is not configured: %s",
            video_id,
        )
        return

    with SessionLocal() as db:

        for attempt_number in range(
            1,
            MAX_PROCESSING_ATTEMPTS + 1,
        ):

            # -------------------------------------------------
            # 1. Claim the video.
            # -------------------------------------------------

            video = db.execute(
                text("""
                    UPDATE public.videos
                    SET
                        status = 'processing',
                        updated_at = NOW()
                    WHERE id = :video_id
                      AND status = 'uploaded'
                    RETURNING
                        id,
                        user_id,
                        storage_path
                """),
                {
                    "video_id": str(parsed_video_id),
                },
            ).mappings().first()

            if not video:
                db.rollback()

                logger.info(
                    "Video is not eligible for processing: %s",
                    video_id,
                )
                return

            # -------------------------------------------------
            # 2. Increment the outbox attempt counter.
            # -------------------------------------------------

            attempts = db.execute(
                text("""
                    UPDATE private.video_processing_outbox
                    SET attempts = attempts + 1
                    WHERE video_id = :video_id
                      AND event_type = 'video.uploaded'
                      AND processed_at IS NULL
                    RETURNING attempts
                """),
                {
                    "video_id": str(parsed_video_id),
                },
            ).scalar_one_or_none()

            if attempts is None:
                db.rollback()

                logger.warning(
                    "No pending processing event found: %s",
                    video_id,
                )
                return

            db.commit()

            thumbnail_path = (
                f"videos/{video['user_id']}/"
                f"{parsed_video_id}/thumbnail.jpg"
            )

            try:

                # -------------------------------------------------
                # 3. Download and process the original video.
                # -------------------------------------------------

                with tempfile.TemporaryDirectory(
                    prefix="synapse-video-"
                ) as temp_dir:

                    temp_root = Path(temp_dir)

                    extension = (
                        Path(video["storage_path"]).suffix or ".mp4"
                    )

                    input_path = (
                        temp_root / f"original{extension}"
                    )

                    thumbnail_file = (
                        temp_root / "thumbnail.jpg"
                    )

                    # Download original video.
                    download_video(
                        video["storage_path"],
                        input_path,
                    )

                    # Extract actual duration.
                    duration = extract_video_duration(
                        input_path,
                    )

                    # Generate thumbnail.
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

                    # Upload thumbnail to Supabase Storage.
                    upload_thumbnail(
                        thumbnail_path,
                        thumbnail_file,
                    )

                # -------------------------------------------------
                # 4. Update video metadata.
                # -------------------------------------------------

                result = db.execute(
                    text("""
                        UPDATE public.videos
                        SET
                            thumbnail_path = :thumbnail_path,
                            duration_seconds = :duration,
                            status = 'ready',
                            updated_at = NOW()
                        WHERE id = :video_id
                          AND status = 'processing'
                    """),
                    {
                        "thumbnail_path": thumbnail_path,
                        "duration": duration,
                        "video_id": str(parsed_video_id),
                    },
                )

                if result.rowcount != 1:
                    raise RuntimeError(
                        "Video status changed before processing completed."
                    )

                # -------------------------------------------------
                # 5. Mark outbox event as processed.
                # -------------------------------------------------

                outbox_result = db.execute(
                    text("""
                        UPDATE private.video_processing_outbox
                        SET processed_at = NOW()
                        WHERE video_id = :video_id
                          AND event_type = 'video.uploaded'
                          AND processed_at IS NULL
                    """),
                    {
                        "video_id": str(parsed_video_id),
                    },
                )

                if outbox_result.rowcount != 1:
                    raise RuntimeError(
                        "Could not mark the processing event as completed."
                    )

                db.commit()

                logger.info(
                    "Video processing completed successfully: %s",
                    video_id,
                )

                return

            except Exception as exc:

                db.rollback()

                logger.exception(
                    "Video processing failed: %s (attempt %s/%s)",
                    video_id,
                    attempts,
                    MAX_PROCESSING_ATTEMPTS,
                )

                # -------------------------------------------------
                # 6. Clean up partial thumbnail artifacts.
                # -------------------------------------------------

                try:
                    cleanup_processing_artifacts(
                        thumbnail_path,
                    )

                except Exception:
                    logger.exception(
                        "Could not clean processing artifacts: %s",
                        video_id,
                    )

                # -------------------------------------------------
                # 7. Retry if attempts remain.
                # -------------------------------------------------

                if attempts < MAX_PROCESSING_ATTEMPTS:

                    retry_result = db.execute(
                        text("""
                            UPDATE public.videos
                            SET
                                status = 'uploaded',
                                updated_at = NOW()
                            WHERE id = :video_id
                              AND status = 'processing'
                        """),
                        {
                            "video_id": str(parsed_video_id),
                        },
                    )

                    if retry_result.rowcount != 1:
                        db.rollback()

                        logger.warning(
                            "Video state changed; retry cancelled: %s",
                            video_id,
                        )
                        return

                    db.execute(
                        text("""
                            UPDATE private.video_processing_outbox
                            SET payload =
                                COALESCE(payload, '{}'::jsonb)
                                || jsonb_build_object(
                                    'last_error', :error,
                                    'last_attempt_at', NOW()
                                )
                            WHERE video_id = :video_id
                              AND event_type = 'video.uploaded'
                              AND processed_at IS NULL
                        """),
                        {
                            "video_id": str(parsed_video_id),
                            "error": str(exc)[:2000],
                        },
                    )

                    db.commit()

                    delay = RETRY_DELAYS_SECONDS[attempts - 1]

                    logger.warning(
                        "Retrying video processing in %s seconds: %s",
                        delay,
                        video_id,
                    )

                    time.sleep(delay)

                    continue

                # -------------------------------------------------
                # 8. Maximum attempts exhausted.
                # -------------------------------------------------

                db.execute(
                    text("""
                        UPDATE public.videos
                        SET
                            status = 'failed',
                            updated_at = NOW()
                        WHERE id = :video_id
                          AND status = 'processing'
                    """),
                    {
                        "video_id": str(parsed_video_id),
                    },
                )

                db.execute(
                    text("""
                        UPDATE private.video_processing_outbox
                        SET
                            processed_at = NOW(),
                            payload =
                                COALESCE(payload, '{}'::jsonb)
                                || jsonb_build_object(
                                    'last_error', :error,
                                    'failed_at', NOW()
                                )
                        WHERE video_id = :video_id
                          AND event_type = 'video.uploaded'
                          AND processed_at IS NULL
                    """),
                    {
                        "video_id": str(parsed_video_id),
                        "error": str(exc)[:2000],
                    },
                )

                db.commit()

                logger.error(
                    "Video permanently failed after %s attempts: %s",
                    MAX_PROCESSING_ATTEMPTS,
                    video_id,
                )

                return
