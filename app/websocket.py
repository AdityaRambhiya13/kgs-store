# ============================================================
# websocket.py — WebSocket Connection Manager
# ============================================================
from fastapi import WebSocket
from typing import Dict, List, Optional
import asyncio


class ConnectionManager:
    """Manages WebSocket connections for real-time updates with scoped customer delivery."""

    def __init__(self):
        self.active_connections: Dict[str, List[WebSocket]] = {
            "customer": [],
            "admin": [],
        }
        self.customer_phones: Dict[WebSocket, str] = {}

    async def connect(self, websocket: WebSocket, channel: str, phone: Optional[str] = None):
        """Accept and register a WebSocket connection."""
        await websocket.accept()
        if channel not in self.active_connections:
            self.active_connections[channel] = []
        self.active_connections[channel].append(websocket)
        if channel == "customer" and phone:
            self.customer_phones[websocket] = phone

    def disconnect(self, websocket: WebSocket, channel: str):
        """Remove a WebSocket connection."""
        if channel in self.active_connections:
            if websocket in self.active_connections[channel]:
                self.active_connections[channel].remove(websocket)
        self.customer_phones.pop(websocket, None)

    async def _safe_send(self, ws: WebSocket, message: dict) -> bool:
        try:
            await asyncio.wait_for(ws.send_json(message), timeout=2.0)
            return True
        except Exception:
            return False

    async def broadcast(self, channel: str, message: dict):
        """Broadcast a message concurrently to all connections in a channel."""
        if channel not in self.active_connections:
            return
        conns = list(self.active_connections[channel])
        if not conns:
            return
        results = await asyncio.gather(*(self._safe_send(c, message) for c in conns))
        for conn, ok in zip(conns, results):
            if not ok:
                self.disconnect(conn, channel)

    async def send_to_customer(self, phone: str, message: dict):
        """Send an order/payment event only to sockets authenticated for that phone."""
        if not phone:
            return
        targets = [ws for ws, p in list(self.customer_phones.items()) if p == phone]
        if not targets:
            return
        results = await asyncio.gather(*(self._safe_send(c, message) for c in targets))
        for conn, ok in zip(targets, results):
            if not ok:
                self.disconnect(conn, "customer")

    async def broadcast_all(self, message: dict):
        """Broadcast to all channels."""
        for channel in list(self.active_connections.keys()):
            await self.broadcast(channel, message)


# Singleton instance
manager = ConnectionManager()
