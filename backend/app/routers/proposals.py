"""Propostas comerciais ligadas a oportunidades: criação, estados, duplicação e PDF.

O DX-CRM não envia propostas por email nesta fase: "Marcar como enviada" regista que a proposta
foi enviada pelo comercial (por exemplo, com o PDF descarregado daqui).
"""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_, select

from ..audit import activity, audit
from ..config import get_settings
from ..deps import ADMIN_ROLES, Ctx, get_ctx, writer
from ..models import Contact, Opportunity, Proposal, Tenant, User
from ..services.proposals import VAT_RATES, compute, effective_status, to_pdf
from .opportunities import get_opportunity, scope_opportunities

router = APIRouter(prefix="/proposals", tags=["Propostas"])


def _today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


class ItemIn(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, le=Decimal("1000000"))
    unit_price: Decimal = Field(ge=0, le=Decimal("100000000"))
    discount_pct: Decimal = Field(default=Decimal(0), ge=0, le=100)
    vat_rate: Decimal = Decimal(23)

    @field_validator("vat_rate")
    @classmethod
    def _vat(cls, v):
        if v not in VAT_RATES:
            raise ValueError("Taxa de IVA inválida (0, 6, 13 ou 23 %).")
        return v


class ProposalIn(BaseModel):
    opportunity_id: uuid.UUID
    title: str = Field(min_length=1, max_length=200)
    issue_date: date | None = None
    valid_until: date | None = None
    items: list[ItemIn] = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)
    terms: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def _dates(self):
        if self.issue_date and self.valid_until and self.valid_until < self.issue_date:
            raise ValueError("A validade não pode ser anterior à data da proposta.")
        return self


class ProposalUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    issue_date: date | None = None
    valid_until: date | None = None
    items: list[ItemIn] | None = Field(default=None, min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)
    terms: str | None = Field(default=None, max_length=5000)


class StatusIn(BaseModel):
    status: str
    note: str | None = Field(default=None, max_length=500)

    @field_validator("status")
    @classmethod
    def _s(cls, v):
        if v not in ("rascunho", "enviada", "aceite", "recusada"):
            raise ValueError("Estado inválido.")
        return v


TRANSITIONS = {
    "rascunho": {"enviada"},
    "enviada": {"aceite", "recusada", "rascunho"},
    "aceite": {"enviada"},
    "recusada": {"enviada"},
}


