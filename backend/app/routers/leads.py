"""Leads (entradas) e contactos."""
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..audit import activity
from ..config import get_settings
from ..deps import Ctx, get_ctx, writer
from ..models import (
    Activity,
    Company,
    Contact,
    Lead,
    LeadStatus,
    Opportunity,
    Pipeline,
    Role,
    Stage,
)
from ..serializers import contact_out, lead_out, opportunity_out
from ..services.access import ensure_pipeline_access, filter_pipelines
from ..services.companies import find_or_create_company, link_contact
from ..services.custom_fields import (
    field_out,
    list_fields,
    validate_values,
    with_formulas,
)
from ..services.ingest import IngestError, ingest_lead, normalize
from .opportunities import owners_map, scope_opportunities

router = APIRouter(tags=["Leads e contactos"])


class LeadCreate(BaseModel):
    first_name: str = ""
    last_name: str = ""
    email: EmailStr | None = None
    phone: str | None = None
    company_name: str | None = None
    service: str | None = None
    budget: float | None = Field(default=None, ge=0)
    message: str | None = None
    source: str | None = "manual"
    channel: str = "manual"
    campaign: str | None = None
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    tags: list[str] = []
    consent: bool | None = None


class LeadUpdate(BaseModel):
    status: LeadStatus | None = None
    owner_id: uuid.UUID | None = None
    lost_reason: str | None = None


class ContactUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    whatsapp: str | None = None
    company_name: str | None = None
    nif: str | None = Field(default=None, max_length=20)
    website: str | None = None
    location: str | None = None
    postal_code: str | None = None
    sector: str | None = None
    tags: list[str] | None = None
    notes: str | None = None
    consent_marketing: bool | None = None
    company_id: uuid.UUID | None = None
    clear_company: bool = False
    custom: dict | None = None


def _lead_scope(ctx: Ctx, q):
    if ctx.active_tenant_id:
        q = q.where(Lead.tenant_id == ctx.active_tenant_id)
    if ctx.user.role == Role.sales:
        q = q.where(or_(Lead.owner_id == ctx.user.id, Lead.owner_id.is_(None)))
    return q


