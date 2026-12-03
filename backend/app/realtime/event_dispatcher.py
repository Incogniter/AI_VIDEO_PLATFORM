import asyncio
import logging
import socket
import uuid

from sqlalchemy import text

from app.db.session import SessionLocal
from app.realtime.connection_manager import manager


logger = logging.getLogger(__name__)

WORKER_ID = f"{socket.gethostname()}:{uuid.uuid4()}"

BATCH_SIZE = 50
POLL_INTERVAL = 0.5


def claim_pending_events() -> list[dict]:

    with SessionLocal() as db:

        rows = db.execute(
            text("""
                WITH pending AS (
                    SELECT id
                    FROM private.realtime_event_outbox
                    WHERE processed_at IS NULL
                      AND available_at <= NOW()
                      AND (
                          locked_at IS NULL
                          OR locked_at < NOW() - INTERVAL '30 seconds'
                      )
                    ORDER BY created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT :batch_size
                )

                UPDATE private.realtime_event_outbox AS o

                SET
                    locked_at = NOW(),
                    locked_by = :worker_id,
                    attempts = o.attempts + 1

                FROM pending

                WHERE o.id = pending.id

                RETURNING
                    o.id,
                    o.event_type,
                    o.aggregate_type,
                    o.aggregate_id,
                    o.actor_id,
                    o.payload,
                    o.created_at
            """),
            {
                "batch_size": BATCH_SIZE,
                "worker_id": WORKER_ID,
            },
        ).mappings().all()

        db.commit()

        return [dict(row) for row in rows]


def mark_event_processed(event_id: str) -> None:

    with SessionLocal() as db:

        db.execute(
            text("""
                UPDATE private.realtime_event_outbox

                SET
                    processed_at = NOW(),
                    locked_at = NULL,
                    locked_by = NULL,
                    last_error = NULL

                WHERE id = :event_id
                  AND locked_by = :worker_id
                  AND processed_at IS NULL
            """),
            {
                "event_id": event_id,
                "worker_id": WORKER_ID,
            },
        )

        db.commit()


def mark_event_failed(
    event_id: str,
    error: str,
) -> None:

    with SessionLocal() as db:

        db.execute(
            text("""
                UPDATE private.realtime_event_outbox

                SET
                    available_at =
                        NOW() + make_interval(
                            secs => LEAST(
                                300,
                                POWER(2, LEAST(attempts, 8))::integer
                            )
                        ),

                    locked_at = NULL,
                    locked_by = NULL,
                    last_error = :error

                WHERE id = :event_id
                  AND locked_by = :worker_id
                  AND processed_at IS NULL
            """),
            {
                "event_id": event_id,
                "worker_id": WORKER_ID,
                "error": error[:2000],
            },
        )

        db.commit()


def serialize_event(row: dict) -> dict:

    return {
        "type": row["event_type"],
        "event_id": str(row["id"]),
        "aggregate_type": row["aggregate_type"],
        "aggregate_id": str(row["aggregate_id"]),
        "actor_id": (
            str(row["actor_id"])
            if row["actor_id"]
            else None
        ),
        "payload": row["payload"],
        "created_at": (
            row["created_at"].isoformat()
            if row["created_at"]
            else None
        ),
    }


async def run_outbox_dispatcher(
    stop_event: asyncio.Event,
) -> None:

    logger.info("Realtime outbox dispatcher started.")

    while not stop_event.is_set():

        try:

            events = await asyncio.to_thread(
                claim_pending_events
            )

            if not events:

                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=POLL_INTERVAL,
                    )
                except asyncio.TimeoutError:
                    pass

                continue

            for row in events:

                if stop_event.is_set():
                    break

                event_id = str(row["id"])

                try:

                    event = serialize_event(row)

                    delivered = await manager.publish_event(event)

                    if delivered == 0:
                        logger.warning(
                            "Realtime event had no local WebSocket recipients. "
                            "event_id=%s type=%s aggregate=%s:%s",
                            event_id,
                            event["type"],
                            event["aggregate_type"],
                            event["aggregate_id"],
                        )
                    else:
                        logger.info(
                            "Realtime event delivered. "
                            "event_id=%s type=%s recipients=%s",
                            event_id,
                            event["type"],
                            delivered,
                        )

                    await asyncio.to_thread(
                        mark_event_processed,
                        event_id,
                    )

                    await asyncio.to_thread(
                        mark_event_processed,
                        event_id,
                    )

                except Exception as exc:

                    logger.exception(
                        "Realtime event dispatch failed: %s",
                        event_id,
                    )

                    try:
                        await asyncio.to_thread(
                            mark_event_failed,
                            event_id,
                            str(exc),
                        )
                    except Exception:
                        logger.exception(
                            "Could not update failed event: %s",
                            event_id,
                        )

        except Exception:

            logger.exception(
                "Realtime dispatcher encountered an error."
            )

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=2,
                )
            except asyncio.TimeoutError:
                pass

    logger.info("Realtime outbox dispatcher stopped.")