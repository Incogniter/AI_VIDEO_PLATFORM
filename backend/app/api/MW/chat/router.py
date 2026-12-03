from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.MW.auth.service import get_current_user
from app.api.MW.chat.service import (
    create_or_get_conversation,
    get_conversations,
    get_messages,
    mark_conversation_read,
    send_message,
)
from app.db.session import get_db

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


class CreateConversationBody(BaseModel):
    recipient_id: UUID


class SendMessageBody(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


@router.post("/conversations")
def create_conversation(
    body: CreateConversationBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return create_or_get_conversation(
        db=db,
        user=user,
        recipient_id=body.recipient_id,
    )


@router.get("/conversations")
def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return get_conversations(
        db=db,
        user=user,
        limit=limit,
        offset=offset,
    )


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: UUID,
    limit: int = Query(default=40, ge=1, le=100),
    before: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return get_messages(
        db=db,
        user=user,
        conversation_id=conversation_id,
        limit=limit,
        before=before,
    )


@router.post("/conversations/{conversation_id}/messages")
def create_message(
    conversation_id: UUID,
    body: SendMessageBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return send_message(
        db=db,
        user=user,
        conversation_id=conversation_id,
        content=body.content,
    )


@router.post("/conversations/{conversation_id}/read")
def read_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return mark_conversation_read(
        db=db,
        user=user,
        conversation_id=conversation_id,
    )