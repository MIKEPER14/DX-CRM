"""Monitorização de KPI (Business Intelligence): limites por indicador com alerta aos administradores."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import KpiMonitor, Tenant
from ..services import kpi

router = APIRouter(prefix="/kpi-monitors", tags=["Monitorização de KPI"])


def _out(m: KpiMonitor, ev: dict | None = None) -> dict:
    label, fmt, _ = kpi.METRICS.get(m.metric, (m.metric, "number", ()))
    return {"id": str(m.id), "name": m.name, "metric": m.metric, "metric_label": label, "format": fmt,
            "period": m.period, "period_label": kpi.PERIODS.get(m.period, m.period), "comparator": m.comparator,
            "threshold": m.threshold, "notify": m.notify, "enabled": m.enabled,
            "value": ev["value"] if ev else m.last_value, "previous": ev["previous"] if ev else None,
            "status": ev["status"] if ev else m.last_status,
            "last_checked_at": m.last_checked_at.isoformat() if m.last_checked_at else None,
            "last_alert_at": m.last_alert_at.isoformat() if m.last_alert_at else None, "is_demo": m.is_demo}


@router.get("/metrics")
def metrics(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return {"metrics": [{"key": k, "label": v[0], "format": v[1]} for k, v in kpi.METRICS.items()],
            "periods": [{"key": k, "label": v} for k, v in kpi.PERIODS.items()]}


@router.get("")
def list_monitors(ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    rows = ctx.db.scalars(select(KpiMonitor).where(KpiMonitor.tenant_id == tid).order_by(KpiMonitor.created_at)).all()
    cache: dict = {}
    out = []
    for m in rows:
        ev = kpi.evaluate(ctx.db, m, cache) if m.enabled else None
        out.append(_out(m, ev))
    return out


class MonitorIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    metric: str
    period: str = "30d"
    comparator: str = Field("lt", pattern="^(lt|gt)$")
    threshold: float
    notify: bool = True
    enabled: bool = True

    @field_validator("metric")
    @classmethod
    def _metric(cls, v):
        if v not in kpi.METRICS:
            raise ValueError("Indicador desconhecido.")
        return v

    @field_validator("period")
    @classmethod
    def _period(cls, v):
        if v not in kpi.PERIODS:
            raise ValueError("Período inválido.")
        return v


@router.post("", status_code=201)
def create(body: MonitorIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    t = ctx.db.get(Tenant, tid)
    m = KpiMonitor(tenant_id=tid, created_by=ctx.user.id, is_demo=bool(t and t.is_demo), **body.model_dump())
    ctx.db.add(m)
    ctx.db.flush()
    audit(ctx.db, "kpi_monitor_created", user_id=ctx.user.id, tenant_id=tid, entity="kpi_monitor", entity_id=m.id)
    return _out(m, kpi.check(ctx.db, m) if m.enabled else None)


def _get(ctx: Ctx, mid: uuid.UUID) -> KpiMonitor:
    m = ctx.db.get(KpiMonitor, mid)
    if not m or m.tenant_id != ctx.require_tenant():
        raise HTTPException(404, "Monitor não encontrado.")
    return m


@router.put("/{mid}")
def update(mid: uuid.UUID, body: MonitorIn, ctx: Ctx = Depends(admin)):
    m = _get(ctx, mid)
    for k, v in body.model_dump().items():
        setattr(m, k, v)
    m.last_status = None
    return _out(m, kpi.check(ctx.db, m) if m.enabled else None)


@router.delete("/{mid}")
def delete(mid: uuid.UUID, ctx: Ctx = Depends(admin)):
    m = _get(ctx, mid)
    ctx.db.delete(m)
    audit(ctx.db, "kpi_monitor_deleted", user_id=ctx.user.id, tenant_id=m.tenant_id, entity="kpi_monitor", entity_id=mid)
    return {"ok": True}
