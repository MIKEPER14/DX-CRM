"""Inteligência Artificial local: estado, configuração, assistente de dados, sugestões e insights."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import ratelimit
from ..audit import audit
from ..deps import Ctx, admin, get_ctx, writer
from ..models import AiConversation, AiInsight, AiMessage, AiSettings, AiSuggestion, Tenant
from ..services import ai_generate as gen
from ..services import ai_tools, assistant, insights, llm, vectorstore

router = APIRouter(prefix="/ai", tags=["Inteligência Artificial"])


def _limit(ctx: Ctx, n: int = 20) -> None:
    if not ratelimit.hit(f"ai:{ctx.user.id}", n, 60):
        raise HTTPException(429, "Demasiados pedidos à IA num minuto. Aguarde um pouco.")


def _unavailable(e: llm.AiUnavailable) -> HTTPException:
    return HTTPException(503, str(e))


# ---------------------------------------------------------------- Estado e configuração


@router.get("/status")
def status(ctx: Ctx = Depends(get_ctx)):
    st = llm.status()
    st["vector_store"] = vectorstore.healthy()
    if ctx.active_tenant_id:
        s = llm.tenant_settings(ctx.db, ctx.active_tenant_id)
        st["tenant"] = {"enabled": s.enabled, "allow_external": s.allow_external}
    return st


class SettingsIn(BaseModel):
    enabled: bool
    allow_external: bool = False


@router.put("/settings")
def save_settings(body: SettingsIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    s = ctx.db.get(AiSettings, tid)
    if not s:
        s = AiSettings(tenant_id=tid, scoring={})
        ctx.db.add(s)
    changed = {"enabled": body.enabled, "allow_external": body.allow_external}
    s.enabled, s.allow_external, s.updated_by = body.enabled, body.allow_external, ctx.user.id
    audit(ctx.db, "ai_settings_updated", user_id=ctx.user.id, tenant_id=tid, entity="ai_settings", data=changed)
    return changed


# ---------------------------------------------------------------- Ferramentas (consultas pré-definidas)


@router.get("/tools")
def tools(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return {"tools": [{"name": t.name, "label": t.label, "description": t.description, "example": t.example,
                       "parameters": t.args.model_json_schema()} for t in ai_tools.TOOLS.values()],
            "quick_questions": ai_tools.QUICK_QUESTIONS}


class ToolIn(BaseModel):
    args: dict = Field(default_factory=dict)


@router.post("/tools/{name}")
def run_tool(name: str, body: ToolIn, ctx: Ctx = Depends(get_ctx)):
    """Executa uma consulta pré-definida diretamente (funciona mesmo sem o modelo de IA)."""
    ctx.require_tenant()
    _limit(ctx, 60)
    try:
        return ai_tools.run(ctx, name, body.args)
    except ai_tools.ToolError as e:
        raise HTTPException(422, str(e)) from e
    except llm.AiUnavailable as e:
        raise _unavailable(e) from e


# ---------------------------------------------------------------- Conversas do assistente


def _conv_out(c: AiConversation) -> dict:
    return {"id": str(c.id), "title": c.title, "created_at": c.created_at.isoformat() if c.created_at else None,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None, "is_demo": c.is_demo}


@router.get("/conversations")
def conversations(ctx: Ctx = Depends(get_ctx)):
    q = select(AiConversation).where(AiConversation.user_id == ctx.user.id)
    if ctx.active_tenant_id:
        q = q.where(AiConversation.tenant_id == ctx.active_tenant_id)
    return [_conv_out(c) for c in ctx.db.scalars(q.order_by(AiConversation.updated_at.desc()).limit(50)).all()]


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)


@router.post("/conversations", status_code=201)
def new_conversation(body: AskIn, ctx: Ctx = Depends(get_ctx)):
    _limit(ctx)
    conv = assistant.new_conversation(ctx, "Nova conversa")
    msgs = assistant.ask(ctx, conv, body.question.strip())
    return {"conversation": _conv_out(conv), "messages": [assistant.message_out(m) for m in msgs]}


@router.get("/conversations/{cid}")
def get_conversation(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    conv = assistant.get_conversation(ctx, cid)
    msgs = ctx.db.scalars(select(AiMessage).where(AiMessage.conversation_id == conv.id)
                          .order_by(AiMessage.created_at, AiMessage.id)).all()
    return {"conversation": _conv_out(conv), "messages": [assistant.message_out(m) for m in msgs]}


@router.post("/conversations/{cid}/ask")
def ask(cid: uuid.UUID, body: AskIn, ctx: Ctx = Depends(get_ctx)):
    _limit(ctx)
    conv = assistant.get_conversation(ctx, cid)
    if ctx.active_tenant_id and conv.tenant_id != ctx.active_tenant_id:
        raise HTTPException(409, "Esta conversa pertence a outra empresa. Mude de empresa ou inicie uma conversa nova.")
    msgs = assistant.ask(ctx, conv, body.question.strip())
    return {"conversation": _conv_out(conv), "messages": [assistant.message_out(m) for m in msgs]}


@router.delete("/conversations/{cid}")
def delete_conversation(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    conv = assistant.get_conversation(ctx, cid)
    ctx.db.delete(conv)
    return {"ok": True}


# ---------------------------------------------------------------- Sugestões (aprovação humana)


class FollowupIn(BaseModel):
    opportunity_id: uuid.UUID | None = None


class ReplyIn(BaseModel):
    tone: str = Field("cordial", pattern="^(cordial|formal|caloroso)$")


def _gen(ctx: Ctx, fn, *args):
    _limit(ctx, 10)
    try:
        return gen.suggestion_out(fn(ctx, *args))
    except llm.AiUnavailable as e:
        raise _unavailable(e) from e


@router.post("/contacts/{cid}/summary", status_code=201)
def contact_summary(cid: uuid.UUID, ctx: Ctx = Depends(writer)):
    return _gen(ctx, gen.contact_summary, cid)


@router.post("/contacts/{cid}/followup", status_code=201)
def followup(cid: uuid.UUID, body: FollowupIn, ctx: Ctx = Depends(writer)):
    return _gen(ctx, gen.followup, cid, body.opportunity_id)


@router.post("/meetings/{mid}/summary", status_code=201)
def meeting_summary(mid: uuid.UUID, ctx: Ctx = Depends(writer)):
    return _gen(ctx, gen.meeting_summary, mid)


@router.post("/reviews/{rid}/reply", status_code=201)
def review_reply(rid: uuid.UUID, body: ReplyIn, ctx: Ctx = Depends(writer)):
    return _gen(ctx, gen.review_reply, rid, body.tone)


@router.get("/seo/findings")
def seo_findings(ctx: Ctx = Depends(get_ctx)):
    return gen.seo_findings(ctx) or {"empty": True}


@router.post("/seo", status_code=201)
def seo(ctx: Ctx = Depends(writer)):
    return _gen(ctx, gen.seo)


@router.get("/suggestions")
def suggestions(kind: str | None = None, contact_id: uuid.UUID | None = None, meeting_id: uuid.UUID | None = None,
                review_id: uuid.UUID | None = None, ctx: Ctx = Depends(get_ctx)):
    return [gen.suggestion_out(s) for s in gen.list_for(ctx, kind=kind, contact_id=contact_id, meeting_id=meeting_id,
                                                        review_id=review_id)]


class ApplyIn(BaseModel):
    action: str = Field(pattern="^(reject|save_notes|create_task|save_meeting|create_tasks|approve|publish)$")
    content: str | None = Field(default=None, max_length=8000)


@router.post("/suggestions/{sid}/apply")
def apply(sid: uuid.UUID, body: ApplyIn, ctx: Ctx = Depends(writer)):
    s = ctx.db.get(AiSuggestion, sid)
    if not s or (ctx.active_tenant_id and s.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Sugestão não encontrada.")
    res = gen.apply(ctx, s, body.action, body.content)
    return {"suggestion": gen.suggestion_out(s), **res}


# ---------------------------------------------------------------- Insights


def _insight_out(i: AiInsight) -> dict:
    return {"id": str(i.id), "kind": i.kind, "severity": i.severity, "title": i.title, "body": i.body,
            "data": i.data, "source": i.source, "link": i.link, "status": i.status, "model": i.model,
            "created_at": i.created_at.isoformat() if i.created_at else None, "is_demo": i.is_demo}


@router.get("/insights")
def list_insights(status: str | None = Query(None, pattern="^(new|read|dismissed|active)$"),
                  ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    q = select(AiInsight).where(AiInsight.tenant_id == tid)
    if status == "active":
        q = q.where(AiInsight.status != "dismissed")
    elif status:
        q = q.where(AiInsight.status == status)
    return [_insight_out(i) for i in ctx.db.scalars(q.order_by(AiInsight.created_at.desc()).limit(100)).all()]


@router.post("/insights/generate")
def generate_insights(ctx: Ctx = Depends(writer)):
    tid = ctx.require_tenant()
    _limit(ctx, 5)
    t = ctx.db.get(Tenant, tid)
    res = insights.generate(ctx.db, tid)
    audit(ctx.db, "ai_insights_generated", user_id=ctx.user.id, tenant_id=tid, data=res)
    return {**res, "tenant": t.name if t else None}


class InsightStatusIn(BaseModel):
    status: str = Field(pattern="^(new|read|dismissed)$")


@router.post("/insights/{iid}/status")
def insight_status(iid: uuid.UUID, body: InsightStatusIn, ctx: Ctx = Depends(get_ctx)):
    i = ctx.db.get(AiInsight, iid)
    if not i or (ctx.active_tenant_id and i.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Insight não encontrado.")
    i.status = body.status
    return _insight_out(i)
