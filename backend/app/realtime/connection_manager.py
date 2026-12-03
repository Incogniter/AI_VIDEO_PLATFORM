import asyncio
import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:

    def __init__(self):
        self.rooms: dict[str, set[WebSocket]] = {}
        self.socket_rooms: dict[WebSocket, set[str]] = {}
        self.lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        user_id: str,
    ) -> None:

        room = f"user:{user_id}"

        async with self.lock:
            self.rooms.setdefault(room, set()).add(websocket)
            self.socket_rooms.setdefault(websocket, set()).add(room)

    async def join_room(
        self,
        websocket: WebSocket,
        room: str,
    ) -> None:

        async with self.lock:

            if websocket not in self.socket_rooms:
                return

            self.rooms.setdefault(room, set()).add(websocket)
            self.socket_rooms[websocket].add(room)

    async def leave_room(
        self,
        websocket: WebSocket,
        room: str,
    ) -> None:

        async with self.lock:

            connections = self.rooms.get(room)

            if connections:
                connections.discard(websocket)

                if not connections:
                    self.rooms.pop(room, None)

            socket_rooms = self.socket_rooms.get(websocket)

            if socket_rooms:
                socket_rooms.discard(room)

    async def disconnect(
        self,
        websocket: WebSocket,
    ) -> None:

        async with self.lock:

            rooms = self.socket_rooms.pop(websocket, set())

            for room in rooms:

                connections = self.rooms.get(room)

                if connections:
                    connections.discard(websocket)

                    if not connections:
                        self.rooms.pop(room, None)

    async def broadcast(
    self,
    room: str,
    event: dict,
    ) -> int:

        async with self.lock:
            connections = list(self.rooms.get(room, set()))

        disconnected = []
        delivered = 0

        for websocket in connections:
            try:
                await websocket.send_json(event)
                delivered += 1

            except Exception:
                disconnected.append(websocket)

        for websocket in disconnected:
            await self.disconnect(websocket)

        return delivered
  
    async def publish_event(
    self,
    event: dict,
    ) -> int:

        aggregate_type = event["aggregate_type"]
        aggregate_id = event["aggregate_id"]

        if aggregate_type == "video":
            room = f"video:{aggregate_id}"

        elif aggregate_type in ("user", "creator"):
            room = f"user:{aggregate_id}"

        else:
            logger.warning(
                "Unknown realtime aggregate: %s",
                aggregate_type,
            )
            return 0

        return await self.broadcast(room, event)
manager = ConnectionManager()