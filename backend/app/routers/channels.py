"""Configuração dos canais de comunicação (administradores): WhatsApp, Messenger, Instagram, email e chat do site.

Os segredos (tokens e palavras-passe) são cifrados e nunca são devolvidos. Todos os canais começam em modo de
teste; a produção exige credenciais completas, um teste de ligação bem-sucedido e confirmação explícita.
"""
import re
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..audit import audit
from ..config import get_settings
from ..deps import Ctx, admin
from ..models import Channel, Conversation, MessageTemplate, Pipeline, Stage
from ..serializers import _iso
from ..services import channel_providers as prov
from ..services import inbox as svc
from ..services.platform_http import PlatformError

router = APIRouter(prefix="/channels", tags=["Canais de comunicação"])

F = dict  # campo de formulário: key, label, type, required, help
FIELDS: dict[str, list[dict]] = {
    "whatsapp": [
        F(key="phone_number_id", label="ID do número de telefone", required=True,
          help="WhatsApp Manager › Configuração da API › Phone number ID."),
        F(key="waba_id", label="ID da conta WhatsApp Business (WABA)", required=True),
        F(key="display_phone", label="Número apresentado (opcional)", help="Ex.: +351 912 345 678"),
        F(key="access_token", label="Token de acesso (utilizador de sistema)", secret=True, required=True,
          help="Token permanente de um utilizador de sistema com whatsapp_business_messaging e "
               "whatsapp_business_management."),
    ],
    "messenger": [
        F(key="page_id", label="ID da Página do Facebook", required=True),
        F(key="page_access_token", label="Token de acesso da Página", secret=True, required=True,
          help="Com as permissões pages_messaging e pages_manage_metadata."),
    ],
    "instagram": [
        F(key="page_id", label="ID da Página do Facebook ligada", required=True),
        F(key="ig_account_id", label="ID da conta profissional do Instagram", required=True),
        F(key="page_access_token", label="Token de acesso da Página", secret=True, required=True,
          help="Com as permissões instagram_basic, instagram_manage_messages e pages_manage_metadata."),
    ],
    "email": [
        F(key="address", label="Endereço de email", required=True),
        F(key="from_name", label="Nome do remetente"),
        F(key="smtp_host", label="Servidor SMTP", required=True),
        F(key="smtp_port", label="Porta SMTP", type="number", required=True, help="587 (STARTTLS) ou 465 (SSL)."),
        F(key="smtp_user", label="Utilizador SMTP", required=True),
        F(key="smtp_password", label="Palavra-passe SMTP", secret=True, required=True,
          help="Recomendado: palavra-passe de aplicação."),
        F(key="imap_host", label="Servidor IMAP", required=True),
        F(key="imap_port", label="Porta IMAP", type="number", required=True, help="993 (SSL)."),
        F(key="imap_user", label="Utilizador IMAP", required=True),
        F(key="imap_password", label="Palavra-passe IMAP", secret=True, required=True),
        F(key="imap_folder", label="Pasta a ler", help="Por omissão: INBOX."),
    ],
    "webchat": [
        F(key="title", label="Título do chat", help="Ex.: Fale connosco"),
        F(key="greeting", label="Mensagem de boas-vindas", type="textarea"),
        F(key="color", label="Cor (hex)", help="Ex.: #FF6600"),
        F(key="allowed_domains", label="Domínios autorizados", type="list",
          help="Separados por vírgulas. Vazio = qualquer domínio (não recomendado)."),
        F(key="ask_contact", label="Pedir nome e email antes de conversar", type="bool"),
    ],
}
EXTERNAL_KEY = {"whatsapp": "phone_number_id", "messenger": "page_id", "instagram": "ig_account_id",
                "email": "address"}
COMMON = {"create_leads", "pipeline_id", "stage_id"}


def _config_keys(kind: str) -> set[str]:
    return {f["key"] for f in FIELDS[kind] if not f.get("secret")} | COMMON


def webhook_info() -> dict:
    s = get_settings()
    return {"callback_url": f"{s.public_base_url.rstrip('/')}/api/v1/public/meta/webhook",
            "verify_token_set": bool(s.meta_webhook_verify_token), "app_secret_set": bool(s.meta_app_secret),
            "fields": {"whatsapp": ["messages"], "messenger": ["messages", "messaging_postbacks"],
                       "instagram": ["messages"]},
            "public_note": "O endereço tem de estar acessível na Internet para a Meta entregar as mensagens: só "
                           "acontece depois da publicação (Fase 10). Até lá, use o modo de teste."}


