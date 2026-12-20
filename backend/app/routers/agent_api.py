"""API para agentes virtuais (Rafael). Autenticação: `Authorization: Bearer dxa_...`.

Cada ação exige a permissão correspondente na chave, é validada pelo backend e fica registada.
O agente nunca acede diretamente à base de dados. Quando um comercial assume a conversa
(`agent_paused = true`), o agente deve suspender as respostas automáticas; mover ou reencaminhar
oportunidades fica bloqueado enquanto a conversa estiver assumida.
"""
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..audit import activity
from ..db import set_rls
from ..services.modules import not_contracted, tenant_has
from ..deps import get_db
from ..models import (
    AgentAction,
    AgentConversation,
    AgentKey,
    Channel,
    Contact,
    Conversation,
    Message,
    Opportunity,
    Pipeline,
    Role,
    Stage,
    StageKind,
    Task,
    Tenant,
    User,
)
from ..services import inbox as inbox_svc
from ..services.agents import contact_paused, find_key, upsert_conversation
from ..services.companies import find_or_create_company, link_contact
from ..services.ingest import RAFAEL_KEYS, IngestError, find_contact, ingest_lead, normalize, normalize_phone

router = APIRouter(prefix="/agent", tags=["API de agentes (Rafael)"])


@dataclass
class AgentCtx:
    key: AgentKey
    db: Session

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.key.tenant_id


def agent_ctx(request: Request, authorization: str | None = Header(default=None),
              db: Session = Depends(get_db)) -> AgentCtx:
    token = (authorization or "").removeprefix("Bearer ").strip()
    ip = request.client.host if request.client else "?"
    if not ratelimit.hit(f"agent-ip:{ip}", 600):
        raise HTTPException(429, "Limite de pedidos excedido.")
    set_rls(db, bypass=True)
    key = find_key(db, token) if token else None
    if not key:
        raise HTTPException(401, "Chave de agente inválida ou desativada.")
    if not ratelimit.hit(f"agent:{key.id}", 300):
        raise HTTPException(429, "Limite de pedidos excedido para esta chave.")
    if not tenant_has(db, key.tenant_id, "agentes"):
        raise not_contracted("agentes")
    if request.url.path.startswith("/api/v1/agent/inbox") and not tenant_has(db, key.tenant_id, "comunicacoes"):
        raise not_contracted("comunicacoes")
    set_rls(db, tenant_ids=[key.tenant_id])
    key.last_used_at = datetime.now(UTC)
    return AgentCtx(key=key, db=db)


def _safe(v, depth=0):
    if depth > 3:
        return "…"
    if isinstance(v, dict):
        return {str(k)[:60]: _safe(x, depth + 1) for k, x in list(v.items())[:40]}
    if isinstance(v, list):
        return [_safe(x, depth + 1) for x in v[:20]]
    if isinstance(v, str):
        return v[:500]
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    return str(v)[:200]


def run(a: AgentCtx, action: str, scope: str | None, req: dict, fn: Callable[[], dict]):
    """Executa uma ação do agente numa savepoint e regista sempre o resultado (ok, recusado ou erro)."""
    log = AgentAction(tenant_id=a.tenant_id, agent_key_id=a.key.id, agent=a.key.agent, action=action,
                      request=_safe(req), is_demo=a.key.is_demo)
    if scope and scope not in (a.key.scopes or []):
        log.status, log.error = "denied", f"Permissão em falta: {scope}"
        a.db.add(log)
        return JSONResponse({"detail": log.error}, status_code=403)
    try:
        with a.db.begin_nested():
            result = fn()
    except HTTPException as e:
        log.status, log.error = "error", str(e.detail)[:1000]
        a.db.add(log)
        return JSONResponse({"detail": e.detail}, status_code=e.status_code)
    log.status, log.result = "ok", _safe(result)
    a.db.add(log)
    return result