def proposal_out(p: Proposal, names: dict | None = None) -> dict:
    names = names or {}
    return {
        "id": str(p.id), "number": p.number, "title": p.title, "status": p.status,
        "effective_status": effective_status(p.status, p.valid_until, _today()),
        "opportunity_id": str(p.opportunity_id), "opportunity_title": names.get(("o", p.opportunity_id)),
        "contact_id": str(p.contact_id) if p.contact_id else None, "contact_name": names.get(("c", p.contact_id)),
        "issue_date": p.issue_date.isoformat(), "valid_until": p.valid_until.isoformat() if p.valid_until else None,
        "items": p.items or [], "subtotal": float(p.subtotal), "discount_total": float(p.discount_total),
        "vat_total": float(p.vat_total), "total": float(p.total), "notes": p.notes, "terms": p.terms,
        "sent_at": p.sent_at.isoformat() if p.sent_at else None,
        "decided_at": p.decided_at.isoformat() if p.decided_at else None, "decision_note": p.decision_note,
        "created_by_name": names.get(("u", p.created_by)), "is_demo": p.is_demo,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def _names(ctx: Ctx, rows: list[Proposal]) -> dict:
    out = {}
    oids = {p.opportunity_id for p in rows}
    cids = {p.contact_id for p in rows if p.contact_id}
    if oids:
        out |= {("o", i): t for i, t in ctx.db.execute(select(Opportunity.id, Opportunity.title).where(Opportunity.id.in_(oids)))}
    if cids:
        out |= {("c", c.id): c.full_name for c in ctx.db.scalars(select(Contact).where(Contact.id.in_(cids)))}
    out |= {("u", u.id): u.name for u in ctx.db.scalars(select(User)).all()}
    return out


def _visible(ctx: Ctx, q):
    if ctx.active_tenant_id:
        q = q.where(Proposal.tenant_id == ctx.active_tenant_id)
    return q.where(Proposal.opportunity_id.in_(scope_opportunities(ctx, select(Opportunity.id))))


def _get(ctx: Ctx, pid: uuid.UUID) -> Proposal:
    p = ctx.db.scalar(_visible(ctx, select(Proposal).where(Proposal.id == pid)))
    if not p:
        raise HTTPException(404, "Proposta não encontrada.")
    return p


def _apply_items(p: Proposal, items: list[ItemIn]) -> None:
    lines, totals = compute([i.model_dump() for i in items])
    p.items = lines
    for k, v in totals.items():
        setattr(p, k, v)


@router.get("")
def list_proposals(status: str | None = None, opportunity_id: uuid.UUID | None = None,
                   contact_id: uuid.UUID | None = None, search: str | None = None,
                   page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                   ctx: Ctx = Depends(get_ctx)):
    q = _visible(ctx, select(Proposal))
    today = _today()
    if status == "expirada":
        q = q.where(Proposal.status == "enviada", Proposal.valid_until < today)
    elif status == "enviada":
        q = q.where(Proposal.status == "enviada", or_(Proposal.valid_until.is_(None), Proposal.valid_until >= today))
    elif status:
        q = q.where(Proposal.status == status)
    if opportunity_id:
        q = q.where(Proposal.opportunity_id == opportunity_id)
    if contact_id:
        q = q.where(Proposal.contact_id == contact_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Proposal.title.ilike(like), Proposal.number.ilike(like)))
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    sums = ctx.db.execute(select(Proposal.status, func.count(), func.coalesce(func.sum(Proposal.total), 0))
                          .where(Proposal.id.in_(_visible(ctx, select(Proposal.id)))).group_by(Proposal.status)).all()
    rows = ctx.db.scalars(q.order_by(Proposal.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    names = _names(ctx, rows)
    return {"items": [proposal_out(p, names) for p in rows], "total": total,
            "summary": {s: {"count": c, "total": float(v)} for s, c, v in sums}}


@router.post("", status_code=201)
def create_proposal(body: ProposalIn, ctx: Ctx = Depends(writer)):
    o = get_opportunity(ctx, body.opportunity_id)
    issue = body.issue_date or _today()
    # Numeração sequencial por empresa (bloqueio para evitar números repetidos em pedidos simultâneos).
    ctx.db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"proposal:{o.tenant_id}"))))
    seq = (ctx.db.scalar(select(func.max(Proposal.seq)).where(Proposal.tenant_id == o.tenant_id)) or 0) + 1
    p = Proposal(tenant_id=o.tenant_id, seq=seq, number=f"PROP-{issue.year}-{seq:04d}", opportunity_id=o.id,
                 contact_id=o.contact_id, title=body.title, status="rascunho", issue_date=issue,
                 valid_until=body.valid_until or issue + timedelta(days=30), notes=body.notes, terms=body.terms,
                 created_by=ctx.user.id, is_demo=o.is_demo)
    _apply_items(p, body.items)
    ctx.db.add(p)
    ctx.db.flush()
    activity(ctx.db, "proposal_created", tenant_id=o.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
             user_id=ctx.user.id, data={"proposal_id": str(p.id), "number": p.number, "total": float(p.total)},
             is_demo=o.is_demo)
    return proposal_out(p, _names(ctx, [p]))


