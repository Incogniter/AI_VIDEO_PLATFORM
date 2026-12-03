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
from app.realtime.connection_manager import manager


router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


# =====================================================
# REQUEST MODELS
# =====================================================

class CreateConversationBody(BaseModel):
    recipient_id: UUID


class SendMessageBody(BaseModel):
    content: str = Field(
        min_length=1,
        max_length=5000,
    )


# =====================================================
# CREATE OR GET CONVERSATION
# =====================================================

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


# =====================================================
# LIST CONVERSATIONS
# =====================================================

@router.get("/conversations")
def list_conversations(
    limit: int = Query(
        default=30,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return get_conversations(
        db=db,
        user=user,
        limit=limit,
        offset=offset,
    )


# =====================================================
# LIST MESSAGES
# =====================================================

@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: UUID,
    limit: int = Query(
        default=40,
        ge=1,
        le=100,
    ),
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


# =====================================================
# SEND MESSAGE
# =====================================================

@router.post("/conversations/{conversation_id}/messages")
async def create_message(
    conversation_id: UUID,
    body: SendMessageBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    result = send_message(
        db=db,
        user=user,
        conversation_id=conversation_id,
        content=body.content,
    )

    # Publish only after the database transaction commits.
    # The recipient receives the event through their user room.

    await manager.broadcast(
        f"user:{result['recipient_id']}",
        {
            "type": "chat.message.created",
            "payload": result,
        },
    )

    return result


# =====================================================
# MARK CONVERSATION AS READ
# =====================================================

@router.post("/conversations/{conversation_id}/read")
async def read_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    result = mark_conversation_read(
        db=db,
        user=user,
        conversation_id=conversation_id,
    )

    recipient_id = result.get("recipient_id")

    # Notify the other participant that their messages
    # have been read.

    if recipient_id:
        await manager.broadcast(
            f"user:{recipient_id}",
            {
                "type": "chat.message.read",
                "payload": result,
            },
        )

    return result