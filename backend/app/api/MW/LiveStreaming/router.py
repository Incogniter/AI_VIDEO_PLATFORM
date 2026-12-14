from typing import Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Query,
    status,
)

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.MW.auth.service import (
    get_current_user,
    get_optional_current_user,
)

from app.api.MW.LiveStreaming import service

from app.db.session import get_db


router = APIRouter(
    prefix="/live",
    tags=["Live Streaming"],
)


class CreateLiveStreamBody(BaseModel):

    title: str = Field(min_length=1, max_length=120)

    description: str = Field(
        default="",
        max_length=2000,
    )

    visibility: Literal["public", "unlisted"] = "public"


# ---------------------------------------------------------
# Create stream
# ---------------------------------------------------------

@router.post(
    "/streams",
    status_code=status.HTTP_201_CREATED,
)
def create_live_stream(
    body: CreateLiveStreamBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    return service.create_stream(
        db,
        user,
        body.model_dump(),
    )


# ---------------------------------------------------------
# Public discovery
# ---------------------------------------------------------

@router.get("/streams")
def list_live_streams(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):

    return service.list_public_streams(
        db,
        limit,
        offset,
    )


# ---------------------------------------------------------
# My streams
# ---------------------------------------------------------

@router.get("/mine")
def list_my_streams(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    return service.list_my_streams(
        db,
        user,
        limit,
        offset,
    )


# ---------------------------------------------------------
# Get stream details
# ---------------------------------------------------------

@router.get("/streams/{stream_id}")
def get_live_stream(
    stream_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):

    return service.get_stream(
        db,
        stream_id,
        user,
    )


# ---------------------------------------------------------
# Resolve unlisted link
# ---------------------------------------------------------

@router.get("/unlisted/{share_token}")
def resolve_unlisted_stream(
    share_token: str,
    db: Session = Depends(get_db),
):

    return service.get_unlisted_stream(
        db,
        share_token,
    )


# ---------------------------------------------------------
# Start broadcasting
# ---------------------------------------------------------

@router.post("/streams/{stream_id}/start")
def start_live_stream(
    stream_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    return service.start_stream(
        db,
        stream_id,
        user,
    )


# ---------------------------------------------------------
# Viewer / host token
# ---------------------------------------------------------

@router.post("/streams/{stream_id}/token")
def get_live_stream_token(
    stream_id: UUID,
    share_token: str | None = Query(
        default=None,
        min_length=20,
        max_length=200,
    ),
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):

    return service.get_viewer_token(
        db,
        stream_id,
        user,
        share_token,
    )


# ---------------------------------------------------------
# End broadcast
# ---------------------------------------------------------

@router.post("/streams/{stream_id}/end")
async def end_live_stream(
    stream_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):

    return await service.end_stream(
        db,
        stream_id,
        user,
    )