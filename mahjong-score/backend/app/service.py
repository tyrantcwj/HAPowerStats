from __future__ import annotations

import random
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import EXPIRE_HOURS, MAX_PLAYERS, NICKNAME_MAX_LEN, SEAT_WINDS
from app.db import session_scope
from app.models import Player, Room, Round, RoundScore
from app.schemas import (
    JoinOut,
    PlayerOut,
    RoomOut,
    RoundOut,
    RoundScoreOut,
)

_lock = threading.RLock()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _normalize_nickname(name: str) -> str:
    nickname = (name or "").strip()
    if not nickname:
        raise HTTPException(status_code=400, detail="请填写昵称")
    if len(nickname) > NICKNAME_MAX_LEN:
        raise HTTPException(status_code=400, detail=f"昵称最多 {NICKNAME_MAX_LEN} 个字")
    return nickname


def _purge_expired(session: Session) -> None:
    cutoff = _now() - timedelta(hours=EXPIRE_HOURS)
    expired = session.scalars(select(Room).where(Room.updated_at < cutoff)).all()
    for room in expired:
        session.delete(room)


def _touch(room: Room) -> None:
    room.updated_at = _now()


def _load_room(session: Session, code: str) -> Room:
    _purge_expired(session)
    room = session.scalar(
        select(Room)
        .where(Room.code == code)
        .options(
            selectinload(Room.players),
            selectinload(Room.rounds).selectinload(Round.scores),
        )
    )
    if room is None:
        raise HTTPException(status_code=404, detail="房间不存在或已过期")
    return room


def _player_by_token(session: Session, token: str) -> Player | None:
    return session.scalar(select(Player).where(Player.token == token))


def authenticate(code: str, token: str) -> Player:
    if not token:
        raise HTTPException(status_code=401, detail="请先加入房间")
    with _lock:
        with session_scope() as session:
            _purge_expired(session)
            player = _player_by_token(session, token)
            if player is None:
                raise HTTPException(status_code=401, detail="身份无效，请重新加入")
            room = session.get(Room, player.room_id)
            if room is None or room.code != code:
                raise HTTPException(status_code=401, detail="身份与房间不匹配")
            session.expunge(player)
            return player


def _new_code(session: Session) -> str:
    used = set(session.scalars(select(Room.code)).all())
    for _ in range(80):
        code = f"{random.randint(0, 9999):04d}"
        if code not in used:
            return code
    raise HTTPException(status_code=503, detail="房间号已用尽，请稍后重试")


def _snapshot_from_room(room: Room, online_ids: set[str] | None = None) -> RoomOut:
    online = online_ids or set()
    players = [
        PlayerOut(
            id=p.id,
            nickname=p.nickname,
            seat=p.seat,
            wind=SEAT_WINDS[p.seat],
            is_host=p.is_host,
            total=p.total_score,
            online=p.id in online,
        )
        for p in sorted(room.players, key=lambda x: x.seat)
    ]
    rounds = [
        RoundOut(
            id=r.id,
            round_no=r.round_no,
            created_at=r.created_at.isoformat(timespec="seconds") + "Z",
            created_by=r.created_by,
            scores=[
                RoundScoreOut(player_id=s.player_id, delta=s.delta) for s in r.scores
            ],
        )
        for r in sorted(room.rounds, key=lambda x: x.round_no)
    ]
    return RoomOut(
        code=room.code,
        status=room.status,
        host_player_id=room.host_player_id,
        players=players,
        rounds=rounds,
        updated_at=room.updated_at.isoformat(timespec="seconds") + "Z",
        ended_at=room.ended_at.isoformat(timespec="seconds") + "Z" if room.ended_at else None,
    )


def get_snapshot(code: str, online_ids: set[str] | None = None) -> dict:
    with _lock:
        with session_scope() as session:
            room = _load_room(session, code)
            return _snapshot_from_room(room, online_ids).model_dump()


def create_room(nickname: str) -> dict:
    nickname = _normalize_nickname(nickname)
    with _lock:
        with session_scope() as session:
            _purge_expired(session)
            player_id = uuid.uuid4().hex
            token = secrets.token_urlsafe(24)
            room = Room(
                code=_new_code(session),
                status="waiting",
                host_player_id=player_id,
            )
            player = Player(
                id=player_id,
                nickname=nickname,
                token=token,
                seat=0,
                is_host=True,
            )
            room.players.append(player)
            session.add(room)
            session.flush()
            return JoinOut(
                room_code=room.code,
                player_id=player_id,
                token=token,
                is_host=True,
            ).model_dump()


