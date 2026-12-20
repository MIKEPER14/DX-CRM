"""Endpoints públicos da caixa de entrada: webhook da Meta (WhatsApp, Messenger, Instagram) e chat do website.

Segurança:
- Webhook da Meta: verificação por `hub.verify_token` e assinatura `X-Hub-Signature-256` (HMAC-SHA256 com o
  segredo da app). Pedidos sem assinatura válida são rejeitados. O canal é encontrado pelo ID do número/página/conta
  e o RLS é limitado à empresa dona do canal antes de gravar.
- Chat do website: chave pública por canal, domínios autorizados (Origin), rate limiting e identificador aleatório
  da conversa guardado no navegador do visitante (só ele vê as mensagens da sua conversa).
"""
import hashlib
import hmac
import json
import logging
import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import set_rls
from ..services.modules import tenant_has
from ..deps import get_db
from ..models import Channel, Conversation, Message
from ..services import channel_providers as prov
from ..services import inbox as svc
from ..services.ingest import normalize_phone
from ..services.platform_http import PlatformError
from ..services.tracking import clean_attribution, valid_visitor
from .public import STATIC, _ip, _origin_host, host_allowed

router = APIRouter(prefix="/public", tags=["Público: mensagens"])
log = logging.getLogger("dx.inbox")
MAX_WEBHOOK = 1_000_000
CHAT_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{24,64}$")
WA_MEDIA = ("image", "document", "audio", "video", "sticker")


# ---------------------------------------------------------------- Webhook da Meta


@router.get("/meta/webhook", include_in_schema=False)
def meta_verify(mode: str = Query(alias="hub.mode", default=""), token: str = Query(alias="hub.verify_token", default=""),
                challenge: str = Query(alias="hub.challenge", default="")):
    expected = get_settings().meta_webhook_verify_token
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge[:200])
    raise HTTPException(403, "Token de verificação inválido.")


def valid_signature(raw: bytes, header: str | None) -> bool:
    secret = get_settings().meta_app_secret
    if not secret or not header or not header.startswith("sha256="):
        return False
    digest = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, header.removeprefix("sha256="))


def _channel(db: Session, kind: str, external_id: str) -> Channel | None:
    set_rls(db, bypass=True)
    ch = db.scalar(select(Channel).where(Channel.kind == kind, Channel.external_id == str(external_id)))
    # Canais de empresas sem o módulo de comunicações contratado são ignorados.
    if not ch or not ch.enabled or not tenant_has(db, ch.tenant_id, "comunicacoes"):
        set_rls(db, tenant_ids=[])
        return None
    set_rls(db, tenant_ids=[ch.tenant_id])
    return ch


def _ts(v) -> datetime:
    try:
        return datetime.fromtimestamp(int(v) / (1000 if int(v) > 10**11 else 1), tz=UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)


def _wa_media(ch: Channel, msg: dict) -> tuple[list[dict], list[tuple[str, bytes]], str | None]:
    typ = msg.get("type")
    media = msg.get(typ) or {}
    caption = media.get("caption")
    name = media.get("filename") or f"{typ}-{msg.get('id', '')[-8:]}"
    note = {"filename": name, "content_type": media.get("mime_type"), "kind": typ}
    if ch.is_demo or not prov.get_secrets(ch).get("access_token") or not media.get("id"):
        return [{**note, "note": "Anexo recebido; não descarregado (canal sem token)."}], [], caption
    try:
        data, ctype = prov.wa_download(ch, media["id"], get_settings().max_upload_mb * 1024 * 1024)
    except PlatformError as e:
        return [{**note, "note": f"Não foi possível descarregar: {e}"[:300]}], [], caption
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf"}.get(
        (ctype or "").split(";")[0], "")
    if ext and not name.lower().endswith(ext):
        name += ext
    return [], [(name, data)], caption


def _wa_text(msg: dict) -> str | None:
    t = msg.get("type")
    if t == "text":
        return (msg.get("text") or {}).get("body")
    if t == "button":
        return (msg.get("button") or {}).get("text")
    if t == "interactive":
        i = msg.get("interactive") or {}
        return (i.get("button_reply") or i.get("list_reply") or {}).get("title")
    if t == "location":
        loc = msg.get("location") or {}
        return f"[Localização] {loc.get('name') or ''} {loc.get('latitude')},{loc.get('longitude')}".strip()
    if t == "contacts":
        return "[Contacto partilhado]"
    if t in ("reaction",):
        return None
    if t not in WA_MEDIA:
        return f"[Mensagem do tipo «{t}» não suportada]"
    return None


