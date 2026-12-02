import logging
import subprocess
import tempfile
import threading
import time

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import httpx

from sqlalchemy import text

from app.api.MW.videos.cleanup import cleanup_processing_artifacts
from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET
from app.core.config import get_settings
from app.db.session import SessionLocal

from app.api.MW.streaming.hls_service import generate_hls
from app.api.MW.streaming.storage import (
    upload_hls_directory,
    delete_hls_directory,
)


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# PROCESSING CONFIGURATION
# ---------------------------------------------------------

MAX_PROCESSING_ATTEMPTS = 3

RETRY_DELAYS_SECONDS = [5, 15]

PROCESSING_TIMEOUT_SECONDS = 1800

STALE_PROCESSING_MINUTES = 30

HEARTBEAT_INTERVAL_SECONDS = 60

# Thumbnail extraction and HLS generation run concurrently.
MEDIA_PROCESSING_WORKERS = 2


# ---------------------------------------------------------
# PROCESSING HEARTBEAT
# ---------------------------------------------------------

def start_processing_heartbeat(video_id: str):
    """
    Refresh video and outbox timestamps while processing
    is actively running.

    A separate database session is used so the heartbeat
    does not interfere with the main processing transaction.
    """

    stop_event = threading.Event()

    def heartbeat_worker():

        while not stop_event.wait(HEARTBEAT_INTERVAL_SECONDS):

            try:

                with SessionLocal() as heartbeat_db:

                    result = heartbeat_db.execute(
                        text("""
                            UPDATE public.videos v
                            SET updated_at = NOW()
                            FROM private.video_processing_outbox o
                            WHERE v.id = :video_id
                              AND v.status = 'processing'
                              AND o.video_id = v.id
                              AND o.event_type = 'video.uploaded'
                              AND o.processed_at IS NULL
                        """),
                        {
                            "video_id": video_id,
                        },
                    )

                    if result.rowcount != 1:

                        heartbeat_db.rollback()

                        logger.warning(
                            "Heartbeat stopped because video is "
                            "no longer processing: %s",
                            video_id,
                        )

                        return

                    heartbeat_db.execute(
                        text("""
                            UPDATE private.video_processing_outbox
                            SET locked_at = NOW()
                            WHERE video_id = :video_id
                              AND event_type = 'video.uploaded'
                              AND processed_at IS NULL
                        """),
                        {
                            "video_id": video_id,
                        },
                    )

                    heartbeat_db.commit()

                logger.debug(
                    "Processing heartbeat refreshed: %s",
                    video_id,
                )

            except Exception:

                logger.exception(
                    "Processing heartbeat failed: %s",
                    video_id,
                )

    thread = threading.Thread(
        target=heartbeat_worker,
        name=f"video-heartbeat-{video_id}",
        daemon=True,
    )

    thread.start()

    return stop_event, thread


def stop_processing_heartbeat(
    stop_event: threading.Event,
    thread: threading.Thread,
) -> None:
    """
    Stop the heartbeat thread cleanly.
    """

    stop_event.set()

    thread.join(timeout=5)


# ---------------------------------------------------------
# SUPABASE STORAGE
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# VIDEO PROCESSING HELPERS
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# DATABASE HELPERS
# ---------------------------------------------------------

