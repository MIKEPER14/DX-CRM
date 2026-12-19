"""Configuração e registo das conversões offline (Google Ads) e Conversions API (Meta)."""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..audit import audit
from ..deps import Ctx, admin
from ..models import Contact, ConversionEvent, ConversionSettings, Opportunity
from ..services.conversions import EVENT_LABELS, PLATFORM_LABELS, preview

router = APIRouter(prefix="/conversions", tags=["Conversões offline"])


def _settings(ctx: Ctx, tid: uuid.UUID) -> ConversionSettings:
    s = ctx.db.scalar(select(ConversionSettings).where(ConversionSettings.tenant_id == tid))
    if not s:
        s = ConversionSettings(tenant_id=tid, mode="test", meta_event_qualified="Lead", meta_event_won="Purchase",
                               google_enabled=False, meta_enabled=False)
        ctx.db.add(s)
        ctx.db.flush()
    return s


def settings_out(s: ConversionSettings) -> dict:
    return {
        "google_enabled": s.google_enabled, "google_customer_id": s.google_customer_id,
        "google_action_qualified": s.google_action_qualified, "google_action_won": s.google_action_won,
        "meta_enabled": s.meta_enabled, "meta_pixel_id": s.meta_pixel_id,
        "meta_event_qualified": s.meta_event_qualified, "meta_event_won": s.meta_event_won, "mode": s.mode,
        "live_available": False,
        "live_note": "O envio real exige as credenciais do Google Ads e da Meta (Fase 5). Até lá os eventos são "
                     "preparados e validados em modo de teste, sem qualquer envio.",
    }


class SettingsIn(BaseModel):
    google_enabled: bool = False
    google_customer_id: str | None = Field(default=None, max_length=20)
    google_action_qualified: str | None = Field(default=None, max_length=120)
    google_action_won: str | None = Field(default=None, max_length=120)
    meta_enabled: bool = False
    meta_pixel_id: str | None = Field(default=None, max_length=40)
    meta_event_qualified: str = Field(default="Lead", min_length=1, max_length=60)
    meta_event_won: str = Field(default="Purchase", min_length=1, max_length=60)
    mode: str = "test"

    @field_validator("google_customer_id")
    @classmethod
    def _cid(cls, v):
        if not v:
            return None
        digits = re.sub(r"\D", "", v)
        if len(digits) != 10:
            raise ValueError("O ID de cliente Google Ads tem 10 dígitos (ex.: 123-456-7890).")
        return digits

    @field_validator("meta_pixel_id")
    @classmethod
    def _pix(cls, v):
        if not v:
            return None
        if not re.fullmatch(r"\d{5,20}", v.strip()):
            raise ValueError("O ID do pixel da Meta só tem algarismos.")
        return v.strip()


@router.get("/settings")
def get_settings_(ctx: Ctx = Depends(admin)):
    return settings_out(_settings(ctx, ctx.require_tenant()))


@router.put("/settings")
def put_settings(body: SettingsIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    if body.mode != "test":
        raise HTTPException(422, "O modo de produção exige credenciais das plataformas (Fase 5). Use o modo de teste.")
    s = _settings(ctx, tid)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    audit(ctx.db, "conversion_settings_updated", user_id=ctx.user.id, tenant_id=tid, entity="conversion_settings",
          data={"google": s.google_enabled, "meta": s.meta_enabled, "mode": s.mode})
    return settings_out(s)


@router.get("/events")
def events(status: str | None = None, platform: str | None = None, limit: int = Query(100, ge=1, le=500),
           ctx: Ctx = Depends(admin)):
    q = select(ConversionEvent).order_by(ConversionEvent.occurred_at.desc()).limit(limit)
    if ctx.active_tenant_id:
        q = q.where(ConversionEvent.tenant_id == ctx.active_tenant_id)
    if status:
        q = q.where(ConversionEvent.status == status)
    if platform:
        q = q.where(ConversionEvent.platform == platform)
    rows = ctx.db.scalars(q).all()
    oids = {r.opportunity_id for r in rows if r.opportunity_id}
    titles = dict(ctx.db.execute(select(Opportunity.id, Opportunity.title).where(Opportunity.id.in_(oids))).all()) if oids else {}
    cids = {r.contact_id for r in rows if r.contact_id}
    names = {c.id: c.full_name for c in ctx.db.scalars(select(Contact).where(Contact.id.in_(cids)))} if cids else {}
    return [{"id": str(r.id), "platform": r.platform, "platform_label": PLATFORM_LABELS.get(r.platform, r.platform),
             "event": r.event, "event_label": EVENT_LABELS.get(r.event, r.event), "event_key": r.event_key,
             "opportunity_id": str(r.opportunity_id) if r.opportunity_id else None,
             "opportunity_title": titles.get(r.opportunity_id), "contact_name": names.get(r.contact_id),
             "value": float(r.value) if r.value is not None else None, "status": r.status, "reason": r.reason,
             "payload": r.payload, "is_demo": r.is_demo, "occurred_at": r.occurred_at.isoformat()} for r in rows]


class PreviewIn(BaseModel):
    opportunity_id: uuid.UUID
    event: str = "won"


@router.post("/preview")
def preview_event(body: PreviewIn, ctx: Ctx = Depends(admin)):
    """Mostra o que seria preparado para uma oportunidade, sem gravar nem enviar nada."""
    if body.event not in EVENT_LABELS:
        raise HTTPException(422, "Evento inválido.")
    o = ctx.db.get(Opportunity, body.opportunity_id)
    if not o or (ctx.active_tenant_id and o.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Oportunidade não encontrada.")
    return {"event": body.event, "results": preview(ctx.db, o, body.event, _settings(ctx, o.tenant_id))}