def _opp(a: AgentCtx, oid: uuid.UUID) -> Opportunity:
    o = a.db.get(Opportunity, oid)
    if not o or o.tenant_id != a.tenant_id:
        raise HTTPException(404, "Oportunidade não encontrada.")
    return o


def _contact(a: AgentCtx, cid: uuid.UUID) -> Contact:
    c = a.db.get(Contact, cid)
    if not c or c.tenant_id != a.tenant_id:
        raise HTTPException(404, "Contacto não encontrado.")
    return c


def _ensure_not_paused(a: AgentCtx, contact_id) -> None:
    if contact_paused(a.db, a.tenant_id, contact_id):
        raise HTTPException(409, "Conversa assumida por um comercial: ação do agente suspensa.")


def _opp_brief(a: AgentCtx, o: Opportunity) -> dict:
    stage = a.db.get(Stage, o.stage_id)
    return {"id": str(o.id), "title": o.title, "pipeline_id": str(o.pipeline_id), "stage_id": str(o.stage_id),
            "stage": stage.name if stage else None, "status": o.status.value, "lead_score": o.lead_score,
            "owner_id": str(o.owner_id) if o.owner_id else None, "version": o.version,
            "agent_paused": contact_paused(a.db, a.tenant_id, o.contact_id)}


def _register_conv(a: AgentCtx, conversation_id, contact_id, opp_id):
    if conversation_id:
        upsert_conversation(a.db, a.tenant_id, a.key.agent, str(conversation_id), contact_id, opp_id, a.key.is_demo)


# ---------------------------------------------------------------- Consulta


@router.get("/me")
def me(a: AgentCtx = Depends(agent_ctx)):
    t = a.db.get(Tenant, a.tenant_id)
    return {"agent": a.key.agent, "name": a.key.name, "tenant": t.name if t else None, "scopes": a.key.scopes or [],
            "is_demo": a.key.is_demo}


@router.get("/pipelines")
def pipelines(a: AgentCtx = Depends(agent_ctx)):
    ps = a.db.scalars(select(Pipeline).where(Pipeline.tenant_id == a.tenant_id, Pipeline.archived.is_(False))
                      .order_by(Pipeline.position)).all()
    return [{"id": str(p.id), "name": p.name, "is_default": p.is_default,
             "stages": [{"id": str(s.id), "name": s.name, "kind": s.kind.value, "position": s.position}
                        for s in p.stages if not s.archived]} for p in ps]