@router.get("/leads")
def list_leads(
    search: str | None = None,
    status: LeadStatus | None = None,
    to_contact: bool = False,
    source: str | None = None,
    channel: str | None = None,
    agent: str | None = None,
    campaign: str | None = None,
    owner_id: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: Ctx = Depends(get_ctx),
):
    q = _lead_scope(ctx, select(Lead))
    if search:
        like = f"%{search.strip()}%"
        q = q.join(Contact, Contact.id == Lead.contact_id).where(
            or_(Contact.first_name.ilike(like), Contact.last_name.ilike(like), Contact.email.ilike(like),
                Contact.phone.ilike(like), Contact.company_name.ilike(like), Lead.campaign.ilike(like))
        )
    if status:
        q = q.where(Lead.status == status)
    if to_contact:
        q = q.where(Lead.status == LeadStatus.nova)
    if source:
        q = q.where(Lead.source == source)
    if channel:
        q = q.where(Lead.channel == channel)
    if agent:
        q = q.where(Lead.agent == agent)
    if campaign:
        q = q.where(Lead.campaign == campaign)
    if owner_id:
        q = q.where(Lead.owner_id == (None if owner_id == "none" else uuid.UUID(owner_id)))
    tz = ZoneInfo(get_settings().timezone)
    if date_from:
        q = q.where(Lead.received_at >= (date_from if date_from.tzinfo else date_from.replace(tzinfo=tz)))
    if date_to:
        q = q.where(Lead.received_at < (date_to if date_to.tzinfo else date_to.replace(tzinfo=tz)))
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.scalars(
        q.options(selectinload(Lead.contact)).order_by(Lead.received_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    owners = owners_map(ctx)
    return {"items": [lead_out(x, owners) for x in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/leads/facets")
def facets(ctx: Ctx = Depends(get_ctx)):
    """Valores disponíveis para filtros (origens, canais, campanhas)."""
    base = _lead_scope(ctx, select(Lead))
    sub = base.subquery()
    return {
        "sources": sorted(x for x in ctx.db.scalars(select(sub.c.source).distinct()) if x),
        "channels": sorted(x for x in ctx.db.scalars(select(sub.c.channel).distinct()) if x),
        "campaigns": sorted(x for x in ctx.db.scalars(select(sub.c.campaign).distinct()) if x),
    }


@router.post("/leads", status_code=201)
def create_lead(body: LeadCreate, ctx: Ctx = Depends(writer)):
    tenant_id = ctx.require_tenant()
    if body.pipeline_id:
        pipeline = ensure_pipeline_access(ctx, ctx.db.get(Pipeline, body.pipeline_id))
    else:
        pipeline = ctx.db.scalar(filter_pipelines(ctx,
            select(Pipeline).where(Pipeline.tenant_id == tenant_id, Pipeline.archived.is_(False))
            .order_by(Pipeline.is_default.desc(), Pipeline.position)
        ))
    if not pipeline or pipeline.tenant_id != tenant_id:
        raise HTTPException(422, "Não existe nenhum funil ativo. Crie um funil primeiro.")
    stages = [s for s in pipeline.stages if not s.archived]
    stage = next((s for s in stages if s.id == body.stage_id), None) if body.stage_id else stages[0]
    if not stage:
        raise HTTPException(422, "Fase inválida.")
    payload = body.model_dump(mode="json", exclude={"pipeline_id", "stage_id", "owner_id", "source", "channel"})
    try:
        data = normalize(payload)
    except IngestError as e:
        raise HTTPException(422, str(e)) from None
    owner = body.owner_id or (ctx.user.id if ctx.user.role == Role.sales else None)
    res = ingest_lead(ctx.db, tenant_id=tenant_id, data=data, pipeline=pipeline, stage=stage,
                      source=body.source, channel=body.channel, owner_id=owner, extra_tags=body.tags,
                      user_id=ctx.user.id)
    return res.as_dict()


@router.get("/leads/{lid}")
def get_lead(lid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    lead = ctx.db.scalar(_lead_scope(ctx, select(Lead).where(Lead.id == lid)).options(selectinload(Lead.contact)))
    if not lead:
        raise HTTPException(404, "Lead não encontrada.")
    return lead_out(lead, owners_map(ctx))


@router.patch("/leads/{lid}")
def update_lead(lid: uuid.UUID, body: LeadUpdate, ctx: Ctx = Depends(writer)):
    lead = ctx.db.scalar(_lead_scope(ctx, select(Lead).where(Lead.id == lid)).options(selectinload(Lead.contact)))
    if not lead:
        raise HTTPException(404, "Lead não encontrada.")
    data = body.model_dump(exclude_unset=True)
    if "status" in data and data["status"] != LeadStatus.nova and lead.first_contacted_at is None:
        lead.first_contacted_at = func.now()
    for k, v in data.items():
        setattr(lead, k, v)
    activity(ctx.db, "lead_updated", tenant_id=lead.tenant_id, contact_id=lead.contact_id,
             opportunity_id=lead.opportunity_id, user_id=ctx.user.id,
             data={k: (v.value if hasattr(v, "value") else str(v) if v is not None else None) for k, v in data.items()})
    ctx.db.flush()
    ctx.db.refresh(lead)
    return lead_out(lead, owners_map(ctx))


# ---------- Contactos ----------


@router.get("/contacts")
def list_contacts(
    search: str | None = None,
    company_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: Ctx = Depends(get_ctx),
):
    q = select(Contact)
    if ctx.active_tenant_id:
        q = q.where(Contact.tenant_id == ctx.active_tenant_id)
    if ctx.user.role == Role.sales:
        mine = select(Opportunity.contact_id).where(
            or_(Opportunity.owner_id == ctx.user.id, Opportunity.owner_id.is_(None))
        )
        q = q.where(Contact.id.in_(mine))
    if company_id:
        q = q.where(Contact.company_id == company_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Contact.first_name.ilike(like), Contact.last_name.ilike(like), Contact.email.ilike(like),
                        Contact.phone.ilike(like), Contact.company_name.ilike(like)))
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.scalars(q.order_by(Contact.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [contact_out(c) for c in rows], "total": total, "page": page, "page_size": page_size}


def _get_contact(ctx: Ctx, cid: uuid.UUID) -> Contact:
    q = select(Contact).where(Contact.id == cid)
    if ctx.user.role == Role.sales:
        mine = select(Opportunity.contact_id).where(
            or_(Opportunity.owner_id == ctx.user.id, Opportunity.owner_id.is_(None))
        )
        q = q.where(Contact.id.in_(mine))
    c = ctx.db.scalar(q)
    if not c:
        raise HTTPException(404, "Contacto não encontrado.")
    return c


@router.get("/contacts/{cid}")
def get_contact(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    """Ficha completa: contacto, leads (entradas), oportunidades e histórico."""
    c = _get_contact(ctx, cid)
    owners = owners_map(ctx)
    leads = ctx.db.scalars(select(Lead).where(Lead.contact_id == c.id).options(selectinload(Lead.contact))
                           .order_by(Lead.received_at.desc())).all()
    opps = ctx.db.scalars(
        scope_opportunities(ctx, select(Opportunity).where(Opportunity.contact_id == c.id))
        .options(selectinload(Opportunity.contact), selectinload(Opportunity.stage))
        .order_by(Opportunity.created_at.desc())
    ).all()
    stage_names = {s.id: s.name for s in ctx.db.scalars(select(Stage).where(Stage.id.in_([o.stage_id for o in opps])))}
    hist = ctx.db.scalars(select(Activity).where(Activity.contact_id == c.id).order_by(Activity.created_at.desc())
                          .limit(200)).all()
    fields = list_fields(ctx.db, c.tenant_id, "contact")
    return {
        "contact": {**contact_out(c), "custom": with_formulas(fields, c.custom)},
        "fields": [field_out(f) for f in fields],
        "leads": [lead_out(x, owners) for x in leads],
        "opportunities": [{**opportunity_out(o, owners), "stage_name": stage_names.get(o.stage_id)} for o in opps],
        "history": [{"id": str(a.id), "type": a.type, "data": a.data, "user_name": owners.get(a.user_id),
                     "opportunity_id": str(a.opportunity_id) if a.opportunity_id else None,
                     "created_at": a.created_at.isoformat()} for a in hist],
    }


@router.patch("/contacts/{cid}")
def update_contact(cid: uuid.UUID, body: ContactUpdate, ctx: Ctx = Depends(writer)):
    c = _get_contact(ctx, cid)
    data = body.model_dump(exclude_unset=True, exclude={"company_id", "clear_company", "custom"})
    if "company_name" in data:
        # O nome da empresa é gerido através da ligação à ficha da empresa.
        name = (data.pop("company_name") or "").strip()
        if name:
            link_contact(c, find_or_create_company(ctx.db, c.tenant_id, name, is_demo=c.is_demo))
            data["company_id"] = c.company_id
        else:
            link_contact(c, None)
            data["company_id"] = None
    for k, v in data.items():
        if k != "company_id":
            setattr(c, k, v)
    if body.company_id is not None:
        company = ctx.db.get(Company, body.company_id)
        if not company or company.tenant_id != c.tenant_id:
            raise HTTPException(422, "Empresa inválida.")
        link_contact(c, company)
        data["company_id"] = company.id
    if body.clear_company:
        link_contact(c, None)
        data["company_id"] = None
    if body.custom is not None:
        c.custom = validate_values(list_fields(ctx.db, c.tenant_id, "contact"), c.custom, body.custom)
        data["custom"] = sorted(body.custom)
    if "consent_marketing" in data:
        c.consent_at = func.now()
    activity(ctx.db, "contact_updated", tenant_id=c.tenant_id, contact_id=c.id, user_id=ctx.user.id,
             data={"fields": sorted(data)})
    ctx.db.flush()
    ctx.db.refresh(c)
    return contact_out(c)