@router.get("/{pid}")
def get_proposal(pid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    p = _get(ctx, pid)
    return proposal_out(p, _names(ctx, [p]))


@router.patch("/{pid}")
def update_proposal(pid: uuid.UUID, body: ProposalUpdate, ctx: Ctx = Depends(writer)):
    p = _get(ctx, pid)
    if p.status != "rascunho":
        raise HTTPException(409, "Só é possível editar propostas em rascunho. Volte a pô-la em rascunho ou duplique-a.")
    data = body.model_dump(exclude_unset=True)
    if "items" in data and body.items is not None:
        _apply_items(p, body.items)
    for k in ("title", "issue_date", "valid_until", "notes", "terms"):
        if k in data and (data[k] is not None or k in ("notes", "terms", "valid_until")):
            setattr(p, k, data[k])
    if p.valid_until and p.valid_until < p.issue_date:
        raise HTTPException(422, "A validade não pode ser anterior à data da proposta.")
    ctx.db.flush()
    return proposal_out(p, _names(ctx, [p]))


@router.post("/{pid}/status")
def set_status(pid: uuid.UUID, body: StatusIn, ctx: Ctx = Depends(writer)):
    p = _get(ctx, pid)
    if body.status == p.status:
        return proposal_out(p, _names(ctx, [p]))
    if body.status not in TRANSITIONS.get(p.status, set()):
        raise HTTPException(409, f"Não é possível passar de «{p.status}» para «{body.status}».")
    now = datetime.now(UTC)
    old = p.status
    p.status = body.status
    if body.status == "enviada":
        p.sent_at = p.sent_at or now
        p.decided_at, p.decision_note = None, None
    elif body.status in ("aceite", "recusada"):
        p.decided_at, p.decision_note = now, body.note
    elif body.status == "rascunho":
        p.sent_at = None
    o = ctx.db.get(Opportunity, p.opportunity_id)
    activity(ctx.db, {"enviada": "proposal_sent", "aceite": "proposal_accepted", "recusada": "proposal_rejected",
                      "rascunho": "proposal_reopened"}[body.status], tenant_id=p.tenant_id, contact_id=p.contact_id,
             opportunity_id=p.opportunity_id, user_id=ctx.user.id,
             data={"proposal_id": str(p.id), "number": p.number, "total": float(p.total), "from": old,
                   "note": body.note}, is_demo=p.is_demo)
    if o:
        o.last_interaction_at = now
    audit(ctx.db, "proposal_status", user_id=ctx.user.id, tenant_id=p.tenant_id, entity="proposal", entity_id=p.id,
          data={"from": old, "to": body.status})
    return proposal_out(p, _names(ctx, [p]))


@router.post("/{pid}/duplicate", status_code=201)
def duplicate(pid: uuid.UUID, ctx: Ctx = Depends(writer)):
    src = _get(ctx, pid)
    items = [ItemIn(**{k: it[k] for k in ("description", "quantity", "unit_price", "discount_pct", "vat_rate")})
             for it in src.items or []]
    body = ProposalIn(opportunity_id=src.opportunity_id, title=f"{src.title} (cópia)"[:200], items=items,
                      notes=src.notes, terms=src.terms)
    return create_proposal(body, ctx)


@router.delete("/{pid}")
def delete_proposal(pid: uuid.UUID, ctx: Ctx = Depends(writer)):
    p = _get(ctx, pid)
    if p.status != "rascunho":
        raise HTTPException(409, "Só é possível eliminar propostas em rascunho.")
    if ctx.user.role not in ADMIN_ROLES and p.created_by != ctx.user.id:
        raise HTTPException(403, "Só pode eliminar propostas criadas por si.")
    audit(ctx.db, "proposal_deleted", user_id=ctx.user.id, tenant_id=p.tenant_id, entity="proposal", entity_id=p.id,
          data={"number": p.number})
    ctx.db.delete(p)
    return {"ok": True}


@router.get("/{pid}/pdf")
def proposal_pdf(pid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    p = _get(ctx, pid)
    t = ctx.db.get(Tenant, p.tenant_id)
    c = ctx.db.get(Contact, p.contact_id) if p.contact_id else None
    contact = {"name": c.full_name if c else None, "company": c.company_name if c else None,
               "nif": c.nif if c else None, "email": c.email if c else None, "phone": c.phone if c else None,
               "location": c.location if c else None}
    data = proposal_out(p, _names(ctx, [p]))
    data["status"] = data["effective_status"]
    pdf = to_pdf(data, t.name if t else "DX-CRM", contact, p.is_demo)
    audit(ctx.db, "proposal_exported", user_id=ctx.user.id, tenant_id=p.tenant_id, entity="proposal", entity_id=p.id)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{p.number}.pdf"'})
