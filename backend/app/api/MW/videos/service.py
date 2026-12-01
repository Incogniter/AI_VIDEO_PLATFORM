import json
import logging
from pathlib import PurePath
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.videos.constants import (
    MAX_VIDEO_UPLOAD_BYTES,
    TUS_CHUNK_SIZE_BYTES,
    VIDEO_MIME_TYPES_BY_EXTENSION,
    VIDEO_STORAGE_BUCKET,
)

logger = logging.getLogger(__name__)


def _get_user_id(user: dict) -> UUID:
    try:
        return UUID(str(user["id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid user session is required.",
        ) from exc


def initiate_video_upload(
    db: Session,
    user: dict,
    payload: dict,
) -> dict[str, object]:

    original_filename = PurePath(
        payload["filename"].replace("\\", "/")
    ).name.strip()

    extension = PurePath(original_filename).suffix.lower()

    mime_type = VIDEO_MIME_TYPES_BY_EXTENSION.get(extension)

    if not mime_type:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Use an MP4, MOV, M4V, or WebM video.",
        )

    size_bytes = payload["size_bytes"]

    if size_bytes < 1 or size_bytes > MAX_VIDEO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The video must be 50 MB or smaller.",
        )

    user_id = _get_user_id(user)

    video_id = uuid4()

    storage_path = (
        f"videos/{user_id}/{video_id}/original{extension}"
    )

    try:
        db.execute(
            text(
                """
                INSERT INTO public.videos (
                    id,
                    user_id,
                    title,
                    description,
                    storage_path,
                    original_filename,
                    mime_type,
                    size_bytes,
                    visibility,
                    status
                )
                VALUES (
                    :id,
                    :user_id,
                    :title,
                    :description,
                    :storage_path,
                    :original_filename,
                    :mime_type,
                    :size_bytes,
                    :visibility,
                    'uploading'
                )
                """
            ),
            {
                "id": str(video_id),
                "user_id": str(user_id),
                "title": payload["title"].strip(),
                "description": payload["description"].strip(),
                "storage_path": storage_path,
                "original_filename": original_filename,
                "mime_type": mime_type,
                "size_bytes": size_bytes,
                "visibility": payload["visibility"],
            },
        )

        db.commit()

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not create video upload record"
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not start this video upload.",
        ) from exc

    return {
        "video_id": str(video_id),
        "bucket_name": VIDEO_STORAGE_BUCKET,
        "storage_path": storage_path,
        "mime_type": mime_type,
        "chunk_size": TUS_CHUNK_SIZE_BYTES,
    }


def complete_video_upload(
    db: Session,
    user: dict,
    video_id: UUID,
) -> dict[str, str]:

    user_id = _get_user_id(user)

    try:
        video = db.execute(
            text(
                """
                SELECT
                    id,
                    user_id,
                    title,
                    storage_path,
                    mime_type,
                    size_bytes,
                    visibility,
                    status
                FROM public.videos
                WHERE id = :id
                  AND user_id = :user_id
                FOR UPDATE
                """
            ),
            {
                "id": str(video_id),
                "user_id": str(user_id),
            },
        ).mappings().first()

        if not video:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Video upload not found.",
            )

        if video["status"] == "uploaded":
            db.commit()

            return {
                "video_id": str(video_id),
                "status": "uploaded",
            }

        if video["status"] != "uploading":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This video upload cannot be completed.",
            )

        expected_prefix = f"videos/{user_id}/{video_id}/"

        if not video["storage_path"].startswith(expected_prefix):
            logger.error(
                "Video upload path does not match owner and ID: video_id=%s",
                video_id,
            )

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This video upload cannot be completed.",
            )

        stored_object = db.execute(
            text(
                """
                SELECT metadata
                FROM storage.objects
                WHERE bucket_id = :bucket_id
                  AND name = :storage_path
                """
            ),
            {
                "bucket_id": VIDEO_STORAGE_BUCKET,
                "storage_path": video["storage_path"],
            },
        ).mappings().first()

        if not stored_object:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The video has not finished uploading.",
            )

        metadata = stored_object["metadata"] or {}

        actual_size = int(metadata.get("size", 0))

        actual_mime_type = (
            metadata.get("mimetype")
            or metadata.get("contentType")
        )

        if actual_size < 1 or actual_size > MAX_VIDEO_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="The uploaded video exceeds the 50 MB limit.",
            )

        if actual_size != video["size_bytes"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The uploaded video size did not match the upload request.",
            )

        if (
            actual_mime_type
            and actual_mime_type != video["mime_type"]
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The uploaded video type did not match the upload request.",
            )

        db.execute(
            text(
                """
                UPDATE public.videos
                SET
                    status = 'uploaded',
                    size_bytes = :size_bytes,
                    updated_at = NOW()
                WHERE id = :id
                """
            ),
            {
                "size_bytes": actual_size,
                "id": str(video_id),
            },
        )

        event_payload = json.dumps(
            {
                "video_id": str(video_id),
                "user_id": str(user_id),
                "storage_path": video["storage_path"],
                "mime_type": video["mime_type"],
                "size_bytes": actual_size,
                "visibility": video["visibility"],
            }
        )

        db.execute(
            text(
                """
                INSERT INTO private.video_processing_outbox (
                    video_id,
                    event_type,
                    payload
                )
                VALUES (
                    :video_id,
                    'video.uploaded',
                    CAST(:payload AS jsonb)
                )
                ON CONFLICT (video_id, event_type)
                DO NOTHING
                """
            ),
            {
                "video_id": str(video_id),
                "payload": event_payload,
            },
        )

        db.commit()

    except HTTPException:
        if db.in_transaction():
            db.rollback()

        raise

    except (
        SQLAlchemyError,
        TypeError,
        ValueError,
    ) as exc:
        db.rollback()

        logger.exception(
            "Could not confirm video upload"
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not confirm this video upload.",
        ) from exc

    return {
        "video_id": str(video_id),
        "status": "uploaded",
    }

def get_user_videos(
    db: Session,
    user: dict,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, object]:

    user_id = _get_user_id(user)

    try:
        total = db.execute(
            text("""
                SELECT COUNT(*)
                FROM public.videos
                WHERE user_id = :user_id
            """),
            {"user_id": str(user_id)},
        ).scalar_one()

        rows = db.execute(
            text("""
                SELECT
                    id,
                    title,
                    description,
                    original_filename,
                    mime_type,
                    size_bytes,
                    duration_seconds,
                    visibility,
                    status,
                    created_at,
                    updated_at
                FROM public.videos
                WHERE user_id = :user_id
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
                OFFSET :offset
            """),
            {
                "user_id": str(user_id),
                "limit": limit,
                "offset": offset,
            },
        ).mappings().all()

        items = [
            {
                "video_id": str(row["id"]),
                "title": row["title"],
                "description": row["description"] or "",
                "original_filename": row["original_filename"],
                "mime_type": row["mime_type"],
                "size_bytes": row["size_bytes"],
                "duration_seconds": (
                    float(row["duration_seconds"])
                    if row["duration_seconds"] is not None
                    else None
                ),
                "visibility": row["visibility"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not fetch videos for user_id=%s",
            user_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve your videos.",
        ) from exc