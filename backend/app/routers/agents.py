"""Administração dos agentes virtuais: chaves de API, permissões, registo de ações e conversas assumidas."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..audit import activity, audit
from ..deps import Ctx, admin, get_ctx, writer
from ..models import AgentAction, AgentConversation, AgentKey, Contact, Pipeline, Stage, User
from ..services.agents import SCOPES, contact_paused, new_token, set_paused
from .leads import _get_contact

router = APIRouter(tags=["Agentes virtuais"])


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    agent: str = Field(default="rafael", pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    scopes: list[str] = []
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    assign_owner_ids: list[uuid.UUID] = []
    is_active: bool = True

    @field_validator("scopes")
    @classmethod
    def _s(cls, v):
        bad = [s for s in v if s not in SCOPES]
        if bad:
            raise ValueError("Permissões desconhecidas: " + ", ".join(bad))
        return list(dict.fromkeys(v))


def key_out(k: AgentKey, token: str | None = None) -> dict:
    d = {
        "id": str(k.id), "name": k.name, "agent": k.agent, "key_prefix": f"dxa_{k.key_prefix}_…",
        "scopes": k.scopes or [], "pipeline_id": str(k.pipeline_id) if k.pipeline_id else None,
        "stage_id": str(k.stage_id) if k.stage_id else None, "assign_owner_ids": k.assign_owner_ids or [],
        "is_active": k.is_active, "is_demo": k.is_demo,
        "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
        "created_at": k.created_at.isoformat() if k.created_at else None,
    }
    if token:
        d["token"] = token
    return d


def _validate(ctx: Ctx, body: KeyIn, tid: uuid.UUID) -> None:
    if body.pipeline_id:
        p = ctx.db.get(Pipeline, body.pipeline_id)
        if not p or p.tenant_id != tid:
            raise HTTPException(422, "Funil inválido.")
    if body.stage_id:
        s = ctx.db.get(Stage, body.stage_id)
        if not s or s.tenant_id != tid or (body.pipeline_id and s.pipeline_id != body.pipeline_id):
            raise HTTPException(422, "Coluna inválida.")
    for uid in body.assign_owner_ids:
        u = ctx.db.get(User, uid)
        if not u or u.tenant_id != tid or not u.is_active:
            raise HTTPException(422, "Comercial inválido na lista de distribuição.")


def _get_key(ctx: Ctx, kid: uuid.UUID) -> AgentKey:
    k = ctx.db.get(AgentKey, kid)
    if not k or (ctx.active_tenant_id and k.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Chave não encontrada.")
    return k


@router.get("/agents/scopes")
def scopes(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return [{"key": k, "label": v} for k, v in SCOPES.items()]


@router.get("/agents/keys")
def list_keys(ctx: Ctx = Depends(admin)):
    q = select(AgentKey).order_by(AgentKey.created_at)
    if ctx.active_tenant_id:
        q = q.where(AgentKey.tenant_id == ctx.active_tenant_id)
    return [key_out(k) for k in ctx.db.scalars(q).all()]


@router.post("/agents/keys", status_code=201)
def create_key(body: KeyIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    _validate(ctx, body, tid)
    token, prefix, h = new_token()
    k = AgentKey(tenant_id=tid, key_prefix=prefix, key_hash=h, created_by=ctx.user.id,
                 **body.model_dump(exclude={"assign_owner_ids"}),
                 assign_owner_ids=[str(u) for u in body.assign_owner_ids])
    ctx.db.add(k)
    ctx.db.flush()
    audit(ctx.db, "agent_key_created", user_id=ctx.user.id, tenant_id=tid, entity="agent_key", entity_id=k.id,
          data={"scopes": k.scopes})
    return key_out(k, token)


@router.put("/agents/keys/{kid}")
def update_key(kid: uuid.UUID, body: KeyIn, ctx: Ctx = Depends(admin)):
    k = _get_key(ctx, kid)
    _validate(ctx, body, k.tenant_id)
    for f, v in body.model_dump(exclude={"assign_owner_ids"}).items():
        setattr(k, f, v)
    k.assign_owner_ids = [str(u) for u in body.assign_owner_ids]
    audit(ctx.db, "agent_key_updated", user_id=ctx.user.id, tenant_id=k.tenant_id, entity="agent_key",
          entity_id=k.id, data={"scopes": k.scopes, "active": k.is_active})
    return key_out(k)


@router.post("/agents/keys/{kid}/rotate")
def rotate_key(kid: uuid.UUID, ctx: Ctx = Depends(admin)):
    k = _get_key(ctx, kid)
    token, prefix, h = new_token()
    k.key_prefix, k.key_hash = prefix, h
    audit(ctx.db, "agent_key_rotated", user_id=ctx.user.id, tenant_id=k.tenant_id, entity="agent_key", entity_id=k.id)
    return key_out(k, token)


@router.get("/agents/overview")
def overview(ctx: Ctx = Depends(admin)):
    """Resumo por agente virtual (Rafael e outros): chaves, ações dos últimos 30 dias, conversas e leads."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import func

    from ..models import Lead

    since = datetime.now(UTC) - timedelta(days=30)

    def scoped(q, model):
        return q.where(model.tenant_id == ctx.active_tenant_id) if ctx.active_tenant_id else q

    agents: dict[str, dict] = {}

    def row(name: str) -> dict:
        return agents.setdefault(name, {"agent": name, "keys": 0, "active_keys": 0, "last_used_at": None,
                                        "actions": {"ok": 0, "denied": 0, "error": 0}, "conversations": 0,
                                        "paused": 0, "leads_30d": 0, "scopes": []})

    for k in ctx.db.scalars(scoped(select(AgentKey), AgentKey)).all():
        r = row(k.agent)
        r["keys"] += 1
        r["active_keys"] += int(k.is_active)
        r["scopes"] = sorted(set(r["scopes"]) | set(k.scopes or []))
        if k.last_used_at and (not r["last_used_at"] or k.last_used_at.isoformat() > r["last_used_at"]):
            r["last_used_at"] = k.last_used_at.isoformat()
    for agent, st, n in ctx.db.execute(scoped(select(AgentAction.agent, AgentAction.status, func.count())
                                              .where(AgentAction.created_at >= since), AgentAction)
                                       .group_by(AgentAction.agent, AgentAction.status)).all():
        row(agent)["actions"][st] = row(agent)["actions"].get(st, 0) + n
    for agent, total, paused in ctx.db.execute(scoped(select(AgentConversation.agent, func.count(),
                                                             func.count().filter(AgentConversation.paused.is_(True))),
                                                      AgentConversation).group_by(AgentConversation.agent)).all():
        row(agent).update(conversations=total, paused=paused)
    for agent, n in ctx.db.execute(scoped(select(Lead.agent, func.count()).where(Lead.agent.is_not(None),
                                                                                  Lead.received_at >= since), Lead)
                                   .group_by(Lead.agent)).all():
        row(agent)["leads_30d"] = n
    return sorted(agents.values(), key=lambda a: a["agent"])


