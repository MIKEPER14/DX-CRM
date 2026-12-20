"""Caixa de entrada omnicanal: conversas, mensagens, notas internas, respostas rápidas e histórico."""
import uuid
from datetime import UTC, date, datetime, time, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError

from ..audit import audit
from ..config import get_settings
from ..deps import Ctx, admin, get_ctx, writer
from ..models import (
    STAFF_ROLES,
    Channel,
    Contact,
    Conversation,
    Message,
    MessageTemplate,
    Opportunity,
    QuickReply,
    Role,
    Stage,
    User,
)
from ..serializers import _iso
from ..services import channel_providers as prov
from ..services import inbox as svc
from ..services.agents import contact_paused, set_paused
from .opportunities import scope_opportunities

router = APIRouter(prefix="/inbox", tags=["Caixa de entrada"])


# ---------------------------------------------------------------- Visibilidade


def visible_conversations(ctx: Ctx, q):
    """Comerciais veem as conversas atribuídas a si, ou sem responsável cujo negócio (se houver) podem ver."""
    if ctx.active_tenant_id:
        q = q.where(Conversation.tenant_id == ctx.active_tenant_id)
    opps = scope_opportunities(ctx, select(Opportunity.id))
    linked_ok = or_(Conversation.opportunity_id.is_(None), Conversation.opportunity_id.in_(opps))
    if ctx.user.role == Role.sales:
        q = q.where(or_(Conversation.assigned_user_id == ctx.user.id,
                        and_(Conversation.assigned_user_id.is_(None), linked_ok)))
    else:
        q = q.where(or_(Conversation.assigned_user_id == ctx.user.id, linked_ok))
    return q


def get_conv(ctx: Ctx, cid: uuid.UUID) -> Conversation:
    c = ctx.db.scalar(visible_conversations(ctx, select(Conversation).where(Conversation.id == cid)))
    if not c:
        raise HTTPException(404, "Conversa não encontrada.")
    return c


def _users(ctx: Ctx) -> dict:
    return {u.id: u.name for u in ctx.db.scalars(select(User)).all()}


def channel_brief(ch: Channel) -> dict:
    return {"id": str(ch.id), "kind": ch.kind, "kind_label": prov.KINDS.get(ch.kind, ch.kind), "name": ch.name,
            "mode": ch.mode, "enabled": ch.enabled, "is_demo": ch.is_demo}


def conv_out(c: Conversation, ch: Channel | None, users: dict, contact: Contact | None = None) -> dict:
    return {
        "id": str(c.id), "tenant_id": str(c.tenant_id), "channel": channel_brief(ch) if ch else None,
        "contact_id": str(c.contact_id) if c.contact_id else None,
        "contact_name": contact.full_name if contact else None,
        "opportunity_id": str(c.opportunity_id) if c.opportunity_id else None,
        "display_name": c.display_name or (contact.full_name if contact else None) or c.external_thread_id,
        "subject": c.subject, "status": c.status,
        "assigned_user_id": str(c.assigned_user_id) if c.assigned_user_id else None,
        "assigned_user_name": users.get(c.assigned_user_id), "handled_by": c.handled_by, "agent": c.agent,
        "unread_count": c.unread_count, "opted_out": c.opted_out, "last_message_at": _iso(c.last_message_at),
        "last_inbound_at": _iso(c.last_inbound_at), "last_preview": c.last_preview, "is_demo": c.is_demo,
        "created_at": _iso(c.created_at),
    }


def message_out(m: Message, users: dict) -> dict:
    return {
        "id": str(m.id), "conversation_id": str(m.conversation_id), "direction": m.direction, "sender": m.sender,
        "user_name": users.get(m.user_id), "body": m.body, "template": m.template, "attachments": m.attachments or [],
        "status": m.status, "error": m.error, "is_demo": m.is_demo, "created_at": _iso(m.created_at),
    }


def window_out(ch: Channel, c: Conversation) -> dict:
    w = svc.window(ch, c, "user")
    deadline = None
    if c.last_inbound_at and ch.kind in ("whatsapp", "messenger", "instagram"):
        deadline = _iso(c.last_inbound_at + svc.WINDOW)
    return {"free_text": w.free_text, "template_only": w.template_only, "tag": w.tag, "reason": w.reason,
            "free_until": deadline}


