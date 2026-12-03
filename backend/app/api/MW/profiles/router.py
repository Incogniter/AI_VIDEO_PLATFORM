from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.MW.profiles.service import (
    get_public_profile,
    get_public_profile_videos,
    get_search_suggestions,
)

from app.db.session import get_db


router = APIRouter(
    tags=["Profiles and Search"]
)


@router.get("/profiles/{user_id}")
def public_profile(
    user_id: UUID,
    db: Session = Depends(get_db),
):
    return get_public_profile(
        db=db,
        user_id=user_id,
    )


@router.get("/profiles/{user_id}/videos")
def public_profile_videos(
    user_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return get_public_profile_videos(
        db=db,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )


@router.get("/search/suggestions")
def search_suggestions(
    q: str = Query(min_length=2, max_length=100),
    limit: int = Query(default=6, ge=1, le=10),
    db: Session = Depends(get_db),
):
    return get_search_suggestions(
        db=db,
        query=q,
        limit=limit,
    )