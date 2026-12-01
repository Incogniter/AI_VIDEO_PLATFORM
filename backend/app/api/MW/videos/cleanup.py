import logging
from uuid import UUID
from urllib.parse import quote

import httpx

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET


logger = logging.getLogger(__name__)


def delete_storage_objects(paths: list[str]) -> None:
    """
    Delete one or more objects from Supabase Storage.
    """

    settings = get_settings()

    if (
        not settings.SUPABASE_URL
        or not settings.SUPABASE_SERVICE_ROLE_KEY
    ):
        raise RuntimeError(
            "Supabase Storage cleanup is not configured."
        )

    # Remove empty paths and duplicates.
    unique_paths = list(
        dict.fromkeys(
            path for path in paths if path
        )
    )

    if not unique_paths:
        return

    admin_key = settings.SUPABASE_SERVICE_ROLE_KEY

    headers = {
        "apikey": admin_key,
    }

    if not admin_key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {admin_key}"

    bucket = quote(VIDEO_STORAGE_BUCKET, safe="")

    url = (
        f"{settings.SUPABASE_URL}"
        f"/storage/v1/object/{bucket}"
    )

    try:
        # Supabase Storage bulk deletion.
        response = httpx.request(
            method="DELETE",
            url=url,
            headers=headers,
            json={
                "prefixes": unique_paths,
            },
            timeout=30.0,
        )

        response.raise_for_status()

    except httpx.HTTPStatusError as exc:
        logger.error(
            "Supabase Storage cleanup failed: status=%s body=%s",
            exc.response.status_code,
            exc.response.text[:500],
        )

        raise RuntimeError(
            "Could not delete video Storage objects."
        ) from exc

    except httpx.HTTPError as exc:
        logger.exception(
            "Supabase Storage request failed."
        )

        raise RuntimeError(
            "Could not connect to Supabase Storage."
        ) from exc

    logger.info(
        "Supabase Storage cleanup successful: deleted_paths=%s",
        len(unique_paths),
    )
def cleanup_processing_artifacts(
    thumbnail_path: str | None,
) -> None:
    """
    Remove a partially generated thumbnail after processing fails.

    The original video is retained so the failed record can be
    inspected or explicitly deleted.
    """

    if not thumbnail_path:
        return

    delete_storage_objects([thumbnail_path])

def delete_video(
    db: Session,
    user: dict,
    video_id: UUID,
) -> dict[str, str]:
    """
    Delete a ready or failed video's Storage objects and database record.

    Only the authenticated owner can delete their video.
    """

    try:
        user_id = UUID(str(user["id"]))

    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid user session is required.",
        ) from exc

    try:
        # 1. Lock and retrieve the video.
        video = db.execute(
            text("""
                SELECT
                    id,
                    user_id,
                    storage_path,
                    thumbnail_path,
                    status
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

        # 2. Only ready and failed videos can be deleted.
        # Uploading uses the cancellation endpoint.
        # Uploaded/processing videos may be handled by the worker.
        if video["status"] not in ("ready", "failed"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Only ready or failed videos can be deleted. "
                    "Cancel an active upload using the upload cancellation action."
                ),
            )

        # 3. Validate Storage paths.
        expected_prefix = f"videos/{user_id}/{video_id}/"

        storage_paths = [
            video["storage_path"],
            video["thumbnail_path"],
        ]

        for path in storage_paths:
            if path and not path.startswith(expected_prefix):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Invalid video Storage path.",
                )

        # 4. Delete original video and thumbnail from Storage.
        delete_storage_objects(storage_paths)

        # 5. Delete database record.
        # Outbox record is removed through ON DELETE CASCADE.
        result = db.execute(
            text("""
                DELETE FROM public.videos
                WHERE id = :video_id
                  AND user_id = :user_id
                  AND status IN ('ready', 'failed')
            """),
            {
                "video_id": str(video_id),
                "user_id": str(user_id),
            },
        )

        if result.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Video state changed during deletion.",
            )

        db.commit()

        logger.info(
            "Video deleted successfully: %s",
            video_id,
        )

        return {
            "video_id": str(video_id),
            "status": "deleted",
        }

    except HTTPException:
        db.rollback()
        raise

    except (SQLAlchemyError, httpx.HTTPError, RuntimeError) as exc:
        db.rollback()

        logger.exception(
            "Video deletion failed: video_id=%s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete this video. Please retry.",
        ) from exc