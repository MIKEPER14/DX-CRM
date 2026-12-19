"""Oportunidades e Kanban: quadro, movimentação, edição concorrente e movimentação em massa."""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import selectinload

from ..audit import activity, audit
from ..config import get_settings
from ..deps import Ctx, get_ctx, writer
from ..models import (
    Activity,
    Contact,
    Lead,
    LeadStatus,
    Milestone,
    Opportunity,
    OppStatus,
    Pipeline,
    Role,
    Stage,
    StageKind,
    User,
)
from ..serializers import days_since, opportunity_out, stage_out
from ..services.access import ensure_pipeline_access, filter_opportunities
from ..services.custom_fields import (
    field_out,
    key_applies,
    list_fields,
    validate_values,
    with_formulas,
)
from ..services.conversions import on_stage_change as on_conversion_stage
from ..services.pipelines import REQUIRABLE_FIELDS

router = APIRouter(prefix="/opportunities", tags=["Oportunidades e Kanban"])


class MoveIn(BaseModel):
    stage_id: uuid.UUID
    index: int | None = Field(default=None, ge=0, description="Posição pretendida na coluna de destino")
    version: int
    updates: dict = Field(default_factory=dict, description="Campos obrigatórios preenchidos no momento")


class OppUpdate(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    value: Decimal | None = Field(default=None, ge=0)
    owner_id: uuid.UUID | None = None
    clear_owner: bool = False
    priority: str | None = Field(default=None, pattern="^(baixa|media|alta)$")
    lead_score: int | None = Field(default=None, ge=0, le=100)
    tags: list[str] | None = None
    next_action: str | None = None
    next_action_at: datetime | None = None
    expected_close_date: date | None = None
    lost_reason: str | None = None
    source: str | None = None
    campaign: str | None = None
    custom: dict | None = None


class OppCreate(BaseModel):
    contact_id: uuid.UUID
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    value: Decimal = Field(default=Decimal(0), ge=0)
    owner_id: uuid.UUID | None = None
    priority: str = Field(default="media", pattern="^(baixa|media|alta)$")
    tags: list[str] = []
    custom: dict = {}


class BulkMoveIn(BaseModel):
    opportunity_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    stage_id: uuid.UUID
    confirm: bool = False
    updates: dict = Field(default_factory=dict)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


# ---------- utilitários ----------


def scope_opportunities(ctx: Ctx, q: Select) -> Select:
    """Comerciais veem apenas as oportunidades atribuídas a si ou sem responsável."""
    if ctx.user.role == Role.sales:
        q = q.where(or_(Opportunity.owner_id == ctx.user.id, Opportunity.owner_id.is_(None)))
    if ctx.active_tenant_id:
        q = q.where(Opportunity.tenant_id == ctx.active_tenant_id)
    return filter_opportunities(ctx, q)


def opp_fields(ctx: Ctx, tenant_id: uuid.UUID, pipeline_id: uuid.UUID | None):
    return [f for f in list_fields(ctx.db, tenant_id, "opportunity") if key_applies(f, pipeline_id)]


def owners_map(ctx: Ctx) -> dict:
    return {u.id: u.name for u in ctx.db.scalars(select(User)).all()}


def get_opportunity(ctx: Ctx, oid: uuid.UUID) -> Opportunity:
    q = scope_opportunities(ctx, select(Opportunity).where(Opportunity.id == oid))
    o = ctx.db.scalar(q.options(selectinload(Opportunity.contact), selectinload(Opportunity.stage)))
    if not o:
        raise HTTPException(404, "Oportunidade não encontrada.")
    return o


def _conflict(o: Opportunity, ctx: Ctx):
    return HTTPException(
        409,
        {
            "message": "Esta oportunidade foi alterada por outro utilizador. Os dados foram atualizados.",
            "current": opportunity_out(o, owners_map(ctx)),
        },
    )


def _apply_updates(o: Opportunity, updates: dict) -> None:
    for key, value in updates.items():
        if key not in REQUIRABLE_FIELDS:
            raise HTTPException(422, f"Campo desconhecido: {key}")
        if value in (None, ""):
            continue
        if key in ("email", "phone"):
            setattr(o.contact, key, str(value).strip())
        elif key == "value":
            o.value = Decimal(str(value))
        elif key == "owner_id":
            o.owner_id = uuid.UUID(str(value))
        elif key == "next_action_at":
            o.next_action_at = datetime.fromisoformat(str(value))
        elif key == "expected_close_date":
            o.expected_close_date = date.fromisoformat(str(value))
        else:
            setattr(o, key, str(value))


def missing_required(o: Opportunity, stage: Stage) -> list[str]:
    required = list(stage.required_fields or [])
    if stage.kind == StageKind.lost and "lost_reason" not in required:
        required.append("lost_reason")
    missing = []
    for f in required:
        if f in ("email", "phone"):
            val = getattr(o.contact, f, None)
        elif f == "value":
            val = o.value if o.value and o.value > 0 else None
        else:
            val = getattr(o, f, None)
        if val in (None, ""):
            missing.append(f)
    return missing


def _position_at(ctx: Ctx, stage_id: uuid.UUID, index: int | None, exclude: uuid.UUID) -> float:
    positions = list(
        ctx.db.scalars(
            select(Opportunity.position)
            .where(Opportunity.stage_id == stage_id, Opportunity.id != exclude)
            .order_by(Opportunity.position)
        )
    )
    if not positions:
        return 1000.0
    if index is None or index >= len(positions):
        return positions[-1] + 1000.0
    if index <= 0:
        return positions[0] - 1000.0
    return (positions[index - 1] + positions[index]) / 2


_MILESTONE_LEAD_STATUS = {
    Milestone.contacted: LeadStatus.contactada,
    Milestone.qualified: LeadStatus.qualificada,
    Milestone.meeting: LeadStatus.qualificada,
    Milestone.proposal: LeadStatus.qualificada,
    Milestone.negotiation: LeadStatus.qualificada,
}


def _sync_leads(ctx: Ctx, o: Opportunity, stage: Stage, now: datetime) -> None:
    leads = ctx.db.scalars(select(Lead).where(Lead.opportunity_id == o.id)).all()
    for lead in leads:
        if stage.kind == StageKind.won:
            lead.status = LeadStatus.convertida
        elif stage.kind == StageKind.lost:
            lead.status = LeadStatus.perdida
            lead.lost_reason = o.lost_reason
        elif stage.milestone in _MILESTONE_LEAD_STATUS:
            target = _MILESTONE_LEAD_STATUS[stage.milestone]
            order = [LeadStatus.nova, LeadStatus.contactada, LeadStatus.qualificada]
            if lead.status in order and order.index(target) > order.index(lead.status):
                lead.status = target
        if stage.position > 0 and lead.first_contacted_at is None and stage.milestone is not None:
            lead.first_contacted_at = now


def apply_stage_change(
    ctx: Ctx,
    o: Opportunity,
    target: Stage,
    *,
    index: int | None = None,
    reason: str | None = None,
    validate: bool = True,
) -> None:
    now = datetime.now(UTC)
    old_stage = o.stage
    if validate:
        missing = missing_required(o, target)
        if missing:
            raise HTTPException(
                422,
                {
                    "message": "Preencha os campos obrigatórios desta fase.",
                    "missing_fields": missing,
                    "labels": {f: REQUIRABLE_FIELDS[f] for f in missing},
                },
            )
    o.position = _position_at(ctx, target.id, index, o.id)
    if old_stage.id != target.id:
        o.stage_id = target.id
        o.stage = target
        o.stage_entered_at = now
        o.status = OppStatus(target.kind.value)
        o.closed_at = now if target.kind != StageKind.open else None
        if o.owner_id is None and target.default_owner_id is not None:
            o.owner_id = target.default_owner_id
        if target.kind != StageKind.lost:
            o.lost_reason = o.lost_reason if target.kind == StageKind.open else None
        activity(
            ctx.db,
            "stage_changed",
            tenant_id=o.tenant_id,
            contact_id=o.contact_id,
            opportunity_id=o.id,
            user_id=ctx.user.id,
            data={
                "from_stage_id": str(old_stage.id),
                "from_stage": old_stage.name,
                "to_stage_id": str(target.id),
                "to_stage": target.name,
                "to_kind": target.kind.value,
                "to_milestone": target.milestone.value if target.milestone else None,
                "reason": reason,
                "lost_reason": o.lost_reason,
            },
        )
        _sync_leads(ctx, o, target, now)
        on_conversion_stage(ctx.db, o, target, now)
    o.version += 1
    # Automações (Fase 8) serão executadas aqui através da fila de workflows.


def _stats(opps: list[Opportunity], stage: Stage) -> dict:
    total = sum(float(o.value or 0) for o in opps)
    days = [days_since(o.stage_entered_at) or 0 for o in opps]
    overdue = 0
    now = datetime.now(UTC)
    for o, d in zip(opps, days, strict=True):
        late = stage.max_days is not None and stage.kind == StageKind.open and d > stage.max_days
        if o.next_action_at and o.status == OppStatus.open and o.next_action_at < now:
            late = True
        overdue += int(late)
    return {
        "count": len(opps),
        "total_value": round(total, 2),
        "weighted_value": round(total * stage.probability / 100, 2),
        "avg_days": round(sum(days) / len(days), 1) if days else 0,
        "overdue": overdue,
    }


def _apply_filters(q: Select, search, owner_id, source, priority, tag, campaign) -> Select:
    if search:
        like = f"%{search.strip()}%"
        q = q.join(Contact, Contact.id == Opportunity.contact_id).where(
            or_(
                Opportunity.title.ilike(like),
                Contact.first_name.ilike(like),
                Contact.last_name.ilike(like),
                Contact.email.ilike(like),
                Contact.phone.ilike(like),
                Contact.company_name.ilike(like),
            )
        )
    if owner_id:
        q = q.where(Opportunity.owner_id == (None if owner_id == "none" else uuid.UUID(owner_id)))
    if source:
        q = q.where(Opportunity.source == source)
    if campaign:
        q = q.where(Opportunity.campaign == campaign)
    if priority:
        q = q.where(Opportunity.priority == priority)
    if tag:
        q = q.where(Opportunity.tags.any(tag))
    return q


# ---------- endpoints ----------


@router.get("/board/{pipeline_id}")
def board(
    pipeline_id: uuid.UUID,
    search: str | None = None,
    owner_id: str | None = None,
    source: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    campaign: str | None = None,
    ctx: Ctx = Depends(get_ctx),
):
    p = ensure_pipeline_access(ctx, ctx.db.get(Pipeline, pipeline_id))
    stages = [s for s in p.stages if not s.archived]
    q = select(Opportunity).where(Opportunity.pipeline_id == p.id)
    q = scope_opportunities(ctx, q)
    q = _apply_filters(q, search, owner_id, source, priority, tag, campaign)
    q = q.options(selectinload(Opportunity.contact)).order_by(Opportunity.position)
    opps = ctx.db.scalars(q).all()
    owners = owners_map(ctx)
    by_stage: dict[uuid.UUID, list[Opportunity]] = {s.id: [] for s in stages}
    for o in opps:
        if o.stage_id in by_stage:
            by_stage[o.stage_id].append(o)
    stage_map = {s.id: s for s in stages}
    return {
        "pipeline": {"id": str(p.id), "name": p.name, "card_fields": p.card_fields or [], "is_demo": p.is_demo},
        "columns": [
            {
                "stage": stage_out(s),
                "stats": _stats(by_stage[s.id], s),
                "cards": [opportunity_out(o, owners, stage_map[s.id]) for o in by_stage[s.id]],
            }
            for s in stages
        ],
        "totals": {
            "count": len(opps),
            "open_value": round(sum(float(o.value or 0) for o in opps if o.status == OppStatus.open), 2),
            "forecast": round(
                sum(
                    float(o.value or 0) * stage_map[o.stage_id].probability / 100
                    for o in opps
                    if o.status == OppStatus.open and o.stage_id in stage_map
                ),
                2,
            ),
        },
    }


@router.get("")
def list_opportunities(
    pipeline_id: uuid.UUID | None = None,
    stage_id: uuid.UUID | None = None,
    status: OppStatus | None = None,
    search: str | None = None,
    owner_id: str | None = None,
    source: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    campaign: str | None = None,
    closed_from: datetime | None = None,
    closed_to: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    ctx: Ctx = Depends(get_ctx),
):
    q = scope_opportunities(ctx, select(Opportunity))
    if pipeline_id:
        q = q.where(Opportunity.pipeline_id == pipeline_id)
    if stage_id:
        q = q.where(Opportunity.stage_id == stage_id)
    if status:
        q = q.where(Opportunity.status == status)
    tz = ZoneInfo(get_settings().timezone)
    if closed_from:
        q = q.where(Opportunity.closed_at >= (closed_from if closed_from.tzinfo else closed_from.replace(tzinfo=tz)))
    if closed_to:
        q = q.where(Opportunity.closed_at < (closed_to if closed_to.tzinfo else closed_to.replace(tzinfo=tz)))
    q = _apply_filters(q, search, owner_id, source, priority, tag, campaign)
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.scalars(
        q.options(selectinload(Opportunity.contact), selectinload(Opportunity.stage))
        .order_by(Opportunity.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    owners = owners_map(ctx)
    items = []
    for o in rows:
        d = opportunity_out(o, owners)
        d["stage_name"] = o.stage.name
        d["stage_color"] = o.stage.color
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("", status_code=201)
def create_opportunity(body: OppCreate, ctx: Ctx = Depends(writer)):
    contact = ctx.db.get(Contact, body.contact_id)
    pipeline = ensure_pipeline_access(ctx, ctx.db.get(Pipeline, body.pipeline_id))
    if not contact or contact.tenant_id != pipeline.tenant_id:
        raise HTTPException(404, "Contacto ou funil não encontrado.")
    stages = [s for s in pipeline.stages if not s.archived]
    stage = next((s for s in stages if s.id == body.stage_id), None) if body.stage_id else stages[0]
    if not stage:
        raise HTTPException(422, "Fase inválida.")
    o = Opportunity(
        tenant_id=pipeline.tenant_id,
        contact_id=contact.id,
        pipeline_id=pipeline.id,
        stage_id=stage.id,
        title=body.title,
        value=body.value,
        owner_id=body.owner_id or (ctx.user.id if ctx.user.role == Role.sales else None) or stage.default_owner_id,
        priority=body.priority,
        tags=body.tags,
        status=OppStatus(stage.kind.value),
        source=contact.first_source,
        custom=validate_values(opp_fields(ctx, pipeline.tenant_id, pipeline.id), {}, body.custom,
                               pipeline_id=pipeline.id),
    )
    o.contact = contact
    o.stage = stage
    o.position = _position_at(ctx, stage.id, None, uuid.uuid4())
    ctx.db.add(o)
    ctx.db.flush()
    activity(ctx.db, "created", tenant_id=o.tenant_id, contact_id=contact.id, opportunity_id=o.id, user_id=ctx.user.id,
             data={"stage": stage.name})
    return opportunity_out(o, owners_map(ctx))


@router.get("/{oid}")
def get_one(oid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    o = get_opportunity(ctx, oid)
    d = opportunity_out(o, owners_map(ctx))
    d["stage_name"] = o.stage.name
    fields = opp_fields(ctx, o.tenant_id, o.pipeline_id)
    d["fields"] = [field_out(f) for f in fields]
    d["custom"] = with_formulas(fields, o.custom, {"value": float(o.value or 0), "lead_score": o.lead_score})
    return d


@router.patch("/{oid}")
def update_opportunity(oid: uuid.UUID, body: OppUpdate, ctx: Ctx = Depends(writer)):
    o = get_opportunity(ctx, oid)
    ctx.db.refresh(o, with_for_update=True)
    if o.version != body.version:
        raise _conflict(o, ctx)
    data = body.model_dump(exclude_unset=True, exclude={"version", "clear_owner", "custom"})
    changes = {}
    if body.custom is not None:
        new_custom = validate_values(opp_fields(ctx, o.tenant_id, o.pipeline_id), o.custom, body.custom,
                                     pipeline_id=o.pipeline_id)
        if new_custom != (o.custom or {}):
            changed_keys = sorted(k for k in {*new_custom, *(o.custom or {})}
                                  if new_custom.get(k) != (o.custom or {}).get(k))
            o.custom = new_custom
            changes["custom"] = {"fields": changed_keys}
    for k, v in data.items():
        old = getattr(o, k)
        if old != v:
            setattr(o, k, v)
            changes[k] = {"from": str(old) if old is not None else None, "to": str(v) if v is not None else None}
    if body.clear_owner:
        o.owner_id = None
        changes["owner_id"] = {"to": None}
    if changes:
        o.version += 1
        activity(ctx.db, "updated", tenant_id=o.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                 user_id=ctx.user.id, data=changes)
    return opportunity_out(o, owners_map(ctx))


@router.post("/{oid}/move")
def move(oid: uuid.UUID, body: MoveIn, ctx: Ctx = Depends(writer)):
    o = get_opportunity(ctx, oid)
    ctx.db.refresh(o, with_for_update=True)
    if o.version != body.version:
        raise _conflict(o, ctx)
    target = ctx.db.get(Stage, body.stage_id)
    if not target or target.pipeline_id != o.pipeline_id or target.archived:
        raise HTTPException(422, "Fase de destino inválida.")
    _apply_updates(o, body.updates)
    apply_stage_change(ctx, o, target, index=body.index)
    audit(ctx.db, "opportunity_moved", user_id=ctx.user.id, tenant_id=o.tenant_id, entity="opportunity",
          entity_id=o.id, data={"to_stage": target.name})
    ctx.db.flush()
    return opportunity_out(o, owners_map(ctx), target)


@router.post("/bulk-move")
def bulk_move(body: BulkMoveIn, ctx: Ctx = Depends(writer)):
    """Sem `confirm` devolve uma pré-visualização; com `confirm=true` aplica a movimentação."""
    target = ctx.db.get(Stage, body.stage_id)
    if not target or target.archived:
        raise HTTPException(422, "Fase de destino inválida.")
    q = scope_opportunities(ctx, select(Opportunity).where(Opportunity.id.in_(body.opportunity_ids)))
    opps = ctx.db.scalars(q.options(selectinload(Opportunity.contact), selectinload(Opportunity.stage))).all()
    preview = []
    for o in opps:
        problem = None
        if o.pipeline_id != target.pipeline_id:
            problem = "Pertence a outro funil"
        elif o.stage_id == target.id:
            problem = "Já está nesta fase"
        else:
            snapshot = {k: getattr(o, k) for k in ("lost_reason", "value", "next_action", "next_action_at")}
            _apply_updates(o, body.updates)
            miss = missing_required(o, target)
            for k, v in snapshot.items():
                setattr(o, k, v)
            if miss:
                problem = "Campos obrigatórios em falta: " + ", ".join(REQUIRABLE_FIELDS[m] for m in miss)
        preview.append({"id": str(o.id), "title": o.title, "from_stage": o.stage.name, "problem": problem})
    movable = [p for p in preview if not p["problem"]]
    if not body.confirm:
        ctx.db.rollback()
        return {"to_stage": target.name, "preview": preview, "movable": len(movable),
                "skipped": len(preview) - len(movable), "not_found": len(body.opportunity_ids) - len(opps)}
    ok_ids = {p["id"] for p in movable}
    for o in opps:
        if str(o.id) in ok_ids:
            _apply_updates(o, body.updates)
            apply_stage_change(ctx, o, target, reason="movimentação em massa")
    audit(ctx.db, "opportunities_bulk_moved", user_id=ctx.user.id, tenant_id=target.tenant_id,
          data={"to_stage": target.name, "count": len(ok_ids)})
    return {"moved": len(ok_ids), "skipped": len(preview) - len(ok_ids)}


@router.get("/{oid}/history")
def history(oid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    o = get_opportunity(ctx, oid)
    owners = owners_map(ctx)
    rows = ctx.db.scalars(
        select(Activity)
        .where(or_(Activity.opportunity_id == o.id, and_(Activity.contact_id == o.contact_id,
                                                          Activity.opportunity_id.is_(None))))
        .order_by(Activity.created_at.desc())
        .limit(200)
    ).all()
    return [
        {"id": str(a.id), "type": a.type, "data": a.data, "user_name": owners.get(a.user_id),
         "created_at": a.created_at.isoformat()}
        for a in rows
    ]


@router.post("/{oid}/notes", status_code=201)
def add_note(oid: uuid.UUID, body: NoteIn, ctx: Ctx = Depends(writer)):
    o = get_opportunity(ctx, oid)
    a = activity(ctx.db, "note", tenant_id=o.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                 user_id=ctx.user.id, data={"text": body.text})
    o.last_interaction_at = datetime.now(UTC)
    ctx.db.flush()
    return {"id": str(a.id)}
