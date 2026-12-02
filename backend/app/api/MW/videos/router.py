from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Query,
    status,
    Response,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.api.MW.auth.service import (
    get_current_user,
    get_optional_current_user,
)
from app.api.MW.videos.cleanup import delete_video
from app.api.MW.videos.processing import process_video
from app.api.MW.videos.service import (
    cancel_video_upload,
    complete_video_upload,
    get_user_videos,
    initiate_video_upload,
    retry_failed_video,
    update_video_visibility,
    get_my_videos,
    get_recently_published_video,
    get_public_videos,
    get_video_detail,
)
from app.api.MW.streaming.playback import (
    get_hls_master_playlist,
    get_hls_variant_playlist,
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

class VideoSummaryResponse(BaseModel):
    video_id: UUID

    creator_id: UUID | None = None
    creator_display_name: str | None = None
    creator_avatar_url: str | None = None

    title: str
    description: str
    original_filename: str | None
    mime_type: str | None
    size_bytes: int | None
    duration_seconds: float | None
    thumbnail_url: str | None = None
    video_url: str | None = None

    visibility: Literal["public", "private"]

    status: Literal[
        "uploading",
        "uploaded",
        "processing",
        "ready",
        "failed",
    ]

    created_at: datetime
    updated_at: datetime
class VideoListResponse(BaseModel):
    items: list[VideoSummaryResponse]
    total: int
    limit: int
    offset: int
class VideoUploadCancelResponse(BaseModel):
    video_id: UUID
    status: Literal["cancelled"]
    
class VideoDeleteResponse(BaseModel):
    video_id: UUID
    status: Literal["deleted"]
    
class VideoVisibilityUpdateBody(BaseModel):
    visibility: Literal["public", "private"]

class VideoVisibilityUpdateResponse(BaseModel):
    video_id: UUID
    visibility: Literal["public", "private"]    
class VideoRetryResponse(BaseModel):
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
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, str]:

    result = complete_video_upload(
        db,
        user,
        video_id,
    )
    background_tasks.add_task(
        process_video,
        str(video_id),
    )

    return result
@router.get(
    "",
    response_model=VideoListResponse,
)
def list_my_videos(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, object]:

    return get_user_videos(
        db=db,
        user=user,
        limit=limit,
        offset=offset,
    )
@router.delete(
    "/{video_id}/upload",
    response_model=VideoUploadCancelResponse,
)
def cancel_video_upload_endpoint(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, str]:

    return cancel_video_upload(
        db=db,
        user=user,
        video_id=video_id,
    )
@router.delete(
    "/{video_id}",
    response_model=VideoDeleteResponse,
)
def delete_video_endpoint(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, str]:

    return delete_video(
        db=db,
        user=user,
        video_id=video_id,
    )

@router.patch(
    "/{video_id}/visibility",
    response_model=VideoVisibilityUpdateResponse,
)
def update_video_visibility_endpoint(
    video_id: UUID,
    body: VideoVisibilityUpdateBody,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, str]:

    return update_video_visibility(
        db=db,
        user=user,
        video_id=video_id,
        visibility=body.visibility,
    )
    
@router.post(
    "/{video_id}/retry",
    response_model=VideoRetryResponse,
)
def retry_video_processing_endpoint(
    video_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, str]:

    result = retry_failed_video(
        db=db,
        user=user,
        video_id=video_id,
    )

    background_tasks.add_task(
        process_video,
        str(video_id),
    )

    return result

@router.get(
    "/mine",
    response_model=VideoListResponse,
)
def list_my_video_library(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, object]:
    return get_my_videos(
        db=db,
        user=user,
        limit=limit,
        offset=offset,
    )
@router.get(
    "/mine/published",
    response_model=VideoListResponse,
)
def get_latest_published_video(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict[str, object]:

    return get_recently_published_video(
        db=db,
        user=user,
    )
@router.get(
    "/public",
    response_model=VideoListResponse,
)
def list_public_videos(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
) -> dict[str, object]:

    return get_public_videos(
        db=db,
        limit=limit,
        offset=offset,
        search=search,
    )
    
@router.get(
    "/{video_id}",
    response_model=VideoSummaryResponse,
)
def get_video_detail_endpoint(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
) -> dict[str, object]:

    return get_video_detail(
        db=db,
        video_id=video_id,
        user=user,
    )

@router.get(
    "/{video_id}/hls/master.m3u8",
)
def get_video_hls_master(
    video_id: UUID,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):

    playlist = get_hls_master_playlist(
        db=db,
        video_id=video_id,
        user=user,
    )

    return Response(
        content=playlist,
        media_type="application/vnd.apple.mpegurl",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/{video_id}/hls/{variant}/index.m3u8",
)
def get_video_hls_variant(
    video_id: UUID,
    variant: str,
    db: Session = Depends(get_db),
    user: dict | None = Depends(get_optional_current_user),
):

    playlist = get_hls_variant_playlist(
        db=db,
        video_id=video_id,
        variant=variant,
        user=user,
    )

    return Response(
        content=playlist,
        media_type="application/vnd.apple.mpegurl",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )