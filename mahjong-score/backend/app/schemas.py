from __future__ import annotations

from pydantic import BaseModel, Field


class NicknameIn(BaseModel):
    nickname: str = Field(..., min_length=1, max_length=32)


class JoinOut(BaseModel):
    room_code: str
    player_id: str
    token: str
    is_host: bool


class RoundIn(BaseModel):
    scores: dict[str, int]


class PlayerOut(BaseModel):
    id: str
    nickname: str
    seat: int
    wind: str
    is_host: bool
    total: int
    online: bool = False


class RoundScoreOut(BaseModel):
    player_id: str
    delta: int


class RoundOut(BaseModel):
    id: int
    round_no: int
    created_at: str
    created_by: str
    scores: list[RoundScoreOut]


class RoomOut(BaseModel):
    code: str
    status: str
    host_player_id: str
    players: list[PlayerOut]
    rounds: list[RoundOut]
    updated_at: str
    ended_at: str | None = None
