import json
import logging
from pathlib import PurePath
from uuid import UUID, uuid4
from urllib.parse import quote
import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.core.config import get_settings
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

def cancel_video_upload(
    db: Session,
    user: dict,
    video_id: UUID,
) -> dict[str, str]:

    user_id = _get_user_id(user)
    settings = get_settings()

    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Video upload cleanup is not configured.",
        )

    try:
        # Lock the video row so completion and cancellation cannot
        # modify the same upload simultaneously.
        video = db.execute(
            text("""
                SELECT id, storage_path, status
                FROM public.videos
                WHERE id = :id
                  AND user_id = :user_id
                FOR UPDATE
            """),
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

        # Completion wins if it already changed the status.
        if video["status"] != "uploading":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This upload has already completed or entered processing "
                    "and can no longer be cancelled."
                ),
            )

        # Validate that the object belongs to this user and video.
        expected_prefix = f"videos/{user_id}/{video_id}/"
        storage_path = video["storage_path"]

        if not storage_path.startswith(expected_prefix):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Invalid video storage path.",
            )

        # Delete the object through Supabase Storage API.
        admin_key = settings.SUPABASE_SERVICE_ROLE_KEY

        headers = {
            "apikey": admin_key,
        }

        # Legacy service_role keys are JWTs.
        # New sb_secret_ keys are not JWTs.
        if not admin_key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {admin_key}"

        bucket = quote(VIDEO_STORAGE_BUCKET, safe="")
        object_path = quote(storage_path, safe="/")

        storage_url = (
            f"{settings.SUPABASE_URL}/storage/v1/object/"
            f"{bucket}/{object_path}"
        )

        try:
            response = httpx.delete(
                storage_url,
                headers=headers,
                timeout=15.0,
            )
        except httpx.RequestError as exc:
            db.rollback()

            logger.exception(
                "Storage deletion failed for video_id=%s",
                video_id,
            )

            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not remove the uploaded video. Please retry.",
            ) from exc

        # A missing object is already in the desired state.
        if response.status_code not in (200, 204, 404):
            logger.error(
                "Storage deletion failed: status=%s body=%s",
                response.status_code,
                response.text[:500],
            )

            db.rollback()

            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not remove the uploaded video. Please retry.",
            )

        # Delete the database record only after Storage cleanup succeeds.
        result = db.execute(
            text("""
                DELETE FROM public.videos
                WHERE id = :id
                  AND user_id = :user_id
                  AND status = 'uploading'
            """),
            {
                "id": str(video_id),
                "user_id": str(user_id),
            },
        )

        if result.rowcount != 1:
            db.rollback()

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The upload state changed during cancellation.",
            )

        db.commit()

        return {
            "video_id": str(video_id),
            "status": "cancelled",
        }

    except HTTPException:
        if db.in_transaction():
            db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not cancel video upload video_id=%s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not cancel this video upload.",
        ) from exc
        
def create_signed_storage_urls(
    paths: list[str],
) -> dict[str, str]:

    settings = get_settings()

    if not paths:
        return {}

    if (
        not settings.SUPABASE_URL
        or not settings.SUPABASE_SERVICE_ROLE_KEY
    ):
        logger.error("Supabase Storage signing is not configured.")
        return {}

    unique_paths = list(dict.fromkeys(paths))

    admin_key = settings.SUPABASE_SERVICE_ROLE_KEY

    headers = {
        "apikey": admin_key,
        "Content-Type": "application/json",
    }

    if not admin_key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {admin_key}"

    url = (
        f"{settings.SUPABASE_URL}"
        f"/storage/v1/object/sign/{VIDEO_STORAGE_BUCKET}"
    )

    try:

        response = httpx.post(
            url,
            headers=headers,
            json={
                "expiresIn": 14400,
                "paths": unique_paths,
            },
            timeout=15.0,
        )

        response.raise_for_status()

        results = response.json()

        signed_urls = {}

        for item in results:

            path = item.get("path")
            signed_url = item.get("signedURL")

            if not path or not signed_url:
                continue

            if signed_url.startswith("http"):
                signed_urls[path] = signed_url
            else:
                signed_urls[path] = (
                    f"{settings.SUPABASE_URL}"
                    f"/storage/v1{signed_url}"
                )

        return signed_urls

    except (httpx.HTTPError, ValueError):

        logger.exception(
            "Could not generate signed Storage URLs."
        )

        return {}

