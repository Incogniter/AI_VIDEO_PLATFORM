from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


# =========================================================
# SHARED HELPERS
# =========================================================

def user_id_from(user: dict) -> UUID:
    try:
        return UUID(str(user["id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid user session is required.",
        ) from exc


def _handle_db_error(db: Session, message: str, exc: Exception):
    db.rollback()
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=message,
    ) from exc


def _commit(db: Session, message: str):
    try:
        db.commit()
    except SQLAlchemyError as exc:
        _handle_db_error(db, message, exc)


def _actor_name(user: dict) -> str:
    metadata = user.get("user_metadata") or {}

    return (
        metadata.get("display_name")
        or metadata.get("full_name")
        or user.get("email")
        or "Someone"
    )


def ensure_video_access(
    db: Session,
    video_id: UUID,
    user: dict | None = None,
) -> dict[str, Any]:

    current_user_id = (
        str(user_id_from(user)) if user else None
    )

    video = db.execute(
        text("""
            SELECT
                id,
                user_id,
                title,
                visibility,
                status
            FROM public.videos
            WHERE id = :video_id
              AND status = 'ready'
              AND (
                  visibility = 'public'
                  OR user_id = :user_id
              )
            LIMIT 1
        """),
        {
            "video_id": str(video_id),
            "user_id": current_user_id,
        },
    ).mappings().first()

    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Video not found or unavailable.",
        )

    return dict(video)


def create_notification(
    db: Session,
    recipient_id: UUID | str | None,
    actor_id: UUID | str | None,
    notification_type: str,
    message: str,
    video_id: UUID | None = None,
    comment_id: UUID | None = None,
) -> None:

    if not recipient_id:
        return

    if actor_id and str(recipient_id) == str(actor_id):
        return

    db.execute(
        text("""
            INSERT INTO public.notifications (
                recipient_id,
                actor_id,
                video_id,
                comment_id,
                notification_type,
                message
            )
            VALUES (
                :recipient_id,
                :actor_id,
                :video_id,
                :comment_id,
                :notification_type,
                :message
            )
        """),
        {
            "recipient_id": str(recipient_id),
            "actor_id": str(actor_id) if actor_id else None,
            "video_id": str(video_id) if video_id else None,
            "comment_id": str(comment_id) if comment_id else None,
            "notification_type": notification_type,
            "message": message,
        },
    )


# =========================================================
# 1. VIDEO METADATA
# =========================================================

def update_video_metadata(
    db: Session,
    video_id: UUID,
    user: dict,
    title: str,
    description: str,
):

    current_user_id = user_id_from(user)

    title = title.strip()
    description = description.strip()

    if not title:
        raise HTTPException(
            status_code=422,
            detail="Video title cannot be empty.",
        )

    try:
        result = db.execute(
            text("""
                UPDATE public.videos
                SET
                    title = :title,
                    description = :description,
                    updated_at = NOW()
                WHERE id = :video_id
                  AND user_id = :user_id
                RETURNING
                    id,
                    title,
                    description,
                    updated_at
            """),
            {
                "video_id": str(video_id),
                "user_id": str(current_user_id),
                "title": title,
                "description": description,
            },
        ).mappings().first()

        if not result:
            raise HTTPException(
                status_code=404,
                detail="Video not found or you do not own this video.",
            )

        db.commit()

        return {
            "video_id": str(result["id"]),
            "title": result["title"],
            "description": result["description"] or "",
            "updated_at": result["updated_at"],
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not update video metadata.",
            exc,
        )


# =========================================================
# 2. RESUME PLAYBACK
# =========================================================

def get_video_progress(
    db: Session,
    video_id: UUID,
    user: dict,
):

    current_user_id = user_id_from(user)

    ensure_video_access(db, video_id, user)

    row = db.execute(
        text("""
            SELECT
                position_seconds,
                duration_seconds,
                completed,
                updated_at
            FROM public.video_progress
            WHERE video_id = :video_id
              AND user_id = :user_id
        """),
        {
            "video_id": str(video_id),
            "user_id": str(current_user_id),
        },
    ).mappings().first()

    if not row:
        return {
            "video_id": str(video_id),
            "position_seconds": 0,
            "duration_seconds": None,
            "completed": False,
            "updated_at": None,
        }

    return {
        "video_id": str(video_id),
        "position_seconds": float(row["position_seconds"]),
        "duration_seconds": (
            float(row["duration_seconds"])
            if row["duration_seconds"] is not None
            else None
        ),
        "completed": row["completed"],
        "updated_at": row["updated_at"],
    }