@router.get("/contacts/lookup")
def lookup(email: str | None = None, phone: str | None = None, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        if not email and not phone:
            raise HTTPException(422, "Indique email ou telefone.")
        c = find_contact(a.db, a.tenant_id, email.strip().lower() if email else None, normalize_phone(phone))
        if not c:
            return {"found": False}
        opps = a.db.scalars(select(Opportunity).where(Opportunity.contact_id == c.id)
                            .order_by(Opportunity.created_at.desc()).limit(10)).all()
        return {"found": True, "contact": {"id": str(c.id), "name": c.full_name},
                "opportunities": [_opp_brief(a, o) for o in opps],
                "agent_paused": contact_paused(a.db, a.tenant_id, c.id)}
    return run(a, "contacts.lookup", "contacts:read", {"email": bool(email), "phone": bool(phone)}, fn)


@router.get("/conversations/{conversation_id}")
def conversation_status(conversation_id: str, a: AgentCtx = Depends(agent_ctx)):
    conv = a.db.scalar(select(AgentConversation).where(
        AgentConversation.tenant_id == a.tenant_id, AgentConversation.agent == a.key.agent,
        AgentConversation.conversation_id == conversation_id[:200]))
    if not conv:
        return {"known": False, "paused": False}
    paused = conv.paused or contact_paused(a.db, a.tenant_id, conv.contact_id)
    return {"known": True, "paused": paused, "contact_id": str(conv.contact_id) if conv.contact_id else None,
            "opportunity_id": str(conv.opportunity_id) if conv.opportunity_id else None}


# ---------------------------------------------------------------- Ações


@router.post("/leads", status_code=201)
def create_lead(payload: dict, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        try:
            data = normalize(payload)
        except IngestError as e:
            raise HTTPException(422, str(e)) from None
        if data.get("lead_score") is not None and "score:update" not in (a.key.scopes or []):
            data["lead_score"] = None
            data["qualification"].pop("lead_score", None)
        pipeline = a.db.get(Pipeline, a.key.pipeline_id) if a.key.pipeline_id else None
        if not pipeline or pipeline.archived:
            pipeline = a.db.scalar(select(Pipeline).where(Pipeline.tenant_id == a.tenant_id,
                                                          Pipeline.archived.is_(False))
                                   .order_by(Pipeline.is_default.desc(), Pipeline.position))
        if not pipeline:
            raise HTTPException(422, "A empresa não tem funis ativos.")
        stage = a.db.get(Stage, a.key.stage_id) if a.key.stage_id else None
        if not stage or stage.pipeline_id != pipeline.id or stage.archived:
            stage = next((s for s in pipeline.stages if not s.archived), None)
        owner_id = None
        if a.key.assign_owner_ids:
            owner_id = uuid.UUID(a.key.assign_owner_ids[a.key.round_robin_index % len(a.key.assign_owner_ids)])
            a.key.round_robin_index += 1
        res = ingest_lead(a.db, tenant_id=a.tenant_id, data=data, pipeline=pipeline, stage=stage, channel="chat",
                          agent=a.key.agent, form_name=f"Agente {a.key.name}", owner_id=owner_id,
                          is_demo=a.key.is_demo)
        _register_conv(a, data["qualification"].get("conversation_id"), res.contact_id, res.opportunity_id)
        return {**res.as_dict(), "agent_paused": contact_paused(a.db, a.tenant_id, res.contact_id)}
    return run(a, "leads.create", "leads:create", payload, fn)


class ContactPatch(BaseModel):
    first_name: str | None = Field(default=None, max_length=120)
    last_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=40)
    company_name: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=200)
    postal_code: str | None = Field(default=None, max_length=20)
    sector: str | None = Field(default=None, max_length=120)
    nif: str | None = Field(default=None, max_length=20)