def webchat_snippet(ch: Channel) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f'<script async src="{base}/api/v1/public/chat.js" data-chat="{ch.external_id}"></script>'


def channel_out(ctx: Ctx, ch: Channel) -> dict:
    sec = prov.get_secrets(ch)
    n = ctx.db.scalar(select(func.count()).select_from(Conversation).where(Conversation.channel_id == ch.id))
    missing = prov.missing(ch)
    return {
        "id": str(ch.id), "tenant_id": str(ch.tenant_id), "kind": ch.kind, "kind_label": prov.KINDS[ch.kind],
        "name": ch.name, "external_id": ch.external_id, "config": ch.config or {},
        "secrets_set": {k: bool(sec.get(k)) for k in prov.SECRET_KEYS if any(
            f["key"] == k for f in FIELDS[ch.kind])},
        "mode": ch.mode, "enabled": ch.enabled, "status": ch.status, "last_error": ch.last_error,
        "last_poll_at": _iso(ch.last_poll_at), "is_demo": ch.is_demo, "missing": missing,
        "live_available": ch.kind != "webchat" and not ch.is_demo and not missing,
        "conversations": n, "create_leads": svc.create_leads(ch),
        "snippet": webchat_snippet(ch) if ch.kind == "webchat" else None,
        "templates": ctx.db.scalar(select(func.count()).select_from(MessageTemplate).where(
            MessageTemplate.channel_id == ch.id)) if ch.kind == "whatsapp" else None,
        "created_at": _iso(ch.created_at),
    }


