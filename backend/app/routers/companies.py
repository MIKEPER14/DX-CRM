"""Empresas (contas B2B): lista, ficha, edição e ligação de contactos."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..audit import audit
from ..deps import Ctx, admin, get_ctx, writer
from ..models import Company, Contact, Opportunity, OppStatus, Stage, User
from ..serializers import contact_out, opportunity_out
from ..services.companies import link_contact
from ..services.custom_fields import (
    field_out,
    list_fields,
    validate_values,
    with_formulas,
)
from .opportunities import owners_map, scope_opportunities

router = APIRouter(prefix="/companies", tags=["Empresas"])


class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    nif: str | None = Field(default=None, max_length=20)
    website: str | None = Field(default=None, max_length=300)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    sector: str | None = Field(default=None, max_length=120)
    size: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=200)
    postal_code: str | None = Field(default=None, max_length=20)
    owner_id: uuid.UUID | None = None
    tags: list[str] = []
    notes: str | None = Field(default=None, max_length=10000)
    custom: dict = {}


class CompanyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    nif: str | None = Field(default=None, max_length=20)
    website: str | None = Field(default=None, max_length=300)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    sector: str | None = Field(default=None, max_length=120)
    size: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=200)
    postal_code: str | None = Field(default=None, max_length=20)
    owner_id: uuid.UUID | None = None
    tags: list[str] | None = None
    notes: str | None = Field(default=None, max_length=10000)
    custom: dict | None = None


class LinkIn(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


def company_out(c: Company, owners: dict | None = None, stats: dict | None = None, fields=None) -> dict:
    d = {
        "id": str(c.id),
        "tenant_id": str(c.tenant_id),
        "name": c.name,
        "nif": c.nif,
        "website": c.website,
        "email": c.email,
        "phone": c.phone,
        "sector": c.sector,
        "size": c.size,
        "location": c.location,
        "postal_code": c.postal_code,
        "owner_id": str(c.owner_id) if c.owner_id else None,
        "owner_name": (owners or {}).get(c.owner_id),
        "tags": c.tags or [],
        "notes": c.notes,
        "custom": with_formulas(fields, c.custom) if fields is not None else (c.custom or {}),
        "is_demo": c.is_demo,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
    if stats is not None:
        d.update(stats)
    return d


def _validate_owner(ctx: Ctx, tenant_id: uuid.UUID, owner_id: uuid.UUID | None) -> None:
    if owner_id is None:
        return
    u = ctx.db.get(User, owner_id)
    if not u or not u.is_active or (u.tenant_id not in (None, tenant_id)):
        raise HTTPException(422, "Responsável inválido.")


def _get(ctx: Ctx, cid: uuid.UUID) -> Company:
    c = ctx.db.get(Company, cid)
    if not c or (ctx.active_tenant_id and c.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Empresa não encontrada.")
    return c


def _stats(ctx: Ctx, ids: list[uuid.UUID]) -> dict:
    if not ids:
        return {}
    contacts = dict(ctx.db.execute(
        select(Contact.company_id, func.count()).where(Contact.company_id.in_(ids)).group_by(Contact.company_id)
    ).all())
    q = scope_opportunities(ctx, select(
        Contact.company_id,
        func.count().filter(Opportunity.status == OppStatus.open),
        func.coalesce(func.sum(Opportunity.value).filter(Opportunity.status == OppStatus.open), 0),
        func.coalesce(func.sum(Opportunity.value).filter(Opportunity.status == OppStatus.won), 0),
    ).join(Contact, Contact.id == Opportunity.contact_id).where(Contact.company_id.in_(ids))
                            .group_by(Contact.company_id))
    opps = {row[0]: row[1:] for row in ctx.db.execute(q).all()}
    out = {}
    for i in ids:
        o = opps.get(i, (0, 0, 0))
        out[i] = {"contacts_count": contacts.get(i, 0), "open_opportunities": o[0],
                  "open_value": float(o[1] or 0), "won_value": float(o[2] or 0)}
    return out


@router.get("")
def list_companies(
    search: str | None = None,
    owner_id: str | None = None,
    sector: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: Ctx = Depends(get_ctx),
):
    q = select(Company)
    if ctx.active_tenant_id:
        q = q.where(Company.tenant_id == ctx.active_tenant_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Company.name.ilike(like), Company.nif.ilike(like), Company.email.ilike(like),
                        Company.website.ilike(like), Company.location.ilike(like)))
    if owner_id:
        q = q.where(Company.owner_id == (None if owner_id == "none" else uuid.UUID(owner_id)))
    if sector:
        q = q.where(Company.sector == sector)
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.scalars(q.order_by(Company.name).offset((page - 1) * page_size).limit(page_size)).all()
    owners = owners_map(ctx)
    stats = _stats(ctx, [c.id for c in rows])
    return {"items": [company_out(c, owners, stats.get(c.id)) for c in rows], "total": total,
            "page": page, "page_size": page_size}


@router.get("/facets")
def facets(ctx: Ctx = Depends(get_ctx)):
    q = select(Company.sector).where(Company.sector.is_not(None)).distinct()
    if ctx.active_tenant_id:
        q = q.where(Company.tenant_id == ctx.active_tenant_id)
    return {"sectors": sorted(s for s in ctx.db.scalars(q) if s)}


@router.post("", status_code=201)
def create(body: CompanyIn, ctx: Ctx = Depends(writer)):
    tenant_id = ctx.require_tenant()
    dup = ctx.db.scalar(select(Company).where(Company.tenant_id == tenant_id,
                                              func.lower(Company.name) == body.name.strip().lower()))
    if dup:
        raise HTTPException(409, {"message": "Já existe uma empresa com este nome.", "company_id": str(dup.id)})
    _validate_owner(ctx, tenant_id, body.owner_id)
    fields = list_fields(ctx.db, tenant_id, "company")
    data = body.model_dump(exclude={"custom"})
    data["name"] = data["name"].strip()
    c = Company(tenant_id=tenant_id, **data, custom=validate_values(fields, {}, body.custom))
    ctx.db.add(c)
    ctx.db.flush()
    audit(ctx.db, "company_created", user_id=ctx.user.id, tenant_id=tenant_id, entity="company", entity_id=c.id)
    return company_out(c, owners_map(ctx), fields=fields)


@router.get("/{cid}")
def get_company(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    c = _get(ctx, cid)
    owners = owners_map(ctx)
    contacts = ctx.db.scalars(select(Contact).where(Contact.company_id == c.id).order_by(Contact.first_name)).all()
    opps = ctx.db.scalars(
        scope_opportunities(ctx, select(Opportunity).join(Contact, Contact.id == Opportunity.contact_id)
                            .where(Contact.company_id == c.id))
        .options(selectinload(Opportunity.contact), selectinload(Opportunity.stage))
        .order_by(Opportunity.created_at.desc())
    ).all()
    stage_names = {s.id: s.name for s in ctx.db.scalars(select(Stage).where(Stage.id.in_([o.stage_id for o in opps])))}
    fields = list_fields(ctx.db, c.tenant_id, "company")
    return {
        "company": company_out(c, owners, _stats(ctx, [c.id]).get(c.id), fields=fields),
        "fields": [field_out(f) for f in fields],
        "contacts": [contact_out(x) for x in contacts],
        "opportunities": [{**opportunity_out(o, owners), "stage_name": stage_names.get(o.stage_id)} for o in opps],
    }


@router.patch("/{cid}")
def update(cid: uuid.UUID, body: CompanyUpdate, ctx: Ctx = Depends(writer)):
    c = _get(ctx, cid)
    data = body.model_dump(exclude_unset=True, exclude={"custom"})
    if "owner_id" in data:
        _validate_owner(ctx, c.tenant_id, data["owner_id"])
    if data.get("name"):
        name = data["name"].strip()
        dup = ctx.db.scalar(select(Company).where(Company.tenant_id == c.tenant_id, Company.id != c.id,
                                                  func.lower(Company.name) == name.lower()))
        if dup:
            raise HTTPException(409, "Já existe uma empresa com este nome.")
        data["name"] = name
    for k, v in data.items():
        setattr(c, k, v)
    fields = list_fields(ctx.db, c.tenant_id, "company")
    if body.custom is not None:
        c.custom = validate_values(fields, c.custom, body.custom)
    if "name" in data:
        for contact in ctx.db.scalars(select(Contact).where(Contact.company_id == c.id)):
            contact.company_name = c.name
    audit(ctx.db, "company_updated", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="company", entity_id=c.id,
          data={"fields": sorted([*data, *(["custom"] if body.custom is not None else [])])})
    ctx.db.flush()
    return company_out(c, owners_map(ctx), fields=fields)


@router.post("/{cid}/contacts")
def link_contacts(cid: uuid.UUID, body: LinkIn, ctx: Ctx = Depends(writer)):
    c = _get(ctx, cid)
    contacts = ctx.db.scalars(select(Contact).where(Contact.id.in_(body.contact_ids))).all()
    if len(contacts) != len(set(body.contact_ids)) or any(x.tenant_id != c.tenant_id for x in contacts):
        raise HTTPException(422, "Contactos inválidos.")
    for x in contacts:
        link_contact(x, c)
    audit(ctx.db, "company_contacts_linked", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="company",
          entity_id=c.id, data={"contacts": len(contacts)})
    return {"linked": len(contacts)}


@router.delete("/{cid}")
def delete(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    """Só é possível eliminar uma empresa sem contactos associados (nunca apaga contactos)."""
    c = _get(ctx, cid)
    n = ctx.db.scalar(select(func.count()).select_from(Contact).where(Contact.company_id == c.id))
    if n:
        raise HTTPException(409, f"A empresa tem {n} contacto(s) associado(s). Desassocie-os primeiro.")
    audit(ctx.db, "company_deleted", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="company", entity_id=c.id,
          data={"name": c.name})
    ctx.db.delete(c)
    return {"deleted": True}