def handle_whatsapp(db: Session, value: dict) -> int:
    pnid = (value.get("metadata") or {}).get("phone_number_id")
    ch = _channel(db, "whatsapp", pnid) if pnid else None
    if not ch:
        return 0
    names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts") or []}
    n = 0
    for msg in value.get("messages") or []:
        wa_id = msg.get("from")
        if not wa_id or msg.get("type") == "reaction":
            continue
        attachments, raw, caption = ([], [], None)
        if msg.get("type") in WA_MEDIA:
            attachments, raw, caption = _wa_media(ch, msg)
        body = _wa_text(msg) or caption
        referral = msg.get("referral") or {}
        source = "meta_ads" if referral.get("source_type") == "ad" else None
        with db.begin_nested():
            m = svc.record_inbound(db, ch, wa_id, external_id=msg.get("id"), body=body, at=_ts(msg.get("timestamp")),
                                   display_name=names.get(wa_id), phone=normalize_phone("+" + wa_id),
                                   attachments=attachments, raw_attachments=raw, source=source,
                                   extra=({"attribution": {"utm_source": "facebook", "utm_medium": "paid",
                                                           "ad_id": str(referral.get("source_id") or "")[:60]}}
                                          if source else None))
        n += 1 if m else 0
    for st in value.get("statuses") or []:
        err = "; ".join(str(e.get("title") or e.get("message") or e.get("code")) for e in st.get("errors") or [])
        svc.update_status(db, ch, str(st.get("id") or ""), str(st.get("status") or ""), err or None)
    db.flush()
    return n


def handle_messaging(db: Session, kind: str, entry: dict) -> int:
    """Messenger (object=page, entry.id = ID da Página) e Instagram (object=instagram, entry.id = ID da conta)."""
    ch = _channel(db, kind, str(entry.get("id") or ""))
    if not ch:
        return 0
    n = 0
    for ev in entry.get("messaging") or []:
        msg = ev.get("message")
        sender = (ev.get("sender") or {}).get("id")
        if not msg or not sender or msg.get("is_echo") or msg.get("is_deleted"):
            continue
        atts = [{"filename": a.get("type") or "anexo", "kind": a.get("type"),
                 "note": "Anexo recebido no " + prov.KINDS[kind] + " (ver na plataforma)."}
                for a in msg.get("attachments") or []]
        name = None
        exists = db.scalar(select(Conversation.id).where(Conversation.channel_id == ch.id,
                                                         Conversation.external_thread_id == sender))
        if not exists and ch.mode == "live" and not ch.is_demo:
            name = prov.meta_profile(ch, sender)
        referral = msg.get("referral") or ev.get("referral") or {}
        source = "meta_ads" if referral.get("source") == "ADS" or referral.get("ad_id") else None
        with db.begin_nested():
            m = svc.record_inbound(db, ch, sender, external_id=msg.get("mid"), body=msg.get("text"),
                                   at=_ts(ev.get("timestamp")), display_name=name, attachments=atts, source=source)
        n += 1 if m else 0
    db.flush()
    return n


@router.post("/meta/webhook", include_in_schema=False)
async def meta_webhook(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    if len(raw) > MAX_WEBHOOK:
        raise HTTPException(413, "Pedido demasiado grande.")
    if not valid_signature(raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(403, "Assinatura inválida.")
    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "JSON inválido.") from None
    obj = payload.get("object")
    total = 0
    for entry in payload.get("entry") or []:
        try:
            if obj == "whatsapp_business_account":
                for change in entry.get("changes") or []:
                    if change.get("field") == "messages":
                        total += handle_whatsapp(db, change.get("value") or {})
            elif obj == "page":
                total += handle_messaging(db, "messenger", entry)
            elif obj == "instagram":
                total += handle_messaging(db, "instagram", entry)
        except Exception:  # noqa: BLE001 — a Meta repete o envio se não responder 200; registamos e seguimos
            log.exception("Falha ao processar uma entrada do webhook da Meta")
    return {"received": total}


# ---------------------------------------------------------------- Chat do website


@router.get("/chat.js", include_in_schema=False)
def chat_js():
    return Response((STATIC / "chat.js").read_text(encoding="utf-8"),
                    media_type="application/javascript; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=3600", "Access-Control-Allow-Origin": "*"})


def _chat(db: Session, key: str) -> Channel:
    if not key.startswith("dxc_"):
        raise HTTPException(404, "Chat não encontrado.")
    ch = _channel(db, "webchat", key)
    if not ch:
        raise HTTPException(404, "Chat não encontrado.")
    return ch


CORS = {"Access-Control-Allow-Origin": "*"}