def mark_processing_failed(
    db,
    video_id: str,
    error: str,
) -> None:

    db.execute(
        text("""
            UPDATE public.videos
            SET
                status = 'failed',
                updated_at = NOW()
            WHERE id = :video_id
              AND status IN ('uploaded', 'processing')
        """),
        {
            "video_id": video_id,
        },
    )

    db.execute(
        text("""
            UPDATE private.video_processing_outbox
            SET
                processed_at = NOW(),
                locked_at = NULL,
                locked_by = NULL,
                last_error = :error,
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
            "video_id": video_id,
            "error": error[:2000],
        },
    )

    db.commit()


# ---------------------------------------------------------
# MAIN VIDEO PROCESSING FUNCTION
# ---------------------------------------------------------

def process_video(video_id: str) -> None:

    parsed_video_id = UUID(video_id)
    video_id = str(parsed_video_id)

    settings = get_settings()

    with SessionLocal() as db:

        # -------------------------------------------------
        # 1. Validate configuration.
        # -------------------------------------------------

        if (
            not settings.SUPABASE_URL
            or not settings.SUPABASE_SERVICE_ROLE_KEY
        ):

            error = (
                "Video processing is not configured. "
                "Check SUPABASE_URL and "
                "SUPABASE_SERVICE_ROLE_KEY."
            )

            logger.error("%s Video: %s", error, video_id)

            mark_processing_failed(
                db,
                video_id,
                error,
            )

            return

        # -------------------------------------------------
        # 2. Claim the video once.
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
                "video_id": video_id,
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
        # 3. Claim the outbox event and increment attempts.
        # -------------------------------------------------

        attempts = db.execute(
            text("""
                UPDATE private.video_processing_outbox
                SET
                    attempts = attempts + 1,
                    locked_at = NOW(),
                    locked_by = 'fastapi-background-task'
                WHERE video_id = :video_id
                  AND event_type = 'video.uploaded'
                  AND processed_at IS NULL
                RETURNING attempts
            """),
            {
                "video_id": video_id,
            },
        ).scalar_one_or_none()

        if attempts is None:

            db.rollback()

            logger.warning(
                "No pending outbox event found: %s",
                video_id,
            )

            return

        db.commit()

        # -------------------------------------------------
        # 4. Start processing heartbeat.
        # -------------------------------------------------

        heartbeat_stop_event, heartbeat_thread = (
            start_processing_heartbeat(video_id)
        )

        try:

            thumbnail_path = (
                f"videos/{video['user_id']}/"
                f"{parsed_video_id}/thumbnail.jpg"
            )

            # -------------------------------------------------
            # 5. Execute processing attempts.
            # -------------------------------------------------

            for attempt_number in range(
                1,
                MAX_PROCESSING_ATTEMPTS + 1,
            ):

                # Increment attempts for retries.
                # Do not claim the video again.

                if attempt_number > 1:

                    attempts = db.execute(
                        text("""
                            UPDATE private.video_processing_outbox
                            SET
                                attempts = attempts + 1,
                                locked_at = NOW(),
                                locked_by = 'fastapi-background-task'
                            WHERE video_id = :video_id
                              AND event_type = 'video.uploaded'
                              AND processed_at IS NULL
                            RETURNING attempts
                        """),
                        {
                            "video_id": video_id,
                        },
                    ).scalar_one_or_none()

                    if attempts is None:

                        db.rollback()

                        logger.warning(
                            "Processing event no longer pending: %s",
                            video_id,
                        )

                        return

                    db.commit()

                try:

                    # -----------------------------------------
                    # 6. Create temporary processing directory.
                    # -----------------------------------------

                    with tempfile.TemporaryDirectory(
                        prefix="synapse-video-"
                    ) as temp_dir:

                        temp_root = Path(temp_dir)

                        extension = (
                            Path(video["storage_path"]).suffix
                            or ".mp4"
                        )

                        input_path = (
                            temp_root / f"original{extension}"
                        )

                        thumbnail_file = (
                            temp_root / "thumbnail.jpg"
                        )

                        hls_directory = temp_root / "hls"

                        # -------------------------------------
                        # 7. Download original video.
                        # -------------------------------------

                        stage_started_at = time.monotonic()

                        download_video(
                            video["storage_path"],
                            input_path,
                        )

                        download_elapsed = (
                            time.monotonic() - stage_started_at
                        )

                        original_size_mb = (
                            input_path.stat().st_size / (1024 * 1024)
                        )

                        logger.info(
                            "Original video downloaded: "
                            "video_id=%s elapsed=%.2fs size_mb=%.2f",
                            video_id,
                            download_elapsed,
                            original_size_mb,
                        )

                        # -------------------------------------
                        # 8. Extract video duration.
                        # -------------------------------------

                        stage_started_at = time.monotonic()

                        duration = extract_video_duration(
                            input_path
                        )

                        probe_elapsed = (
                            time.monotonic() - stage_started_at
                        )

                        logger.info(
                            "Video metadata extracted: "
                            "video_id=%s duration=%.2fs elapsed=%.2fs",
                            video_id,
                            duration,
                            probe_elapsed,
                        )

                        # -------------------------------------
                        # 9. Generate thumbnail and HLS
                        #    concurrently.
                        # -------------------------------------

                        parallel_started_at = time.monotonic()

                        with ThreadPoolExecutor(
                            max_workers=MEDIA_PROCESSING_WORKERS,
                            thread_name_prefix="video-processing",
                        ) as executor:

                            thumbnail_future = executor.submit(
                                extract_thumbnail,
                                input_path,
                                thumbnail_file,
                                duration,
                            )

                            hls_future = executor.submit(
                                generate_hls,
                                input_path,
                                hls_directory,
                            )

                            # Wait for both jobs and propagate errors.
                            thumbnail_future.result()

                            hls_result = hls_future.result()

                        parallel_elapsed = (
                            time.monotonic() - parallel_started_at
                        )

                        if (
                            not thumbnail_file.exists()
                            or thumbnail_file.stat().st_size == 0
                        ):
                            raise RuntimeError(
                                "Thumbnail extraction failed."
                            )

                        if not hls_directory.exists():
                            raise RuntimeError(
                                "HLS output directory was not created."
                            )

                        logger.info(
                            "Parallel media generation completed: "
                            "video_id=%s elapsed=%.2fs "
                            "resolutions=%s segments=%s",
                            video_id,
                            parallel_elapsed,
                            hls_result["resolutions"],
                            hls_result["segment_count"],
                        )

                        # -------------------------------------
                        # 10. Upload thumbnail once.
                        # -------------------------------------

                        stage_started_at = time.monotonic()

                        upload_thumbnail(
                            thumbnail_path,
                            thumbnail_file,
                        )

                        thumbnail_upload_elapsed = (
                            time.monotonic() - stage_started_at
                        )

                        logger.info(
                            "Thumbnail uploaded: "
                            "video_id=%s elapsed=%.2fs size_kb=%.2f",
                            video_id,
                            thumbnail_upload_elapsed,
                            thumbnail_file.stat().st_size / 1024,
                        )

                        # -------------------------------------
                        # 11. Upload HLS files once.
                        # -------------------------------------

                        stage_started_at = time.monotonic()

                        hls_upload_result = upload_hls_directory(
                            local_directory=hls_directory,
                            user_id=str(video["user_id"]),
                            video_id=video_id,
                            attempt_number=attempt_number,
                        )

                        hls_upload_elapsed = (
                            time.monotonic() - stage_started_at
                        )

                        hls_path = (
                            hls_upload_result["master_playlist_path"]
                        )

                        logger.info(
                            "HLS files uploaded: "
                            "video_id=%s elapsed=%.2fs files=%s",
                            video_id,
                            hls_upload_elapsed,
                            hls_upload_result["file_count"],
                        )

                        logger.info(
                            "HLS processing completed: "
                            "video_id=%s resolutions=%s segments=%s",
                            video_id,
                            hls_result["resolutions"],
                            hls_result["segment_count"],
                        )

                    # -----------------------------------------
                    # 12. Update video and outbox atomically.
                    # -----------------------------------------

                    result = db.execute(
                        text("""
                            UPDATE public.videos
                            SET
                                thumbnail_path = :thumbnail_path,
                                hls_path = :hls_path,
                                duration_seconds = :duration,
                                status = 'ready',
                                updated_at = NOW()
                            WHERE id = :video_id
                              AND status = 'processing'
                        """),
                        {
                            "thumbnail_path": thumbnail_path,
                            "hls_path": hls_path,
                            "duration": duration,
                            "video_id": video_id,
                        },
                    )

                    if result.rowcount != 1:

                        raise RuntimeError(
                            "Video status changed before "
                            "processing completed."
                        )

                    outbox_result = db.execute(
                        text("""
                            UPDATE private.video_processing_outbox
                            SET
                                processed_at = NOW(),
                                locked_at = NULL,
                                locked_by = NULL,
                                last_error = NULL,
                                payload =
                                    COALESCE(payload, '{}'::jsonb)
                                    - 'last_error'
                                    - 'failed_at'
                                    - 'last_attempt_at'
                            WHERE video_id = :video_id
                              AND event_type = 'video.uploaded'
                              AND processed_at IS NULL
                        """),
                        {
                            "video_id": video_id,
                        },
                    )

                    if outbox_result.rowcount != 1:

                        raise RuntimeError(
                            "Could not complete the processing event."
                        )

                    db.commit()

                    logger.info(
                        "Video processing completed: %s",
                        video_id,
                    )

                    return

                except Exception as exc:

                    db.rollback()

                    logger.exception(
                        "Video processing failed: %s "
                        "(attempt %s/%s)",
                        video_id,
                        attempt_number,
                        MAX_PROCESSING_ATTEMPTS,
                    )

                    error = str(exc)[:2000]

                    # -----------------------------------------
                    # 13. Clean partial thumbnail artifacts.
                    # -----------------------------------------

                    try:

                        cleanup_processing_artifacts(
                            thumbnail_path,
                        )

                    except Exception:

                        logger.exception(
                            "Thumbnail cleanup failed: %s",
                            video_id,
                        )

                    # -----------------------------------------
                    # 14. Clean partial HLS artifacts.
                    # -----------------------------------------

                    try:

                        delete_hls_directory(
                            user_id=str(video["user_id"]),
                            video_id=video_id,
                            attempt_number=attempt_number,
                        )

                    except Exception:

                        logger.exception(
                            "HLS cleanup failed: %s (attempt %s)",
                            video_id,
                            attempt_number,
                        )

                    # -----------------------------------------
                    # 15. Retry if attempts remain.
                    # -----------------------------------------

                    if attempt_number < MAX_PROCESSING_ATTEMPTS:

                        db.execute(
                            text("""
                                UPDATE private.video_processing_outbox
                                SET
                                    payload =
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
                                "video_id": video_id,
                                "error": error,
                            },
                        )

                        db.commit()

                        delay = RETRY_DELAYS_SECONDS[
                            attempt_number - 1
                        ]

                        logger.warning(
                            "Retrying video %s in %s seconds.",
                            video_id,
                            delay,
                        )

                        time.sleep(delay)

                        continue

                    # -----------------------------------------
                    # 16. All attempts exhausted.
                    # -----------------------------------------

                    mark_processing_failed(
                        db,
                        video_id,
                        error,
                    )

                    logger.error(
                        "Video failed after %s attempts: %s",
                        MAX_PROCESSING_ATTEMPTS,
                        video_id,
                    )

                    return

        finally:

            # Always stop heartbeat:
            # success, failure, retry exhaustion, or exception.

            stop_processing_heartbeat(
                heartbeat_stop_event,
                heartbeat_thread,
            )


