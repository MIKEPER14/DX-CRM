"""Sessões individuais: criadas no login, validadas em cada pedido, terminadas pelo utilizador ou administrador."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import User, UserSession

TOUCH_SECONDS = 60


def client_ip(request: Request | None) -> str | None:
    return (request.client.host if request and request.client else None)


def create(db: Session, user: User, request: Request | None, mfa: bool) -> UserSession:
    s = get_settings()
    now = datetime.now(UTC)
    row = UserSession(id=uuid.uuid4(), user_id=user.id, last_seen_at=now, mfa=mfa,
                      expires_at=now + timedelta(minutes=s.session_minutes), ip=client_ip(request),
                      user_agent=(request.headers.get("user-agent") or "")[:300] if request else None)
    db.add(row)
    db.flush()
    return row


def validate(db: Session, user: User, sid: str | None) -> UserSession | None:
    """Sessão ativa (não terminada, não expirada, sem inatividade excessiva) ou None."""
    if not sid:
        return None
    try:
        row = db.get(UserSession, uuid.UUID(sid))
    except ValueError:
        return None
    now = datetime.now(UTC)
    if not row or row.user_id != user.id or row.revoked_at or row.expires_at <= now:
        return None
    idle = get_settings().session_idle_minutes
    if idle > 0 and row.last_seen_at and now - row.last_seen_at > timedelta(minutes=idle):
        row.revoked_at, row.revoked_reason = now, "inatividade"
        return None
    if not row.last_seen_at or (now - row.last_seen_at).total_seconds() > TOUCH_SECONDS:
        row.last_seen_at = now
    return row


def revoke(db: Session, sid: uuid.UUID, reason: str) -> None:
    db.execute(update(UserSession).where(UserSession.id == sid, UserSession.revoked_at.is_(None))
               .values(revoked_at=datetime.now(UTC), revoked_reason=reason))


def revoke_all(db: Session, user_id: uuid.UUID, reason: str, except_sid: uuid.UUID | None = None) -> int:
    q = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_sid:
        q = q.where(UserSession.id != except_sid)
    return db.execute(q.values(revoked_at=datetime.now(UTC), revoked_reason=reason)).rowcount or 0


def active(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    now = datetime.now(UTC)
    return list(db.scalars(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
                                                     UserSession.expires_at > now)
                           .order_by(UserSession.last_seen_at.desc().nullslast())).all())


def out(row: UserSession, current: uuid.UUID | None = None) -> dict:
    return {"id": str(row.id), "created_at": row.created_at.isoformat() if row.created_at else None,
            "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
            "expires_at": row.expires_at.isoformat(), "ip": row.ip, "user_agent": row.user_agent, "mfa": row.mfa,
            "current": row.id == current}
