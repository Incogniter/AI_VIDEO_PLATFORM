import hashlib
import hmac
import logging
import secrets

from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4

from fastapi import HTTPException
from livekit import api
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings


logger = logging.getLogger(__name__)

TOKEN_TTL_MINUTES = 20


# =========================================================
# CONFIGURATION
# =========================================================

def get_livekit_config():

    settings = get_settings()

    livekit_url = settings.LIVEKIT_URL.strip().rstrip("/")
    api_key = settings.LIVEKIT_API_KEY.strip()
    api_secret = settings.LIVEKIT_API_SECRET.strip()

    if not livekit_url or not api_key or not api_secret:
        raise HTTPException(
            status_code=503,
            detail="Live streaming is not configured.",
        )

    parsed = urlsplit(livekit_url)

    if parsed.scheme not in ("ws", "wss", "http", "https"):
        raise HTTPException(
            status_code=503,
            detail="Invalid LiveKit server URL.",
        )

    if not parsed.netloc:
        raise HTTPException(
            status_code=503,
            detail="Invalid LiveKit server URL.",
        )

    return livekit_url, api_key, api_secret


def get_livekit_api_url(livekit_url: str) -> str:

    parsed = urlsplit(livekit_url)

    scheme = {
        "wss": "https",
        "ws": "http",
        "https": "https",
        "http": "http",
    }[parsed.scheme]

    return urlunsplit(
        (
            scheme,
            parsed.netloc,
            parsed.path.rstrip("/"),
            "",
            "",
        )
    )


# =========================================================
# UTILITIES
# =========================================================

def hash_share_token(token: str) -> str:

    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def get_display_name(user: dict | None) -> str:

    if not user:
        return "Viewer"

    metadata = user.get("user_metadata") or {}

    return (
        metadata.get("full_name")
        or metadata.get("name")
        or user.get("email")
        or "Streamline User"
    )[:80]


def serialize_stream(row):

    return {
        "id": row["id"],
        "host_user_id": row["host_user_id"],
        "title": row["title"],
        "description": row["description"],
        "visibility": row["visibility"],
        "status": row["status"],
        "thumbnail_url": row["thumbnail_url"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "created_at": row["created_at"],
    }


# =========================================================
# LIVEKIT TOKEN GENERATION
# =========================================================

def generate_livekit_token(
    room_name: str,
    identity: str,
    display_name: str,
    can_publish: bool,
):

    _, api_key, api_secret = get_livekit_config()

    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_name(display_name)
        .with_ttl(
            timedelta(minutes=TOKEN_TTL_MINUTES)
        )
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=can_publish,
                can_subscribe=True,
                can_publish_data=can_publish,
            )
        )
    )

    return token.to_jwt()


# =========================================================
# CREATE STREAM
# =========================================================

def create_stream(
    db: Session,
    user: dict,
    payload: dict,
):

    stream_id = uuid4()

    room_name = f"streamline-{stream_id.hex}"

    title = payload["title"].strip()
    description = payload.get("description", "").strip()
    visibility = payload["visibility"]

    if not title:
        raise HTTPException(
            status_code=422,
            detail="Stream title cannot be empty.",
        )

    share_token = (
        secrets.token_urlsafe(32)
        if visibility == "unlisted"
        else None
    )

    try:

        row = db.execute(
            text("""
                INSERT INTO private.live_streams (
                    id,
                    host_user_id,
                    title,
                    description,
                    visibility,
                    status,
                    room_name,
                    share_token_hash
                )
                VALUES (
                    :id,
                    :host_user_id,
                    :title,
                    :description,
                    :visibility,
                    'created',
                    :room_name,
                    :share_token_hash
                )
                RETURNING *
            """),
            {
                "id": str(stream_id),
                "host_user_id": str(user["id"]),
                "title": title,
                "description": description,
                "visibility": visibility,
                "room_name": room_name,
                "share_token_hash": (
                    hash_share_token(share_token)
                    if share_token
                    else None
                ),
            },
        ).mappings().one()

        db.commit()

    except SQLAlchemyError as exc:

        db.rollback()

        logger.exception(
            "Live stream creation failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not create live stream.",
        ) from exc

    result = serialize_stream(row)

    if share_token:
        result["share_token"] = share_token

    return result


# =========================================================
# PUBLIC LIVE STREAMS
# =========================================================