@router.get("/agents/actions")
def list_actions(status: str | None = None, limit: int = Query(100, ge=1, le=500), ctx: Ctx = Depends(admin)):
    q = select(AgentAction).order_by(AgentAction.created_at.desc()).limit(limit)
    if ctx.active_tenant_id:
        q = q.where(AgentAction.tenant_id == ctx.active_tenant_id)
    if status:
        q = q.where(AgentAction.status == status)
    keys = {k.id: k.name for k in ctx.db.scalars(select(AgentKey)).all()}
    return [{"id": str(x.id), "agent": x.agent, "key_name": keys.get(x.agent_key_id), "action": x.action,
             "status": x.status, "request": x.request, "result": x.result, "error": x.error, "is_demo": x.is_demo,
             "created_at": x.created_at.isoformat()} for x in ctx.db.scalars(q).all()]


@router.get("/agents/conversations")
def list_conversations(paused: bool | None = None, ctx: Ctx = Depends(admin)):
    q = select(AgentConversation).order_by(AgentConversation.updated_at.desc()).limit(200)
    if ctx.active_tenant_id:
        q = q.where(AgentConversation.tenant_id == ctx.active_tenant_id)
    if paused is not None:
        q = q.where(AgentConversation.paused.is_(paused))
    rows = ctx.db.scalars(q).all()
    cids = {r.contact_id for r in rows if r.contact_id}
    names = {c.id: c.full_name for c in ctx.db.scalars(select(Contact).where(Contact.id.in_(cids)))} if cids else {}
    users = {u.id: u.name for u in ctx.db.scalars(select(User)).all()}
    return [{"id": str(r.id), "agent": r.agent, "conversation_id": r.conversation_id,
             "contact_id": str(r.contact_id) if r.contact_id else None, "contact_name": names.get(r.contact_id),
             "opportunity_id": str(r.opportunity_id) if r.opportunity_id else None, "paused": r.paused,
             "paused_by_name": users.get(r.paused_by), "paused_at": r.paused_at.isoformat() if r.paused_at else None,
             "updated_at": r.updated_at.isoformat() if r.updated_at else None} for r in rows]


# ---------------------------------------------------------------- Assumir conversa (comerciais)


@router.get("/contacts/{cid}/agent")
def contact_agent(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    c = _get_contact(ctx, cid)
    rows = ctx.db.scalars(select(AgentConversation).where(AgentConversation.contact_id == c.id)).all()
    users = {u.id: u.name for u in ctx.db.scalars(select(User)).all()}
    return {"paused": contact_paused(ctx.db, c.tenant_id, c.id),
            "conversations": [{"agent": r.agent, "conversation_id": r.conversation_id, "paused": r.paused,
                               "paused_by_name": users.get(r.paused_by),
                               "paused_at": r.paused_at.isoformat() if r.paused_at else None} for r in rows]}


class PauseIn(BaseModel):
    paused: bool


@router.post("/contacts/{cid}/agent")
def pause_agent(cid: uuid.UUID, body: PauseIn, ctx: Ctx = Depends(writer)):
    c = _get_contact(ctx, cid)
    n = set_paused(ctx.db, c.tenant_id, c.id, body.paused, ctx.user.id, c.is_demo)
    activity(ctx.db, "agent_paused" if body.paused else "agent_resumed", tenant_id=c.tenant_id, contact_id=c.id,
             user_id=ctx.user.id, data={"conversations": n}, is_demo=c.is_demo)
    audit(ctx.db, "agent_paused" if body.paused else "agent_resumed", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="contact", entity_id=c.id)
    ctx.db.flush()
    return contact_agent(cid, ctx)
