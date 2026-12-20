"""Caixa de entrada omnicanal: conversas, mensagens recebidas e respostas.

Regras de envio (aplicadas aqui, para pessoas e agentes):
- Canal em modo de teste: a resposta fica registada com o estado «test» e NUNCA é enviada à plataforma.
- WhatsApp: texto livre só até 24 h depois da última mensagem do contacto; depois, só modelos aprovados.
- Messenger/Instagram: resposta normal até 24 h; entre 24 h e 7 dias só uma pessoa pode responder (etiqueta
  HUMAN_AGENT); depois de 7 dias não é possível responder.
- Contactos que pediram para não ser contactados (opt-out) não recebem mensagens.
- Modelos de marketing exigem consentimento de marketing do contacto.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import activity
from ..config import get_settings
from ..models import (
    Channel,
    Contact,
    Conversation,
    Document,
    Message,
    MessageTemplate,
    Opportunity,
    OppStatus,
    Pipeline,
    Stage,
    StageKind,
    User,
)
from . import channel_providers as prov
from . import storage
from .ingest import find_contact, ingest_lead, normalize_phone
from .platform_http import PlatformError

WINDOW = timedelta(hours=24)
HUMAN_AGENT_WINDOW = timedelta(days=7)
OPT_OUT_WORDS = {"stop", "parar", "cancelar", "sair", "unsubscribe", "remover"}
CHANNEL_FOR_LEAD = {"whatsapp": "whatsapp", "messenger": "messenger", "instagram": "instagram", "email": "email",
                    "webchat": "chat"}
DEFAULT_SOURCE = {"whatsapp": "direto", "messenger": "meta_organico", "instagram": "meta_organico",
                  "email": "direto", "webchat": "direto"}


class SendError(ValueError):
    pass


# ---------------------------------------------------------------- Conversas e receção


def _split_name(name: str | None) -> tuple[str, str]:
    parts = (name or "").strip().split()
    if not parts:
        return "", ""
    return parts[0][:120], " ".join(parts[1:])[:120]


def _default_entry(db: Session, ch: Channel) -> tuple[Pipeline, Stage] | None:
    cfg = ch.config or {}
    p = db.get(Pipeline, uuid.UUID(cfg["pipeline_id"])) if cfg.get("pipeline_id") else None
    if p is None or p.tenant_id != ch.tenant_id:
        p = db.scalar(select(Pipeline).where(Pipeline.tenant_id == ch.tenant_id, Pipeline.archived.is_(False))
                      .order_by(Pipeline.is_default.desc(), Pipeline.created_at))
    if p is None:
        return None
    st = db.get(Stage, uuid.UUID(cfg["stage_id"])) if cfg.get("stage_id") else None
    if st is None or st.pipeline_id != p.id:
        st = db.scalar(select(Stage).where(Stage.pipeline_id == p.id, Stage.kind == StageKind.open)
                       .order_by(Stage.position))
    return (p, st) if st else None


def create_leads(ch: Channel) -> bool:
    return bool((ch.config or {}).get("create_leads", ch.kind != "email"))


def get_conversation(db: Session, ch: Channel, thread_id: str, *, display_name: str | None = None,
                     email: str | None = None, phone: str | None = None, source: str | None = None,
                     at: datetime | None = None, message: str | None = None, consent: bool | None = None,
                     extra: dict | None = None) -> tuple[Conversation, bool]:
    """Encontra ou cria a conversa e liga-a ao contacto (criando contacto, lead e oportunidade se necessário)."""
    conv = db.scalar(select(Conversation).where(Conversation.channel_id == ch.id,
                                                Conversation.external_thread_id == thread_id[:320]))
    created = conv is None
    if conv is None:
        conv = Conversation(tenant_id=ch.tenant_id, channel_id=ch.id, external_thread_id=thread_id[:320],
                            is_demo=ch.is_demo)
        db.add(conv)
    if display_name and not conv.display_name:
        conv.display_name = display_name[:200]
    elif not conv.display_name and (email or phone):
        conv.display_name = (email or phone)[:200]
    if conv.contact_id is None and (created or email or phone):
        _link_contact(db, ch, conv, display_name=display_name, email=email, phone=phone, source=source, at=at,
                      message=message, consent=consent, extra=extra)
    db.flush()
    return conv, created


def _link_contact(db: Session, ch: Channel, conv: Conversation, *, display_name, email, phone, source, at, message,
                  consent, extra=None) -> None:
    contact = find_contact(db, ch.tenant_id, (email or "").lower() or None, phone)
    # No chat do website só se cria a lead quando o visitante deixa email ou telefone.
    identified = ch.kind != "webchat" or bool(email or phone)
    if contact is None and create_leads(ch) and identified:
        entry = _default_entry(db, ch)
        if entry:
            first, last = _split_name(display_name)
            data = {"first_name": first, "last_name": last, "email": (email or "").lower() or None, "phone": phone,
                    "message": (message or "")[:2000] or None, "attribution": {}, **(extra or {}),
                    **({"consent": consent} if consent is not None else {})}
            res = ingest_lead(db, tenant_id=ch.tenant_id, data=data, pipeline=entry[0], stage=entry[1],
                              source=source or DEFAULT_SOURCE.get(ch.kind), channel=CHANNEL_FOR_LEAD[ch.kind],
                              form_name=ch.name, is_demo=ch.is_demo, received_at=at)
            contact = db.get(Contact, res.contact_id)
            conv.opportunity_id = res.opportunity_id
    if contact is None:
        return
    conv.contact_id = contact.id
    if ch.kind == "whatsapp" and phone and not contact.whatsapp:
        contact.whatsapp = phone
    if conv.opportunity_id is None:
        conv.opportunity_id = db.scalar(select(Opportunity.id).where(
            Opportunity.contact_id == contact.id, Opportunity.status == OppStatus.open)
            .order_by(Opportunity.created_at.desc()))
    if conv.opportunity_id and not conv.assigned_user_id:
        conv.assigned_user_id = db.scalar(select(Opportunity.owner_id).where(Opportunity.id == conv.opportunity_id))


def refresh_opportunity_unread(db: Session, opportunity_id) -> None:
    if not opportunity_id:
        return
    o = db.get(Opportunity, opportunity_id)
    if o:
        o.unread_messages = int(db.scalar(select(func.coalesce(func.sum(Conversation.unread_count), 0)).where(
            Conversation.opportunity_id == opportunity_id)) or 0)


def _preview(m: Message) -> str:
    if m.template:
        return f"[Modelo] {m.template.get('name')}"
    if m.body:
        return m.body[:300]
    return "[Anexo]" if m.attachments else ""


def save_attachment(db: Session, conv: Conversation, filename: str, data: bytes, user_id=None) -> dict | None:
    """Guarda um anexo como documento do contacto (validação por conteúdo). Devolve None se não for permitido."""
    try:
        name, ctype = storage.validate(filename, data)
    except storage.StorageError:
        return None
    key, digest = storage.save(conv.tenant_id, data)
    d = Document(tenant_id=conv.tenant_id, contact_id=conv.contact_id, opportunity_id=conv.opportunity_id,
                 filename=name, content_type=ctype, size=len(data), sha256=digest, storage_key=key,
                 category="Anexo de conversa", uploaded_by=user_id, is_demo=conv.is_demo)
    db.add(d)
    db.flush()
    return {"document_id": str(d.id), "filename": name, "content_type": ctype, "size": len(data)}


def record_inbound(db: Session, ch: Channel, thread_id: str, *, external_id: str | None, body: str | None,
                   at: datetime | None = None, display_name: str | None = None, email: str | None = None,
                   phone: str | None = None, attachments: list[dict] | None = None,
                   raw_attachments: list[tuple[str, bytes]] | None = None, source: str | None = None,
                   subject: str | None = None, consent: bool | None = None,
                   extra: dict | None = None) -> Message | None:
    """Regista uma mensagem recebida (idempotente pelo ID externo). Devolve None se já existia."""
    at = at or datetime.now(UTC)
    conv, _ = get_conversation(db, ch, thread_id, display_name=display_name, email=email, phone=phone,
                               source=source, at=at, message=body, consent=consent, extra=extra)
    if external_id and db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
                                                          Message.external_id == external_id[:300])):
        return None
    atts = list(attachments or [])
    for name, data in raw_attachments or []:
        saved = save_attachment(db, conv, name, data)
        atts.append(saved or {"filename": name, "unsupported": True,
                              "note": "Tipo de ficheiro não permitido; não foi guardado."})
    m = Message(tenant_id=ch.tenant_id, conversation_id=conv.id, direction="in", sender="contact",
                body=(body or "")[:20000] or None, attachments=atts, external_id=(external_id or "")[:300] or None,
                status="received", is_demo=ch.is_demo)
    m.created_at = at
    db.add(m)
    if subject and not conv.subject:
        conv.subject = subject[:300]
    conv.unread_count = (conv.unread_count or 0) + 1
    conv.last_message_at = at
    conv.last_inbound_at = at
    conv.last_preview = _preview(m)
    if conv.status == "closed":
        conv.status = "open"
    # Pedido de exclusão no WhatsApp (ex.: «STOP», «PARAR»)
    if ch.kind == "whatsapp" and body and body.strip().lower() in OPT_OUT_WORDS:
        conv.opted_out = True
        if conv.contact_id and (c := db.get(Contact, conv.contact_id)):
            c.consent_marketing = False
            c.consent_at = at
    db.flush()
    if conv.opportunity_id:
        o = db.get(Opportunity, conv.opportunity_id)
        if o:
            o.last_interaction_at = at
    refresh_opportunity_unread(db, conv.opportunity_id)
    if conv.contact_id:
        activity(db, "message_received", tenant_id=ch.tenant_id, contact_id=conv.contact_id,
                 opportunity_id=conv.opportunity_id,
                 data={"conversation_id": str(conv.id), "channel": ch.kind, "preview": conv.last_preview[:120]},
                 is_demo=ch.is_demo, created_at=at)
    return m


def update_status(db: Session, ch: Channel, external_id: str, status: str, error: str | None = None) -> bool:
    """Estados de entrega do WhatsApp (sent/delivered/read/failed). Nunca regride um estado."""
    order = ["sent", "delivered", "read"]
    m = db.scalar(select(Message).join(Conversation, Conversation.id == Message.conversation_id).where(
        Conversation.channel_id == ch.id, Message.external_id == external_id[:300]))
    if not m:
        return False
    if status == "failed":
        m.status, m.error = "failed", (error or "Falha na entrega")[:500]
    elif status in order and (m.status not in order or order.index(status) > order.index(m.status)):
        m.status = status
    return True


def mark_read(db: Session, conv: Conversation) -> None:
    if conv.unread_count:
        conv.unread_count = 0
        refresh_opportunity_unread(db, conv.opportunity_id)


# ---------------------------------------------------------------- Envio


@dataclass
class Window:
    free_text: bool
    template_only: bool
    tag: str | None
    reason: str | None


def window(ch: Channel, conv: Conversation, sender: str = "user", now: datetime | None = None) -> Window:
    now = now or datetime.now(UTC)
    if conv.opted_out:
        return Window(False, False, None, "O contacto pediu para não ser contactado por este canal.")
    last = conv.last_inbound_at
    if ch.kind == "whatsapp":
        if last and now - last <= WINDOW:
            return Window(True, False, None, None)
        return Window(False, True, None, "Passaram mais de 24 h desde a última mensagem do contacto: "
                                         "no WhatsApp só é possível enviar um modelo aprovado.")
    if ch.kind in ("messenger", "instagram"):
        if last and now - last <= WINDOW:
            return Window(True, False, None, None)
        if last and now - last <= HUMAN_AGENT_WINDOW and sender == "user":
            return Window(True, False, "HUMAN_AGENT", "Fora das 24 h: a resposta segue com a etiqueta HUMAN_AGENT "
                                                       "(só respostas humanas, até 7 dias).")
        return Window(False, False, None, "Já não é possível responder: a Meta só permite respostas até 7 dias "
                                          "depois da última mensagem do contacto (24 h para agentes automáticos).")
    if ch.kind == "webchat":
        return Window(True, False, None, None)
    return Window(True, False, None, None)  # email


def _attachments_data(db: Session, conv: Conversation, ids: list[str]) -> tuple[list[dict], list[tuple[str, str, bytes]]]:
    meta, raw = [], []
    for i in ids[:5]:
        try:
            d = db.get(Document, uuid.UUID(str(i)))
        except ValueError:
            d = None
        if not d or d.tenant_id != conv.tenant_id or (d.contact_id and d.contact_id != conv.contact_id):
            raise SendError("Anexo inválido.")
        meta.append({"document_id": str(d.id), "filename": d.filename, "content_type": d.content_type, "size": d.size})
        raw.append((d.filename, d.content_type, storage.path_for(d.storage_key).read_bytes()))
    return meta, raw


def send_message(db: Session, conv: Conversation, *, sender: str = "user", user: User | None = None,
                 body: str | None = None, template: dict | None = None, attachment_ids: list[str] | None = None,
                 agent: str | None = None) -> Message:
    """Regista e (em modo de produção) envia uma resposta. Lança SendError se as regras não o permitirem."""
    ch = db.get(Channel, conv.channel_id)
    if not ch or not ch.enabled:
        raise SendError("O canal está desativado.")
    body = (body or "").strip() or None
    if not body and not template and not attachment_ids:
        raise SendError("Escreva uma mensagem.")
    w = window(ch, conv, sender)
    if conv.opted_out:
        raise SendError(w.reason)
    tpl_row = None
    if template:
        if ch.kind != "whatsapp":
            raise SendError("Os modelos só existem no WhatsApp.")
        tpl_row = db.scalar(select(MessageTemplate).where(
            MessageTemplate.channel_id == ch.id, MessageTemplate.name == template.get("name"),
            MessageTemplate.language == (template.get("language") or "pt_PT")))
        if not tpl_row and not ch.is_demo:
            raise SendError("Modelo desconhecido. Sincronize os modelos do WhatsApp.")
        if tpl_row and tpl_row.status and tpl_row.status != "APPROVED":
            raise SendError("Este modelo ainda não está aprovado pela Meta.")
        if tpl_row and tpl_row.category == "MARKETING":
            c = db.get(Contact, conv.contact_id) if conv.contact_id else None
            if not c or c.consent_marketing is not True:
                raise SendError("Modelos de marketing exigem consentimento de marketing do contacto.")
        body = None
    elif not w.free_text:
        raise SendError(w.reason or "Não é possível enviar por este canal.")
    meta, raw = _attachments_data(db, conv, attachment_ids or [])
    if raw and ch.kind in ("messenger", "instagram"):
        # Valida já o formato e o tamanho (também em modo de teste), segundo os limites oficiais da Meta.
        for _name, ctype, data in raw:
            try:
                prov.meta_attachment_type(ch.kind, ctype, len(data))
            except PlatformError as e:
                raise SendError(str(e)) from None
    now = datetime.now(UTC)
    m = Message(tenant_id=conv.tenant_id, conversation_id=conv.id, direction="out", sender=sender,
                user_id=user.id if user else None, body=body,
                template=({"name": template["name"], "language": template.get("language") or "pt_PT",
                           "params": [str(p)[:500] for p in (template.get("params") or [])][:10]} if template else None),
                attachments=meta, is_demo=conv.is_demo)
    m.created_at = now
    contact = db.get(Contact, conv.contact_id) if conv.contact_id else None
    if ch.kind == "webchat":
        m.status = "sent"  # entregue pelo próprio widget do CRM
    elif ch.mode != "live" or ch.is_demo or conv.is_demo:
        m.status = "test"
        m.error = "Modo de teste: registada no CRM, não enviada à plataforma."
    else:
        to = conv.external_thread_id
        if ch.kind == "email":
            to = conv.external_thread_id
        subj = None
        last_in = None
        if ch.kind == "email":
            subj = conv.subject or "Contacto"
            subj = subj if subj.lower().startswith("re:") else f"Re: {subj}"
            last_in = db.scalar(select(Message.external_id).where(
                Message.conversation_id == conv.id, Message.direction == "in").order_by(Message.created_at.desc()))
        try:
            m.external_id = prov.send(ch, prov.Outgoing(to=to, body=body, template=m.template, attachments=raw,
                                                        subject=subj, in_reply_to=last_in, tag=w.tag))[:300] or None
            m.status = "sent"
            ch.status, ch.last_error = "ok", None
        except PlatformError as e:
            m.status, m.error = "failed", str(e)[:500]
            if e.auth:
                ch.status, ch.last_error = "error", str(e)[:500]
    db.add(m)
    conv.last_message_at = now
    conv.last_preview = _preview(m)
    if user and sender == "user":
        mark_read(db, conv)
        if not conv.assigned_user_id:
            conv.assigned_user_id = user.id
    if conv.status == "closed":
        conv.status = "open"
    db.flush()
    if conv.opportunity_id and (o := db.get(Opportunity, conv.opportunity_id)):
        o.last_interaction_at = now
    if contact:
        activity(db, "message_sent", tenant_id=conv.tenant_id, contact_id=contact.id,
                 opportunity_id=conv.opportunity_id, user_id=user.id if user else None,
                 data={"conversation_id": str(conv.id), "channel": ch.kind, "status": m.status,
                       "agent": agent, "preview": m.body[:120] if m.body else conv.last_preview[:120]},
                 is_demo=conv.is_demo)
    return m


def add_note(db: Session, conv: Conversation, user: User, body: str) -> Message:
    body = (body or "").strip()
    if not body:
        raise SendError("Escreva a nota.")
    m = Message(tenant_id=conv.tenant_id, conversation_id=conv.id, direction="note", sender="user", user_id=user.id,
                body=body[:5000], status="note", is_demo=conv.is_demo)
    db.add(m)
    db.flush()
    return m


def start_conversation(db: Session, ch: Channel, contact: Contact) -> Conversation:
    """Conversa iniciada pela empresa (WhatsApp com modelo ou email)."""
    if ch.kind == "whatsapp":
        phone = normalize_phone(contact.whatsapp or contact.phone)
        if not phone:
            raise SendError("O contacto não tem número de WhatsApp/telefone.")
        thread = phone.lstrip("+")
    elif ch.kind == "email":
        if not contact.email:
            raise SendError("O contacto não tem email.")
        thread = contact.email.lower()
    else:
        raise SendError("No Messenger e no Instagram só é possível responder a quem escreveu primeiro.")
    if contact.consent_marketing is False:
        raise SendError("O contacto recusou comunicações (consentimento retirado).")
    conv = db.scalar(select(Conversation).where(Conversation.channel_id == ch.id,
                                                Conversation.external_thread_id == thread))
    if conv is None:
        conv = Conversation(tenant_id=ch.tenant_id, channel_id=ch.id, external_thread_id=thread,
                            contact_id=contact.id, display_name=contact.full_name[:200], is_demo=ch.is_demo)
        conv.opportunity_id = db.scalar(select(Opportunity.id).where(
            Opportunity.contact_id == contact.id, Opportunity.status == OppStatus.open)
            .order_by(Opportunity.created_at.desc()))
        db.add(conv)
        db.flush()
    return conv


def sync_templates(db: Session, ch: Channel) -> int:
    rows = prov.wa_templates(ch)
    now = datetime.now(UTC)
    seen = set()
    for r in rows:
        key = (r.get("name"), r.get("language"))
        if not all(key):
            continue
        seen.add(key)
        t = db.scalar(select(MessageTemplate).where(MessageTemplate.channel_id == ch.id,
                                                    MessageTemplate.name == key[0], MessageTemplate.language == key[1]))
        if t is None:
            t = MessageTemplate(tenant_id=ch.tenant_id, channel_id=ch.id, name=key[0][:200], language=key[1][:20])
            db.add(t)
        t.category, t.status = r.get("category"), r.get("status")
        t.components = r.get("components") or []
        t.synced_at = now
    for t in db.scalars(select(MessageTemplate).where(MessageTemplate.channel_id == ch.id)).all():
        if (t.name, t.language) not in seen:
            db.delete(t)
    db.flush()
    return len(seen)


def template_params_count(t: MessageTemplate) -> int:
    body = next((c for c in t.components or [] if c.get("type") == "BODY"), None)
    return len(set(re.findall(r"\{\{\s*(\d+)\s*\}\}", (body or {}).get("text") or "")))


def poll_email(db: Session, ch: Channel) -> int:
    """Importa os emails novos da caixa IMAP do canal."""
    n = 0
    for e in prov.email_fetch_new(ch):
        if not e.from_addr or e.from_addr == (ch.config or {}).get("address", "").lower():
            continue
        m = record_inbound(db, ch, e.from_addr, external_id=e.message_id or f"uid:{e.uid}", body=e.body,
                           display_name=e.from_name or e.from_addr, email=e.from_addr,
                           raw_attachments=[(name, data) for name, _ct, data in e.attachments
                                            if len(data) <= get_settings().max_upload_mb * 1024 * 1024],
                           subject=e.subject)
        n += 1 if m else 0
    ch.last_poll_at = datetime.now(UTC)
    ch.status, ch.last_error = "ok", None
    return n
