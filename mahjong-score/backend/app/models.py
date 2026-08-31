from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(4), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="waiting")
    host_player_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    players: Mapped[list["Player"]] = relationship(
        "Player",
        back_populates="room",
        cascade="all, delete-orphan",
        order_by="Player.seat",
    )
    rounds: Mapped[list["Round"]] = relationship(
        "Round",
        back_populates="room",
        cascade="all, delete-orphan",
        order_by="Round.round_no",
    )


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (UniqueConstraint("room_id", "seat", name="uq_room_seat"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    nickname: Mapped[str] = mapped_column(String(32))
    seat: Mapped[int] = mapped_column(Integer)
    is_host: Mapped[bool] = mapped_column(Boolean, default=False)
    total_score: Mapped[int] = mapped_column(Integer, default=0)
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    room: Mapped[Room] = relationship("Room", back_populates="players")


class Round(Base):
    __tablename__ = "rounds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), index=True)
    round_no: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    created_by: Mapped[str] = mapped_column(String(32))

    room: Mapped[Room] = relationship("Room", back_populates="rounds")
    scores: Mapped[list["RoundScore"]] = relationship(
        "RoundScore",
        back_populates="round",
        cascade="all, delete-orphan",
    )


class RoundScore(Base):
    __tablename__ = "round_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id", ondelete="CASCADE"), index=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    delta: Mapped[int] = mapped_column(Integer)

    round: Mapped["Round"] = relationship("Round", back_populates="scores")