# ---------------------------------------------------------
# RECOVER INTERRUPTED PROCESSING AFTER API RESTART
# ---------------------------------------------------------

def recover_interrupted_video_processing() -> int:
    """
    Recover stale processing jobs after an API restart.

    The outbox heartbeat is checked first. If it is missing,
    videos.updated_at is used as a fallback.
    """

    recovered_count = 0

    with SessionLocal() as db:

        try:

            stale_videos = db.execute(
                text("""
                    SELECT
                        v.id
                    FROM public.videos v
                    INNER JOIN private.video_processing_outbox o
                        ON o.video_id = v.id
                    WHERE v.status = 'processing'
                      AND o.event_type = 'video.uploaded'
                      AND o.processed_at IS NULL
                      AND COALESCE(
                            o.locked_at,
                            v.updated_at
                          ) <
                          NOW() - (
                              INTERVAL '1 minute'
                              * :stale_minutes
                          )
                    FOR UPDATE OF v SKIP LOCKED
                """),
                {
                    "stale_minutes": STALE_PROCESSING_MINUTES,
                },
            ).mappings().all()

            for row in stale_videos:

                video_id = str(row["id"])

                error = (
                    "Processing was interrupted by an API "
                    "restart or timeout. Please retry."
                )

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
                        "video_id": video_id,
                    },
                )

                db.execute(
                    text("""
                        UPDATE private.video_processing_outbox
                        SET
                            processed_at = NOW(),
                            locked_at = NULL,
                            locked_by = NULL,
                            last_error = :error,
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
                        "video_id": video_id,
                        "error": error,
                    },
                )

                recovered_count += 1

            db.commit()

            logger.info(
                "Recovered %s interrupted video jobs.",
                recovered_count,
            )

            return recovered_count

        except Exception:

            db.rollback()

            logger.exception(
                "Could not recover interrupted video jobs."
            )

            return 0