def get_user_videos(
    db: Session,
    user: dict,
    limit: int = 20,
    offset: int = 0,
    owner_only: bool = False
) -> dict[str, object]:

    user_id = _get_user_id(user)

    try:
        if owner_only:
            visibility_filter = "user_id = :user_id"
        else:
            visibility_filter = """
                status = 'ready'
                AND (
                    visibility = 'public'
                    OR (
                        user_id = :user_id
                        AND visibility = 'private'
                    )
                )
            """

        total = db.execute(
            text(f"""
                SELECT COUNT(*)
                FROM public.videos
                WHERE {visibility_filter}
            """),
            {
                "user_id": str(user_id),
            },
        ).scalar_one()

        rows = db.execute(
            text(f"""
                SELECT
                    id,
                    title,
                    description,
                    storage_path,
                    thumbnail_path,
                    original_filename,
                    mime_type,
                    size_bytes,
                    duration_seconds,
                    visibility,
                    status,
                    created_at,
                    updated_at
                FROM public.videos
                WHERE {visibility_filter}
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

        # Collect original video and thumbnail paths.
        storage_paths = []

        for row in rows:
            if row["storage_path"]:
                storage_paths.append(row["storage_path"])

            if row["thumbnail_path"]:
                storage_paths.append(row["thumbnail_path"])

        # Generate signed URLs.
        signed_urls = create_signed_storage_urls(storage_paths)

        items = []

        for row in rows:
            items.append(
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
                    "thumbnail_url": (
                        signed_urls.get(row["thumbnail_path"])
                        if row["thumbnail_path"]
                        else None
                    ),
                    "video_url": (
                        signed_urls.get(row["storage_path"])
                        if row["storage_path"]
                        else None
                    ),
                }
            )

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

def get_my_videos(
    db: Session,
    user: dict,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, object]:
    return get_user_videos(
        db=db,
        user=user,
        limit=limit,
        offset=offset,
        owner_only=True,
    )

def update_video_visibility(
    db: Session,
    user: dict,
    video_id: UUID,
    visibility: str,
) -> dict[str, str]:

    user_id = _get_user_id(user)

    if visibility not in ("public", "private"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Visibility must be public or private.",
        )

    try:
        result = db.execute(
            text("""
                UPDATE public.videos
                SET
                    visibility = :visibility,
                    updated_at = NOW()
                WHERE id = :video_id
                  AND user_id = :user_id
                RETURNING id, visibility
            """),
            {
                "video_id": str(video_id),
                "user_id": str(user_id),
                "visibility": visibility,
            },
        ).mappings().first()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Video not found.",
            )

        db.commit()

        return {
            "video_id": str(result["id"]),
            "visibility": result["visibility"],
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not update video visibility: video_id=%s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update video visibility.",
        ) from exc
def retry_failed_video(
    db: Session,
    user: dict,
    video_id: UUID,
) -> dict[str, str]:

    user_id = _get_user_id(user)

    try:
        video = db.execute(
            text("""
                SELECT id, status
                FROM public.videos
                WHERE id = :video_id
                  AND user_id = :user_id
                FOR UPDATE
            """),
            {
                "video_id": str(video_id),
                "user_id": str(user_id),
            },
        ).mappings().first()

        if not video:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Video not found.",
            )

        if video["status"] != "failed":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only failed videos can be retried.",
            )

        # Reset the existing outbox event.
        outbox = db.execute(
            text("""
                UPDATE private.video_processing_outbox
                SET
                    attempts = 0,
                    processed_at = NULL,
                    available_at = NOW(),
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
                RETURNING id
            """),
            {
                "video_id": str(video_id),
            },
        ).first()

        if not outbox:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Processing event not found. "
                    "Cannot retry this video."
                ),
            )

        # Make the video eligible for worker processing.
        result = db.execute(
            text("""
                UPDATE public.videos
                SET
                    status = 'uploaded',
                    updated_at = NOW()
                WHERE id = :video_id
                  AND user_id = :user_id
                  AND status = 'failed'
            """),
            {
                "video_id": str(video_id),
                "user_id": str(user_id),
            },
        )

        if result.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Video state changed. Please retry again.",
            )

        db.commit()

        return {
            "video_id": str(video_id),
            "status": "uploaded",
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retry failed video: %s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retry video processing.",
        ) from exc
        
def get_recently_published_video(
    db: Session,
    user: dict,
) -> dict[str, object]:

    user_id = _get_user_id(user)

    try:
        rows = db.execute(
            text("""
                SELECT
                    id,
                    title,
                    description,
                    storage_path,
                    thumbnail_path,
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
                  AND visibility = 'public'
                  AND status = 'ready'
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
            """),
            {"user_id": str(user_id)},
        ).mappings().all()

        storage_paths = []

        for row in rows:
            if row["storage_path"]:
                storage_paths.append(row["storage_path"])

            if row["thumbnail_path"]:
                storage_paths.append(row["thumbnail_path"])

        signed_urls = create_signed_storage_urls(storage_paths)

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
                "thumbnail_url": (
                    signed_urls.get(row["thumbnail_path"])
                    if row["thumbnail_path"]
                    else None
                ),
                "video_url": (
                    signed_urls.get(row["storage_path"])
                    if row["storage_path"]
                    else None
                ),
            }
            for row in rows
        ]

        return {
            "items": items,
            "total": len(items),
            "limit": 1,
            "offset": 0,
        }

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve recently published video."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve your recently published video.",
        ) from exc
def get_public_videos(
    db: Session,
    limit: int = 20,
    offset: int = 0,
    search: str | None = None,
) -> dict[str, object]:

    search_term = search.strip() if search else None

    search_filter = ""
    params: dict[str, object] = {
        "limit": limit,
        "offset": offset,
    }

    if search_term:
        search_filter = """
            AND (
                title ILIKE :search
                OR description ILIKE :search
            )
        """
        params["search"] = f"%{search_term}%"

    try:
        total = db.execute(
            text(f"""
                SELECT COUNT(*)
                FROM public.videos
                WHERE visibility = 'public'
                  AND status = 'ready'
                  {search_filter}
            """),
            params,
        ).scalar_one()

        rows = db.execute(
            text(f"""
                SELECT
                    id,
                    title,
                    description,
                    storage_path,
                    thumbnail_path,
                    original_filename,
                    mime_type,
                    size_bytes,
                    duration_seconds,
                    visibility,
                    status,
                    created_at,
                    updated_at
                FROM public.videos
                WHERE visibility = 'public'
                  AND status = 'ready'
                  {search_filter}
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
                OFFSET :offset
            """),
            params,
        ).mappings().all()

        storage_paths = []

        for row in rows:
            if row["storage_path"]:
                storage_paths.append(row["storage_path"])

            if row["thumbnail_path"]:
                storage_paths.append(row["thumbnail_path"])

        signed_urls = create_signed_storage_urls(storage_paths)

        items = []

        for row in rows:
            items.append({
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
                "thumbnail_url": (
                    signed_urls.get(row["thumbnail_path"])
                    if row["thumbnail_path"]
                    else None
                ),
                "video_url": (
                    signed_urls.get(row["storage_path"])
                    if row["storage_path"]
                    else None
                ),
            })

        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception("Could not retrieve public videos")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve public videos.",
        ) from exc
 
def get_video_detail(
    db: Session,
    video_id: UUID,
    user: dict | None = None,
) -> dict[str, object]:

    user_id = None

    if user:
        user_id = str(_get_user_id(user))

    try:
        video = db.execute(
            text("""
                SELECT
                    v.id,
                    v.user_id,
                    v.title,
                    v.description,
                    v.storage_path,
                    v.thumbnail_path,
                    v.original_filename,
                    v.mime_type,
                    v.size_bytes,
                    v.duration_seconds,
                    v.visibility,
                    v.status,
                    v.created_at,
                    v.updated_at,

                    COALESCE(
                        NULLIF(BTRIM(p.display_name), ''),
                        NULLIF(BTRIM(u.raw_user_meta_data ->> 'display_name'), ''),
                        NULLIF(BTRIM(u.raw_user_meta_data ->> 'full_name'), ''),
                        NULLIF(BTRIM(u.raw_user_meta_data ->> 'name'), ''),
                        NULLIF(SPLIT_PART(u.email, '@', 1), ''),
                        'Creator'
                    ) AS creator_display_name,

                    COALESCE(
                        p.avatar_url,
                        u.raw_user_meta_data ->> 'avatar_url',
                        u.raw_user_meta_data ->> 'picture',
                        u.raw_user_meta_data ->> 'avatar'
                    ) AS creator_avatar_url,

                    COALESCE(p.bio, '') AS creator_bio

                FROM public.videos v

                LEFT JOIN public.profiles p
                    ON p.id = v.user_id

                LEFT JOIN auth.users u
                    ON u.id = v.user_id

                WHERE v.id = :video_id
                  AND v.status = 'ready'
                  AND (
                      v.visibility = 'public'
                      OR (
                          v.visibility = 'private'
                          AND v.user_id = :user_id
                      )
                  )

                LIMIT 1
            """),
            {
                "video_id": str(video_id),
                "user_id": user_id,
            },
        ).mappings().first()

        if not video:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Video not found or unavailable.",
            )

        if not video["storage_path"]:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Video playback is not available yet.",
            )

        storage_paths = [video["storage_path"]]

        if video["thumbnail_path"]:
            storage_paths.append(video["thumbnail_path"])

        signed_urls = create_signed_storage_urls(storage_paths)

        video_url = signed_urls.get(video["storage_path"])

        if not video_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not generate a video playback URL.",
            )

        thumbnail_url = (
            signed_urls.get(video["thumbnail_path"])
            if video["thumbnail_path"]
            else None
        )

        return {
            "video_id": str(video["id"]),

            "creator_id": str(video["user_id"]),
            "creator_display_name": video["creator_display_name"],
            "creator_avatar_url": video["creator_avatar_url"],
            "creator_bio": video["creator_bio"],

            "title": video["title"],
            "description": video["description"] or "",

            "original_filename": video["original_filename"],
            "mime_type": video["mime_type"],
            "size_bytes": video["size_bytes"],

            "duration_seconds": (
                float(video["duration_seconds"])
                if video["duration_seconds"] is not None
                else None
            ),

            "thumbnail_url": thumbnail_url,
            "video_url": video_url,

            "visibility": video["visibility"],
            "status": video["status"],

            "created_at": video["created_at"],
            "updated_at": video["updated_at"],
        }

    except HTTPException:
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve video detail: video_id=%s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve video details.",
        ) from exc