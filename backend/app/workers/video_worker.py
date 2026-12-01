import logging
import os
import signal
import socket
import time
from datetime import datetime
from uuid import uuid4

from sqlalchemy import text

from app.api.MW.videos.cleanup import (
    cleanup_processing_artifacts,
)
from app.api.MW.videos.processing import process_video
from app.db.session import SessionLocal


logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 2
LEASE_TIMEOUT_MINUTES = 15

MAX_PROCESSING_ATTEMPTS = 3
RETRY_DELAYS_SECONDS = {
    1: 5,
    2: 15,
}

WORKER_ID = (
    f"{socket.gethostname()}-{os.getpid()}-{uuid4()}"
)

RUNNING = True


def stop_worker(signum, frame):
    global RUNNING

    logger.info(
        "Worker received shutdown signal: %s",
        signum,
    )

    RUNNING = False


signal.signal(signal.SIGTERM, stop_worker)
signal.signal(signal.SIGINT, stop_worker)


def recover_exhausted_jobs() -> None:
    """
    A worker may crash during its third attempt.

    Once its lease expires, mark that video failed
    rather than allowing a fourth attempt.
    """

    with SessionLocal() as db:
        try:
            db.execute(
                text("""
                    UPDATE public.videos AS v
                    SET
                        status = 'failed',
                        updated_at = NOW()
                    FROM private.video_processing_outbox AS o
                    WHERE o.video_id = v.id
                      AND o.event_type = 'video.uploaded'
                      AND o.processed_at IS NULL
                      AND o.attempts >= :max_attempts
                      AND o.locked_at <
                          NOW() - make_interval(
                              mins => :lease_minutes
                          )
                      AND v.status = 'processing'
                """),
                {
                    "max_attempts": MAX_PROCESSING_ATTEMPTS,
                    "lease_minutes": LEASE_TIMEOUT_MINUTES,
                },
            )

            db.execute(
                text("""
                    UPDATE private.video_processing_outbox
                    SET
                        processed_at = NOW(),
                        last_error = COALESCE(
                            last_error,
                            'Worker lease expired after maximum attempts.'
                        ),
                        locked_at = NULL,
                        locked_by = NULL
                    WHERE processed_at IS NULL
                      AND attempts >= :max_attempts
                      AND locked_at <
                          NOW() - make_interval(
                              mins => :lease_minutes
                          )
                """),
                {
                    "max_attempts": MAX_PROCESSING_ATTEMPTS,
                    "lease_minutes": LEASE_TIMEOUT_MINUTES,
                },
            )

            db.commit()

        except Exception:
            db.rollback()
            logger.exception(
                "Could not recover exhausted video jobs."
            )


def claim_next_job() -> dict | None:
    """
    Claim one eligible outbox event.

    Row locking prevents multiple workers from
    claiming the same event concurrently.
    """

    with SessionLocal() as db:
        try:
            job = db.execute(
                text("""
                    SELECT
                        o.id AS outbox_id,
                        o.video_id,
                        o.attempts
                    FROM private.video_processing_outbox AS o
                    JOIN public.videos AS v
                      ON v.id = o.video_id
                    WHERE o.event_type = 'video.uploaded'
                      AND o.processed_at IS NULL
                      AND o.available_at <= NOW()
                      AND o.attempts < :max_attempts
                      AND (
                          o.locked_at IS NULL
                          OR o.locked_at <
                              NOW() - make_interval(
                                  mins => :lease_minutes
                              )
                      )
                      AND v.status IN ('uploaded', 'processing')
                    ORDER BY o.available_at, o.created_at
                    FOR UPDATE OF o SKIP LOCKED
                    LIMIT 1
                """),
                {
                    "max_attempts": MAX_PROCESSING_ATTEMPTS,
                    "lease_minutes": LEASE_TIMEOUT_MINUTES,
                },
            ).mappings().first()

            if not job:
                db.rollback()
                return None

            attempt = job["attempts"] + 1

            claimed = db.execute(
                text("""
                    UPDATE private.video_processing_outbox
                    SET
                        attempts = :attempt,
                        locked_at = NOW(),
                        locked_by = :worker_id,
                        last_error = NULL
                    WHERE id = :outbox_id
                      AND processed_at IS NULL
                    RETURNING video_id
                """),
                {
                    "attempt": attempt,
                    "worker_id": WORKER_ID,
                    "outbox_id": str(job["outbox_id"]),
                },
            ).scalar_one_or_none()

            if not claimed:
                db.rollback()
                return None

            video = db.execute(
                text("""
                    UPDATE public.videos
                    SET
                        status = 'processing',
                        updated_at = NOW()
                    WHERE id = :video_id
                      AND status IN ('uploaded', 'processing')
                    RETURNING
                        id,
                        user_id,
                        storage_path
                """),
                {
                    "video_id": str(job["video_id"]),
                },
            ).mappings().first()

            if not video:
                db.rollback()
                return None

            db.commit()

            return {
                "outbox_id": str(job["outbox_id"]),
                "video_id": str(video["id"]),
                "user_id": str(video["user_id"]),
                "storage_path": video["storage_path"],
                "attempt": attempt,
            }

        except Exception:
            db.rollback()
            logger.exception("Could not claim video job.")
            raise


