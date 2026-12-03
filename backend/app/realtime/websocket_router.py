import asyncio
import logging

import httpx

from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.db.session import SessionLocal

from app.api.MW.watch.service import ensure_video_access

from app.realtime.connection_manager import manager


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/realtime",
    tags=["Realtime"],
)


async def authenticate_websocket_token(
    token: str,
) -> dict | None:

    settings = get_settings()

    if (
        not token
        or not settings.SUPABASE_URL
        or not settings.SUPABASE_PUBLISHABLE_KEY
    ):
        return None

    try:

        async with httpx.AsyncClient(timeout=5.0) as client:

            response = await client.get(
                f"{settings.SUPABASE_URL}/auth/v1/user",
                headers={
                    "apikey": settings.SUPABASE_PUBLISHABLE_KEY,
                    "Authorization": f"Bearer {token}",
                },
            )

        if response.status_code != 200:
            return None

        user = response.json()

        if not isinstance(user, dict) or not user.get("id"):
            return None

        return user

    except (httpx.HTTPError, ValueError):

        logger.exception(
            "WebSocket authentication failed."
        )

        return None


def can_access_video(
    video_id: UUID,
    user: dict,
) -> bool:

    try:

        with SessionLocal() as db:

            ensure_video_access(
                db=db,
                video_id=video_id,
                user=user,
            )

        return True

    except Exception:

        return False


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
):

    await websocket.accept()

    user = None
    user_id = None

    try:

        # The first message must authenticate the connection.
        auth_message = await asyncio.wait_for(
            websocket.receive_json(),
            timeout=8,
        )

        if auth_message.get("type") != "auth":
            await websocket.close(
                code=4401,
                reason="Authentication required.",
            )
            return

        user = await authenticate_websocket_token(
            auth_message.get("access_token", "")
        )

        if not user:

            await websocket.close(
                code=4401,
                reason="Invalid or expired session.",
            )

            return

        user_id = str(user["id"])

        await manager.connect(
            websocket,
            user_id,
        )

        await websocket.send_json({
            "type": "connection.ready",
            "user_id": user_id,
        })

        while True:

            message = await websocket.receive_json()

            message_type = message.get("type")

            if message_type == "ping":

                await websocket.send_json({
                    "type": "pong",
                })

                continue

            resource_type = message.get("resource_type")
            resource_id = message.get("resource_id")

            if resource_type != "video" or not resource_id:
                await websocket.send_json({
                    "type": "error",
                    "message": "Unsupported subscription resource.",
                })
                continue

            try:
                video_id = UUID(str(resource_id))
            except ValueError:

                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid video ID.",
                })

                continue

            if message_type == "subscribe":

                allowed = await asyncio.to_thread(
                    can_access_video,
                    video_id,
                    user,
                )

                if not allowed:

                    await websocket.send_json({
                        "type": "error",
                        "message": "You cannot access this video.",
                    })

                    continue

                room = f"video:{video_id}"

                await manager.join_room(
                    websocket,
                    room,
                )

                await websocket.send_json({
                    "type": "subscription.ready",
                    "resource_type": "video",
                    "resource_id": str(video_id),
                })

            elif message_type == "unsubscribe":

                room = f"video:{video_id}"

                await manager.leave_room(
                    websocket,
                    room,
                )

                await websocket.send_json({
                    "type": "subscription.removed",
                    "resource_id": str(video_id),
                })

            else:

                await websocket.send_json({
                    "type": "error",
                    "message": "Unsupported WebSocket action.",
                })

    except asyncio.TimeoutError:

        await websocket.close(
            code=4408,
            reason="Authentication timeout.",
        )

    except WebSocketDisconnect:
        pass

    except Exception:

        logger.exception(
            "WebSocket connection failed for user %s",
            user_id,
        )

    finally:

        await manager.disconnect(websocket)