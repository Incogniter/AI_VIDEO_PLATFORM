import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.MW.router import router as mw_router
from app.api.MW.videos.processing import (
    recover_interrupted_video_processing,
)
from app.core.config import get_settings
from app.db.session import close_database_connection
from app.realtime.event_dispatcher import (
    run_outbox_dispatcher,
)

settings = get_settings()

@asynccontextmanager
async def lifespan(_: FastAPI):
    recover_interrupted_video_processing()
    dispatcher_stop = asyncio.Event()
    dispatcher_task = asyncio.create_task(
        run_outbox_dispatcher(dispatcher_stop),
        name="realtime-outbox-dispatcher",
    )

    try:
        yield
    finally:
        dispatcher_stop.set()
        try:
            await asyncio.wait_for(
                dispatcher_task,
                timeout=5,
            )
        except asyncio.TimeoutError:
            dispatcher_task.cancel()
            try:
                await dispatcher_task
            except asyncio.CancelledError:
                pass
        close_database_connection()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="Backend API for the AI Video & Communication Platform",
    lifespan=lifespan,
    openapi_url=None,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(
    mw_router,
    prefix=settings.API_V1_PREFIX,
)