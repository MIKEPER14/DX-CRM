"""Administração de campos personalizados (criar, editar, ordenar, ocultar e arquivar)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import CustomField, Pipeline
from ..services.custom_fields import (
    BUILTIN_NUMERIC,
    ENTITIES,
    FIELD_TYPES,
    KEY_RE,
    field_out,
    formula_names,
    list_fields,
    numeric_names,
    parse_formula,
    slugify_key,
)

router = APIRouter(prefix="/custom-fields", tags=["Campos personalizados"])

ENTITY_PATTERN = "^(contact|company|opportunity)$"


class FieldIn(BaseModel):
    entity: str = Field(pattern=ENTITY_PATTERN)
    label: str = Field(min_length=1, max_length=120)
    key: str | None = Field(default=None, max_length=60)
    type: str
    options: list[str] = []
    formula: str | None = None
    required: bool = False
    hidden: bool = False
    pipeline_id: uuid.UUID | None = None


class FieldUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    options: list[str] | None = None
    formula: str | None = None
    required: bool | None = None
    hidden: bool | None = None
    pipeline_id: uuid.UUID | None = None
    clear_pipeline: bool = False


class ReorderIn(BaseModel):
    entity: str = Field(pattern=ENTITY_PATTERN)
    field_ids: list[uuid.UUID]


def _clean_options(options: list[str]) -> list[str]:
    opts = [o.strip() for o in options if o and o.strip()]
    opts = list(dict.fromkeys(opts))
    if any(len(o) > 120 for o in opts) or len(opts) > 200:
        raise HTTPException(422, "Opções inválidas (máximo 200 opções de 120 caracteres).")
    return opts


def _check(ctx: Ctx, tenant_id: uuid.UUID, entity: str, ftype: str, options: list[str], formula: str | None,
           pipeline_id: uuid.UUID | None, exclude_key: str | None = None) -> None:
    if ftype not in FIELD_TYPES:
        raise HTTPException(422, "Tipo de campo inválido.")
    if ftype in ("select", "multiselect") and not options:
        raise HTTPException(422, "Indique pelo menos uma opção para a lista.")
    if ftype == "formula":
        others = [f for f in list_fields(ctx.db, tenant_id, entity) if f.key != exclude_key]
        try:
            parse_formula(formula or "", numeric_names(others, entity))
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    if pipeline_id is not None:
        if entity != "opportunity":
            raise HTTPException(422, "Só os campos de oportunidades podem ser limitados a um funil.")
        p = ctx.db.get(Pipeline, pipeline_id)
        if not p or p.tenant_id != tenant_id:
            raise HTTPException(422, "Funil inválido.")


def _get(ctx: Ctx, fid: uuid.UUID) -> CustomField:
    f = ctx.db.get(CustomField, fid)
    if not f:
        raise HTTPException(404, "Campo não encontrado.")
    return f


@router.get("/meta")
def meta():
    return {"entities": ENTITIES, "types": FIELD_TYPES, "builtin_numeric": BUILTIN_NUMERIC}


@router.get("")
def list_all(
    entity: str | None = Query(default=None, pattern=ENTITY_PATTERN),
    include_archived: bool = False,
    ctx: Ctx = Depends(get_ctx),
):
    if not ctx.active_tenant_id:
        return []
    q = select(CustomField).where(CustomField.tenant_id == ctx.active_tenant_id)
    if entity:
        q = q.where(CustomField.entity == entity)
    if not include_archived:
        q = q.where(CustomField.archived.is_(False))
    return [field_out(f) for f in ctx.db.scalars(q.order_by(CustomField.entity, CustomField.position))]


@router.post("", status_code=201)
def create(body: FieldIn, ctx: Ctx = Depends(admin)):
    tenant_id = ctx.require_tenant()
    key = (body.key or slugify_key(body.label)).strip().lower()
    if not KEY_RE.match(key):
        raise HTTPException(422, "Identificador inválido: use letras minúsculas, números e _ (começando por letra).")
    if key in BUILTIN_NUMERIC.get(body.entity, {}):
        raise HTTPException(422, "Esse identificador está reservado.")
    exists = ctx.db.scalar(select(CustomField).where(
        CustomField.tenant_id == tenant_id, CustomField.entity == body.entity, CustomField.key == key))
    if exists:
        raise HTTPException(409, "Já existe um campo com esse identificador (pode estar arquivado).")
    options = _clean_options(body.options)
    _check(ctx, tenant_id, body.entity, body.type, options, body.formula, body.pipeline_id)
    pos = ctx.db.scalar(select(func.coalesce(func.max(CustomField.position), -1)).where(
        CustomField.tenant_id == tenant_id, CustomField.entity == body.entity)) + 1
    f = CustomField(
        tenant_id=tenant_id,
        entity=body.entity,
        key=key,
        label=body.label.strip(),
        type=body.type,
        options=options,
        formula=body.formula if body.type == "formula" else None,
        required=body.required and body.type != "formula",
        hidden=body.hidden,
        pipeline_id=body.pipeline_id,
        position=pos,
    )
    ctx.db.add(f)
    ctx.db.flush()
    audit(ctx.db, "custom_field_created", user_id=ctx.user.id, tenant_id=tenant_id, entity="custom_field",
          entity_id=f.id, data={"key": key, "type": body.type, "entity": body.entity})
    return field_out(f)


@router.patch("/{fid}")
def update(fid: uuid.UUID, body: FieldUpdate, ctx: Ctx = Depends(admin)):
    f = _get(ctx, fid)
    options = _clean_options(body.options) if body.options is not None else (f.options or [])
    formula = body.formula if body.formula is not None else f.formula
    pipeline_id = None if body.clear_pipeline else (body.pipeline_id or f.pipeline_id)
    _check(ctx, f.tenant_id, f.entity, f.type, options, formula, pipeline_id, exclude_key=f.key)
    if body.label is not None:
        f.label = body.label.strip()
    f.options = options
    if f.type == "formula":
        f.formula = formula
    if body.required is not None:
        f.required = body.required and f.type != "formula"
    if body.hidden is not None:
        f.hidden = body.hidden
    f.pipeline_id = pipeline_id
    audit(ctx.db, "custom_field_updated", user_id=ctx.user.id, tenant_id=f.tenant_id, entity="custom_field",
          entity_id=f.id, data=body.model_dump(exclude_unset=True, mode="json"))
    return field_out(f)


@router.post("/reorder")
def reorder(body: ReorderIn, ctx: Ctx = Depends(admin)):
    tenant_id = ctx.require_tenant()
    fields = {f.id: f for f in list_fields(ctx.db, tenant_id, body.entity)}
    if set(body.field_ids) != set(fields):
        raise HTTPException(422, "A lista tem de incluir todos os campos ativos desta entidade.")
    for i, fid in enumerate(body.field_ids):
        fields[fid].position = i
    return [field_out(fields[i]) for i in body.field_ids]


def _used_in_formula(ctx: Ctx, f: CustomField) -> list[str]:
    return [o.label for o in list_fields(ctx.db, f.tenant_id, f.entity)
            if o.type == "formula" and o.id != f.id and f.key in formula_names(o.formula or "")]


@router.post("/{fid}/archive")
def archive(fid: uuid.UUID, ctx: Ctx = Depends(admin)):
    """Arquiva o campo. Os valores já guardados mantêm-se e voltam a aparecer se o campo for restaurado."""
    f = _get(ctx, fid)
    users = _used_in_formula(ctx, f)
    if users:
        raise HTTPException(409, f"Este campo é usado nas fórmulas: {', '.join(users)}.")
    f.archived = True
    audit(ctx.db, "custom_field_archived", user_id=ctx.user.id, tenant_id=f.tenant_id, entity="custom_field",
          entity_id=f.id)
    return field_out(f)


@router.post("/{fid}/restore")
def restore(fid: uuid.UUID, ctx: Ctx = Depends(admin)):
    f = _get(ctx, fid)
    f.archived = False
    f.position = ctx.db.scalar(select(func.coalesce(func.max(CustomField.position), -1)).where(
        CustomField.tenant_id == f.tenant_id, CustomField.entity == f.entity,
        CustomField.archived.is_(False))) + 1
    audit(ctx.db, "custom_field_restored", user_id=ctx.user.id, tenant_id=f.tenant_id, entity="custom_field",
          entity_id=f.id)
    return field_out(f)