def save_video_progress(
    db: Session,
    video_id: UUID,
    user: dict,
    position_seconds: float,
    duration_seconds: float | None,
    completed: bool,
):

    current_user_id = user_id_from(user)

    ensure_video_access(db, video_id, user)

    if (
        duration_seconds is not None
        and position_seconds > duration_seconds + 2
    ):
        raise HTTPException(
            status_code=422,
            detail="Playback position exceeds video duration.",
        )

    try:
        result = db.execute(
            text("""
                INSERT INTO public.video_progress (
                    user_id,
                    video_id,
                    position_seconds,
                    duration_seconds,
                    completed,
                    updated_at
                )
                VALUES (
                    :user_id,
                    :video_id,
                    :position,
                    :duration,
                    :completed,
                    NOW()
                )
                ON CONFLICT (user_id, video_id)
                DO UPDATE SET
                    position_seconds = EXCLUDED.position_seconds,
                    duration_seconds = COALESCE(
                        EXCLUDED.duration_seconds,
                        public.video_progress.duration_seconds
                    ),
                    completed = EXCLUDED.completed,
                    updated_at = NOW()
                RETURNING
                    position_seconds,
                    duration_seconds,
                    completed,
                    updated_at
            """),
            {
                "user_id": str(current_user_id),
                "video_id": str(video_id),
                "position": position_seconds,
                "duration": duration_seconds,
                "completed": completed,
            },
        ).mappings().one()

        db.commit()

        return {
            "video_id": str(video_id),
            "position_seconds": float(result["position_seconds"]),
            "duration_seconds": (
                float(result["duration_seconds"])
                if result["duration_seconds"] is not None
                else None
            ),
            "completed": result["completed"],
            "updated_at": result["updated_at"],
        }

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not save playback progress.",
            exc,
        )


