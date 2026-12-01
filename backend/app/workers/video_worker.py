import logging
import os
import signal
import socket
import threading
import time

from uuid import uuid4

from sqlalchemy import text

from app.api.MW.videos.processing import process_video
from app.db.session import SessionLocal


logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 2

LEASE_TIMEOUT_MINUTES = 15
HEARTBEAT_INTERVAL_SECONDS = 30

MAX_PROCESSING_ATTEMPTS = 3

RETRY_DELAYS_SECONDS = {
    1: 5,
    2: 15,
}

WORKER_ID = (
    f"{socket.gethostname()}-{os.getpid()}-{uuid4()}"
)

RUNNING = True


# --------------------------------------------------
# SHUTDOWN
# --------------------------------------------------

def stop_worker(signum, frame):
    global RUNNING

    logger.info(
        "Worker received shutdown signal: %s",
        signum,
    )

    RUNNING = False


signal.signal(signal.SIGTERM, stop_worker)
signal.signal(signal.SIGINT, stop_worker)


# --------------------------------------------------
# HEARTBEAT
# --------------------------------------------------

def heartbeat_loop(
    outbox_id: str,
    stop_event: threading.Event,
    lease_lost: threading.Event,
):
    """
    Renew the job lease while video processing runs.

    Uses a separate database session because the
    processing thread may already be using its own.
    """

    while not stop_event.wait(
        HEARTBEAT_INTERVAL_SECONDS
    ):
        try:
            with SessionLocal() as db:

                result = db.execute(
                    text("""
                        UPDATE private.video_processing_outbox
                        SET locked_at = NOW()
                        WHERE id = :outbox_id
                          AND locked_by = :worker_id
                          AND processed_at IS NULL
                    """),
                    {
                        "outbox_id": outbox_id,
                        "worker_id": WORKER_ID,
                    },
                )

                db.commit()

                if result.rowcount != 1:
                    logger.error(
                        "Worker lost lease for job %s",
                        outbox_id,
                    )

                    lease_lost.set()
                    return

                logger.debug(
                    "Heartbeat renewed for job %s",
                    outbox_id,
                )

        except Exception:
            logger.exception(
                "Heartbeat failed for job %s",
                outbox_id,
            )


# --------------------------------------------------
# OWNERSHIP VALIDATION
# --------------------------------------------------

def lock_owned_job(db, job: dict):
    """
    Lock the outbox row and verify that this worker
    still owns the job.

    Must be called inside a transaction.
    """

    result = db.execute(
        text("""
            SELECT
                id,
                video_id,
                attempts,
                locked_by,
                processed_at
            FROM private.video_processing_outbox
            WHERE id = :outbox_id
            FOR UPDATE
        """),
        {
            "outbox_id": job["outbox_id"],
        },
    ).mappings().first()

    if not result:
        raise RuntimeError(
            "Outbox job no longer exists."
        )

    if result["locked_by"] != WORKER_ID:
        raise RuntimeError(
            "Worker no longer owns this job."
        )

    if result["processed_at"] is not None:
        raise RuntimeError(
            "Job has already been processed."
        )

    return result


# --------------------------------------------------
# RECOVER EXHAUSTED JOBS
# --------------------------------------------------