def mode_note(ch: Channel, c: Conversation) -> str | None:
    if ch.kind == "webchat":
        return "As respostas aparecem no chat do website do visitante."
    if ch.is_demo or c.is_demo:
        return "Conversa de DEMONSTRAÇÃO: as respostas ficam só registadas no CRM."
    if ch.mode != "live":
        return "Canal em modo de teste: as respostas ficam registadas no CRM e não são enviadas."
    return None


# ---------------------------------------------------------------- Conversas


@router.get("/conversations")
def list_conversations(
    kind: str | None = None, channel_id: uuid.UUID | None = None, status: str | None = None,
    assigned: str | None = Query(default=None, pattern="^(me|none|all)$"), unread: bool = False,
    q: str | None = None, contact_id: uuid.UUID | None = None, opportunity_id: uuid.UUID | None = None,
    handled_by: str | None = Query(default=None, pattern="^(human|agent)$"),
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    ctx: Ctx = Depends(get_ctx),
):
    base = visible_conversations(ctx, select(Conversation).join(Channel, Channel.id == Conversation.channel_id))
    if kind:
        base = base.where(Channel.kind == kind)
    if channel_id:
        base = base.where(Conversation.channel_id == channel_id)
    if status:
        base = base.where(Conversation.status == status)
    if assigned == "me":
        base = base.where(Conversation.assigned_user_id == ctx.user.id)
    elif assigned == "none":
        base = base.where(Conversation.assigned_user_id.is_(None))
    if unread:
        base = base.where(Conversation.unread_count > 0)
    if contact_id:
        base = base.where(Conversation.contact_id == contact_id)
    if opportunity_id:
        base = base.where(Conversation.opportunity_id == opportunity_id)
    if handled_by:
        base = base.where(Conversation.handled_by == handled_by)
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        msg_hit = select(Message.conversation_id).where(Message.body.ilike(like))
        base = base.outerjoin(Contact, Contact.id == Conversation.contact_id).where(or_(
            Conversation.display_name.ilike(like), Conversation.subject.ilike(like),
            Conversation.external_thread_id.ilike(like), Contact.email.ilike(like), Contact.phone.ilike(like),
            (Contact.first_name + " " + Contact.last_name).ilike(like), Conversation.id.in_(msg_hit)))
    total = ctx.db.scalar(select(func.count()).select_from(base.subquery()))
    rows = ctx.db.scalars(base.order_by(Conversation.last_message_at.desc().nullslast(), Conversation.created_at.desc())
                          .limit(limit).offset(offset)).all()
    users = _users(ctx)
    chans = {c.id: c for c in ctx.db.scalars(select(Channel).where(
        Channel.id.in_({r.channel_id for r in rows}))).all()} if rows else {}
    contacts = {c.id: c for c in ctx.db.scalars(select(Contact).where(
        Contact.id.in_({r.contact_id for r in rows if r.contact_id}))).all()} if rows else {}
    return {"total": total, "items": [conv_out(r, chans.get(r.channel_id), users, contacts.get(r.contact_id))
                                      for r in rows]}


@router.get("/counts")
def counts(ctx: Ctx = Depends(get_ctx)):
    base = visible_conversations(ctx, select(Conversation).join(Channel, Channel.id == Conversation.channel_id)
                                 .where(Conversation.status != "closed"))
    sub = base.subquery()
    by_kind = {}
    for kind, n, unread in ctx.db.execute(
            select(Channel.kind, func.count(), func.coalesce(func.sum(sub.c.unread_count), 0))
            .select_from(sub).join(Channel, Channel.id == sub.c.channel_id).group_by(Channel.kind)).all():
        by_kind[kind] = {"open": n, "unread": int(unread)}
    unread_total = sum(v["unread"] for v in by_kind.values())
    mine = ctx.db.scalar(select(func.count()).select_from(sub).where(sub.c.assigned_user_id == ctx.user.id))
    none = ctx.db.scalar(select(func.count()).select_from(sub).where(sub.c.assigned_user_id.is_(None)))
    return {"by_kind": by_kind, "unread": unread_total, "mine": mine, "unassigned": none}


