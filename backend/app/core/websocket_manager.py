from fastapi import WebSocket
import json
import logging

logger = logging.getLogger(__name__)

class WebSocketManager:
    def __init__(self):
        self.connections: dict[str, list[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, session_id: str):
        await websocket.accept()
        self.connections.setdefault(session_id, []).append(websocket)

    def disconnect(self, websocket: WebSocket, session_id: str):
        if session_id in self.connections:
            self.connections[session_id] = [w for w in self.connections[session_id] if w != websocket]
            if not self.connections[session_id]:
                del self.connections[session_id]

    async def broadcast(self, session_id: str, message: dict):
        if session_id not in self.connections:
            return
        dead = []
        for ws in self.connections[session_id]:
            try:
                await ws.send_text(json.dumps(message))
            except Exception:
                dead.append(ws)
        for ws in dead:
            try:
                self.connections[session_id].remove(ws)
            except ValueError:
                pass

    async def broadcast_event(self, session_id: str, event: dict):
        await self.broadcast(session_id, {"type": "event", "event": event})

    async def broadcast_focus(self, session_id: str, data: dict):
        await self.broadcast(session_id, {"type": "focus_update", "data": data})

    async def broadcast_distraction(self, session_id: str, data: dict):
        await self.broadcast(session_id, {"type": "distraction", "data": data})

ws_manager = WebSocketManager()
