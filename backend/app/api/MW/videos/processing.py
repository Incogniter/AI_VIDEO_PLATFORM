import logging
import subprocess
import tempfile
import threading
import time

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
    expected_size_bytes: int,
) -> int:
    """
    Download the original video from Supabase Storage.

    Validates the downloaded file against the expected
    database size to detect incomplete downloads.
    """

    url = get_storage_object_url(storage_path)

    with httpx.Client(timeout=60.0) as client:

        with client.stream(
            "GET",
            url,
            headers=get_storage_headers(),
        ) as response:

            logger.info(
                "Original video download response: status=%s "
                "content_length=%s path=%s",
                response.status_code,
                response.headers.get("content-length", "unknown"),
                storage_path,
            )

            response.raise_for_status()

            with destination.open("wb") as file:

                for chunk in response.iter_bytes(1024 * 1024):

                    if chunk:
                        file.write(chunk)

    actual_size_bytes = destination.stat().st_size

    if actual_size_bytes <= 0:

        raise RuntimeError(
            f"Downloaded video is empty: {storage_path}"
        )

    if actual_size_bytes != expected_size_bytes:

        raise RuntimeError(
            "Downloaded video size mismatch: "
            f"expected={expected_size_bytes} bytes, "
            f"actual={actual_size_bytes} bytes, "
            f"storage_path={storage_path}"
        )

    logger.info(
        "Original video download verified: path=%s bytes=%s",
        storage_path,
        actual_size_bytes,
    )

    return actual_size_bytes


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
    """
    Extract video duration using FFprobe.

    Provides detailed diagnostics when FFprobe fails.
    """

    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(input_path),
    ]

    logger.info(
        "Inspecting source duration: file=%s size_bytes=%s",
        input_path,
        input_path.stat().st_size,
    )

    try:

        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )

    except subprocess.TimeoutExpired as exc:

        logger.exception(
            "FFprobe duration inspection timed out: %s",
            input_path,
        )

        raise RuntimeError(
            f"FFprobe timed out while reading {input_path.name}."
        ) from exc

    if result.returncode != 0:

        logger.error(
            "FFprobe duration inspection failed: file=%s "
            "exit_code=%s stdout=%s stderr=%s",
            input_path,
            result.returncode,
            (result.stdout or "")[-2000:],
            (result.stderr or "")[-4000:],
        )

        raise RuntimeError(
            "Could not read video duration. "
            f"FFprobe exit code: {result.returncode}. "
            f"Details: "
            f"{(result.stderr or 'No FFprobe error output')[-1000:]}"
        )

    raw_duration = (result.stdout or "").strip()

    if not raw_duration:

        logger.error(
            "FFprobe returned an empty duration: file=%s stderr=%s",
            input_path,
            (result.stderr or "")[-4000:],
        )

        raise RuntimeError(
            "FFprobe did not return a video duration. "
            "The source may be incomplete or unsupported."
        )

    try:

        duration = float(raw_duration)

    except ValueError as exc:

        logger.exception(
            "FFprobe returned an invalid duration: file=%s stdout=%r",
            input_path,
            raw_duration,
        )

        raise RuntimeError(
            f"FFprobe returned an invalid duration: {raw_duration!r}"
        ) from exc

    if duration <= 0:

        raise ValueError(
            f"Invalid video duration: {duration}"
        )

    logger.info(
        "FFprobe duration verified: file=%s duration_seconds=%.3f",
        input_path,
        duration,
    )

    return duration


def extract_thumbnail(
    input_path: Path,
    thumbnail_file: Path,
    duration: float,
) -> None:
    """
    Extract a thumbnail from the video.

    First attempts extraction at a suitable timestamp.
    Falls back to the first frame if necessary.
    """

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

    logger.warning(
        "Primary thumbnail extraction failed. "
        "Trying first-frame fallback: file=%s stderr=%s",
        input_path,
        (result.stderr or "")[-2000:],
    )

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

        raise RuntimeError(
            "Thumbnail extraction failed."
        )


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

            logger.error(
                "%s Video: %s",
                error,
                video_id,
            )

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
                    storage_path,
                    size_bytes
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
        # 3. Claim outbox event and increment attempts.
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
                            int(video["size_bytes"]),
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
                        # 9. Generate thumbnail FIRST.
                        # -------------------------------------

                        thumbnail_started_at = time.monotonic()

                        logger.info(
                            "Thumbnail generation started: "
                            "video_id=%s source=%s duration=%.2fs",
                            video_id,
                            input_path.name,
                            duration,
                        )

                        extract_thumbnail(
                            input_path,
                            thumbnail_file,
                            duration,
                        )

                        thumbnail_elapsed = (
                            time.monotonic() - thumbnail_started_at
                        )

                        logger.info(
                            "Thumbnail generation completed: "
                            "video_id=%s elapsed=%.2fs size_kb=%.2f",
                            video_id,
                            thumbnail_elapsed,
                            thumbnail_file.stat().st_size / 1024,
                        )

                        # -------------------------------------
                        # 10. Generate HLS AFTER thumbnail.
                        # -------------------------------------

                        hls_started_at = time.monotonic()

                        logger.info(
                            "HLS generation started: "
                            "video_id=%s source=%s",
                            video_id,
                            input_path.name,
                        )

                        hls_result = generate_hls(
                            input_path,
                            hls_directory,
                        )

                        hls_elapsed = (
                            time.monotonic() - hls_started_at
                        )

                        logger.info(
                            "HLS generation completed: "
                            "video_id=%s elapsed=%.2fs "
                            "resolutions=%s segments=%s",
                            video_id,
                            hls_elapsed,
                            hls_result["resolutions"],
                            hls_result["segment_count"],
                        )

                        # -------------------------------------
                        # 11. Validate generated artifacts.
                        # -------------------------------------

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

                        # -------------------------------------
                        # 12. Upload thumbnail.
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
                        # 13. Upload HLS files.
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
                    # 14. Update video and outbox atomically.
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
                    # 15. Clean partial thumbnail artifacts.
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
                    # 16. Clean partial HLS artifacts.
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
                    # 17. Retry if attempts remain.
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
                    # 18. All attempts exhausted.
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