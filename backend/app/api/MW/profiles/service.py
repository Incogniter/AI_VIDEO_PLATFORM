import logging
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.videos.service import create_signed_storage_urls

logger = logging.getLogger(__name__)


def get_public_profile(
    db: Session,
    user_id: UUID,
) -> dict[str, object]:

    try:
        row = db.execute(
            text("""
                SELECT
                    id,
                    display_name,
                    bio,
                    avatar_url,
                    created_at
                FROM public.profiles
                WHERE id = :user_id
            """),
            {"user_id": str(user_id)},
        ).mappings().first()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="This profile could not be found.",
            )

        return {
            "user_id": str(row["id"]),
            "display_name": row["display_name"] or "Creator",
            "bio": row["bio"] or "",
            "avatar_url": row["avatar_url"],
            "created_at": row["created_at"],
        }

    except HTTPException:
        raise

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve public profile."
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve this profile.",
        ) from exc


def get_public_profile_videos(
    db: Session,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, object]:

    try:
        total = db.execute(
            text("""
                SELECT COUNT(*)
                FROM public.videos
                WHERE user_id = :user_id
                  AND status = 'ready'
                  AND visibility = 'public'
            """),
            {"user_id": str(user_id)},
        ).scalar_one()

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
                  AND status = 'ready'
                  AND visibility = 'public'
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

        storage_paths = [
            path
            for row in rows
            for path in (
                row["storage_path"],
                row["thumbnail_path"],
            )
            if path
        ]

        signed_urls = create_signed_storage_urls(
            storage_paths
        )

        items = []

        for row in rows:
            items.append({
                "video_id": str(row["id"]),
                "creator_id": str(user_id),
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
                "thumbnail_url": signed_urls.get(
                    row["thumbnail_path"]
                ),
                "video_url": signed_urls.get(
                    row["storage_path"]
                ),
                "visibility": row["visibility"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            })

        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve public videos."
        )

        raise HTTPException(
            status_code=503,
            detail="Could not retrieve this creator's videos.",
        ) from exc


def get_search_suggestions(
    db: Session,
    query: str,
    limit: int = 6,
) -> dict[str, object]:

    normalized = query.strip()

    if len(normalized) < 2:
        return {
            "users": [],
            "videos": [],
        }

    pattern = f"%{normalized}%"
    prefix = f"{normalized}%"

    try:
        users = db.execute(
            text("""
                SELECT
                    id,
                    display_name,
                    avatar_url
                FROM public.profiles
                WHERE COALESCE(display_name, '') ILIKE :pattern
                ORDER BY
                    CASE
                        WHEN lower(display_name) = lower(:query)
                            THEN 0
                        WHEN lower(display_name) LIKE lower(:prefix)
                            THEN 1
                        ELSE 2
                    END,
                    display_name ASC
                LIMIT :limit
            """),
            {
                "pattern": pattern,
                "prefix": prefix,
                "query": normalized,
                "limit": limit,
            },
        ).mappings().all()

        videos = db.execute(
            text("""
                SELECT
                    v.id,
                    v.title,
                    v.thumbnail_path,
                    v.user_id,
                    p.display_name AS creator_display_name,
                    p.avatar_url AS creator_avatar_url
                FROM public.videos v
                LEFT JOIN public.profiles p
                    ON p.id = v.user_id
                WHERE v.status = 'ready'
                  AND v.visibility = 'public'
                  AND v.title ILIKE :pattern
                ORDER BY
                    CASE
                        WHEN lower(v.title) = lower(:query)
                            THEN 0
                        WHEN lower(v.title) LIKE lower(:prefix)
                            THEN 1
                        ELSE 2
                    END,
                    v.created_at DESC
                LIMIT :limit
            """),
            {
                "pattern": pattern,
                "prefix": prefix,
                "query": normalized,
                "limit": limit,
            },
        ).mappings().all()

        # The limit represents the total number of suggestions,
        # not a separate limit for each category.
        user_count = min(len(users), (limit + 1) // 2)
        video_count = min(len(videos), limit - user_count)

        # Fill unused slots from the other category.
        if video_count < limit // 2:
            user_count = min(len(users), limit - video_count)

        selected_users = users[:user_count]
        selected_videos = videos[:video_count]

        thumbnail_paths = [
            row["thumbnail_path"]
            for row in selected_videos
            if row["thumbnail_path"]
        ]

        thumbnail_urls = create_signed_storage_urls(
            thumbnail_paths
        )

        return {
            "users": [
                {
                    "user_id": str(row["id"]),
                    "display_name": (
                        row["display_name"] or "Creator"
                    ),
                    "avatar_url": row["avatar_url"],
                }
                for row in selected_users
            ],
            "videos": [
                {
                    "video_id": str(row["id"]),
                    "title": row["title"],
                    "thumbnail_url": thumbnail_urls.get(
                        row["thumbnail_path"]
                    ),
                    "creator_id": str(row["user_id"]),
                    "creator_display_name": (
                        row["creator_display_name"] or "Creator"
                    ),
                    "creator_avatar_url": (
                        row["creator_avatar_url"]
                    ),
                }
                for row in selected_videos
            ],
        }
    except SQLAlchemyError as exc:
        db.rollback()

        logger.exception(
            "Could not retrieve search suggestions."
        )

        raise HTTPException(
            status_code=503,
            detail="Search suggestions are temporarily unavailable.",
        ) from exc