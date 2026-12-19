"""Administração da captação: sites com tracking e formulários alojados."""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from ..audit import audit
from ..deps import Ctx, admin
from ..models import Contact, LeadForm, Pipeline, Stage, TrackingSite, TrackingTouch, User
from ..security import random_token
from .public import FIELD_TYPES, KEY_RE, form_urls, tracking_snippet

router = APIRouter(tags=["Captação: tracking e formulários"])

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$|^localhost$")


def _domains(v: list[str]) -> list[str]:
    out = []
    for d in v:
        d = d.strip().lower()
        d = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0].lstrip(".")
        if d.startswith("www."):
            d = d[4:]
        if not d:
            continue
        if not DOMAIN_RE.match(d):
            raise ValueError(f"Domínio inválido: {d}")
        out.append(d)
    return list(dict.fromkeys(out))[:20]


# ---------------------------------------------------------------- Sites (tracking)


class SiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    allowed_domains: list[str] = []
    require_consent: bool = True
    is_active: bool = True

    @field_validator("allowed_domains")
    @classmethod
    def _d(cls, v):
        return _domains(v)


def site_out(db, s: TrackingSite) -> dict:
    total = db.scalar(select(func.count()).select_from(TrackingTouch).where(TrackingTouch.site_id == s.id)) or 0
    linked = db.scalar(select(func.count()).select_from(TrackingTouch)
                       .where(TrackingTouch.site_id == s.id, TrackingTouch.contact_id.is_not(None))) or 0
    last = db.scalar(select(func.max(TrackingTouch.occurred_at)).where(TrackingTouch.site_id == s.id))
    return {
        "id": str(s.id), "name": s.name, "public_key": s.public_key, "allowed_domains": s.allowed_domains or [],
        "require_consent": s.require_consent, "is_active": s.is_active, "is_demo": s.is_demo,
        "snippet": tracking_snippet(s), "touches": total, "linked_touches": linked,
        "last_touch_at": last.isoformat() if last else None,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _get_site(ctx: Ctx, sid: uuid.UUID) -> TrackingSite:
    s = ctx.db.get(TrackingSite, sid)
    if not s or (ctx.active_tenant_id and s.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Site não encontrado.")
    return s


@router.get("/tracking/sites")
def list_sites(ctx: Ctx = Depends(admin)):
    q = select(TrackingSite).order_by(TrackingSite.created_at)
    if ctx.active_tenant_id:
        q = q.where(TrackingSite.tenant_id == ctx.active_tenant_id)
    return [site_out(ctx.db, s) for s in ctx.db.scalars(q).all()]


@router.post("/tracking/sites", status_code=201)
def create_site(body: SiteIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    s = TrackingSite(tenant_id=tid, public_key="dxs_" + random_token(15), **body.model_dump())
    ctx.db.add(s)
    ctx.db.flush()
    audit(ctx.db, "tracking_site_created", user_id=ctx.user.id, tenant_id=tid, entity="tracking_site", entity_id=s.id)
    return site_out(ctx.db, s)


@router.put("/tracking/sites/{sid}")
def update_site(sid: uuid.UUID, body: SiteIn, ctx: Ctx = Depends(admin)):
    s = _get_site(ctx, sid)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    audit(ctx.db, "tracking_site_updated", user_id=ctx.user.id, tenant_id=s.tenant_id, entity="tracking_site",
          entity_id=s.id)
    return site_out(ctx.db, s)


@router.get("/tracking/touches")
def list_touches(site_id: uuid.UUID | None = None, contact_id: uuid.UUID | None = None,
                 limit: int = Query(100, ge=1, le=500), ctx: Ctx = Depends(admin)):
    q = select(TrackingTouch).order_by(TrackingTouch.occurred_at.desc()).limit(limit)
    if ctx.active_tenant_id:
        q = q.where(TrackingTouch.tenant_id == ctx.active_tenant_id)
    if site_id:
        q = q.where(TrackingTouch.site_id == site_id)
    if contact_id:
        q = q.where(TrackingTouch.contact_id == contact_id)
    rows = ctx.db.scalars(q).all()
    cids = {t.contact_id for t in rows if t.contact_id}
    names = {c.id: c.full_name for c in ctx.db.scalars(select(Contact).where(Contact.id.in_(cids)))} if cids else {}
    return [
        {"id": str(t.id), "site_id": str(t.site_id), "visitor_id": t.visitor_id[:8] + "…", "source": t.source,
         "attribution": t.attribution, "consent": t.consent, "contact_id": str(t.contact_id) if t.contact_id else None,
         "contact_name": names.get(t.contact_id), "is_demo": t.is_demo, "occurred_at": t.occurred_at.isoformat()}
        for t in rows
    ]


# ---------------------------------------------------------------- Formulários


class FormField(BaseModel):
    key: str
    label: str = Field(min_length=1, max_length=120)
    type: str = "text"
    required: bool = False
    options: list[str] = []
    placeholder: str | None = Field(default=None, max_length=120)

    @field_validator("key")
    @classmethod
    def _k(cls, v):
        if not KEY_RE.match(v) or v in ("consent", "dx_hp", "dx_visitor_id", "_sid"):
            raise ValueError("Chave de campo inválida (minúsculas, números e _).")
        return v

    @field_validator("type")
    @classmethod
    def _t(cls, v):
        if v not in FIELD_TYPES:
            raise ValueError("Tipo de campo inválido.")
        return v

    @field_validator("options")
    @classmethod
    def _o(cls, v):
        return [o.strip()[:120] for o in v if o.strip()][:50]


class FormIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    fields: list[FormField] = Field(min_length=1, max_length=30)
    submit_label: str = Field(default="Enviar", min_length=1, max_length=60)
    success_message: str = Field(default="Obrigado! Entraremos em contacto brevemente.", min_length=1, max_length=500)
    redirect_url: str | None = Field(default=None, max_length=500)
    consent_text: str | None = Field(default=None, max_length=1000)
    consent_required: bool = True
    allowed_domains: list[str] = []
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    default_tags: list[str] = []
    assign_owner_ids: list[uuid.UUID] = []
    is_active: bool = True

    @field_validator("redirect_url")
    @classmethod
    def _r(cls, v):
        if v in (None, ""):
            return None
        if not re.match(r"^https?://[^\s]+$", v):
            raise ValueError("O URL de redirecionamento tem de começar por http:// ou https://")
        return v

    @field_validator("allowed_domains")
    @classmethod
    def _d(cls, v):
        return _domains(v)

    @field_validator("default_tags")
    @classmethod
    def _tags(cls, v):
        return [t.strip()[:60] for t in v if t.strip()][:10]

    @field_validator("fields")
    @classmethod
    def _f(cls, v):
        keys = [f.key for f in v]
        if len(set(keys)) != len(keys):
            raise ValueError("Existem campos com a mesma chave.")
        if not any(k in keys for k in ("email", "phone")):
            raise ValueError("O formulário precisa de um campo 'email' ou 'phone' para identificar o contacto.")
        for f in v:
            if f.type == "select" and not f.options:
                raise ValueError(f"O campo «{f.label}» precisa de opções.")
        return v


def form_out(f: LeadForm) -> dict:
    return {
        "id": str(f.id), "name": f.name, "title": f.title, "description": f.description, "fields": f.fields or [],
        "submit_label": f.submit_label, "success_message": f.success_message, "redirect_url": f.redirect_url,
        "consent_text": f.consent_text, "consent_required": f.consent_required,
        "allowed_domains": f.allowed_domains or [], "pipeline_id": str(f.pipeline_id), "stage_id": str(f.stage_id),
        "default_tags": f.default_tags or [], "assign_owner_ids": f.assign_owner_ids or [],
        "is_active": f.is_active, "is_demo": f.is_demo, "public_key": f.public_key,
        "submissions": f.submissions or 0,
        "last_submission_at": f.last_submission_at.isoformat() if f.last_submission_at else None,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        **form_urls(f),
    }


def _validate_form(ctx: Ctx, body: FormIn, tid: uuid.UUID) -> None:
    p = ctx.db.get(Pipeline, body.pipeline_id)
    s = ctx.db.get(Stage, body.stage_id)
    if not p or p.tenant_id != tid or p.archived or not s or s.pipeline_id != p.id or s.archived:
        raise HTTPException(422, "Funil ou coluna de destino inválidos.")
    for uid in body.assign_owner_ids:
        u = ctx.db.get(User, uid)
        if not u or u.tenant_id != tid or not u.is_active:
            raise HTTPException(422, "Comercial inválido na lista de atribuição.")


def _get_form(ctx: Ctx, fid: uuid.UUID) -> LeadForm:
    f = ctx.db.get(LeadForm, fid)
    if not f or (ctx.active_tenant_id and f.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Formulário não encontrado.")
    return f


def _apply(f: LeadForm, body: FormIn) -> None:
    d = body.model_dump()
    d["fields"] = [x.model_dump() for x in body.fields]
    d["assign_owner_ids"] = [str(u) for u in body.assign_owner_ids]
    for k, v in d.items():
        setattr(f, k, v)


@router.get("/forms")
def list_forms(ctx: Ctx = Depends(admin)):
    q = select(LeadForm).order_by(LeadForm.created_at)
    if ctx.active_tenant_id:
        q = q.where(LeadForm.tenant_id == ctx.active_tenant_id)
    return [form_out(f) for f in ctx.db.scalars(q).all()]


@router.post("/forms", status_code=201)
def create_form(body: FormIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    _validate_form(ctx, body, tid)
    f = LeadForm(tenant_id=tid, public_key="dxf_" + random_token(15))
    _apply(f, body)
    ctx.db.add(f)
    ctx.db.flush()
    audit(ctx.db, "form_created", user_id=ctx.user.id, tenant_id=tid, entity="lead_form", entity_id=f.id)
    return form_out(f)


@router.put("/forms/{fid}")
def update_form(fid: uuid.UUID, body: FormIn, ctx: Ctx = Depends(admin)):
    f = _get_form(ctx, fid)
    _validate_form(ctx, body, f.tenant_id)
    _apply(f, body)
    audit(ctx.db, "form_updated", user_id=ctx.user.id, tenant_id=f.tenant_id, entity="lead_form", entity_id=f.id)
    return form_out(f)


@router.post("/forms/{fid}/duplicate", status_code=201)
def duplicate_form(fid: uuid.UUID, ctx: Ctx = Depends(admin)):
    src = _get_form(ctx, fid)
    f = LeadForm(tenant_id=src.tenant_id, public_key="dxf_" + random_token(15))
    for k in ("title", "description", "fields", "submit_label", "success_message", "redirect_url", "consent_text",
              "consent_required", "allowed_domains", "pipeline_id", "stage_id", "default_tags", "assign_owner_ids"):
        setattr(f, k, getattr(src, k))
    f.name = f"{src.name} (cópia)"[:120]
    f.is_active = False
    ctx.db.add(f)
    ctx.db.flush()
    audit(ctx.db, "form_duplicated", user_id=ctx.user.id, tenant_id=f.tenant_id, entity="lead_form", entity_id=f.id)
    return form_out(f)