@router.get("/channels")
def inbox_channels(ctx: Ctx = Depends(get_ctx)):
    """Canais ativos (para filtros e para iniciar conversas). A configuração fica na página Canais."""
    q = select(Channel).where(Channel.enabled.is_(True)).order_by(Channel.kind, Channel.name)
    if ctx.active_tenant_id:
        q = q.where(Channel.tenant_id == ctx.active_tenant_id)
    return [channel_brief(c) for c in ctx.db.scalars(q).all()]


def _templates(ctx: Ctx, ch: Channel) -> list[dict]:
    if ch.kind != "whatsapp":
        return []
    rows = ctx.db.scalars(select(MessageTemplate).where(MessageTemplate.channel_id == ch.id)
                          .order_by(MessageTemplate.name)).all()
    return [{"name": t.name, "language": t.language, "category": t.category, "status": t.status,
             "params": svc.template_params_count(t),
             "text": next((c.get("text") for c in t.components or [] if c.get("type") == "BODY"), None)}
            for t in rows]


@router.get("/conversations/{cid}")
def get_conversation(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    c = get_conv(ctx, cid)
    ch = ctx.db.get(Channel, c.channel_id)
    users = _users(ctx)
    contact = ctx.db.get(Contact, c.contact_id) if c.contact_id else None
    opp = None
    if c.opportunity_id:
        o = ctx.db.scalar(scope_opportunities(ctx, select(Opportunity).where(Opportunity.id == c.opportunity_id)))
        if o:
            st = ctx.db.get(Stage, o.stage_id)
            opp = {"id": str(o.id), "title": o.title, "value": float(o.value or 0), "status": o.status.value,
                   "stage": st.name if st else None, "stage_color": st.color if st else None,
                   "pipeline_id": str(o.pipeline_id), "owner_name": users.get(o.owner_id), "tags": o.tags or [],
                   "lead_score": o.lead_score, "source": o.source}
    msgs = ctx.db.scalars(select(Message).where(Message.conversation_id == c.id)
                          .order_by(Message.created_at.desc()).limit(300)).all()
    history = []
    if contact:
        others = ctx.db.scalars(visible_conversations(ctx, select(Conversation).where(
            Conversation.contact_id == contact.id, Conversation.id != c.id))
            .order_by(Conversation.last_message_at.desc().nullslast()).limit(10)).all()
        chans = {x.id: x for x in ctx.db.scalars(select(Channel).where(
            Channel.id.in_({o.channel_id for o in others}))).all()} if others else {}
        history = [conv_out(o, chans.get(o.channel_id), users, contact) for o in others]
    return {
        **conv_out(c, ch, users, contact),
        "messages": [message_out(m, users) for m in reversed(msgs)],
        "contact": ({"id": str(contact.id), "full_name": contact.full_name, "email": contact.email,
                     "phone": contact.phone, "whatsapp": contact.whatsapp, "company_name": contact.company_name,
                     "tags": contact.tags or [], "consent_marketing": contact.consent_marketing,
                     "first_source": contact.first_source, "is_demo": contact.is_demo} if contact else None),
        "opportunity": opp,
        "other_conversations": history,
        "window": window_out(ch, c),
        "mode_note": mode_note(ch, c),
        "templates": _templates(ctx, ch),
        "attachments_supported": ch.kind in ("whatsapp", "email", "webchat", "messenger", "instagram"),
        "agent_paused": contact_paused(ctx.db, c.tenant_id, c.contact_id),
    }


@router.post("/conversations/{cid}/read")
def read(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    c = get_conv(ctx, cid)
    svc.mark_read(ctx.db, c)
    return {"ok": True}


class ConvPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(open|pending|closed)$")
    assigned_user_id: str | None = None  # "" = sem responsável
    opportunity_id: str | None = None  # "" = desassociar
    handled_by: str | None = Field(default=None, pattern="^(human|agent)$")
    agent: str | None = Field(default=None, max_length=40)


@router.patch("/conversations/{cid}")
def patch_conversation(cid: uuid.UUID, body: ConvPatch, ctx: Ctx = Depends(writer)):
    c = get_conv(ctx, cid)
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and body.status:
        c.status = body.status
    if "assigned_user_id" in changes:
        if not body.assigned_user_id:
            c.assigned_user_id = None
        else:
            u = ctx.db.get(User, uuid.UUID(body.assigned_user_id))
            if not u or not u.is_active or (u.tenant_id != c.tenant_id and u.role not in STAFF_ROLES):
                raise HTTPException(422, "Utilizador inválido para esta empresa.")
            if ctx.user.role == Role.sales and u.id != ctx.user.id:
                raise HTTPException(403, "Os comerciais só podem atribuir conversas a si próprios.")
            c.assigned_user_id = u.id
    if "opportunity_id" in changes:
        if not body.opportunity_id:
            old = c.opportunity_id
            c.opportunity_id = None
            ctx.db.flush()
            svc.refresh_opportunity_unread(ctx.db, old)
        else:
            o = ctx.db.scalar(scope_opportunities(ctx, select(Opportunity).where(
                Opportunity.id == uuid.UUID(body.opportunity_id))))
            if not o or o.tenant_id != c.tenant_id:
                raise HTTPException(404, "Oportunidade não encontrada.")
            if c.contact_id and o.contact_id != c.contact_id:
                raise HTTPException(422, "A oportunidade pertence a outro contacto.")
            old = c.opportunity_id
            c.opportunity_id, c.contact_id = o.id, o.contact_id
            ctx.db.flush()
            svc.refresh_opportunity_unread(ctx.db, old)
            svc.refresh_opportunity_unread(ctx.db, o.id)
    if "handled_by" in changes and body.handled_by:
        if body.handled_by == "agent":
            c.agent = (body.agent or c.agent or "rafael").strip().lower()[:40]
        c.handled_by = body.handled_by
        if c.contact_id:
            # Assumir a conversa suspende o agente (API do Rafael); devolvê-la retoma-o.
            set_paused(ctx.db, c.tenant_id, c.contact_id, body.handled_by == "human", ctx.user.id, c.is_demo)
        ctx.db.add(Message(tenant_id=c.tenant_id, conversation_id=c.id, direction="note", sender="system",
                           user_id=ctx.user.id, status="note", is_demo=c.is_demo,
                           body=(f"Conversa transferida para o agente virtual «{c.agent}»."
                                 if body.handled_by == "agent" else "Conversa assumida por um comercial.")))
    audit(ctx.db, "conversation.update", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="conversation",
          entity_id=str(c.id), data={k: v for k, v in changes.items()})
    ctx.db.flush()
    return get_conversation(cid, ctx)


class MessageIn(BaseModel):
    kind: str = Field(default="message", pattern="^(message|note)$")
    body: str | None = Field(default=None, max_length=4096)
    template: dict | None = None
    attachment_ids: list[str] = Field(default_factory=list, max_length=5)


@router.post("/conversations/{cid}/messages", status_code=201)
def post_message(cid: uuid.UUID, body: MessageIn, ctx: Ctx = Depends(writer)):
    c = get_conv(ctx, cid)
    try:
        if body.kind == "note":
            m = svc.add_note(ctx.db, c, ctx.user, body.body or "")
        else:
            m = svc.send_message(ctx.db, c, sender="user", user=ctx.user, body=body.body, template=body.template,
                                 attachment_ids=body.attachment_ids)
    except svc.SendError as e:
        raise HTTPException(422, str(e)) from None
    return message_out(m, _users(ctx))


@router.post("/attachments", status_code=201)
async def upload_attachment(conversation_id: uuid.UUID = Form(...), file: UploadFile = File(...),
                            ctx: Ctx = Depends(writer)):
    c = get_conv(ctx, conversation_id)
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Ficheiro demasiado grande (máximo {get_settings().max_upload_mb} MB).")
    saved = svc.save_attachment(ctx.db, c, file.filename or "ficheiro", data, ctx.user.id)
    if not saved:
        raise HTTPException(422, "Tipo de ficheiro não permitido.")
    return saved


class StartIn(BaseModel):
    channel_id: uuid.UUID
    contact_id: uuid.UUID


@router.post("/conversations", status_code=201)
def start(body: StartIn, ctx: Ctx = Depends(writer)):
    from .leads import _get_contact

    contact = _get_contact(ctx, body.contact_id)
    ch = ctx.db.get(Channel, body.channel_id)
    if not ch or ch.tenant_id != contact.tenant_id or not ch.enabled:
        raise HTTPException(404, "Canal não encontrado.")
    try:
        c = svc.start_conversation(ctx.db, ch, contact)
    except svc.SendError as e:
        raise HTTPException(422, str(e)) from None
    if not c.assigned_user_id:
        c.assigned_user_id = ctx.user.id
    return {"id": str(c.id)}


# ---------------------------------------------------------------- Histórico de comunicações


@router.get("/messages")
def history(
    kind: str | None = None, direction: str | None = Query(default=None, pattern="^(in|out|note)$"),
    contact_id: uuid.UUID | None = None, q: str | None = None, date_from: date | None = None,
    date_to: date | None = None, limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0),
    ctx: Ctx = Depends(get_ctx),
):
    convs = visible_conversations(ctx, select(Conversation.id))
    base = (select(Message, Conversation, Channel)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .join(Channel, Channel.id == Conversation.channel_id)
            .where(Message.conversation_id.in_(convs), Message.sender != "system"))
    if kind:
        base = base.where(Channel.kind == kind)
    if direction:
        base = base.where(Message.direction == direction)
    if contact_id:
        base = base.where(Conversation.contact_id == contact_id)
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        base = base.where(or_(Message.body.ilike(like), Conversation.display_name.ilike(like)))
    if date_from:
        base = base.where(Message.created_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to:
        base = base.where(Message.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC))
    total = ctx.db.scalar(select(func.count()).select_from(base.with_only_columns(Message.id).subquery()))
    rows = ctx.db.execute(base.order_by(Message.created_at.desc()).limit(limit).offset(offset)).all()
    users = _users(ctx)
    return {"total": total, "items": [
        {**message_out(m, users), "channel": channel_brief(ch), "display_name": c.display_name,
         "contact_id": str(c.contact_id) if c.contact_id else None} for m, c, ch in rows]}


# ---------------------------------------------------------------- Respostas rápidas


class QuickReplyIn(BaseModel):
    shortcut: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_\-]+$")
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=4000)


