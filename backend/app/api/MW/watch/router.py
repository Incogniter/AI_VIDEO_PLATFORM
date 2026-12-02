from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy.orm import Session

from app.api.MW.auth.service import (
    get_current_user,
    get_optional_current_user,
)
from app.db.session import get_db

from app.api.MW.watch import service as watch_service


router = APIRouter(
    prefix="/watch",
    tags=["Watch Page"],
)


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
    content: str = Field(
        validation_alias=AliasChoices("content", "body"),
        min_length=1,
        max_length=5000,
    )

    parent_id: UUID | None = None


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
    return watch_service.update_video_metadata(
        db=db,
        video_id=video_id,
        user=user,
        title=body.title,
        description=body.description,
    )


# =========================================================
# 2. RESUME PLAYBACK
# =========================================================

@router.get("/videos/{video_id}/progress")
def get_video_progress(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.get_video_progress(
        db=db,
        video_id=video_id,
        user=user,
    )


@router.put("/videos/{video_id}/progress")
def save_video_progress(
    video_id: UUID,
    body: ProgressUpdateBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.save_video_progress(
        db=db,
        video_id=video_id,
        user=user,
        position_seconds=body.position_seconds,
        duration_seconds=body.duration_seconds,
        completed=body.completed,
    )


# =========================================================
# 3. SUBSCRIPTIONS
# =========================================================

@router.get("/creators/{creator_id}/subscription")
def get_subscription_status(
    creator_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):
    return watch_service.get_subscription_status(
        db=db,
        creator_id=creator_id,
        user=user,
    )


@router.post("/creators/{creator_id}/subscription")
def subscribe_to_creator(
    creator_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.subscribe_to_creator(
        db=db,
        creator_id=creator_id,
        user=user,
    )


@router.delete("/creators/{creator_id}/subscription")
def unsubscribe_from_creator(
    creator_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.unsubscribe_from_creator(
        db=db,
        creator_id=creator_id,
        user=user,
    )


# =========================================================
# 4. VIDEO LIKES / DISLIKES
# =========================================================

@router.get("/videos/{video_id}/reactions")
def get_video_reactions(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):
    return watch_service.get_video_reactions(
        db=db,
        video_id=video_id,
        user=user,
    )


@router.put("/videos/{video_id}/reactions")
def set_video_reaction(
    video_id: UUID,
    body: ReactionBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.set_video_reaction(
        db=db,
        video_id=video_id,
        user=user,
        reaction=body.reaction,
    )


@router.delete("/videos/{video_id}/reactions")
def remove_video_reaction(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.remove_video_reaction(
        db=db,
        video_id=video_id,
        user=user,
    )


# =========================================================
# 5. COMMENTS / REPLIES
# =========================================================

@router.get("/videos/{video_id}/comments")
def get_video_comments(
    video_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):
    return watch_service.get_video_comments(
        db=db,
        video_id=video_id,
        user=user,
        limit=limit,
        offset=offset,
    )


@router.get("/comments/{comment_id}/replies")
def get_comment_replies(
    comment_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):
    return watch_service.get_comment_replies(
        db=db,
        comment_id=comment_id,
        user=user,
        limit=limit,
        offset=offset,
    )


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
    return watch_service.create_video_comment(
        db=db,
        video_id=video_id,
        user=user,
        content=body.content,
        parent_id=body.parent_id,
    )


@router.delete("/comments/{comment_id}")
def delete_comment(
    comment_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.delete_comment(
        db=db,
        comment_id=comment_id,
        user=user,
    )


# =========================================================
# 6. COMMENT REACTIONS
# =========================================================

@router.get("/comments/{comment_id}/reactions")
def get_comment_reactions(
    comment_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):
    return watch_service.get_comment_reactions(
        db=db,
        comment_id=comment_id,
        user=user,
    )


@router.put("/comments/{comment_id}/reactions")
def set_comment_reaction(
    comment_id: UUID,
    body: ReactionBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.set_comment_reaction(
        db=db,
        comment_id=comment_id,
        user=user,
        reaction=body.reaction,
    )


@router.delete("/comments/{comment_id}/reactions")
def remove_comment_reaction(
    comment_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.remove_comment_reaction(
        db=db,
        comment_id=comment_id,
        user=user,
    )


# =========================================================
# 7. NOTIFICATIONS
# =========================================================

@router.get("/notifications")
def get_notifications(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    unread_only: bool = False,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.get_notifications(
        db=db,
        user=user,
        limit=limit,
        offset=offset,
        unread_only=unread_only,
    )


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.mark_notification_read(
        db=db,
        notification_id=notification_id,
        user=user,
    )


@router.patch("/notifications/read-all")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return watch_service.mark_all_notifications_read(
        db=db,
        user=user,
    )