def join_room(code: str, nickname: str) -> dict:
    nickname = _normalize_nickname(nickname)
    code = (code or "").strip()
    if len(code) != 4 or not code.isdigit():
        raise HTTPException(status_code=400, detail="房间码为 4 位数字")
    with _lock:
        with session_scope() as session:
            room = _load_room(session, code)
            if room.status == "ended":
                raise HTTPException(status_code=409, detail="对局已结束")
            if room.status == "playing":
                raise HTTPException(status_code=409, detail="对局已开始，无法加入")
            if len(room.players) >= MAX_PLAYERS:
                raise HTTPException(status_code=409, detail="房间已满")
            taken = {p.nickname for p in room.players}
            if nickname in taken:
                raise HTTPException(status_code=409, detail="该昵称已被使用")
            used_seats = {p.seat for p in room.players}
            seat = next(i for i in range(MAX_PLAYERS) if i not in used_seats)
            player_id = uuid.uuid4().hex
            token = secrets.token_urlsafe(24)
            player = Player(
                id=player_id,
                room_id=room.id,
                nickname=nickname,
                token=token,
                seat=seat,
                is_host=False,
            )
            session.add(player)
            _touch(room)
            session.flush()
            return JoinOut(
                room_code=room.code,
                player_id=player_id,
                token=token,
                is_host=False,
            ).model_dump()


def start_room(code: str, token: str) -> dict:
    with _lock:
        with session_scope() as session:
            room = _load_room(session, code)
            player = _require_host(session, room, token)
            if room.status != "waiting":
                raise HTTPException(status_code=409, detail="对局已经开始或已结束")
            if len(room.players) < MAX_PLAYERS:
                raise HTTPException(status_code=400, detail="满 4 人后才能开始")
            room.status = "playing"
            _touch(room)
            return _snapshot_from_room(room).model_dump()


def add_round(code: str, token: str, scores: dict[str, int]) -> dict:
    with _lock:
        with session_scope() as session:
            room = _load_room(session, code)
            player = _require_member(session, room, token)
            if room.status != "playing":
                raise HTTPException(status_code=409, detail="对局未开始或已结束")
            if len(room.players) != MAX_PLAYERS:
                raise HTTPException(status_code=400, detail="人数不足，无法记分")
            parsed = _validate_scores(room, scores)
            if all(delta == 0 for delta in parsed.values()):
                raise HTTPException(status_code=400, detail="本局分数不能全是 0")
            round_no = len(room.rounds) + 1
            rnd = Round(room_id=room.id, round_no=round_no, created_by=player.id)
            for pid, delta in parsed.items():
                rnd.scores.append(RoundScore(player_id=pid, delta=delta))
            session.add(rnd)
            by_id = {p.id: p for p in room.players}
            for pid, delta in parsed.items():
                by_id[pid].total_score += delta
            _touch(room)
            session.flush()
            session.refresh(room)
            room = _load_room(session, code)
            return _snapshot_from_room(room).model_dump()


def undo_last(code: str, token: str) -> dict:
    with _lock:
        with session_scope() as session:
            room = _load_room(session, code)
            _require_member(session, room, token)
            if room.status != "playing":
                raise HTTPException(status_code=409, detail="当前不能撤销")
            if not room.rounds:
                raise HTTPException(status_code=400, detail="没有可撤销的局")
            last = max(room.rounds, key=lambda r: r.round_no)
            by_id = {p.id: p for p in room.players}
            for item in last.scores:
                if item.player_id in by_id:
                    by_id[item.player_id].total_score -= item.delta
            session.delete(last)
            _touch(room)
            session.flush()
            session.expire_all()
            room = _load_room(session, code)
            return _snapshot_from_room(room).model_dump()


def end_room(code: str, token: str) -> dict:
    with _lock:
        with session_scope() as session:
            room = _load_room(session, code)
            _require_host(session, room, token)
            if room.status == "ended":
                raise HTTPException(status_code=409, detail="对局已经结束")
            room.status = "ended"
            room.ended_at = _now()
            _touch(room)
            return _snapshot_from_room(room).model_dump()


def _require_member(session: Session, room: Room, token: str) -> Player:
    player = _player_by_token(session, token)
    if player is None or player.room_id != room.id:
        raise HTTPException(status_code=401, detail="身份无效")
    return player


def _require_host(session: Session, room: Room, token: str) -> Player:
    player = _require_member(session, room, token)
    if not player.is_host:
        raise HTTPException(status_code=403, detail="只有房主可以操作")
    return player


def _validate_scores(room: Room, scores: dict[str, int]) -> dict[str, int]:
    player_ids = {p.id for p in room.players}
    if set(scores.keys()) != player_ids:
        raise HTTPException(status_code=400, detail="必须填写四家分数")
    parsed: dict[str, int] = {}
    for pid, raw in scores.items():
        try:
            delta = int(raw)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="分数必须是整数") from exc
        parsed[pid] = delta
    if sum(parsed.values()) != 0:
        raise HTTPException(status_code=400, detail="四家分数合计必须为 0")
    return parsed