@router.get("/chat/{key}/config")
def chat_config(key: str, request: Request, db: Session = Depends(get_db)):
    ch = _chat(db, key)
    if not host_allowed(_origin_host(request), (ch.config or {}).get("allowed_domains") or []):
        raise HTTPException(403, "Domínio não autorizado.")
    cfg = ch.config or {}
    return JSONResponse({"title": cfg.get("title") or "Fale connosco", "greeting": cfg.get("greeting") or "",
                         "color": cfg.get("color") or "#FF6600", "ask_contact": bool(cfg.get("ask_contact")),
                         "demo": ch.is_demo}, headers={**CORS, "Cache-Control": "public, max-age=300"})


@router.options("/chat/{key}/messages", include_in_schema=False)
def chat_preflight(key: str):  # noqa: ARG001
    return Response(status_code=204, headers={**CORS, "Access-Control-Allow-Methods": "GET, POST",
                                              "Access-Control-Allow-Headers": "Content-Type",
                                              "Access-Control-Max-Age": "600"})


def _visible(m: Message) -> dict:
    return {"id": str(m.id), "from": "visitor" if m.direction == "in" else "team", "text": m.body,
            "at": m.created_at.isoformat() if m.created_at else None}


@router.post("/chat/{key}/messages")
async def chat_send(key: str, request: Request, db: Session = Depends(get_db)):
    ip = _ip(request)
    if not ratelimit.hit(f"chat:{ip}", 20) or not ratelimit.hit(f"chatkey:{key}", 600):
        raise HTTPException(429, "Está a enviar mensagens demasiado depressa. Aguarde um pouco.")
    raw = await request.body()
    if len(raw) > 8000:
        raise HTTPException(413, "Mensagem demasiado grande.")
    ch = _chat(db, key)
    if not host_allowed(_origin_host(request), (ch.config or {}).get("allowed_domains") or []):
        raise HTTPException(403, "Domínio não autorizado.")
    try:
        body = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "JSON inválido.") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "Formato inválido.")
    token = str(body.get("token") or "")
    text = str(body.get("text") or "").strip()[:2000]
    if not CHAT_TOKEN_RE.match(token) or not text:
        raise HTTPException(422, "Mensagem inválida.")
    if str(body.get("website") or ""):  # campo armadilha anti-spam
        return JSONResponse({"ok": True}, headers=CORS)
    email = str(body.get("email") or "").strip().lower()[:200] or None
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Email inválido.")
    phone = normalize_phone(str(body.get("phone") or "")[:40]) if body.get("phone") else None
    name = str(body.get("name") or "").strip()[:120] or None
    if (ch.config or {}).get("ask_contact") and not email and not db.scalar(select(Conversation.id).where(
            Conversation.channel_id == ch.id, Conversation.external_thread_id == f"web:{token}")):
        raise HTTPException(422, "Indique o seu email para iniciarmos a conversa.")
    extra = {}
    if vid := valid_visitor(body.get("visitor_id")):
        extra["visitor_id"] = vid
    if isinstance(body.get("attribution"), dict):
        extra["attribution"] = clean_attribution(body["attribution"])
    consent = body.get("consent") if isinstance(body.get("consent"), bool) else None
    m = svc.record_inbound(db, ch, f"web:{token}", external_id=None, body=text, display_name=name, email=email,
                           phone=phone, consent=consent, extra=extra or None)
    return JSONResponse({"ok": True, "message": _visible(m) if m else None}, headers=CORS)


@router.get("/chat/{key}/messages")
def chat_poll(key: str, request: Request, token: str = "", after: str | None = None, db: Session = Depends(get_db)):
    if not ratelimit.hit(f"chatpoll:{_ip(request)}", 120):
        raise HTTPException(429, "Limite de pedidos excedido.")
    ch = _chat(db, key)
    if not host_allowed(_origin_host(request), (ch.config or {}).get("allowed_domains") or []):
        raise HTTPException(403, "Domínio não autorizado.")
    if not CHAT_TOKEN_RE.match(token):
        raise HTTPException(422, "Conversa inválida.")
    conv = db.scalar(select(Conversation).where(Conversation.channel_id == ch.id,
                                                Conversation.external_thread_id == f"web:{token}"))
    if not conv:
        return JSONResponse({"messages": []}, headers=CORS)
    q = select(Message).where(Message.conversation_id == conv.id, Message.direction.in_(("in", "out")))
    if after:
        try:
            q = q.where(Message.created_at > datetime.fromisoformat(after))
        except ValueError:
            raise HTTPException(422, "Data inválida.") from None
    rows = db.scalars(q.order_by(Message.created_at).limit(100)).all()
    return JSONResponse({"messages": [_visible(m) for m in rows]}, headers=CORS)
