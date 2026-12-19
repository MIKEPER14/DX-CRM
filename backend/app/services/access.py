"""Permissões por funil.

Um funil com `allowed_user_ids` vazio é visível para toda a equipa da empresa. Com utilizadores definidos,
só esses (e os perfis de administração) o veem, bem como as respetivas oportunidades.
"""
from fastapi import HTTPException
from sqlalchemy import Select, and_, func, not_, select

from ..deps import ADMIN_ROLES, Ctx
from ..models import Opportunity, Pipeline


def sees_all_pipelines(ctx: Ctx) -> bool:
    return ctx.user.role in ADMIN_ROLES


def _restricted_condition(ctx: Ctx):
    """Condição SQL: funil restrito e o utilizador não está na lista."""
    return and_(
        func.jsonb_array_length(Pipeline.allowed_user_ids) > 0,
        not_(Pipeline.allowed_user_ids.contains([str(ctx.user.id)])),
    )


def filter_pipelines(ctx: Ctx, q: Select) -> Select:
    if sees_all_pipelines(ctx):
        return q
    return q.where(not_(_restricted_condition(ctx)))


def filter_opportunities(ctx: Ctx, q: Select) -> Select:
    if sees_all_pipelines(ctx):
        return q
    hidden = select(Pipeline.id).where(_restricted_condition(ctx))
    return q.where(Opportunity.pipeline_id.not_in(hidden))


def can_use_pipeline(ctx: Ctx, p: Pipeline) -> bool:
    return sees_all_pipelines(ctx) or not p.allowed_user_ids or str(ctx.user.id) in p.allowed_user_ids


def ensure_pipeline_access(ctx: Ctx, p: Pipeline | None) -> Pipeline:
    if not p or (ctx.active_tenant_id and p.tenant_id != ctx.active_tenant_id) or not can_use_pipeline(ctx, p):
        raise HTTPException(404, "Funil não encontrado.")
    return p
