from datetime import datetime
from typing import Literalr
from uuid import UUID

from pydantic import BaseModel, Field


class CreateLiveStreamRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    visibility: Literal["public", "unlisted"] = "public"


class LiveStreamResponse(BaseModel):
    id: UUID
    host_user_id: UUID
    title: str
    description: str
    visibility: Literal["public", "unlisted"]
    status: Literal["created", "live", "ended"]
    thumbnail_url: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime


class LiveStreamListResponse(BaseModel):
    items: list[LiveStreamResponse]
    total: int
    limit: int
    offset: int


class LiveStreamTokenResponse(BaseModel):
    stream_id: UUID
    livekit_url: str
    room_name: str
    token: str
    role: Literal["host", "viewer"]
    token_expires_in: int


class EndLiveStreamResponse(BaseModel):
    stream_id: UUID
    status: Literal["ended"]