def qr_out(r: QuickReply) -> dict:
    return {"id": str(r.id), "shortcut": r.shortcut, "title": r.title, "body": r.body}


@router.get("/quick-replies")
def list_quick_replies(ctx: Ctx = Depends(get_ctx)):
    q = select(QuickReply).order_by(QuickReply.shortcut)
    if ctx.active_tenant_id:
        q = q.where(QuickReply.tenant_id == ctx.active_tenant_id)
    return [qr_out(r) for r in ctx.db.scalars(q).all()]


@router.post("/quick-replies", status_code=201)
def create_quick_reply(body: QuickReplyIn, ctx: Ctx = Depends(admin)):
    r = QuickReply(tenant_id=ctx.require_tenant(), **body.model_dump())
    ctx.db.add(r)
    try:
        with ctx.db.begin_nested():
            ctx.db.flush()
    except IntegrityError:
        raise HTTPException(409, "Já existe uma resposta rápida com este atalho.") from None
    return qr_out(r)


@router.put("/quick-replies/{rid}")
def update_quick_reply(rid: uuid.UUID, body: QuickReplyIn, ctx: Ctx = Depends(admin)):
    r = ctx.db.get(QuickReply, rid)
    if not r or (ctx.active_tenant_id and r.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Resposta rápida não encontrada.")
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    try:
        with ctx.db.begin_nested():
            ctx.db.flush()
    except IntegrityError:
        raise HTTPException(409, "Já existe uma resposta rápida com este atalho.") from None
    return qr_out(r)


@router.delete("/quick-replies/{rid}", status_code=204)
def delete_quick_reply(rid: uuid.UUID, ctx: Ctx = Depends(admin)):
    r = ctx.db.get(QuickReply, rid)
    if not r or (ctx.active_tenant_id and r.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Resposta rápida não encontrada.")
    ctx.db.delete(r)