def _get(ctx: Ctx, cid: uuid.UUID) -> Channel:
    ch = ctx.db.get(Channel, cid)
    if not ch or (ctx.active_tenant_id and ch.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Canal não encontrado.")
    return ch


@router.get("/kinds")
def kinds(ctx: Ctx = Depends(admin)):  # noqa: ARG001
    return {"kinds": [{"kind": k, "label": v, "fields": FIELDS[k]} for k, v in prov.KINDS.items()],
            "webhook": webhook_info()}


@router.get("")
def list_channels(ctx: Ctx = Depends(admin)):
    q = select(Channel).order_by(Channel.kind, Channel.name)
    if ctx.active_tenant_id:
        q = q.where(Channel.tenant_id == ctx.active_tenant_id)
    return [channel_out(ctx, c) for c in ctx.db.scalars(q).all()]


class ChannelIn(BaseModel):
    kind: str | None = Field(default=None, pattern="^(whatsapp|messenger|instagram|email|webchat)$")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    config: dict = Field(default_factory=dict)
    secrets: dict = Field(default_factory=dict)  # só os enviados são alterados; "" apaga
    enabled: bool | None = None


def _clean_config(ctx: Ctx, ch: Channel, values: dict) -> dict:
    cfg = dict(ch.config or {})
    allowed = _config_keys(ch.kind)
    for k, v in values.items():
        if k not in allowed:
            continue
        if k in ("smtp_port", "imap_port"):
            try:
                v = int(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                raise HTTPException(422, "Porta inválida.") from None
        elif k == "allowed_domains":
            items = v if isinstance(v, list) else re.split(r"[,\s]+", str(v or ""))
            v = [d.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0][:120]
                 for d in items if d and d.strip()][:20]
        elif k in ("ask_contact", "create_leads"):
            v = bool(v)
        elif k in ("pipeline_id", "stage_id"):
            v = str(v) if v else None
        elif isinstance(v, str):
            v = v.strip()[:500]
        if k == "address" and v:
            v = v.lower()
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
                raise HTTPException(422, "Endereço de email inválido.")
        if k == "color" and v and not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise HTTPException(422, "Cor inválida (use #RRGGBB).")
        if k in ("phone_number_id", "waba_id", "page_id", "ig_account_id") and v and not re.fullmatch(r"\d{5,25}", v):
            raise HTTPException(422, "Os IDs da Meta só têm algarismos.")
        if v in (None, "", []):
            cfg.pop(k, None)
        else:
            cfg[k] = v
    if cfg.get("pipeline_id"):
        p = ctx.db.get(Pipeline, uuid.UUID(cfg["pipeline_id"]))
        if not p or p.tenant_id != ch.tenant_id:
            raise HTTPException(422, "Funil inválido.")
        if cfg.get("stage_id"):
            st = ctx.db.get(Stage, uuid.UUID(cfg["stage_id"]))
            if not st or st.pipeline_id != p.id:
                raise HTTPException(422, "Fase inválida.")
    else:
        cfg.pop("stage_id", None)
    return cfg


def _flush_unique(ctx: Ctx) -> None:
    try:
        with ctx.db.begin_nested():
            ctx.db.flush()
    except IntegrityError:
        raise HTTPException(409, "Este número, página, conta ou endereço já está ligado a outro canal "
                                 "(possivelmente de outra empresa).") from None


@router.post("", status_code=201)
def create_channel(body: ChannelIn, ctx: Ctx = Depends(admin)):
    if not body.kind or not body.name:
        raise HTTPException(422, "Indique o tipo e o nome do canal.")
    ch = Channel(tenant_id=ctx.require_tenant(), kind=body.kind, name=body.name, config={}, mode="test",
                 enabled=True, status="ok")
    ch.config = _clean_config(ctx, ch, body.config)
    if body.kind == "webchat":
        ch.external_id = "dxc_" + secrets.token_urlsafe(18)
        ch.config.setdefault("title", "Fale connosco")
        ch.config.setdefault("greeting", "Olá! Em que podemos ajudar?")
    else:
        ext = ch.config.get(EXTERNAL_KEY[body.kind])
        if not ext:
            raise HTTPException(422, f"Indique o campo obrigatório: {EXTERNAL_KEY[body.kind]}.")
        ch.external_id = str(ext)
    prov.set_secrets(ch, body.secrets)
    ctx.db.add(ch)
    _flush_unique(ctx)
    audit(ctx.db, "channel.create", user_id=ctx.user.id, tenant_id=ch.tenant_id, entity="channel",
          entity_id=str(ch.id), data={"kind": ch.kind, "name": ch.name})
    return channel_out(ctx, ch)


@router.patch("/{cid}")
def update_channel(cid: uuid.UUID, body: ChannelIn, ctx: Ctx = Depends(admin)):
    ch = _get(ctx, cid)
    if body.name:
        ch.name = body.name
    if body.config:
        ch.config = _clean_config(ctx, ch, body.config)
        if ch.kind != "webchat":
            ext = ch.config.get(EXTERNAL_KEY[ch.kind])
            if not ext:
                raise HTTPException(422, f"O campo {EXTERNAL_KEY[ch.kind]} é obrigatório.")
            ch.external_id = str(ext)
    if body.secrets:
        prov.set_secrets(ch, body.secrets)
    if body.enabled is not None:
        ch.enabled = body.enabled
    if ch.mode == "live" and prov.missing(ch):
        ch.mode = "test"  # credenciais incompletas: volta a modo de teste
    _flush_unique(ctx)
    audit(ctx.db, "channel.update", user_id=ctx.user.id, tenant_id=ch.tenant_id, entity="channel",
          entity_id=str(ch.id), data={"name": ch.name, "config_keys": sorted((body.config or {}).keys()),
                                      "secrets_changed": sorted((body.secrets or {}).keys()),
                                      "enabled": ch.enabled})
    return channel_out(ctx, ch)


@router.delete("/{cid}", status_code=204)
def delete_channel(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    ch = _get(ctx, cid)
    if ctx.db.scalar(select(func.count()).select_from(Conversation).where(Conversation.channel_id == ch.id)):
        raise HTTPException(409, "Este canal tem conversas. Desative-o em vez de o eliminar, para manter o histórico.")
    audit(ctx.db, "channel.delete", user_id=ctx.user.id, tenant_id=ch.tenant_id, entity="channel",
          entity_id=str(ch.id), data={"kind": ch.kind, "name": ch.name})
    ctx.db.delete(ch)


@router.post("/{cid}/test")
def test_channel(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    """Teste de ligação só de leitura (não envia mensagens)."""
    ch = _get(ctx, cid)
    if ch.is_demo:
        return {"ok": False, "message": "Canal de DEMONSTRAÇÃO: não tem ligação real."}
    miss = [m for m in prov.missing(ch) if not m.startswith("META_APP_SECRET")]
    if miss:
        return {"ok": False, "message": "Faltam dados: " + ", ".join(miss)}
    try:
        info = prov.test_connection(ch)
    except PlatformError as e:
        ch.status, ch.last_error = "error", str(e)[:500]
        return {"ok": False, "message": str(e)}
    ch.status, ch.last_error = "ok", None
    return {"ok": True, "message": f"Ligação válida: {info}"}


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(test|live)$")
    confirm: bool = False


@router.post("/{cid}/mode")
def set_mode(cid: uuid.UUID, body: ModeIn, ctx: Ctx = Depends(admin)):
    ch = _get(ctx, cid)
    if body.mode == "live":
        if ch.kind == "webchat":
            raise HTTPException(422, "O chat do website não tem modo de produção externo.")
        if ch.is_demo:
            raise HTTPException(422, "Canais de DEMONSTRAÇÃO nunca enviam mensagens.")
        if miss := prov.missing(ch):
            raise HTTPException(422, "Faltam dados para o modo de produção: " + ", ".join(miss))
        if not body.confirm:
            raise HTTPException(400, "Confirme que as respostas passam a ser enviadas aos contactos reais.")
        try:
            prov.test_connection(ch)
        except PlatformError as e:
            ch.status, ch.last_error = "error", str(e)[:500]
            raise HTTPException(422, f"O teste de ligação falhou: {e}") from None
        ch.status, ch.last_error = "ok", None
    ch.mode = body.mode
    audit(ctx.db, "channel.mode", user_id=ctx.user.id, tenant_id=ch.tenant_id, entity="channel",
          entity_id=str(ch.id), data={"mode": ch.mode})
    return channel_out(ctx, ch)


@router.get("/{cid}/templates")
def templates(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    ch = _get(ctx, cid)
    rows = ctx.db.scalars(select(MessageTemplate).where(MessageTemplate.channel_id == ch.id)
                          .order_by(MessageTemplate.name)).all()
    return [{"id": str(t.id), "name": t.name, "language": t.language, "category": t.category, "status": t.status,
             "params": svc.template_params_count(t), "synced_at": _iso(t.synced_at),
             "text": next((c.get("text") for c in t.components or [] if c.get("type") == "BODY"), None)}
            for t in rows]


@router.post("/{cid}/templates/sync")
def sync_templates(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    ch = _get(ctx, cid)
    if ch.kind != "whatsapp":
        raise HTTPException(422, "Só o WhatsApp tem modelos de mensagem.")
    if ch.is_demo:
        raise HTTPException(422, "Canal de DEMONSTRAÇÃO: os modelos não vêm da Meta.")
    miss = [m for m in prov.missing(ch) if not m.startswith("META_APP_SECRET")]
    if miss:
        raise HTTPException(422, "Faltam dados: " + ", ".join(miss))
    try:
        n = svc.sync_templates(ctx.db, ch)
    except PlatformError as e:
        raise HTTPException(502, f"Não foi possível obter os modelos: {e}") from None
    return {"synced": n}


@router.post("/{cid}/poll")
def poll(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    """Lê agora a caixa IMAP (só leitura; não marca as mensagens como lidas)."""
    ch = _get(ctx, cid)
    if ch.kind != "email":
        raise HTTPException(422, "Só os canais de email são lidos por IMAP.")
    if ch.is_demo or not ch.enabled:
        raise HTTPException(422, "Canal de demonstração ou desativado.")
    if miss := prov.missing(ch):
        raise HTTPException(422, "Faltam dados: " + ", ".join(miss))
    first = "imap_last_uid" not in (ch.config or {})
    try:
        n = svc.poll_email(ctx.db, ch)
    except PlatformError as e:
        ch.status, ch.last_error = "error", str(e)[:500]
        raise HTTPException(502, str(e)) from None
    return {"imported": n, "message": f"{n} mensagens novas importadas." if not first else
            "Primeira leitura: ficou registado o ponto de partida; só os emails novos serão importados."}
