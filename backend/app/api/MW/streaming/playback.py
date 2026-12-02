import logging
import re
from pathlib import PurePosixPath
from uuid import UUID

import httpx

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.streaming.storage import (
    get_storage_headers,
    get_storage_object_url,
)
from app.api.MW.videos.constants import VIDEO_STORAGE_BUCKET
from app.api.MW.videos.service import create_signed_storage_urls
from app.core.config import get_settings


logger = logging.getLogger(__name__)

HLS_SIGNED_URL_TTL_SECONDS = 14400

VARIANT_PATTERN = re.compile(r"^(\d{3,4})p$")


def _get_user_id(user: dict | None) -> str | None:
    if not user:
        return None

    try:
        return str(UUID(str(user["id"])))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid user session is required.",
        ) from exc


def _get_authorized_video(
    db: Session,
    video_id: UUID,
    user: dict | None,
) -> dict:

    user_id = _get_user_id(user)

    try:
        video = db.execute(
            text("""
                SELECT
                    id,
                    user_id,
                    visibility,
                    status,
                    hls_path
                FROM public.videos
                WHERE id = :video_id
                LIMIT 1
            """),
            {
                "video_id": str(video_id),
            },
        ).mappings().first()

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve HLS video record: %s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve video playback information.",
        ) from exc

    if not video or video["status"] != "ready":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Video not found or unavailable.",
        )

    is_owner = (
        user_id is not None
        and str(video["user_id"]) == user_id
    )

    if video["visibility"] == "private" and not is_owner:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Video not found or unavailable.",
        )

    hls_path = video["hls_path"]

    if not hls_path:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="HLS playback is not available for this video yet.",
        )

    expected_prefix = (
        f"videos/{video['user_id']}/{video_id}/hls/"
    )

    if (
        not hls_path.startswith(expected_prefix)
        or not hls_path.endswith("/master.m3u8")
    ):
        logger.error(
            "Invalid HLS storage path for video_id=%s",
            video_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invalid video streaming configuration.",
        )

    return dict(video)


def _download_storage_text(storage_path: str) -> str:

    settings = get_settings()

    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Video storage is not configured.",
        )

    try:
        response = httpx.get(
            get_storage_object_url(storage_path),
            headers=get_storage_headers(),
            timeout=15.0,
        )

        if response.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Streaming playlist not found.",
            )

        response.raise_for_status()

        return response.text

    except HTTPException:
        raise

    except httpx.HTTPError as exc:
        logger.exception(
            "Could not download HLS playlist: %s",
            storage_path,
        )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not retrieve the streaming playlist.",
        ) from exc


def _get_master_variants(master_content: str) -> list[str]:

    variants = []

    for line in master_content.splitlines():

        line = line.strip()

        if not line or line.startswith("#"):
            continue

        playlist_path = PurePosixPath(line)

        if (
            len(playlist_path.parts) != 2
            or playlist_path.parts[1] != "index.m3u8"
            or not VARIANT_PATTERN.fullmatch(playlist_path.parts[0])
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Invalid HLS master playlist.",
            )

        variants.append(playlist_path.parts[0])

    if not variants:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No HLS quality variants are available.",
        )

    return variants


def get_hls_master_playlist(
    db: Session,
    video_id: UUID,
    user: dict | None,
) -> str:

    video = _get_authorized_video(
        db=db,
        video_id=video_id,
        user=user,
    )

    master_content = _download_storage_text(
        video["hls_path"]
    )

    variants = _get_master_variants(master_content)

    rewritten_lines = []

    for line in master_content.splitlines():

        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            rewritten_lines.append(line)
            continue

        variant = PurePosixPath(stripped).parts[0]

        if variant not in variants:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Invalid HLS variant reference.",
            )

        # The browser will request this playlist from FastAPI.
        rewritten_lines.append(
            f"{variant}/index.m3u8"
        )

    return "\n".join(rewritten_lines) + "\n"


def get_hls_variant_playlist(
    db: Session,
    video_id: UUID,
    variant: str,
    user: dict | None,
) -> str:

    if not VARIANT_PATTERN.fullmatch(variant):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid video quality.",
        )

    video = _get_authorized_video(
        db=db,
        video_id=video_id,
        user=user,
    )

    master_content = _download_storage_text(
        video["hls_path"]
    )

    available_variants = _get_master_variants(
        master_content
    )

    if variant not in available_variants:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested video quality is unavailable.",
        )

    hls_directory = PurePosixPath(
        video["hls_path"]
    ).parent

    variant_playlist_path = (
        hls_directory / variant / "index.m3u8"
    ).as_posix()

    playlist_content = _download_storage_text(
        variant_playlist_path
    )

    segment_paths = []
    playlist_lines = []

    for line in playlist_content.splitlines():

        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            playlist_lines.append(line)
            continue

        segment = PurePosixPath(stripped)

        # Our generated HLS playlists use simple .ts filenames.
        # Reject absolute paths and traversal attempts.
        if (
            segment.is_absolute()
            or len(segment.parts) != 1
            or segment.name != stripped
            or segment.suffix.lower() != ".ts"
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Invalid HLS segment reference.",
            )

        segment_path = (
            hls_directory / variant / segment.name
        ).as_posix()

        segment_paths.append(segment_path)
        playlist_lines.append(segment_path)

    if not segment_paths:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No video segments are available.",
        )

    signed_urls = create_signed_storage_urls(
        segment_paths
    )

    if any(path not in signed_urls for path in segment_paths):
        logger.error(
            "Could not sign all HLS segments: video_id=%s variant=%s",
            video_id,
            variant,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not authorize video segments.",
        )

    rewritten_lines = []

    for line in playlist_lines:

        if line in signed_urls:
            rewritten_lines.append(signed_urls[line])
        else:
            rewritten_lines.append(line)

    return "\n".join(rewritten_lines) + "\n"