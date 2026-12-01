import json
import logging
from pathlib import PurePath
from urllib.parse import quote, parse_qs, urljoin, urlparse
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.videos.constants import (
    MAX_VIDEO_UPLOAD_BYTES,
    SIGNED_UPLOAD_TTL_SECONDS,
    TUS_CHUNK_SIZE_BYTES,
    VIDEO_MIME_TYPES_BY_EXTENSION,
    VIDEO_STORAGE_BUCKET,
)
from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _storage_admin_headers() -> dict[str, str]:
    settings = get_settings()
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    if not settings.SUPABASE_URL or not key:
        raise HTTPException(status_code=503, detail="Video uploads are not configured.")

    headers = {"apikey": key, "Content-Type": "application/json"}
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _create_signed_upload_token(storage_path: str) -> str:
    settings = get_settings()
    encoded_path = quote(storage_path, safe="/")
    endpoint = (
        f"{settings.SUPABASE_URL}/storage/v1/object/upload/sign/"
        f"{VIDEO_STORAGE_BUCKET}/{encoded_path}"
    )
    try:
        response = httpx.post(
            endpoint,
            headers=_storage_admin_headers(),
            json={"upsert": False},
            timeout=10.0,
        )
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.exception("Could not create signed video upload token")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not prepare the video upload.",
        ) from exc

    token = body.get("token")
    if not token:
        signed_url = body.get("signedURL") or body.get("signedUrl") or body.get("url")
        if signed_url:
            token = parse_qs(urlparse(urljoin(settings.SUPABASE_URL, signed_url)).query).get("token", [None])[0]
    if not token:
        logger.error("Supabase Storage did not return a signed upload token")
        raise HTTPException(status_code=502, detail="Could not prepare the video upload.")
    return token


