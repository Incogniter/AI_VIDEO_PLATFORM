from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.MW.auth.service import get_current_user
from app.api.MW.videos.service import (
    complete_video_upload,
    initiate_video_upload,
)
from app.db.session import get_db

router = APIRouter(prefix="/videos", tags=["Videos"])


class VideoUploadInitiateBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(default="", max_length=100)
    size_bytes: int = Field(gt=0)
    visibility: Literal["public", "private"] = "private"


class VideoUploadInitiateResponse(BaseModel):
    video_id: UUID
    bucket_name: str
    storage_path: str
    mime_type: str
    chunk_size: int


class VideoUploadCompleteResponse(BaseModel):
    video_id: UUID
    status: Literal["uploaded"]


@router.post(
    "/upload/initiate",
    response_model=VideoUploadInitiateResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_video_upload(
    body: VideoUploadInitiateBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, object]:
    return initiate_video_upload(
        db,
        user,
        body.model_dump(),
    )


@router.post(
    "/{video_id}/complete",
    response_model=VideoUploadCompleteResponse,
)
def confirm_video_upload(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, str]:
    return complete_video_upload(
        db,
        user,
        video_id,
    )
