"""Funis comerciais e respetivas fases (colunas Kanban)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import Milestone, Opportunity, OppStatus, Pipeline, Stage, StageKind, User
from ..serializers import pipeline_out, stage_out
from ..services.access import ensure_pipeline_access, filter_pipelines
from ..services.pipelines import REQUIRABLE_FIELDS, create_pipeline

router = APIRouter(prefix="/pipelines", tags=["Funis comerciais"])

HEX = r"^#[0-9A-Fa-f]{6}$"


class PipelineIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    with_default_stages: bool = True


class PipelineUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    card_fields: list[str] | None = None
    allowed_user_ids: list[uuid.UUID] | None = Field(
        default=None, description="Utilizadores com acesso ao funil; lista vazia = toda a equipa"
    )


class StageIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    color: str = Field(default="#FF6600", pattern=HEX)
    kind: StageKind = StageKind.open
    milestone: Milestone | None = None
    probability: int = Field(default=10, ge=0, le=100)
    max_days: int | None = Field(default=None, ge=1, le=3650)
    required_fields: list[str] = []
    loss_reasons: list[str] = []
    default_owner_id: uuid.UUID | None = None
    position: int | None = None


class StageUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    color: str | None = Field(default=None, pattern=HEX)
    kind: StageKind | None = None
    milestone: Milestone | None = None
    clear_milestone: bool = False
    probability: int | None = Field(default=None, ge=0, le=100)
    max_days: int | None = Field(default=None, ge=1, le=3650)
    clear_max_days: bool = False
    required_fields: list[str] | None = None
    loss_reasons: list[str] | None = None
    default_owner_id: uuid.UUID | None = None
    clear_default_owner: bool = False


class ReorderIn(BaseModel):
    stage_ids: list[uuid.UUID]


class ArchiveStageIn(BaseModel):
    transfer_to_stage_id: uuid.UUID | None = None


def _get_pipeline(ctx: Ctx, pid: uuid.UUID) -> Pipeline:
    return ensure_pipeline_access(ctx, ctx.db.get(Pipeline, pid))


def _validate_users(ctx: Ctx, tenant_id: uuid.UUID, ids: list[uuid.UUID]) -> list[str]:
    for uid in ids:
        u = ctx.db.get(User, uid)
        if not u or not u.is_active or u.tenant_id != tenant_id:
            raise HTTPException(422, "Utilizador inválido para esta empresa.")
    return [str(i) for i in dict.fromkeys(ids)]


def _get_stage(ctx: Ctx, sid: uuid.UUID) -> Stage:
    s = ctx.db.get(Stage, sid)
    if not s:
        raise HTTPException(404, "Fase não encontrada.")
    return s


def _validate_required(fields: list[str]) -> list[str]:
    bad = [f for f in fields if f not in REQUIRABLE_FIELDS]
    if bad:
        raise HTTPException(422, f"Campos obrigatórios inválidos: {', '.join(bad)}")
    return list(dict.fromkeys(fields))


@router.get("/meta")
def meta():
    return {"requirable_fields": REQUIRABLE_FIELDS}


@router.get("")
def list_pipelines(include_archived: bool = False, ctx: Ctx = Depends(get_ctx)):
    q = select(Pipeline).order_by(Pipeline.is_default.desc(), Pipeline.position, Pipeline.name)
    if ctx.active_tenant_id:
        q = q.where(Pipeline.tenant_id == ctx.active_tenant_id)
    if not include_archived:
        q = q.where(Pipeline.archived.is_(False))
    q = filter_pipelines(ctx, q)
    return [pipeline_out(p) for p in ctx.db.scalars(q).all()]


@router.post("", status_code=201)
def create(body: PipelineIn, ctx: Ctx = Depends(admin)):
    tenant_id = ctx.require_tenant()
    has_default = ctx.db.scalar(
        select(func.count()).select_from(Pipeline).where(
            Pipeline.tenant_id == tenant_id, Pipeline.is_default.is_(True), Pipeline.archived.is_(False)
        )
    )
    stages = None if body.with_default_stages else [
        ("Nova", "#FF6600", StageKind.open, None, 10, None, []),
        ("Ganho", "#16A34A", StageKind.won, None, 100, None, []),
        ("Perdido", "#DC2626", StageKind.lost, None, 0, None, ["lost_reason"]),
    ]
    p = create_pipeline(ctx.db, tenant_id, body.name, is_default=not has_default, stages=stages)
    audit(ctx.db, "pipeline_created", user_id=ctx.user.id, tenant_id=tenant_id, entity="pipeline", entity_id=p.id)
    return pipeline_out(p)


@router.get("/{pid}")
def get_pipeline(pid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    return pipeline_out(_get_pipeline(ctx, pid))


@router.patch("/{pid}")
def update_pipeline(pid: uuid.UUID, body: PipelineUpdate, ctx: Ctx = Depends(admin)):
    p = _get_pipeline(ctx, pid)
    if body.name is not None:
        p.name = body.name
    if body.card_fields is not None:
        p.card_fields = body.card_fields
    if body.allowed_user_ids is not None:
        p.allowed_user_ids = _validate_users(ctx, p.tenant_id, body.allowed_user_ids)
    audit(ctx.db, "pipeline_updated", user_id=ctx.user.id, tenant_id=p.tenant_id, entity="pipeline", entity_id=p.id,
          data=body.model_dump(exclude_none=True, mode="json"))
    return pipeline_out(p)


@router.post("/{pid}/default")
def set_default(pid: uuid.UUID, ctx: Ctx = Depends(admin)):
    p = _get_pipeline(ctx, pid)
    if p.archived:
        raise HTTPException(400, "Não é possível definir um funil arquivado como principal.")
    ctx.db.execute(update(Pipeline).where(Pipeline.tenant_id == p.tenant_id).values(is_default=False))
    p.is_default = True
    return pipeline_out(p)


@router.post("/{pid}/duplicate", status_code=201)
def duplicate(pid: uuid.UUID, ctx: Ctx = Depends(admin)):
    src = _get_pipeline(ctx, pid)
    stages = [
        (s.name, s.color, s.kind, s.milestone, s.probability, s.max_days, s.required_fields or [])
        for s in src.stages
        if not s.archived
    ]
    p = create_pipeline(ctx.db, src.tenant_id, f"{src.name} (cópia)", stages=stages)
    p.card_fields = list(src.card_fields or [])
    p.allowed_user_ids = list(src.allowed_user_ids or [])
    for s_src, s_new in zip([s for s in src.stages if not s.archived], p.stages, strict=False):
        s_new.loss_reasons = list(s_src.loss_reasons or [])
        s_new.default_owner_id = s_src.default_owner_id
    return pipeline_out(p)


@router.post("/{pid}/archive")
def archive(pid: uuid.UUID, ctx: Ctx = Depends(admin)):
    p = _get_pipeline(ctx, pid)
    open_count = ctx.db.scalar(
        select(func.count()).select_from(Opportunity).where(
            Opportunity.pipeline_id == p.id, Opportunity.status == OppStatus.open
        )
    )
    p.archived = True
    if p.is_default:
        p.is_default = False
        other = ctx.db.scalar(
            select(Pipeline).where(
                Pipeline.tenant_id == p.tenant_id, Pipeline.archived.is_(False), Pipeline.id != p.id
            ).order_by(Pipeline.position)
        )
        if other:
            other.is_default = True
    audit(ctx.db, "pipeline_archived", user_id=ctx.user.id, tenant_id=p.tenant_id, entity="pipeline", entity_id=p.id,
          data={"open_opportunities": open_count})
    return {"ok": True, "open_opportunities": open_count}


@router.post("/{pid}/restore")
def restore(pid: uuid.UUID, ctx: Ctx = Depends(admin)):
    p = _get_pipeline(ctx, pid)
    p.archived = False
    return pipeline_out(p)


# ---------- Fases ----------


@router.post("/{pid}/stages", status_code=201)
def create_stage(pid: uuid.UUID, body: StageIn, ctx: Ctx = Depends(admin)):
    p = _get_pipeline(ctx, pid)
    active = [s for s in p.stages if not s.archived]
    pos = body.position if body.position is not None else len(active)
    pos = max(0, min(pos, len(active)))
    for s in active:
        if s.position >= pos:
            s.position += 1
    s = Stage(
        tenant_id=p.tenant_id,
        pipeline_id=p.id,
        name=body.name,
        color=body.color,
        kind=body.kind,
        milestone=body.milestone,
        probability=body.probability,
        max_days=body.max_days,
        required_fields=_validate_required(body.required_fields),
        loss_reasons=body.loss_reasons,
        default_owner_id=uuid.UUID(_validate_users(ctx, p.tenant_id, [body.default_owner_id])[0])
        if body.default_owner_id else None,
        position=pos,
    )
    ctx.db.add(s)
    ctx.db.flush()
    audit(ctx.db, "stage_created", user_id=ctx.user.id, tenant_id=p.tenant_id, entity="stage", entity_id=s.id)
    return stage_out(s)


@router.patch("/{pid}/stages/{sid}")
def update_stage(pid: uuid.UUID, sid: uuid.UUID, body: StageUpdate, ctx: Ctx = Depends(admin)):
    s = _get_stage(ctx, sid)
    if s.pipeline_id != pid:
        raise HTTPException(404, "Fase não encontrada neste funil.")
    data = body.model_dump(exclude_unset=True)
    for key in ("name", "color", "kind", "probability", "loss_reasons"):
        if data.get(key) is not None:
            setattr(s, key, data[key])
    if body.milestone is not None:
        s.milestone = body.milestone
    if body.clear_milestone:
        s.milestone = None
    if body.max_days is not None:
        s.max_days = body.max_days
    if body.clear_max_days:
        s.max_days = None
    if body.required_fields is not None:
        s.required_fields = _validate_required(body.required_fields)
    if body.default_owner_id is not None:
        _validate_users(ctx, s.tenant_id, [body.default_owner_id])
        s.default_owner_id = body.default_owner_id
    if body.clear_default_owner:
        s.default_owner_id = None
    audit(ctx.db, "stage_updated", user_id=ctx.user.id, tenant_id=s.tenant_id, entity="stage", entity_id=s.id,
          data={k: (v.value if hasattr(v, "value") else str(v) if isinstance(v, uuid.UUID) else v)
                for k, v in data.items()})
    return stage_out(s)


@router.post("/{pid}/stages/reorder")
def reorder(pid: uuid.UUID, body: ReorderIn, ctx: Ctx = Depends(admin)):
    p = _get_pipeline(ctx, pid)
    active = {s.id: s for s in p.stages if not s.archived}
    if set(body.stage_ids) != set(active):
        raise HTTPException(422, "A lista de fases não corresponde às fases ativas do funil.")
    for i, sid in enumerate(body.stage_ids):
        active[sid].position = i
    ctx.db.flush()
    ctx.db.refresh(p)
    return pipeline_out(p)


@router.post("/{pid}/stages/{sid}/duplicate", status_code=201)
def duplicate_stage(pid: uuid.UUID, sid: uuid.UUID, ctx: Ctx = Depends(admin)):
    s = _get_stage(ctx, sid)
    if s.pipeline_id != pid:
        raise HTTPException(404, "Fase não encontrada neste funil.")
    body = StageIn(
        name=f"{s.name} (cópia)"[:120],
        color=s.color,
        kind=s.kind,
        milestone=s.milestone,
        probability=s.probability,
        max_days=s.max_days,
        required_fields=s.required_fields or [],
        loss_reasons=s.loss_reasons or [],
        default_owner_id=s.default_owner_id,
        position=s.position + 1,
    )
    return create_stage(pid, body, ctx)


@router.post("/{pid}/stages/{sid}/archive")
def archive_stage(pid: uuid.UUID, sid: uuid.UUID, body: ArchiveStageIn, ctx: Ctx = Depends(admin)):
    """Arquiva uma fase. Se tiver oportunidades, exige a fase de destino para as transferir."""
    s = _get_stage(ctx, sid)
    if s.pipeline_id != pid:
        raise HTTPException(404, "Fase não encontrada neste funil.")
    p = s.pipeline
    remaining = [x for x in p.stages if not x.archived and x.id != s.id]
    if not remaining:
        raise HTTPException(400, "Um funil tem de manter pelo menos uma fase ativa.")
    opps = ctx.db.scalars(select(Opportunity).where(Opportunity.stage_id == s.id)).all()
    if opps:
        if not body.transfer_to_stage_id:
            raise HTTPException(
                409,
                {
                    "message": f"A fase tem {len(opps)} oportunidade(s). Escolha a fase de destino para as transferir.",
                    "count": len(opps),
                },
            )
        target = _get_stage(ctx, body.transfer_to_stage_id)
        if target.pipeline_id != pid or target.archived or target.id == s.id:
            raise HTTPException(422, "Fase de destino inválida.")
        from .opportunities import apply_stage_change  # evitar import circular

        for o in opps:
            apply_stage_change(ctx, o, target, reason="transferência por arquivo de fase", validate=False)
    s.archived = True
    for i, x in enumerate(sorted(remaining, key=lambda x: x.position)):
        x.position = i
    audit(ctx.db, "stage_archived", user_id=ctx.user.id, tenant_id=s.tenant_id, entity="stage", entity_id=s.id,
          data={"transferred": len(opps), "to": str(body.transfer_to_stage_id) if opps else None})
    return {"ok": True, "transferred": len(opps)}