@router.patch("/contacts/{cid}")
def update_contact(cid: uuid.UUID, body: ContactPatch, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        c = _contact(a, cid)
        changes, skipped = {}, []
        for k, v in body.model_dump(exclude_none=True).items():
            v = v.strip()
            if not v:
                continue
            if k in ("phone", "whatsapp"):
                v = normalize_phone(v)
            if k == "email":
                v = v.lower()
            # Identificadores (email/telefone) só são preenchidos se estiverem vazios.
            if k in ("email", "phone") and getattr(c, k):
                if getattr(c, k) != v:
                    skipped.append(k)
                continue
            if k == "company_name":
                if not c.company_id:
                    link_contact(c, find_or_create_company(a.db, a.tenant_id, v, is_demo=c.is_demo))
                    changes[k] = v
                continue
            if getattr(c, k) != v:
                setattr(c, k, v)
                changes[k] = v
        if changes:
            activity(a.db, "updated", tenant_id=a.tenant_id, contact_id=c.id,
                     data={"by_agent": a.key.agent, "fields": list(changes)}, is_demo=c.is_demo)
        return {"id": str(c.id), "updated": list(changes), "skipped": skipped,
                "agent_paused": contact_paused(a.db, a.tenant_id, c.id)}
    return run(a, "contacts.update", "contacts:update", {"contact_id": str(cid), **body.model_dump(exclude_none=True)}, fn)


class QualifyIn(BaseModel):
    qualification: dict
    lead_score: int | None = Field(default=None, ge=0, le=100)


@router.post("/opportunities/{oid}/qualify")
def qualify(oid: uuid.UUID, body: QualifyIn, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        o = _opp(a, oid)
        q = {k: _safe(v) for k, v in body.qualification.items() if k in RAFAEL_KEYS and v not in (None, "")}
        if not q:
            raise HTTPException(422, "Sem campos de qualificação reconhecidos: " + ", ".join(RAFAEL_KEYS))
        score = body.lead_score if body.lead_score is not None else q.pop("lead_score", None)
        if score is not None:
            if "score:update" not in (a.key.scopes or []):
                raise HTTPException(403, "Permissão em falta: score:update")
            try:
                o.lead_score = max(0, min(100, int(float(score))))
                o.score_details = {**(o.score_details or {}), "agent_score": o.lead_score}
            except (TypeError, ValueError):
                raise HTTPException(422, "lead_score inválido (0 a 100).") from None
        o.ai_qualification = {**(o.ai_qualification or {}), **q}
        if q.get("next_action"):
            o.next_action = str(q["next_action"])[:300]
        o.last_interaction_at = datetime.now(UTC)
        o.version += 1
        _register_conv(a, q.get("conversation_id"), o.contact_id, o.id)
        activity(a.db, "agent_qualified", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                 data={"agent": a.key.agent, "fields": list(q), "lead_score": o.lead_score}, is_demo=o.is_demo)
        return _opp_brief(a, o)
    return run(a, "opportunities.qualify", "opportunities:qualify", {"opportunity_id": str(oid), **body.model_dump()}, fn)


class ScoreIn(BaseModel):
    lead_score: int = Field(ge=0, le=100)
    reason: str | None = Field(default=None, max_length=500)


@router.post("/opportunities/{oid}/score")
def score(oid: uuid.UUID, body: ScoreIn, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        o = _opp(a, oid)
        old = o.lead_score
        o.lead_score = body.lead_score
        o.score_details = {**(o.score_details or {}), "agent_score": body.lead_score}
        o.version += 1
        activity(a.db, "agent_scored", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                 data={"agent": a.key.agent, "from": old, "to": body.lead_score, "reason": body.reason},
                 is_demo=o.is_demo)
        return _opp_brief(a, o)
    return run(a, "opportunities.score", "score:update", {"opportunity_id": str(oid), **body.model_dump()}, fn)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


@router.post("/opportunities/{oid}/notes", status_code=201)
def note(oid: uuid.UUID, body: NoteIn, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        o = _opp(a, oid)
        act = activity(a.db, "note", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                       data={"text": body.text, "by_agent": a.key.agent}, is_demo=o.is_demo)
        o.last_interaction_at = datetime.now(UTC)
        a.db.flush()
        return {"id": str(act.id), "opportunity_id": str(o.id)}
    return run(a, "opportunities.note", "notes:create", {"opportunity_id": str(oid), "chars": len(body.text)}, fn)


class MoveIn(BaseModel):
    stage_id: uuid.UUID | None = None
    stage_name: str | None = Field(default=None, max_length=120)
    reason: str | None = Field(default=None, max_length=300)


@router.post("/opportunities/{oid}/move")
def move(oid: uuid.UUID, body: MoveIn, a: AgentCtx = Depends(agent_ctx)):
    from .opportunities import apply_stage_change

    def fn():
        o = _opp(a, oid)
        _ensure_not_paused(a, o.contact_id)
        if body.stage_id:
            target = a.db.get(Stage, body.stage_id)
        elif body.stage_name:
            target = a.db.scalar(select(Stage).where(Stage.pipeline_id == o.pipeline_id, Stage.archived.is_(False),
                                                     func.lower(Stage.name) == body.stage_name.strip().lower()))
        else:
            raise HTTPException(422, "Indique stage_id ou stage_name.")
        if not target or target.pipeline_id != o.pipeline_id or target.archived:
            raise HTTPException(422, "Fase de destino inválida para este funil.")
        if target.kind != StageKind.open:
            raise HTTPException(403, "O agente só pode mover oportunidades para fases abertas (ganho/perda é decisão humana).")
        a.db.refresh(o, with_for_update=True)
        shim = SimpleNamespace(db=a.db, user=SimpleNamespace(id=None, role=Role.client_admin))
        apply_stage_change(shim, o, target, reason=f"{a.key.agent}: {body.reason or 'movido pelo agente'}")
        a.db.flush()
        return _opp_brief(a, o)
    return run(a, "opportunities.move", "opportunities:move", {"opportunity_id": str(oid), **body.model_dump(mode="json")}, fn)


class MeetingRequestIn(BaseModel):
    opportunity_id: uuid.UUID
    preferred_times: list[datetime] = Field(default=[], max_length=5)
    notes: str | None = Field(default=None, max_length=2000)


@router.post("/meeting-requests", status_code=201)
def meeting_request(body: MeetingRequestIn, a: AgentCtx = Depends(agent_ctx)):
    """Não marca a reunião: cria uma tarefa de alta prioridade para o comercial confirmar o agendamento."""
    def fn():
        o = _opp(a, body.opportunity_id)
        c = a.db.get(Contact, o.contact_id)
        times = [t if t.tzinfo else t.replace(tzinfo=UTC) for t in body.preferred_times]
        lines = [f"Pedido de reunião feito pelo agente {a.key.agent}."]
        if times:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo("Europe/Lisbon")
            lines.append("Horários sugeridos: " + "; ".join(t.astimezone(tz).strftime("%d/%m/%Y %H:%M") for t in times))
        if body.notes:
            lines.append(body.notes)
        t = Task(tenant_id=a.tenant_id, title=f"Agendar reunião com {c.full_name if c else 'contacto'}"[:200],
                 description="\n".join(lines), type="chamada", priority="alta",
                 due_at=datetime.now(UTC) + timedelta(hours=4), owner_id=o.owner_id, contact_id=o.contact_id,
                 opportunity_id=o.id, is_demo=o.is_demo)
        a.db.add(t)
        a.db.flush()
        activity(a.db, "meeting_requested", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                 data={"agent": a.key.agent, "task_id": str(t.id), "preferred_times": [x.isoformat() for x in times]},
                 is_demo=o.is_demo)
        return {"task_id": str(t.id), "opportunity_id": str(o.id), "status": "pedido_registado"}
    return run(a, "meetings.request", "meetings:request", body.model_dump(mode="json"), fn)


class AgentTaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    type: str = "tarefa"
    priority: str = "media"
    due_at: datetime | None = None
    opportunity_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None

    @field_validator("type")
    @classmethod
    def _t(cls, v):
        if v not in ("tarefa", "chamada", "email", "lembrete"):
            raise ValueError("Tipo inválido.")
        return v

    @field_validator("priority")
    @classmethod
    def _p(cls, v):
        if v not in ("baixa", "media", "alta"):
            raise ValueError("Prioridade inválida.")
        return v


@router.post("/tasks", status_code=201)
def create_task(body: AgentTaskIn, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        o = _opp(a, body.opportunity_id) if body.opportunity_id else None
        c = _contact(a, body.contact_id) if body.contact_id else (a.db.get(Contact, o.contact_id) if o else None)
        if o and c and o.contact_id != c.id:
            raise HTTPException(422, "A oportunidade não pertence a este contacto.")
        if not c:
            raise HTTPException(422, "Indique opportunity_id ou contact_id.")
        due = body.due_at if (body.due_at is None or body.due_at.tzinfo) else body.due_at.replace(tzinfo=UTC)
        t = Task(tenant_id=a.tenant_id, title=body.title, description=body.description, type=body.type,
                 priority=body.priority, due_at=due, owner_id=o.owner_id if o else None, contact_id=c.id,
                 opportunity_id=o.id if o else None, is_demo=c.is_demo)
        a.db.add(t)
        a.db.flush()
        activity(a.db, "task_created", tenant_id=a.tenant_id, contact_id=c.id, opportunity_id=t.opportunity_id,
                 data={"title": t.title, "task_id": str(t.id), "by_agent": a.key.agent}, is_demo=c.is_demo)
        return {"task_id": str(t.id)}
    return run(a, "tasks.create", "tasks:create", body.model_dump(mode="json"), fn)


class AssignIn(BaseModel):
    owner_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=300)


@router.post("/opportunities/{oid}/assign")
def assign(oid: uuid.UUID, body: AssignIn, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        o = _opp(a, oid)
        _ensure_not_paused(a, o.contact_id)
        if body.owner_id:
            owner_id = body.owner_id
        elif a.key.assign_owner_ids:
            owner_id = uuid.UUID(a.key.assign_owner_ids[a.key.round_robin_index % len(a.key.assign_owner_ids)])
            a.key.round_robin_index += 1
        else:
            raise HTTPException(422, "Indique owner_id ou configure a distribuição de comerciais na chave do agente.")
        u = a.db.get(User, owner_id)
        if not u or u.tenant_id != a.tenant_id or not u.is_active or u.role not in (Role.sales, Role.client_admin):
            raise HTTPException(422, "Comercial inválido para esta empresa.")
        old = o.owner_id
        o.owner_id = u.id
        o.version += 1
        activity(a.db, "agent_assigned", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
                 data={"agent": a.key.agent, "from": str(old) if old else None, "to": str(u.id), "to_name": u.name,
                       "reason": body.reason}, is_demo=o.is_demo)
        return {**_opp_brief(a, o), "owner_name": u.name}
    return run(a, "opportunities.assign", "contacts:assign", {"opportunity_id": str(oid), **body.model_dump(mode="json")}, fn)




# ---------------------------------------------------------------- Caixa de entrada (Fase 6)


def _agent_conv(a: AgentCtx, cid: uuid.UUID) -> Conversation:
    c = a.db.get(Conversation, cid)
    if not c or c.tenant_id != a.tenant_id:
        raise HTTPException(404, "Conversa não encontrada.")
    if c.handled_by != "agent" or (c.agent or "rafael") != a.key.agent:
        raise HTTPException(409, "Esta conversa está a ser tratada por um comercial.")
    if contact_paused(a.db, a.tenant_id, c.contact_id):
        raise HTTPException(409, "Conversa assumida por um comercial: ação do agente suspensa.")
    return c


def _agent_msg(m: Message) -> dict:
    return {"id": str(m.id), "direction": m.direction, "sender": m.sender, "body": m.body,
            "template": m.template, "attachments": [{k: v for k, v in x.items() if k != "document_id"}
                                                    for x in m.attachments or []],
            "status": m.status, "created_at": m.created_at.isoformat() if m.created_at else None}


@router.get("/knowledge/search")
def knowledge_search(q: str = Query(min_length=2, max_length=500), limit: int = Query(5, ge=1, le=10),
                     a: AgentCtx = Depends(agent_ctx)):
    """Pesquisa na base de conhecimento da empresa (RAG) para o agente responder com informação aprovada."""
    from ..services import knowledge, llm, vectorstore

    def fn():
        if not tenant_has(a.db, a.tenant_id, "ia"):
            raise HTTPException(403, "Módulo de IA não contratado.")
        try:
            return {"results": [{"title": h["title"], "text": h["text"], "score": h["score"]}
                                for h in knowledge.search(a.db, a.tenant_id, q, limit)]}
        except (llm.AiUnavailable, vectorstore.VectorError) as e:
            raise HTTPException(503, str(e)) from e
    return run(a, "knowledge.search", "knowledge:read", {"q": q[:200]}, fn)


@router.get("/inbox/conversations")
def agent_conversations(unread_only: bool = True, a: AgentCtx = Depends(agent_ctx)):
    """Conversas transferidas para este agente (com mensagens por ler, por omissão)."""
    def fn():
        q = (select(Conversation, Channel).join(Channel, Channel.id == Conversation.channel_id)
             .where(Conversation.tenant_id == a.tenant_id, Conversation.handled_by == "agent",
                    func.coalesce(Conversation.agent, "rafael") == a.key.agent, Conversation.status != "closed"))
        if unread_only:
            q = q.where(Conversation.unread_count > 0)
        rows = a.db.execute(q.order_by(Conversation.last_message_at.desc()).limit(50)).all()
        return {"conversations": [
            {"id": str(c.id), "channel": ch.kind, "contact_id": str(c.contact_id) if c.contact_id else None,
             "opportunity_id": str(c.opportunity_id) if c.opportunity_id else None, "display_name": c.display_name,
             "unread_count": c.unread_count, "last_preview": c.last_preview,
             "last_message_at": c.last_message_at.isoformat() if c.last_message_at else None,
             "agent_paused": contact_paused(a.db, a.tenant_id, c.contact_id)} for c, ch in rows]}
    return run(a, "inbox.list", "inbox:reply", {"unread_only": unread_only}, fn)


@router.get("/inbox/conversations/{cid}/messages")
def agent_messages(cid: uuid.UUID, a: AgentCtx = Depends(agent_ctx)):
    def fn():
        c = _agent_conv(a, cid)
        rows = a.db.scalars(select(Message).where(Message.conversation_id == c.id, Message.direction != "note")
                            .order_by(Message.created_at.desc()).limit(50)).all()
        ch = a.db.get(Channel, c.channel_id)
        w = inbox_svc.window(ch, c, "agent")
        return {"conversation_id": str(c.id), "channel": ch.kind, "can_reply": w.free_text, "reason": w.reason,
                "messages": [_agent_msg(m) for m in reversed(rows)]}
    return run(a, "inbox.messages", "inbox:reply", {"conversation_id": str(cid)}, fn)


class AgentReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.post("/inbox/conversations/{cid}/messages", status_code=201)
def agent_reply(cid: uuid.UUID, body: AgentReplyIn, a: AgentCtx = Depends(agent_ctx)):
    """Resposta do agente. Segue as mesmas regras (janela de 24 h, opt-out, modo de teste) que as respostas humanas."""
    def fn():
        c = _agent_conv(a, cid)
        try:
            m = inbox_svc.send_message(a.db, c, sender="agent", body=body.body, agent=a.key.agent)
        except inbox_svc.SendError as e:
            raise HTTPException(422, str(e)) from None
        inbox_svc.mark_read(a.db, c)
        return _agent_msg(m)
    return run(a, "inbox.reply", "inbox:reply", {"conversation_id": str(cid), "body": body.body}, fn)


class HandoffIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


@router.post("/inbox/conversations/{cid}/handoff")
def agent_handoff(cid: uuid.UUID, body: HandoffIn, a: AgentCtx = Depends(agent_ctx)):
    """O agente devolve a conversa a um comercial (fica por ler na caixa de entrada)."""
    def fn():
        c = _agent_conv(a, cid)
        c.handled_by, c.status = "human", "open"
        c.unread_count = max(c.unread_count or 0, 1)
        a.db.add(Message(tenant_id=c.tenant_id, conversation_id=c.id, direction="note", sender="agent",
                         status="note", is_demo=c.is_demo,
                         body=f"O agente «{a.key.agent}» transferiu a conversa para um comercial."
                              + (f" Motivo: {body.reason}" if body.reason else "")))
        a.db.flush()
        inbox_svc.refresh_opportunity_unread(a.db, c.opportunity_id)
        return {"conversation_id": str(c.id), "handled_by": "human"}
    return run(a, "inbox.handoff", "inbox:reply", {"conversation_id": str(cid), **body.model_dump()}, fn)
