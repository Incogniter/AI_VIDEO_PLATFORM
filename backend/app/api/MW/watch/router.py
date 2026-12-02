from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.MW.auth.service import (
    get_current_user,
    get_optional_current_user,
)
from app.db.session import get_db


router = APIRouter(prefix="/watch", tags=["Watch Page"])


# =========================================================
# REQUEST MODELS
# =========================================================

class MetadataUpdateBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class ProgressUpdateBody(BaseModel):
    position_seconds: float = Field(ge=0)
    duration_seconds: float | None = Field(default=None, ge=0)
    completed: bool = False


class ReactionBody(BaseModel):
    reaction: Literal["like", "dislike"]


class CommentCreateBody(BaseModel):
    content: str = Field(min_length=1, max_length=5000)
    parent_id: UUID | None = None


# =========================================================
# SHARED HELPERS
# =========================================================

def user_id_from(user: dict) -> UUID:
    try:
        return UUID(str(user["id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=401,
            detail="A valid user session is required.",
        ) from exc


def ensure_video_access(
    db: Session,
    video_id: UUID,
    user: dict | None,
) -> dict:

    current_user_id = (
        str(user_id_from(user)) if user else None
    )

    video = db.execute(
        text("""
            SELECT id, user_id, title, visibility, status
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
            status_code=404,
            detail="Video not found or unavailable.",
        )

    return dict(video)


def create_notification(
    db: Session,
    recipient_id: str | UUID | None,
    actor_id: str | UUID | None,
    notification_type: str,
    message: str,
    video_id: UUID | None = None,
    comment_id: UUID | None = None,
) -> None:

    if not recipient_id or (
        actor_id and str(recipient_id) == str(actor_id)
    ):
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

@router.patch("/videos/{video_id}/metadata")
def update_video_metadata(
    video_id: UUID,
    body: MetadataUpdateBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)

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
                RETURNING id, title, description, updated_at
            """),
            {
                "video_id": str(video_id),
                "user_id": str(current_user_id),
                "title": body.title.strip(),
                "description": body.description.strip(),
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
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not update video metadata.",
        ) from exc


# =========================================================
# 2. RESUME PLAYBACK
# =========================================================

@router.get("/videos/{video_id}/progress")
def get_video_progress(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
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


@router.put("/videos/{video_id}/progress")
def save_video_progress(
    video_id: UUID,
    body: ProgressUpdateBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)

    ensure_video_access(db, video_id, user)

    if (
        body.duration_seconds is not None
        and body.position_seconds > body.duration_seconds + 2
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
                "position": body.position_seconds,
                "duration": body.duration_seconds,
                "completed": body.completed,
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

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not save playback progress.",
        ) from exc


# =========================================================
# 3. SUBSCRIPTIONS
# =========================================================

@router.get("/creators/{creator_id}/subscription")
def get_subscription_status(
    creator_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_optional_current_user),
):

    subscriber_id = user_id_from(user) if user else None

    creator = db.execute(
        text("""
            SELECT id, display_name, avatar_url
            FROM public.profiles
            WHERE id = :creator_id
        """),
        {"creator_id": str(creator_id)},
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
        {"creator_id": str(creator_id)},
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
        "creator_id": str(creator_id),
        "display_name": creator["display_name"],
        "avatar_url": creator["avatar_url"],
        "subscriber_count": count,
        "is_subscribed": is_subscribed,
    }


@router.post("/creators/{creator_id}/subscription")
def subscribe_to_creator(
    creator_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    subscriber_id = user_id_from(user)

    if subscriber_id == creator_id:
        raise HTTPException(
            status_code=400,
            detail="You cannot subscribe to yourself.",
        )

    try:
        creator = db.execute(
            text("""
                SELECT id
                FROM public.profiles
                WHERE id = :creator_id
            """),
            {"creator_id": str(creator_id)},
        ).scalar_one_or_none()

        if not creator:
            raise HTTPException(
                status_code=404,
                detail="Creator not found.",
            )

        result = db.execute(
            text("""
                INSERT INTO public.subscriptions (
                    subscriber_id,
                    creator_id
                )
                VALUES (:subscriber_id, :creator_id)
                ON CONFLICT (subscriber_id, creator_id)
                DO NOTHING
                RETURNING id
            """),
            {
                "subscriber_id": str(subscriber_id),
                "creator_id": str(creator_id),
            },
        ).first()

        if result:
            actor_name = (
                user.get("user_metadata", {}).get("display_name")
                or user.get("email")
                or "Someone"
            )

            create_notification(
                db=db,
                recipient_id=creator_id,
                actor_id=subscriber_id,
                notification_type="new_subscriber",
                message=f"{actor_name} subscribed to your channel.",
            )

        count = db.execute(
            text("""
                SELECT COUNT(*)
                FROM public.subscriptions
                WHERE creator_id = :creator_id
            """),
            {"creator_id": str(creator_id)},
        ).scalar_one()

        db.commit()

        return {
            "creator_id": str(creator_id),
            "is_subscribed": True,
            "subscriber_count": count,
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not subscribe to this creator.",
        ) from exc


@router.delete("/creators/{creator_id}/subscription")
def unsubscribe_from_creator(
    creator_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    subscriber_id = user_id_from(user)

    try:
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

        count = db.execute(
            text("""
                SELECT COUNT(*)
                FROM public.subscriptions
                WHERE creator_id = :creator_id
            """),
            {"creator_id": str(creator_id)},
        ).scalar_one()

        db.commit()

        return {
            "creator_id": str(creator_id),
            "is_subscribed": False,
            "subscriber_count": count,
        }

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not unsubscribe from this creator.",
        ) from exc


# =========================================================
# 4. VIDEO LIKES / DISLIKES
# =========================================================

@router.get("/videos/{video_id}/reactions")
def get_video_reactions(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):

    ensure_video_access(db, video_id, user)

    counts = db.execute(
        text("""
            SELECT
                COUNT(*) FILTER (WHERE reaction = 'like') AS likes,
                COUNT(*) FILTER (WHERE reaction = 'dislike') AS dislikes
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


@router.put("/videos/{video_id}/reactions")
def set_video_reaction(
    video_id: UUID,
    body: ReactionBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)
    video = ensure_video_access(db, video_id, user)

    try:
        db.execute(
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
            """),
            {
                "user_id": str(current_user_id),
                "video_id": str(video_id),
                "reaction": body.reaction,
            },
        )

        if body.reaction == "like":
            create_notification(
                db=db,
                recipient_id=video["user_id"],
                actor_id=current_user_id,
                notification_type="new_like",
                message="Someone liked your video.",
                video_id=video_id,
            )

        db.commit()

        return get_video_reactions(
            video_id=video_id,
            db=db,
            user=user,
        )

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not save your reaction.",
        ) from exc


@router.delete("/videos/{video_id}/reactions")
def remove_video_reaction(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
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
            video_id=video_id,
            db=db,
            user=user,
        )

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not remove your reaction.",
        ) from exc


# =========================================================
# 5. COMMENTS
# =========================================================

@router.get("/videos/{video_id}/comments")
def get_video_comments(
    video_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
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
                p.display_name,
                p.avatar_url,
                (
                    SELECT COUNT(*)
                    FROM public.video_comments r
                    WHERE r.parent_id = c.id
                ) AS reply_count
            FROM public.video_comments c
            LEFT JOIN public.profiles p
                ON p.id = c.user_id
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
        {"video_id": str(video_id)},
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


@router.get("/comments/{comment_id}/replies")
def get_comment_replies(
    comment_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):

    parent = db.execute(
        text("""
            SELECT c.id, c.video_id
            FROM public.video_comments c
            WHERE c.id = :comment_id
              AND c.parent_id IS NULL
        """),
        {"comment_id": str(comment_id)},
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
                p.display_name,
                p.avatar_url
            FROM public.video_comments c
            LEFT JOIN public.profiles p
                ON p.id = c.user_id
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
        "limit": limit,
        "offset": offset,
    }


@router.post(
    "/videos/{video_id}/comments",
    status_code=status.HTTP_201_CREATED,
)
def create_video_comment(
    video_id: UUID,
    body: CommentCreateBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)
    video = ensure_video_access(db, video_id, user)

    try:
        parent = None

        if body.parent_id:
            parent = db.execute(
                text("""
                    SELECT id, video_id, user_id
                    FROM public.video_comments
                    WHERE id = :parent_id
                """),
                {"parent_id": str(body.parent_id)},
            ).mappings().first()

            if not parent or str(parent["video_id"]) != str(video_id):
                raise HTTPException(
                    status_code=404,
                    detail="Parent comment not found for this video.",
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
                RETURNING id, video_id, user_id, parent_id, content, created_at
            """),
            {
                "video_id": str(video_id),
                "user_id": str(current_user_id),
                "parent_id": str(body.parent_id) if body.parent_id else None,
                "content": body.content.strip(),
            },
        ).mappings().one()

        actor_name = (
            user.get("user_metadata", {}).get("display_name")
            or user.get("email")
            or "Someone"
        )

        if parent:
            create_notification(
                db=db,
                recipient_id=parent["user_id"],
                actor_id=current_user_id,
                notification_type="new_reply",
                message=f"{actor_name} replied to your comment.",
                video_id=video_id,
                comment_id=result["id"],
            )
        else:
            create_notification(
                db=db,
                recipient_id=video["user_id"],
                actor_id=current_user_id,
                notification_type="new_comment",
                message=f"{actor_name} commented on your video.",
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
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not create your comment.",
        ) from exc


@router.delete("/comments/{comment_id}")
def delete_comment(
    comment_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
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
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not delete the comment.",
        ) from exc


# =========================================================
# 6. NOTIFICATIONS
# =========================================================

@router.get("/notifications")
def get_notifications(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    unread_only: bool = False,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)

    unread_filter = "AND n.is_read = FALSE" if unread_only else ""

    rows = db.execute(
        text(f"""
            SELECT
                n.id,
                n.actor_id,
                n.video_id,
                n.comment_id,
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
              {unread_filter}
            ORDER BY n.created_at DESC
            LIMIT :limit
            OFFSET :offset
        """),
        {
            "user_id": str(current_user_id),
            "limit": limit,
            "offset": offset,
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
                "type": row["notification_type"],
                "message": row["message"],
                "is_read": row["is_read"],
                "created_at": row["created_at"],
                "read_at": row["read_at"],
            }
            for row in rows
        ],
        "unread_count": unread_count,
        "limit": limit,
        "offset": offset,
    }


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)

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


@router.patch("/notifications/read-all")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    current_user_id = user_id_from(user)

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