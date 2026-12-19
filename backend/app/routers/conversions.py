"""Configuração e registo das conversões offline (Google Ads) e Conversions API (Meta)."""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..audit import audit
from ..deps import Ctx, admin
from ..models import Contact, ConversionEvent, ConversionSettings, Opportunity
from ..security import encrypt
from ..services.conversions import EVENT_LABELS, PLATFORM_LABELS, live_problems, preview, send_pending

router = APIRouter(prefix="/conversions", tags=["Conversões offline"])


def _settings(ctx: Ctx, tid: uuid.UUID) -> ConversionSettings:
    s = ctx.db.scalar(select(ConversionSettings).where(ConversionSettings.tenant_id == tid))
    if not s:
        s = ConversionSettings(tenant_id=tid, mode="test", meta_event_qualified="Lead", meta_event_won="Purchase",
                               google_enabled=False, meta_enabled=False)
        ctx.db.add(s)
        ctx.db.flush()
    return s


def settings_out(db, s: ConversionSettings) -> dict:
    problems = live_problems(db, s)
    return {
        "google_enabled": s.google_enabled, "google_customer_id": s.google_customer_id,
        "google_action_qualified": s.google_action_qualified, "google_action_won": s.google_action_won,
        "meta_enabled": s.meta_enabled, "meta_pixel_id": s.meta_pixel_id,
        "meta_event_qualified": s.meta_event_qualified, "meta_event_won": s.meta_event_won, "mode": s.mode,
        "meta_capi_token_set": bool(s.meta_capi_token_enc), "meta_test_event_code": s.meta_test_event_code,
        "live_available": not problems, "live_problems": problems,
        "live_note": "Em produção, os eventos de contactos com consentimento são enviados ao Google Ads (conta "
                     "ligada em Integrações) e à Meta (token da Conversions API). Em teste nada é enviado.",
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
    # Só é alterado quando enviado; "" apaga o token guardado.
    meta_capi_token: str | None = Field(default=None, max_length=600)
    meta_test_event_code: str | None = Field(default=None, max_length=40)
    mode: str = Field(default="test", pattern="^(test|live)$")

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
    return settings_out(ctx.db, _settings(ctx, ctx.require_tenant()))


@router.put("/settings")
def put_settings(body: SettingsIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    s = _settings(ctx, tid)
    data = body.model_dump(exclude={"meta_capi_token", "mode"})
    for k, v in data.items():
        setattr(s, k, v)
    s.meta_test_event_code = (body.meta_test_event_code or "").strip() or None
    if body.meta_capi_token is not None:
        s.meta_capi_token_enc = encrypt(body.meta_capi_token.strip()) if body.meta_capi_token.strip() else None
    if body.mode == "live":
        problems = live_problems(ctx.db, s)
        if problems:
            raise HTTPException(422, "Não é possível ativar o modo de produção: " + " ".join(problems))
    previous = s.mode
    s.mode = body.mode
    audit(ctx.db, "conversion_settings_updated", user_id=ctx.user.id, tenant_id=tid, entity="conversion_settings",
          data={"google": s.google_enabled, "meta": s.meta_enabled, "mode": s.mode, "previous_mode": previous,
                "meta_token_changed": body.meta_capi_token is not None})
    return settings_out(ctx.db, s)


@router.post("/send")
def send_now(ctx: Ctx = Depends(admin)):
    """Envia já os eventos em fila desta empresa (o agendador também o faz periodicamente)."""
    tid = ctx.require_tenant()
    s = _settings(ctx, tid)
    if s.mode != "live":
        raise HTTPException(409, "O modo de produção não está ativo: nada é enviado em modo de teste.")
    counts = send_pending(ctx.db, tenant_id=tid, limit=200)
    audit(ctx.db, "conversions_sent", user_id=ctx.user.id, tenant_id=tid, entity="conversion_events", data=counts)
    return counts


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
             "payload": r.payload, "is_demo": r.is_demo, "occurred_at": r.occurred_at.isoformat(),
             "attempts": r.attempts, "sent_at": r.sent_at.isoformat() if r.sent_at else None,
             "response": r.response} for r in rows]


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
