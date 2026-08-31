from __future__ import annotations

from fastapi import FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import sqlite_path, static_dir
from app.db import init_db
from app.schemas import NicknameIn, RoundIn
from app import service
from app.ws import manager


def _bearer_token(authorization: str | None) -> str:
    if not authorization:
        return ""
    prefix = "Bearer "
    if authorization.startswith(prefix):
        return authorization[len(prefix) :].strip()
    return authorization.strip()


async def _push(code: str) -> None:
    snapshot = service.get_snapshot(code, manager.online_ids(code))
    await manager.broadcast(code, {"type": "snapshot", "room": snapshot})


def create_app(db_path: str | None = None) -> FastAPI:
    init_db(sqlite_path(db_path))
    app = FastAPI(title="麻将记分器", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(HTTPException)
    async def http_exc(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/api/rooms")
    def create_room(body: NicknameIn) -> dict:
        return service.create_room(body.nickname)

    @app.post("/api/rooms/{code}/join")
    async def join_room(code: str, body: NicknameIn) -> dict:
        result = service.join_room(code, body.nickname)
        await _push(code)
        return result

    @app.get("/api/rooms/{code}")
    def get_room(code: str, authorization: str | None = Header(default=None)) -> dict:
        service.authenticate(code, _bearer_token(authorization))
        return service.get_snapshot(code, manager.online_ids(code))

    @app.post("/api/rooms/{code}/start")
    async def start_room(code: str, authorization: str | None = Header(default=None)) -> dict:
        snapshot = service.start_room(code, _bearer_token(authorization))
        await _push(code)
        return snapshot

    @app.post("/api/rooms/{code}/rounds")
    async def add_round(
        code: str,
        body: RoundIn,
        authorization: str | None = Header(default=None),
    ) -> dict:
        snapshot = service.add_round(code, _bearer_token(authorization), body.scores)
        await _push(code)
        return snapshot

    @app.delete("/api/rooms/{code}/rounds/last")
    async def undo_round(code: str, authorization: str | None = Header(default=None)) -> dict:
        snapshot = service.undo_last(code, _bearer_token(authorization))
        await _push(code)
        return snapshot

    @app.post("/api/rooms/{code}/end")
    async def end_room(code: str, authorization: str | None = Header(default=None)) -> dict:
        snapshot = service.end_room(code, _bearer_token(authorization))
        await _push(code)
        return snapshot

    @app.websocket("/ws/rooms/{code}")
    async def room_ws(websocket: WebSocket, code: str, token: str = Query("")) -> None:
        try:
            player = service.authenticate(code, token)
        except HTTPException:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        await manager.connect(code, player.id, websocket)
        await _push(code)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            await manager.disconnect(code, player.id, websocket)
            try:
                await _push(code)
            except HTTPException:
                pass

    assets = static_dir()
    if assets is not None:
        asset_dir = assets / "assets"
        if asset_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=asset_dir), name="assets")

        @app.get("/")
        def index_page() -> FileResponse:
            return FileResponse(assets / "index.html")

        @app.get("/{full_path:path}")
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path.startswith("ws/"):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = assets / full_path
            if candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(assets / "index.html")

    return app


app = create_app()
