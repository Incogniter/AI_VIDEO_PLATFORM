from fastapi import APIRouter
from app.api.MW.LiveStreaming.router import router as live_streaming_router
from app.api.MW.profiles.router import router as profiles_router
from app.api.MW.watch.router import router as watch_router
from app.api.MW.auth.router import router as auth_router
from app.api.MW.health.router import router as health_router
from app.api.MW.videos.router import router as videos_router
from app.api.MW.chat.router import router as chat_router
from app.api.MW.jobpilot.router import router as jobpilot_router

router = APIRouter()

router.include_router(auth_router)
router.include_router(health_router)
router.include_router(videos_router)
router.include_router(watch_router)
router.include_router(profiles_router)
router.include_router(chat_router)
router.include_router(jobpilot_router)
router.include_router(live_streaming_router)