def list_public_streams(
    db: Session,
    limit: int,
    offset: int,
):

    try:

        rows = db.execute(
            text("""
                SELECT
                    id,
                    host_user_id,
                    title,
                    description,
                    visibility,
                    status,
                    thumbnail_url,
                    started_at,
                    ended_at,
                    created_at
                FROM private.live_streams
                WHERE visibility = 'public'
                  AND status = 'live'
                ORDER BY started_at DESC
                LIMIT :limit OFFSET :offset
            """),
            {
                "limit": limit,
                "offset": offset,
            },
        ).mappings().all()

        total = db.execute(
            text("""
                SELECT COUNT(*)
                FROM private.live_streams
                WHERE visibility = 'public'
                  AND status = 'live'
            """)
        ).scalar_one()

        return {
            "items": [
                serialize_stream(row)
                for row in rows
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:

        logger.exception(
            "Failed to retrieve public streams"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve live streams.",
        ) from exc


# =========================================================
# USER'S STREAMS
# =========================================================

def list_my_streams(
    db: Session,
    user: dict,
    limit: int,
    offset: int,
):

    try:

        rows = db.execute(
            text("""
                SELECT
                    id,
                    host_user_id,
                    title,
                    description,
                    visibility,
                    status,
                    thumbnail_url,
                    started_at,
                    ended_at,
                    created_at
                FROM private.live_streams
                WHERE host_user_id = :user_id
                ORDER BY created_at DESC
                LIMIT :limit OFFSET :offset
            """),
            {
                "user_id": str(user["id"]),
                "limit": limit,
                "offset": offset,
            },
        ).mappings().all()

        total = db.execute(
            text("""
                SELECT COUNT(*)
                FROM private.live_streams
                WHERE host_user_id = :user_id
            """),
            {
                "user_id": str(user["id"]),
            },
        ).scalar_one()

        return {
            "items": [
                serialize_stream(row)
                for row in rows
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:

        logger.exception(
            "Failed to retrieve user's streams"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve your streams.",
        ) from exc


# =========================================================
# GET STREAM ROW
# =========================================================

def get_stream_row(
    db: Session,
    stream_id: UUID,
):

    try:

        return db.execute(
            text("""
                SELECT *
                FROM private.live_streams
                WHERE id = :stream_id
            """),
            {
                "stream_id": str(stream_id),
            },
        ).mappings().first()

    except SQLAlchemyError as exc:

        logger.exception(
            "Failed to retrieve stream"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve stream.",
        ) from exc


# =========================================================
# GET STREAM DETAILS
# =========================================================

def get_stream(
    db: Session,
    stream_id: UUID,
    user: dict | None,
):

    row = get_stream_row(
        db,
        stream_id,
    )

    if not row:
        raise HTTPException(
            status_code=404,
            detail="Stream not found.",
        )

    is_host = (
        user is not None
        and str(user["id"]) == str(row["host_user_id"])
    )

    if not is_host:

        if not (
            row["visibility"] == "public"
            and row["status"] == "live"
        ):

            raise HTTPException(
                status_code=404,
                detail="Stream not found.",
            )

    return serialize_stream(row)


# =========================================================
# RESOLVE UNLISTED STREAM
# =========================================================

def get_unlisted_stream(
    db: Session,
    share_token: str,
):

    try:

        row = db.execute(
            text("""
                SELECT
                    id,
                    host_user_id,
                    title,
                    description,
                    visibility,
                    status,
                    thumbnail_url,
                    started_at,
                    ended_at,
                    created_at
                FROM private.live_streams
                WHERE visibility = 'unlisted'
                  AND share_token_hash = :token_hash
                  AND status = 'live'
            """),
            {
                "token_hash": hash_share_token(share_token),
            },
        ).mappings().first()

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Stream not found.",
            )

        return serialize_stream(row)

    except HTTPException:
        raise

    except SQLAlchemyError as exc:

        logger.exception(
            "Failed to resolve unlisted stream"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve stream.",
        ) from exc


# =========================================================
# START STREAM
# =========================================================

def start_stream(
    db: Session,
    stream_id: UUID,
    user: dict,
):

    livekit_url, _, _ = get_livekit_config()

    try:

        row = db.execute(
            text("""
                SELECT *
                FROM private.live_streams
                WHERE id = :stream_id
                FOR UPDATE
            """),
            {
                "stream_id": str(stream_id),
            },
        ).mappings().first()

        if not row or str(row["host_user_id"]) != str(user["id"]):

            raise HTTPException(
                status_code=404,
                detail="Stream not found.",
            )

        if row["status"] == "ended":

            raise HTTPException(
                status_code=409,
                detail="This stream has already ended.",
            )

        # Generate the token before changing the DB state.
        token = generate_livekit_token(
            room_name=row["room_name"],
            identity=str(user["id"]),
            display_name=get_display_name(user),
            can_publish=True,
        )

        if row["status"] == "created":

            db.execute(
                text("""
                    UPDATE private.live_streams
                    SET
                        status = 'live',
                        started_at = NOW(),
                        updated_at = NOW()
                    WHERE id = :stream_id
                """),
                {
                    "stream_id": str(stream_id),
                },
            )

        db.commit()

    except HTTPException:

        db.rollback()
        raise

    except SQLAlchemyError as exc:

        db.rollback()

        logger.exception(
            "Failed to start stream"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not start stream.",
        ) from exc

    return {
        "stream_id": stream_id,
        "status": "live",
        "livekit_url": livekit_url,
        "room_name": row["room_name"],
        "token": token,
        "role": "host",
        "token_expires_in": TOKEN_TTL_MINUTES * 60,
    }


# =========================================================
# VIEWER / HOST TOKEN
# =========================================================

def get_viewer_token(
    db: Session,
    stream_id: UUID,
    user: dict | None,
    share_token: str | None,
):

    row = get_stream_row(
        db,
        stream_id,
    )

    if not row or row["status"] != "live":

        raise HTTPException(
            status_code=404,
            detail="Live stream not found.",
        )

    is_host = (
        user is not None
        and str(user["id"]) == str(row["host_user_id"])
    )

    if not is_host:

        if row["visibility"] == "public":
            pass

        elif row["visibility"] == "unlisted":

            expected_hash = row["share_token_hash"]

            supplied_hash = (
                hash_share_token(share_token)
                if share_token
                else ""
            )

            if not (
                expected_hash
                and hmac.compare_digest(
                    expected_hash,
                    supplied_hash,
                )
            ):

                raise HTTPException(
                    status_code=404,
                    detail="Live stream not found.",
                )

        else:

            raise HTTPException(
                status_code=404,
                detail="Live stream not found.",
            )

    identity = (
        str(user["id"])
        if user
        else f"guest-{secrets.token_urlsafe(12)}"
    )

    token = generate_livekit_token(
        room_name=row["room_name"],
        identity=identity,
        display_name=get_display_name(user),
        can_publish=is_host,
    )

    livekit_url, _, _ = get_livekit_config()

    return {
        "stream_id": stream_id,
        "livekit_url": livekit_url,
        "room_name": row["room_name"],
        "token": token,
        "role": "host" if is_host else "viewer",
        "token_expires_in": TOKEN_TTL_MINUTES * 60,
    }


# =========================================================
# END STREAM
# =========================================================

async def end_stream(
    db: Session,
    stream_id: UUID,
    user: dict,
):

    try:

        row = db.execute(
            text("""
                SELECT *
                FROM private.live_streams
                WHERE id = :stream_id
                FOR UPDATE
            """),
            {
                "stream_id": str(stream_id),
            },
        ).mappings().first()

        if not row or str(row["host_user_id"]) != str(user["id"]):

            raise HTTPException(
                status_code=404,
                detail="Stream not found.",
            )

        if row["status"] != "ended":

            db.execute(
                text("""
                    UPDATE private.live_streams
                    SET
                        status = 'ended',
                        ended_at = NOW(),
                        updated_at = NOW()
                    WHERE id = :stream_id
                """),
                {
                    "stream_id": str(stream_id),
                },
            )

        db.commit()

    except HTTPException:

        db.rollback()
        raise

    except SQLAlchemyError as exc:

        db.rollback()

        logger.exception(
            "Failed to end stream"
        )

        raise HTTPException(
            status_code=503,
            detail="Could not end stream.",
        ) from exc

    # End the LiveKit room and disconnect its participants.
    try:

        livekit_url, api_key, api_secret = get_livekit_config()

        api_url = get_livekit_api_url(
            livekit_url
        )

        client = api.LiveKitAPI(
            api_url,
            api_key=api_key,
            api_secret=api_secret,
        )

        try:

            await client.room.delete_room(
                api.DeleteRoomRequest(
                    room=row["room_name"],
                )
            )

        finally:

            await client.aclose()

    except Exception:

        logger.exception(
            "LiveKit room cleanup failed for stream %s",
            stream_id,
        )

    return {
        "stream_id": stream_id,
        "status": "ended",
    }