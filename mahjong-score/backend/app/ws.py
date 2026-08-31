from __future__ import annotations

import asyncio
import json
from collections import defaultdict

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._rooms: dict[str, dict[str, set[WebSocket]]] = defaultdict(
            lambda: defaultdict(set)
        )
        self._lock = asyncio.Lock()

    async def connect(self, code: str, player_id: str, ws: WebSocket) -> None:
        async with self._lock:
            self._rooms[code][player_id].add(ws)

    async def disconnect(self, code: str, player_id: str, ws: WebSocket) -> None:
        async with self._lock:
            conns = self._rooms.get(code, {}).get(player_id)
            if not conns:
                return
            conns.discard(ws)
            if not conns:
                self._rooms[code].pop(player_id, None)
            if not self._rooms.get(code):
                self._rooms.pop(code, None)

    def online_ids(self, code: str) -> set[str]:
        return set(self._rooms.get(code, {}).keys())

    async def broadcast(self, code: str, payload: dict) -> None:
        sockets: list[WebSocket] = []
        async with self._lock:
            for conns in self._rooms.get(code, {}).values():
                sockets.extend(conns)
        message = json.dumps(payload, ensure_ascii=False)
        stale: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_text(message)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for player_id, conns in list(self._rooms.get(code, {}).items()):
                    for ws in stale:
                        conns.discard(ws)
                    if not conns:
                        self._rooms[code].pop(player_id, None)


manager = ConnectionManager()
