"""Centro de notificações do utilizador autenticado."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update

from ..deps import Ctx, get_ctx
from ..models import Notification, Tenant
from ..serializers import _iso

router = APIRouter(prefix="/notifications", tags=["Notificações"])


def n_out(n: Notification, tenants: dict) -> dict:
    return {"id": str(n.id), "tenant_id": str(n.tenant_id), "tenant_name": tenants.get(n.tenant_id),
            "kind": n.kind, "severity": n.severity, "title": n.title, "body": n.body, "link": n.link,
            "workflow_id": str(n.workflow_id) if n.workflow_id else None, "read": n.read_at is not None,
            "is_demo": n.is_demo, "created_at": _iso(n.created_at)}


def _mine(ctx: Ctx):
    return select(Notification).where(Notification.user_id == ctx.user.id)


@router.get("")
def list_notifications(unread_only: bool = False, kind: str | None = None, limit: int = Query(50, ge=1, le=200),
                       ctx: Ctx = Depends(get_ctx)):
    q = _mine(ctx)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    if kind:
        q = q.where(Notification.kind == kind)
    rows = ctx.db.scalars(q.order_by(Notification.created_at.desc()).limit(limit)).all()
    tids = {n.tenant_id for n in rows}
    tenants = dict(ctx.db.execute(select(Tenant.id, Tenant.name).where(Tenant.id.in_(tids))).all()) if tids else {}
    unread = ctx.db.scalar(select(func.count()).select_from(_mine(ctx).where(Notification.read_at.is_(None))
                                                            .subquery()))
    return {"items": [n_out(n, tenants) for n in rows], "unread": unread}


@router.get("/count")
def count(ctx: Ctx = Depends(get_ctx)):
    return {"unread": ctx.db.scalar(select(func.count()).select_from(
        _mine(ctx).where(Notification.read_at.is_(None)).subquery()))}


@router.post("/{nid}/read")
def mark_read(nid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    n = ctx.db.get(Notification, nid)
    if not n or n.user_id != ctx.user.id:
        raise HTTPException(404, "Notificação não encontrada.")
    n.read_at = n.read_at or datetime.now(UTC)
    return {"ok": True}


@router.post("/read-all")
def mark_all(ctx: Ctx = Depends(get_ctx)):
    res = ctx.db.execute(update(Notification).where(Notification.user_id == ctx.user.id,
                                                    Notification.read_at.is_(None))
                         .values(read_at=datetime.now(UTC)).execution_options(synchronize_session=False))
    return {"updated": res.rowcount}