def initiate_video_upload(db: Session, user: dict, payload: dict) -> dict[str, object]:
    original_filename = PurePath(payload["filename"].replace("\\", "/")).name.strip()
    extension = PurePath(original_filename).suffix.lower()
    mime_type = VIDEO_MIME_TYPES_BY_EXTENSION.get(extension)
    if not mime_type:
        raise HTTPException(status_code=415, detail="Use an MP4, MOV, M4V, or WebM video.")

    size_bytes = payload["size_bytes"]
    if size_bytes < 1 or size_bytes > MAX_VIDEO_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The video must be 50 MB or smaller.")

    try:
        user_id = UUID(str(user["id"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="A valid user session is required.") from exc

    video_id = uuid4()
    storage_path = f"videos/{user_id}/{video_id}/original{extension}"    
    try:
        db.execute(
            text(
                """
                INSERT INTO public.videos (
                    id, user_id, title, description, storage_path,
                    original_filename, mime_type, size_bytes, visibility, status
                ) VALUES (
                    :id, :user_id, :title, :description, :storage_path,
                    :original_filename, :mime_type, :size_bytes, :visibility, 'uploading'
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
        logger.exception("Could not create video upload record")
        raise HTTPException(status_code=503, detail="Could not start this video upload.") from exc

    try:
        upload_token = _create_signed_upload_token(storage_path)
    except HTTPException:
        db.execute(
            text("UPDATE public.videos SET status = 'failed', updated_at = NOW() WHERE id = :id"),
            {"id": str(video_id)},
        )
        db.commit()
        raise

    return {
        "video_id": str(video_id),
        "bucket_name": VIDEO_STORAGE_BUCKET,
        "storage_path": storage_path,
        "upload_token": upload_token,
        "mime_type": mime_type,
        "expires_in": SIGNED_UPLOAD_TTL_SECONDS,
        "chunk_size": TUS_CHUNK_SIZE_BYTES,
    }


def refresh_video_upload_token(db: Session, user: dict, video_id: UUID) -> dict[str, object]:
    try:
        user_id = UUID(str(user["id"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=401,
            detail="A valid user session is required."
        ) from exc

    try:
        video = db.execute(
            text(
                """
                SELECT storage_path, mime_type, status
                FROM public.videos
                WHERE id = :id
                  AND user_id = :user_id
                  AND created_at > NOW() - INTERVAL '24 hours'
                """
            ),
            {
                "id": str(video_id),
                "user_id": str(user_id)
            },
        ).mappings().first()

        db.rollback()

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not resume this video upload."
        ) from exc

    if not video:
        raise HTTPException(
            status_code=404,
            detail="Video upload not found."
        )

    expected_prefix = f"videos/{user_id}/{video_id}/"

    if not video["storage_path"].startswith(expected_prefix):
        logger.error(
            "Video upload path does not match its owner and id: video_id=%s",
            video_id
        )
        raise HTTPException(
            status_code=409,
            detail="This video upload cannot be resumed."
        )

    if video["status"] != "uploading":
        raise HTTPException(
            status_code=409,
            detail="This video is not waiting for an upload."
        )

    upload_token = _create_signed_upload_token(video["storage_path"])

    return {
        "video_id": str(video_id),
        "bucket_name": VIDEO_STORAGE_BUCKET,
        "storage_path": video["storage_path"],
        "upload_token": upload_token,
        "mime_type": video["mime_type"],
        "expires_in": SIGNED_UPLOAD_TTL_SECONDS,
        "chunk_size": TUS_CHUNK_SIZE_BYTES,
    }
def complete_video_upload(db: Session, user: dict, video_id: UUID) -> dict[str, str]:
    try:
        user_id = UUID(str(user["id"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="A valid user session is required.") from exc

    try:
        video = db.execute(
            text(
                """
                SELECT id, user_id, title, storage_path, mime_type, size_bytes,
                       visibility, status
                FROM public.videos
                WHERE id = :id AND user_id = :user_id
                FOR UPDATE
                """
            ),
            {"id": str(video_id), "user_id": str(user_id)},
        ).mappings().first()
        if not video:
            raise HTTPException(status_code=404, detail="Video upload not found.")
        if video["status"] == "uploaded":
            db.commit()
            return {"video_id": str(video_id), "status": "uploaded"}
        if video["status"] != "uploading":
            raise HTTPException(status_code=409, detail="This video upload cannot be completed.")

        stored_object = db.execute(
            text(
                """
                SELECT metadata
                FROM storage.objects
                WHERE bucket_id = :bucket_id AND name = :storage_path
                """
            ),
            {"bucket_id": VIDEO_STORAGE_BUCKET, "storage_path": video["storage_path"]},
        ).mappings().first()
        if not stored_object:
            raise HTTPException(status_code=409, detail="The video has not finished uploading.")

        metadata = stored_object["metadata"] or {}
        actual_size = int(metadata.get("size", 0))
        actual_mime_type = metadata.get("mimetype") or metadata.get("contentType")
        if actual_size < 1 or actual_size > MAX_VIDEO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="The uploaded video exceeds the 50 MB limit.")
        if actual_size != video["size_bytes"]:
            raise HTTPException(status_code=422, detail="The uploaded video size did not match the upload request.")
        if actual_mime_type and actual_mime_type != video["mime_type"]:
            raise HTTPException(status_code=422, detail="The uploaded video type did not match the upload request.")

        db.execute(
            text(
                """
                UPDATE public.videos
                SET status = 'uploaded', size_bytes = :size_bytes, updated_at = NOW()
                WHERE id = :id
                """
            ),
            {"size_bytes": actual_size, "id": str(video_id)},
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
                INSERT INTO private.video_processing_outbox (video_id, event_type, payload)
                VALUES (:video_id, 'video.uploaded', CAST(:payload AS jsonb))
                ON CONFLICT (video_id, event_type) DO NOTHING
                """
            ),
            {"video_id": str(video_id), "payload": event_payload},
        )
        db.commit()
    except HTTPException:
        if db.in_transaction():
            db.rollback()
        raise
    except (SQLAlchemyError, TypeError, ValueError) as exc:
        db.rollback()
        logger.exception("Could not confirm video upload")
        raise HTTPException(status_code=503, detail="Could not confirm this video upload.") from exc

    return {"video_id": str(video_id), "status": "uploaded"}