def recover_exhausted_jobs() -> None:
    """
    Recover jobs whose final processing attempt
    crashed and whose lease has expired.
    """

    with SessionLocal() as db:
        try:
            jobs = db.execute(
                text("""
                    SELECT
                        o.id AS outbox_id,
                        o.video_id
                    FROM private.video_processing_outbox AS o
                    WHERE o.event_type = 'video.uploaded'
                      AND o.processed_at IS NULL
                      AND o.attempts >= :max_attempts
                      AND o.locked_at <
                          NOW() - make_interval(
                              mins => :lease_minutes
                          )
                    ORDER BY o.created_at
                    FOR UPDATE OF o SKIP LOCKED
                """),
                {
                    "max_attempts": MAX_PROCESSING_ATTEMPTS,
                    "lease_minutes": LEASE_TIMEOUT_MINUTES,
                },
            ).mappings().all()

            for job in jobs:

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
                        "video_id": str(job["video_id"]),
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
                        WHERE id = :outbox_id
                          AND processed_at IS NULL
                    """),
                    {
                        "outbox_id": str(job["outbox_id"]),
                    },
                )

                logger.error(
                    "Recovered exhausted job: %s",
                    job["video_id"],
                )

            db.commit()

        except Exception:
            db.rollback()

            logger.exception(
                "Could not recover exhausted jobs."
            )


# --------------------------------------------------
# CLAIM NEXT JOB
# --------------------------------------------------

def claim_next_job() -> dict | None:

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
                      AND v.status IN (
                          'uploaded',
                          'processing'
                      )
                    ORDER BY o.available_at, o.created_at
                    LIMIT 1
                    FOR UPDATE OF o SKIP LOCKED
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
                      AND status IN (
                          'uploaded',
                          'processing'
                      )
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

            logger.exception(
                "Could not claim video job."
            )

            raise


# --------------------------------------------------
# COMPLETE JOB
# --------------------------------------------------

def complete_job(
    job: dict,
    thumbnail_path: str,
    duration: float,
) -> None:

    with SessionLocal() as db:
        try:
            # Lock and verify ownership first.
            lock_owned_job(db, job)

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
                    "video_id": job["video_id"],
                },
            )

            if result.rowcount != 1:
                raise RuntimeError(
                    "Could not update video status to ready."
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


# --------------------------------------------------
# FAIL JOB
# --------------------------------------------------

def fail_job(
    job: dict,
    error: Exception,
) -> None:

    attempt = job["attempt"]
    video_id = job["video_id"]

    error_message = str(error)[:2000]

    with SessionLocal() as db:
        try:
            # Never modify a job after losing ownership.
            lock_owned_job(db, job)

            if attempt < MAX_PROCESSING_ATTEMPTS:

                delay = RETRY_DELAYS_SECONDS[attempt]

                result = db.execute(
                    text("""
                        UPDATE public.videos
                        SET
                            status = 'uploaded',
                            updated_at = NOW()
                        WHERE id = :video_id
                          AND status = 'processing'
                    """),
                    {
                        "video_id": video_id,
                    },
                )

                if result.rowcount != 1:
                    raise RuntimeError(
                        "Could not reset video for retry."
                    )

                result = db.execute(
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

                if result.rowcount != 1:
                    raise RuntimeError(
                        "Could not schedule processing retry."
                    )

                logger.warning(
                    "Video %s failed on attempt %s. "
                    "Retry scheduled in %s seconds.",
                    video_id,
                    attempt,
                    delay,
                )

            else:

                result = db.execute(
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

                if result.rowcount != 1:
                    raise RuntimeError(
                        "Could not mark video as failed."
                    )

                result = db.execute(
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

                if result.rowcount != 1:
                    raise RuntimeError(
                        "Could not mark outbox event as failed."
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


# --------------------------------------------------
# PROCESS JOB
# --------------------------------------------------

def process_job(job: dict) -> None:

    logger.info(
        "Processing video=%s attempt=%s worker=%s",
        job["video_id"],
        job["attempt"],
        WORKER_ID,
    )

    stop_event = threading.Event()
    lease_lost = threading.Event()

    heartbeat = threading.Thread(
        target=heartbeat_loop,
        args=(
            job["outbox_id"],
            stop_event,
            lease_lost,
        ),
        daemon=True,
    )

    heartbeat.start()

    try:
        thumbnail_path, duration = process_video(job)

        if lease_lost.is_set():
            raise RuntimeError(
                "Worker lost its processing lease."
            )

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

        try:
            if not lease_lost.is_set():
                fail_job(job, exc)

        except Exception:
            logger.exception(
                "Could not handle failed job: %s",
                job["video_id"],
            )

    finally:
        stop_event.set()
        heartbeat.join(timeout=5)


# --------------------------------------------------
# WORKER LOOP
# --------------------------------------------------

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
            logger.exception(
                "Worker loop error."
            )

        time.sleep(POLL_INTERVAL_SECONDS)

    logger.info(
        "Video worker stopped."
    )


# --------------------------------------------------
# ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s %(message)s"
        ),
    )

    run_worker()