def complete_job(
    job: dict,
    thumbnail_path: str,
    duration: float,
) -> None:

    with SessionLocal() as db:
        try:
            result = db.execute(
                text("""
                    UPDATE public.videos AS v
                    SET
                        thumbnail_path = :thumbnail_path,
                        duration_seconds = :duration,
                        status = 'ready',
                        updated_at = NOW()
                    FROM private.video_processing_outbox AS o
                    WHERE o.id = :outbox_id
                      AND o.video_id = v.id
                      AND o.locked_by = :worker_id
                      AND o.processed_at IS NULL
                      AND v.status = 'processing'
                """),
                {
                    "thumbnail_path": thumbnail_path,
                    "duration": duration,
                    "outbox_id": job["outbox_id"],
                    "worker_id": WORKER_ID,
                },
            )

            if result.rowcount != 1:
                raise RuntimeError(
                    "Job lease was lost before completion."
                )

            result = db.execute(
                text("""
                    UPDATE private.video_processing_outbox
                    SET
                        processed_at = NOW(),
                        locked_at = NULL,
                        locked_by = NULL,
                        last_error = NULL
                    WHERE id = :outbox_id
                      AND locked_by = :worker_id
                      AND processed_at IS NULL
                """),
                {
                    "outbox_id": job["outbox_id"],
                    "worker_id": WORKER_ID,
                },
            )

            if result.rowcount != 1:
                raise RuntimeError(
                    "Could not complete outbox event."
                )

            db.commit()

            logger.info(
                "Video ready: %s",
                job["video_id"],
            )

        except Exception:
            db.rollback()
            raise


def fail_job(
    job: dict,
    error: Exception,
) -> None:

    attempt = job["attempt"]
    video_id = job["video_id"]

    thumbnail_path = (
        f"videos/{job['user_id']}/{video_id}/thumbnail.jpg"
    )

    try:
        cleanup_processing_artifacts(thumbnail_path)
    except Exception:
        logger.exception(
            "Thumbnail cleanup failed: %s",
            video_id,
        )

    error_message = str(error)[:2000]

    with SessionLocal() as db:
        try:
            if attempt < MAX_PROCESSING_ATTEMPTS:
                delay = RETRY_DELAYS_SECONDS[attempt]

                db.execute(
                    text("""
                        UPDATE public.videos
                        SET
                            status = 'uploaded',
                            updated_at = NOW()
                        WHERE id = :video_id
                          AND status = 'processing'
                    """),
                    {"video_id": video_id},
                )

                db.execute(
                    text("""
                        UPDATE private.video_processing_outbox
                        SET
                            available_at =
                                NOW() + make_interval(
                                    secs => :delay
                                ),
                            locked_at = NULL,
                            locked_by = NULL,
                            last_error = :error,
                            payload =
                                COALESCE(payload, '{}'::jsonb)
                                || jsonb_build_object(
                                    'last_error', :error,
                                    'last_attempt_at', NOW()
                                )
                        WHERE id = :outbox_id
                          AND locked_by = :worker_id
                          AND processed_at IS NULL
                    """),
                    {
                        "delay": delay,
                        "error": error_message,
                        "outbox_id": job["outbox_id"],
                        "worker_id": WORKER_ID,
                    },
                )

                logger.warning(
                    "Video %s failed on attempt %s. "
                    "Retry scheduled in %s seconds.",
                    video_id,
                    attempt,
                    delay,
                )

            else:
                db.execute(
                    text("""
                        UPDATE public.videos
                        SET
                            status = 'failed',
                            updated_at = NOW()
                        WHERE id = :video_id
                          AND status = 'processing'
                    """),
                    {"video_id": video_id},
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
                        WHERE id = :outbox_id
                          AND locked_by = :worker_id
                          AND processed_at IS NULL
                    """),
                    {
                        "error": error_message,
                        "outbox_id": job["outbox_id"],
                        "worker_id": WORKER_ID,
                    },
                )

                logger.error(
                    "Video permanently failed: %s",
                    video_id,
                )

            db.commit()

        except Exception:
            db.rollback()
            logger.exception(
                "Could not record processing failure: %s",
                video_id,
            )
            raise


def process_job(job: dict) -> None:
    logger.info(
        "Processing video=%s attempt=%s worker=%s",
        job["video_id"],
        job["attempt"],
        WORKER_ID,
    )

    try:
        thumbnail_path, duration = process_video(job)

        complete_job(
            job,
            thumbnail_path,
            duration,
        )

    except Exception as exc:
        logger.exception(
            "Processing failed for video=%s",
            job["video_id"],
        )

        fail_job(job, exc)


def run_worker() -> None:
    logger.info(
        "Video worker started: %s",
        WORKER_ID,
    )

    while RUNNING:
        try:
            recover_exhausted_jobs()

            job = claim_next_job()

            if job:
                process_job(job)
                continue

        except Exception:
            logger.exception("Worker loop error.")

        time.sleep(POLL_INTERVAL_SECONDS)

    logger.info("Video worker stopped.")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s %(message)s"
        ),
    )

    run_worker()