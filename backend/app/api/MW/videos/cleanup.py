import logging
from uuid import UUID

import httpx

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.streaming.storage import (
    delete_storage_objects as delete_storage_files,
    list_storage_objects,
)
from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# STORAGE CLEANUP
# ---------------------------------------------------------

def delete_storage_objects(paths: list[str]) -> int:
    """
    Delete exact Storage object paths using the shared
    Storage implementation.

    The shared implementation handles batching and
    Supabase Storage authentication.
    """

    unique_paths = list(
        dict.fromkeys(
            path.strip("/")
            for path in paths
            if path and path.strip("/")
        )
    )

    if not unique_paths:
        return 0

    return delete_storage_files(unique_paths)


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


# ---------------------------------------------------------
# DELETE VIDEO
# ---------------------------------------------------------

def delete_video(
    db: Session,
    user: dict,
    video_id: UUID,
) -> dict[str, str]:
    """
    Delete a ready or failed video's Storage objects and database record.

    Deletes:
        - Original uploaded video.
        - Generated thumbnail.
        - Every HLS playlist and segment.
        - HLS artifacts from all processing attempts.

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

        # -------------------------------------------------
        # 1. Lock and retrieve the video.
        # -------------------------------------------------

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

        # -------------------------------------------------
        # 2. Validate video state.
        # -------------------------------------------------

        if video["status"] not in ("ready", "failed"):

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Only ready or failed videos can be deleted. "
                    "Cancel an active upload using the upload "
                    "cancellation action."
                ),
            )

        # -------------------------------------------------
        # 3. Build and validate the video Storage prefix.
        # -------------------------------------------------

        expected_prefix = (
            f"videos/{user_id}/{video_id}/"
        )

        hls_prefix = f"{expected_prefix}hls"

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

        # -------------------------------------------------
        # 4. Discover all HLS artifacts.
        # -------------------------------------------------

        hls_paths = list_storage_objects(hls_prefix)

        # Ensure every discovered object belongs to this
        # video's HLS directory.
        validated_hls_paths = []

        for path in hls_paths:

            if not path.startswith(f"{hls_prefix}/"):

                logger.error(
                    "Unexpected HLS Storage path: video_id=%s path=%s",
                    video_id,
                    path,
                )

                raise RuntimeError(
                    "Invalid HLS Storage object discovered."
                )

            validated_hls_paths.append(path)

        # -------------------------------------------------
        # 5. Combine original, thumbnail and HLS objects.
        # -------------------------------------------------

        all_storage_paths = list(
            dict.fromkeys(
                path
                for path in (
                    storage_paths + validated_hls_paths
                )
                if path
            )
        )

        logger.info(
            "Deleting video Storage artifacts: "
            "video_id=%s original_and_thumbnail=%s "
            "hls_objects=%s total=%s",
            video_id,
            len([p for p in storage_paths if p]),
            len(validated_hls_paths),
            len(all_storage_paths),
        )

        # -------------------------------------------------
        # 6. Delete all Storage objects.
        # -------------------------------------------------

        deleted_count = delete_storage_objects(
            all_storage_paths
        )

        logger.info(
            "Video Storage cleanup completed: "
            "video_id=%s deleted_objects=%s",
            video_id,
            deleted_count,
        )

        # -------------------------------------------------
        # 7. Delete the database record.
        # -------------------------------------------------

        # The associated outbox record is expected to be
        # removed through its ON DELETE CASCADE constraint.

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

        # -------------------------------------------------
        # 8. Commit database deletion.
        # -------------------------------------------------

        db.commit()

        logger.info(
            "Video deleted successfully: "
            "video_id=%s storage_objects=%s",
            video_id,
            deleted_count,
        )

        return {
            "video_id": str(video_id),
            "status": "deleted",
        }

    except HTTPException:

        db.rollback()
        raise

    except (
        SQLAlchemyError,
        httpx.HTTPError,
        RuntimeError,
        ValueError,
    ) as exc:

        db.rollback()

        logger.exception(
            "Video deletion failed: video_id=%s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete this video. Please retry.",
        ) from exc