"""Relatórios agendados: envio periódico de templates de relatório a utilizadores do CRM."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..audit import audit
from ..deps import Ctx, admin, get_ctx, writer
from ..models import Channel, ReportDelivery, ReportSchedule, ReportTemplate, Tenant
from ..serializers import _iso
from ..services import notifications as notif
from ..services import report_schedules as svc
from ..services import storage

router = APIRouter(prefix="/reports/schedules", tags=["Relatórios agendados"])


class ScheduleIn(BaseModel):
    template_id: uuid.UUID
    name: str = Field(min_length=2, max_length=160)
    frequency: str = Field(default="weekly", pattern="^(daily|weekly|monthly)$")
    weekday: int = Field(default=0, ge=0, le=6)
    day_of_month: int = Field(default=1, ge=1, le=31)
    hour: int = Field(default=8, ge=0, le=23)
    format: str = Field(default="pdf", pattern="^(pdf|xlsx|csv)$")
    recipient_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    channel_id: uuid.UUID | None = None
    enabled: bool = True


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(test|live)$")


def s_out(s: ReportSchedule, names: dict, tpl_names: dict) -> dict:
    return {"id": str(s.id), "tenant_id": str(s.tenant_id), "template_id": str(s.template_id),
            "template_name": tpl_names.get(s.template_id), "name": s.name, "frequency": s.frequency,
            "weekday": s.weekday, "day_of_month": s.day_of_month, "hour": s.hour, "format": s.format,
            "recipient_ids": [str(r) for r in s.recipient_ids or []],
            "recipient_names": [names.get(str(r), "—") for r in s.recipient_ids or []],
            "channel_id": str(s.channel_id) if s.channel_id else None, "mode": s.mode, "enabled": s.enabled,
            "description": svc.describe(s), "next_run_at": _iso(s.next_run_at), "last_run_at": _iso(s.last_run_at),
            "last_status": s.last_status, "is_demo": s.is_demo}


def d_out(d: ReportDelivery) -> dict:
    return {"id": str(d.id), "schedule_id": str(d.schedule_id), "status": d.status, "recipients": d.recipients,
            "filename": d.filename, "size": d.size, "error": d.error, "manual": d.manual, "is_demo": d.is_demo,
            "created_at": _iso(d.created_at)}


def _names(ctx: Ctx, tid) -> dict:
    return {str(u.id): u.name for u in notif.tenant_users(ctx.db, tid)} if tid else {}


def _tpl_names(ctx: Ctx) -> dict:
    return dict(ctx.db.execute(select(ReportTemplate.id, ReportTemplate.name)).all())


def _get(ctx: Ctx, sid: uuid.UUID) -> ReportSchedule:
    s = ctx.db.get(ReportSchedule, sid)
    if not s:
        raise HTTPException(404, "Agendamento não encontrado.")
    return s


def _validate(ctx: Ctx, tid: uuid.UUID, body: ScheduleIn) -> None:
    tpl = ctx.db.get(ReportTemplate, body.template_id)
    if not tpl or tpl.tenant_id != tid:
        raise HTTPException(422, "Template de relatório inválido.")
    allowed = {u.id for u in notif.tenant_users(ctx.db, tid)}
    bad = [r for r in body.recipient_ids if r not in allowed]
    if bad:
        raise HTTPException(422, "Os destinatários têm de ser utilizadores do CRM com acesso a esta empresa.")
    if body.channel_id:
        ch = ctx.db.get(Channel, body.channel_id)
        if not ch or ch.tenant_id != tid or ch.kind != "email":
            raise HTTPException(422, "Canal de email inválido.")


@router.get("")
def list_schedules(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(ReportSchedule).order_by(ReportSchedule.created_at.desc())).all()
    names = _names(ctx, ctx.active_tenant_id)
    tn = _tpl_names(ctx)
    channels = []
    if ctx.active_tenant_id:
        channels = [{"id": str(c.id), "name": c.name, "mode": c.mode, "is_demo": c.is_demo}
                    for c in ctx.db.scalars(select(Channel).where(Channel.tenant_id == ctx.active_tenant_id,
                                                                  Channel.kind == "email",
                                                                  Channel.enabled.is_(True)))]
    return {"items": [s_out(s, names, tn) for s in rows],
            "users": [{"id": k, "name": v} for k, v in names.items()], "channels": channels}


@router.post("", status_code=201)
def create_schedule(body: ScheduleIn, ctx: Ctx = Depends(writer)):
    tid = ctx.require_tenant()
    _validate(ctx, tid, body)
    t = ctx.db.get(Tenant, tid)
    s = ReportSchedule(tenant_id=tid, **body.model_dump(exclude={"recipient_ids"}),
                       recipient_ids=[str(r) for r in body.recipient_ids], mode="test", created_by=ctx.user.id,
                       is_demo=bool(t and t.is_demo))
    s.next_run_at = svc.next_run(s)
    ctx.db.add(s)
    ctx.db.flush()
    audit(ctx.db, "report_schedule_created", user_id=ctx.user.id, tenant_id=tid, entity="report_schedule",
          entity_id=s.id, data={"name": s.name, "frequency": s.frequency})
    return s_out(s, _names(ctx, tid), _tpl_names(ctx))


@router.put("/{sid}")
def update_schedule(sid: uuid.UUID, body: ScheduleIn, ctx: Ctx = Depends(writer)):
    s = _get(ctx, sid)
    _validate(ctx, s.tenant_id, body)
    old_recipients = set(s.recipient_ids or [])
    for k, v in body.model_dump(exclude={"recipient_ids"}).items():
        setattr(s, k, v)
    s.recipient_ids = [str(r) for r in body.recipient_ids]
    if s.mode == "live" and set(s.recipient_ids) - old_recipients and s.authorized_by != ctx.user.id:
        s.mode = "test"  # novos destinatários exigem nova autorização do envio real
    s.next_run_at = svc.next_run(s)
    audit(ctx.db, "report_schedule_updated", user_id=ctx.user.id, tenant_id=s.tenant_id, entity="report_schedule",
          entity_id=s.id, data={"name": s.name, "mode": s.mode})
    ctx.db.flush()
    return s_out(s, _names(ctx, s.tenant_id), _tpl_names(ctx))


@router.post("/{sid}/mode")
def set_mode(sid: uuid.UUID, body: ModeIn, ctx: Ctx = Depends(admin)):
    s = _get(ctx, sid)
    s.mode = body.mode
    s.authorized_by = ctx.user.id if body.mode == "live" else None
    audit(ctx.db, "report_schedule_live_authorized" if body.mode == "live" else "report_schedule_test_mode",
          user_id=ctx.user.id, tenant_id=s.tenant_id, entity="report_schedule", entity_id=s.id,
          data={"name": s.name, "recipients": len(s.recipient_ids or [])})
    return s_out(s, _names(ctx, s.tenant_id), _tpl_names(ctx))


@router.delete("/{sid}")
def delete_schedule(sid: uuid.UUID, ctx: Ctx = Depends(writer)):
    s = _get(ctx, sid)
    audit(ctx.db, "report_schedule_deleted", user_id=ctx.user.id, tenant_id=s.tenant_id, entity="report_schedule",
          entity_id=s.id, data={"name": s.name})
    for d in ctx.db.scalars(select(ReportDelivery).where(ReportDelivery.schedule_id == s.id)):
        if d.storage_key:
            storage.delete(d.storage_key)
    ctx.db.delete(s)
    return {"ok": True}


@router.post("/{sid}/run")
def run_now(sid: uuid.UUID, ctx: Ctx = Depends(writer)):
    """Gera já o relatório (e envia-o apenas se o agendamento estiver autorizado em modo de produção)."""
    s = _get(ctx, sid)
    d = svc.deliver(ctx.db, s, manual=True, user_id=ctx.user.id)
    return d_out(d)


@router.get("/{sid}/deliveries")
def deliveries(sid: uuid.UUID, limit: int = Query(30, ge=1, le=100), ctx: Ctx = Depends(get_ctx)):
    _get(ctx, sid)
    rows = ctx.db.scalars(select(ReportDelivery).where(ReportDelivery.schedule_id == sid)
                          .order_by(ReportDelivery.created_at.desc()).limit(limit)).all()
    return [d_out(d) for d in rows]


@router.get("/deliveries/{did}/download")
def download(did: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    d = ctx.db.get(ReportDelivery, did)
    if not d or not d.storage_key:
        raise HTTPException(404, "Ficheiro não disponível.")
    try:
        data = storage.path_for(d.storage_key).read_bytes()
    except (storage.StorageError, OSError):
        raise HTTPException(404, "Ficheiro não disponível.") from None
    ext = (d.filename or "relatorio.pdf").rsplit(".", 1)[-1]
    media = {v[1]: v[0] for v in svc.FORMATS.values()}.get(ext, "application/octet-stream")
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{d.filename}"'})