# =========================================================
# 3. SUBSCRIPTIONS
# =========================================================
def get_subscription_status(
    db: Session,
    creator_id: UUID,
    user: dict | None = None,
):

    subscriber_id = user_id_from(user) if user else None

    creator = db.execute(
        text("""
            SELECT
                u.id,

                COALESCE(
                    NULLIF(BTRIM(p.display_name), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'display_name'), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'full_name'), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'name'), ''),
                    NULLIF(SPLIT_PART(u.email, '@', 1), ''),
                    'Creator'
                ) AS display_name,

                COALESCE(
                    p.avatar_url,
                    u.raw_user_meta_data ->> 'avatar_url',
                    u.raw_user_meta_data ->> 'picture',
                    u.raw_user_meta_data ->> 'avatar'
                ) AS avatar_url,

                COALESCE(p.bio, '') AS bio

            FROM auth.users u

            LEFT JOIN public.profiles p
                ON p.id = u.id

            WHERE u.id = :creator_id

            LIMIT 1
        """),
        {
            "creator_id": str(creator_id),
        },
    ).mappings().first()

    if not creator:
        raise HTTPException(
            status_code=404,
            detail="Creator not found.",
        )

    count = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.subscriptions
            WHERE creator_id = :creator_id
        """),
        {
            "creator_id": str(creator_id),
        },
    ).scalar_one()

    is_subscribed = False

    if subscriber_id:
        is_subscribed = bool(
            db.execute(
                text("""
                    SELECT EXISTS (
                        SELECT 1
                        FROM public.subscriptions
                        WHERE subscriber_id = :subscriber_id
                          AND creator_id = :creator_id
                    )
                """),
                {
                    "subscriber_id": str(subscriber_id),
                    "creator_id": str(creator_id),
                },
            ).scalar_one()
        )

    return {
        "creator_id": str(creator["id"]),
        "display_name": creator["display_name"],
        "avatar_url": creator["avatar_url"],
        "bio": creator["bio"],
        "subscriber_count": count,
        "is_subscribed": is_subscribed,
    }

# =========================================================
# 4. VIDEO LIKES / DISLIKES
# =========================================================

def get_video_reactions(
    db: Session,
    video_id: UUID,
    user: dict | None = None,
):

    ensure_video_access(db, video_id, user)

    counts = db.execute(
        text("""
            SELECT
                COUNT(*) FILTER (
                    WHERE reaction = 'like'
                ) AS likes,
                COUNT(*) FILTER (
                    WHERE reaction = 'dislike'
                ) AS dislikes
            FROM public.video_reactions
            WHERE video_id = :video_id
        """),
        {"video_id": str(video_id)},
    ).mappings().one()

    my_reaction = None

    if user:
        my_reaction = db.execute(
            text("""
                SELECT reaction
                FROM public.video_reactions
                WHERE video_id = :video_id
                  AND user_id = :user_id
            """),
            {
                "video_id": str(video_id),
                "user_id": str(user_id_from(user)),
            },
        ).scalar_one_or_none()

    return {
        "video_id": str(video_id),
        "likes": counts["likes"],
        "dislikes": counts["dislikes"],
        "my_reaction": my_reaction,
    }


def set_video_reaction(
    db: Session,
    video_id: UUID,
    user: dict,
    reaction: str,
):

    current_user_id = user_id_from(user)

    if reaction not in ("like", "dislike"):
        raise HTTPException(
            status_code=422,
            detail="Invalid reaction.",
        )

    video = ensure_video_access(db, video_id, user)

    try:
        result = db.execute(
            text("""
                INSERT INTO public.video_reactions (
                    user_id,
                    video_id,
                    reaction
                )
                VALUES (
                    :user_id,
                    :video_id,
                    :reaction
                )
                ON CONFLICT (user_id, video_id)
                DO UPDATE SET
                    reaction = EXCLUDED.reaction,
                    updated_at = NOW()
                WHERE public.video_reactions.reaction
                    IS DISTINCT FROM EXCLUDED.reaction
                RETURNING reaction
            """),
            {
                "user_id": str(current_user_id),
                "video_id": str(video_id),
                "reaction": reaction,
            },
        ).first()

        # Only notify when a new like is created or a dislike
        # changes into a like. Repeated likes do not create notifications.
        if result and reaction == "like":
            create_notification(
                db=db,
                recipient_id=video["user_id"],
                actor_id=current_user_id,
                notification_type="new_like",
                message=f"{_actor_name(user)} liked your video.",
                video_id=video_id,
            )

        db.commit()

        return get_video_reactions(
            db=db,
            video_id=video_id,
            user=user,
        )

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not save your reaction.",
            exc,
        )


def remove_video_reaction(
    db: Session,
    video_id: UUID,
    user: dict,
):

    current_user_id = user_id_from(user)

    ensure_video_access(db, video_id, user)

    try:
        db.execute(
            text("""
                DELETE FROM public.video_reactions
                WHERE video_id = :video_id
                  AND user_id = :user_id
            """),
            {
                "video_id": str(video_id),
                "user_id": str(current_user_id),
            },
        )

        db.commit()

        return get_video_reactions(
            db=db,
            video_id=video_id,
            user=user,
        )

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not remove your reaction.",
            exc,
        )


# =========================================================
# 5. COMMENTS
# =========================================================
def get_video_comments(
    db: Session,
    video_id: UUID,
    user: dict | None,
    limit: int,
    offset: int,
):

    ensure_video_access(db, video_id, user)

    rows = db.execute(
        text("""
            SELECT
                c.id,
                c.video_id,
                c.user_id,
                c.content,
                c.created_at,
                c.updated_at,

                COALESCE(
                    NULLIF(BTRIM(p.display_name), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'display_name'), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'full_name'), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'name'), ''),
                    NULLIF(SPLIT_PART(u.email, '@', 1), ''),
                    'Creator'
                ) AS display_name,

                COALESCE(
                    p.avatar_url,
                    u.raw_user_meta_data ->> 'avatar_url',
                    u.raw_user_meta_data ->> 'picture',
                    u.raw_user_meta_data ->> 'avatar'
                ) AS avatar_url,

                (
                    SELECT COUNT(*)
                    FROM public.video_comments r
                    WHERE r.parent_id = c.id
                ) AS reply_count

            FROM public.video_comments c

            LEFT JOIN public.profiles p
                ON p.id = c.user_id

            LEFT JOIN auth.users u
                ON u.id = c.user_id

            WHERE c.video_id = :video_id
              AND c.parent_id IS NULL

            ORDER BY c.created_at DESC

            LIMIT :limit
            OFFSET :offset
        """),
        {
            "video_id": str(video_id),
            "limit": limit,
            "offset": offset,
        },
    ).mappings().all()

    total = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.video_comments
            WHERE video_id = :video_id
              AND parent_id IS NULL
        """),
        {
            "video_id": str(video_id),
        },
    ).scalar_one()

    return {
        "items": [
            {
                "id": str(row["id"]),
                "video_id": str(row["video_id"]),
                "user_id": str(row["user_id"]),
                "content": row["content"],
                "display_name": row["display_name"],
                "avatar_url": row["avatar_url"],
                "reply_count": row["reply_count"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
 
def get_comment_replies(
    db: Session,
    comment_id: UUID,
    user: dict | None,
    limit: int,
    offset: int,
):

    parent = db.execute(
        text("""
            SELECT id, video_id
            FROM public.video_comments
            WHERE id = :comment_id
              AND parent_id IS NULL
        """),
        {
            "comment_id": str(comment_id),
        },
    ).mappings().first()

    if not parent:
        raise HTTPException(
            status_code=404,
            detail="Comment not found.",
        )

    ensure_video_access(db, parent["video_id"], user)

    rows = db.execute(
        text("""
            SELECT
                c.id,
                c.video_id,
                c.user_id,
                c.parent_id,
                c.content,
                c.created_at,
                c.updated_at,

                COALESCE(
                    NULLIF(BTRIM(p.display_name), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'display_name'), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'full_name'), ''),
                    NULLIF(BTRIM(u.raw_user_meta_data ->> 'name'), ''),
                    NULLIF(SPLIT_PART(u.email, '@', 1), ''),
                    'Creator'
                ) AS display_name,

                COALESCE(
                    p.avatar_url,
                    u.raw_user_meta_data ->> 'avatar_url',
                    u.raw_user_meta_data ->> 'picture',
                    u.raw_user_meta_data ->> 'avatar'
                ) AS avatar_url

            FROM public.video_comments c

            LEFT JOIN public.profiles p
                ON p.id = c.user_id

            LEFT JOIN auth.users u
                ON u.id = c.user_id

            WHERE c.parent_id = :comment_id

            ORDER BY c.created_at ASC

            LIMIT :limit
            OFFSET :offset
        """),
        {
            "comment_id": str(comment_id),
            "limit": limit,
            "offset": offset,
        },
    ).mappings().all()

    total = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.video_comments
            WHERE parent_id = :comment_id
        """),
        {
            "comment_id": str(comment_id),
        },
    ).scalar_one()

    return {
        "items": [
            {
                "id": str(row["id"]),
                "video_id": str(row["video_id"]),
                "user_id": str(row["user_id"]),
                "parent_id": str(row["parent_id"]),
                "content": row["content"],
                "display_name": row["display_name"],
                "avatar_url": row["avatar_url"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
    
def create_video_comment(
    db: Session,
    video_id: UUID,
    user: dict,
    content: str,
    parent_id: UUID | None = None,
):

    current_user_id = user_id_from(user)

    content = content.strip()

    if not content:
        raise HTTPException(
            status_code=422,
            detail="Comment cannot be empty.",
        )

    video = ensure_video_access(db, video_id, user)

    try:
        parent = None

        if parent_id:
            parent = db.execute(
                text("""
                    SELECT id, video_id, user_id, parent_id
                    FROM public.video_comments
                    WHERE id = :parent_id
                """),
                {"parent_id": str(parent_id)},
            ).mappings().first()

            if (
                not parent
                or str(parent["video_id"]) != str(video_id)
            ):
                raise HTTPException(
                    status_code=404,
                    detail="Parent comment not found for this video.",
                )

            # Only one reply level is supported.
            if parent["parent_id"] is not None:
                raise HTTPException(
                    status_code=400,
                    detail="Replies to replies are not supported.",
                )

        result = db.execute(
            text("""
                INSERT INTO public.video_comments (
                    video_id,
                    user_id,
                    parent_id,
                    content
                )
                VALUES (
                    :video_id,
                    :user_id,
                    :parent_id,
                    :content
                )
                RETURNING
                    id,
                    video_id,
                    user_id,
                    parent_id,
                    content,
                    created_at,
                    updated_at
            """),
            {
                "video_id": str(video_id),
                "user_id": str(current_user_id),
                "parent_id": str(parent_id) if parent_id else None,
                "content": content,
            },
        ).mappings().one()

        if parent:
            create_notification(
                db=db,
                recipient_id=parent["user_id"],
                actor_id=current_user_id,
                notification_type="new_reply",
                message=f"{_actor_name(user)} replied to your comment.",
                video_id=video_id,
                comment_id=result["id"],
            )
        else:
            create_notification(
                db=db,
                recipient_id=video["user_id"],
                actor_id=current_user_id,
                notification_type="new_comment",
                message=f"{_actor_name(user)} commented on your video.",
                video_id=video_id,
                comment_id=result["id"],
            )

        db.commit()

        return {
            "id": str(result["id"]),
            "video_id": str(result["video_id"]),
            "user_id": str(result["user_id"]),
            "parent_id": (
                str(result["parent_id"])
                if result["parent_id"]
                else None
            ),
            "content": result["content"],
            "created_at": result["created_at"],
            "updated_at": result["updated_at"],
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not create your comment.",
            exc,
        )


def delete_comment(
    db: Session,
    comment_id: UUID,
    user: dict,
):

    current_user_id = user_id_from(user)

    try:
        result = db.execute(
            text("""
                DELETE FROM public.video_comments c
                USING public.videos v
                WHERE c.id = :comment_id
                  AND c.video_id = v.id
                  AND (
                      c.user_id = :user_id
                      OR v.user_id = :user_id
                  )
                RETURNING c.id
            """),
            {
                "comment_id": str(comment_id),
                "user_id": str(current_user_id),
            },
        ).first()

        if not result:
            raise HTTPException(
                status_code=404,
                detail="Comment not found or you cannot delete it.",
            )

        db.commit()

        return {
            "comment_id": str(comment_id),
            "status": "deleted",
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not delete the comment.",
            exc,
        )


# =========================================================
# 6. COMMENT REACTIONS
# =========================================================

def get_comment_reactions(
    db: Session,
    comment_id: UUID,
    user: dict | None = None,
):

    comment = db.execute(
        text("""
            SELECT id, video_id
            FROM public.video_comments
            WHERE id = :comment_id
        """),
        {"comment_id": str(comment_id)},
    ).mappings().first()

    if not comment:
        raise HTTPException(
            status_code=404,
            detail="Comment not found.",
        )

    ensure_video_access(db, comment["video_id"], user)

    counts = db.execute(
        text("""
            SELECT
                COUNT(*) FILTER (
                    WHERE reaction = 'like'
                ) AS likes,
                COUNT(*) FILTER (
                    WHERE reaction = 'dislike'
                ) AS dislikes
            FROM public.comment_reactions
            WHERE comment_id = :comment_id
        """),
        {"comment_id": str(comment_id)},
    ).mappings().one()

    my_reaction = None

    if user:
        my_reaction = db.execute(
            text("""
                SELECT reaction
                FROM public.comment_reactions
                WHERE comment_id = :comment_id
                  AND user_id = :user_id
            """),
            {
                "comment_id": str(comment_id),
                "user_id": str(user_id_from(user)),
            },
        ).scalar_one_or_none()

    return {
        "comment_id": str(comment_id),
        "likes": counts["likes"],
        "dislikes": counts["dislikes"],
        "my_reaction": my_reaction,
    }


def set_comment_reaction(
    db: Session,
    comment_id: UUID,
    user: dict,
    reaction: str,
):

    current_user_id = user_id_from(user)

    if reaction not in ("like", "dislike"):
        raise HTTPException(
            status_code=422,
            detail="Invalid reaction.",
        )

    comment = db.execute(
        text("""
            SELECT id, video_id
            FROM public.video_comments
            WHERE id = :comment_id
        """),
        {"comment_id": str(comment_id)},
    ).mappings().first()

    if not comment:
        raise HTTPException(
            status_code=404,
            detail="Comment not found.",
        )

    ensure_video_access(db, comment["video_id"], user)

    try:
        db.execute(
            text("""
                INSERT INTO public.comment_reactions (
                    user_id,
                    comment_id,
                    reaction
                )
                VALUES (
                    :user_id,
                    :comment_id,
                    :reaction
                )
                ON CONFLICT (user_id, comment_id)
                DO UPDATE SET
                    reaction = EXCLUDED.reaction
                WHERE public.comment_reactions.reaction
                    IS DISTINCT FROM EXCLUDED.reaction
            """),
            {
                "user_id": str(current_user_id),
                "comment_id": str(comment_id),
                "reaction": reaction,
            },
        )

        db.commit()

        return get_comment_reactions(
            db=db,
            comment_id=comment_id,
            user=user,
        )

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not save your comment reaction.",
            exc,
        )


def remove_comment_reaction(
    db: Session,
    comment_id: UUID,
    user: dict,
):

    current_user_id = user_id_from(user)

    comment = db.execute(
        text("""
            SELECT id, video_id
            FROM public.video_comments
            WHERE id = :comment_id
        """),
        {"comment_id": str(comment_id)},
    ).mappings().first()

    if not comment:
        raise HTTPException(
            status_code=404,
            detail="Comment not found.",
        )

    ensure_video_access(db, comment["video_id"], user)

    try:
        db.execute(
            text("""
                DELETE FROM public.comment_reactions
                WHERE comment_id = :comment_id
                  AND user_id = :user_id
            """),
            {
                "comment_id": str(comment_id),
                "user_id": str(current_user_id),
            },
        )

        db.commit()

        return get_comment_reactions(
            db=db,
            comment_id=comment_id,
            user=user,
        )

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not remove your comment reaction.",
            exc,
        )


# =========================================================
# 7. NOTIFICATIONS
# =========================================================

def get_notifications(
    db: Session,
    user: dict,
    limit: int,
    offset: int,
    unread_only: bool,
):

    current_user_id = user_id_from(user)

    rows = db.execute(
        text("""
            SELECT
                n.id,
                n.actor_id,
                n.video_id,
                n.comment_id,
                n.conversation_id,
                n.notification_type,
                n.message,
                n.is_read,
                n.created_at,
                n.read_at,
                p.display_name AS actor_name,
                p.avatar_url AS actor_avatar
            FROM public.notifications n
            LEFT JOIN public.profiles p
                ON p.id = n.actor_id
            WHERE n.recipient_id = :user_id
              AND (
                  :unread_only = FALSE
                  OR n.is_read = FALSE
              )
            ORDER BY n.created_at DESC
            LIMIT :limit
            OFFSET :offset
        """),
        {
            "user_id": str(current_user_id),
            "limit": limit,
            "offset": offset,
            "unread_only": unread_only,
        },
    ).mappings().all()

    unread_count = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.notifications
            WHERE recipient_id = :user_id
              AND is_read = FALSE
        """),
        {"user_id": str(current_user_id)},
    ).scalar_one()

    total = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.notifications
            WHERE recipient_id = :user_id
              AND (
                  :unread_only = FALSE
                  OR is_read = FALSE
              )
        """),
        {
            "user_id": str(current_user_id),
            "unread_only": unread_only,
        },
    ).scalar_one()

    return {
        "items": [
            {
                "id": str(row["id"]),
                "actor_id": (
                    str(row["actor_id"])
                    if row["actor_id"]
                    else None
                ),
                "actor_name": row["actor_name"],
                "actor_avatar": row["actor_avatar"],
                "video_id": (
                    str(row["video_id"])
                    if row["video_id"]
                    else None
                ),
                "comment_id": (
                    str(row["comment_id"])
                    if row["comment_id"]
                    else None
                ),
                "conversation_id": (
                    str(row["conversation_id"])
                    if row["conversation_id"]
                    else None
                ),
                "type": row["notification_type"],
                "message": row["message"],
                "is_read": row["is_read"],
                "created_at": row["created_at"],
                "read_at": row["read_at"],
            }
            for row in rows
        ],
        "total": total,
        "unread_count": unread_count,
        "limit": limit,
        "offset": offset,
    }


def mark_notification_read(
    db: Session,
    notification_id: UUID,
    user: dict,
):

    current_user_id = user_id_from(user)

    try:
        result = db.execute(
            text("""
                UPDATE public.notifications
                SET
                    is_read = TRUE,
                    read_at = COALESCE(read_at, NOW())
                WHERE id = :notification_id
                  AND recipient_id = :user_id
                RETURNING id
            """),
            {
                "notification_id": str(notification_id),
                "user_id": str(current_user_id),
            },
        ).first()

        if not result:
            raise HTTPException(
                status_code=404,
                detail="Notification not found.",
            )

        db.commit()

        return {
            "notification_id": str(notification_id),
            "is_read": True,
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not update notification.",
            exc,
        )


def mark_all_notifications_read(
    db: Session,
    user: dict,
):

    current_user_id = user_id_from(user)

    try:
        result = db.execute(
            text("""
                UPDATE public.notifications
                SET
                    is_read = TRUE,
                    read_at = NOW()
                WHERE recipient_id = :user_id
                  AND is_read = FALSE
            """),
            {"user_id": str(current_user_id)},
        )

        db.commit()

        return {
            "updated_count": result.rowcount,
        }

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not mark notifications as read.",
            exc,
        )
        
# =========================================================
# SUBSCRIBE TO CREATOR
# =========================================================

def subscribe_to_creator(
    db: Session,
    creator_id: UUID,
    user: dict,
):
    subscriber_id = user_id_from(user)

    # Prevent users from subscribing to themselves.
    if subscriber_id == creator_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot subscribe to yourself.",
        )

    try:
        # Verify that the creator exists.
        creator_exists = db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM auth.users
                    WHERE id = :creator_id
                )
            """),
            {
                "creator_id": str(creator_id),
            },
        ).scalar_one()

        if not creator_exists:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Creator not found.",
            )

        # Insert subscription.
        # ON CONFLICT prevents duplicate subscriptions.
        inserted = db.execute(
            text("""
                INSERT INTO public.subscriptions (
                    subscriber_id,
                    creator_id
                )
                VALUES (
                    :subscriber_id,
                    :creator_id
                )
                ON CONFLICT (subscriber_id, creator_id)
                DO NOTHING
                RETURNING creator_id
            """),
            {
                "subscriber_id": str(subscriber_id),
                "creator_id": str(creator_id),
            },
        ).first()

        if inserted:
            create_notification(
                db=db,
                recipient_id=creator_id,
                actor_id=subscriber_id,
                notification_type="new_subscriber",
                message=f"{_actor_name(user)} subscribed to your channel.",
            )

        db.commit()

        # Return the updated subscription status.
        return get_subscription_status(
            db=db,
            creator_id=creator_id,
            user=user,
        )

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not subscribe to this creator.",
            exc,
        )


# =========================================================
# UNSUBSCRIBE FROM CREATOR
# =========================================================

def unsubscribe_from_creator(
    db: Session,
    creator_id: UUID,
    user: dict,
):
    subscriber_id = user_id_from(user)

    try:
        # Remove the subscription.
        db.execute(
            text("""
                DELETE FROM public.subscriptions
                WHERE subscriber_id = :subscriber_id
                  AND creator_id = :creator_id
            """),
            {
                "subscriber_id": str(subscriber_id),
                "creator_id": str(creator_id),
            },
        )

        db.commit()

        # Return the updated subscription status.
        return get_subscription_status(
            db=db,
            creator_id=creator_id,
            user=user,
        )

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        _handle_db_error(
            db,
            "Could not unsubscribe from this creator.",
            exc,
        )