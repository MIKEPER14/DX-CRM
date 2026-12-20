"""Fornecedores dos canais de comunicação (arquitetura modular).

Cada fornecedor sabe enviar (só em modo de produção), testar a ligação (apenas leitura) e, quando aplicável, obter
modelos ou ler mensagens novas. O HTTP passa por `platform_http` (simulado nos testes); o email usa SMTP/IMAP através
de `_smtp`/`_imap`, que os testes substituem. Em modo de teste NADA disto é chamado para enviar.
"""
from __future__ import annotations

import email
import email.policy
import imaplib
import json
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from ..config import get_settings
from ..models import Channel
from ..security import decrypt, encrypt
from .platform_http import PlatformError, request, request_bytes

KINDS = {
    "whatsapp": "WhatsApp",
    "messenger": "Facebook Messenger",
    "instagram": "Instagram Direct",
    "email": "Email",
    "webchat": "Chat do website",
}
META_KINDS = ("whatsapp", "messenger", "instagram")
# O que cada tipo precisa para enviar em modo de produção (config + segredos).
REQUIRED = {
    "whatsapp": (["phone_number_id", "waba_id"], ["access_token"]),
    "messenger": (["page_id"], ["page_access_token"]),
    "instagram": (["page_id", "ig_account_id"], ["page_access_token"]),
    "email": (["address", "smtp_host", "smtp_port", "smtp_user", "imap_host", "imap_port", "imap_user"],
              ["smtp_password", "imap_password"]),
    "webchat": ([], []),
}
SECRET_KEYS = {"access_token", "page_access_token", "smtp_password", "imap_password"}


def get_secrets(ch: Channel) -> dict:
    if not ch.secrets_enc:
        return {}
    try:
        return json.loads(decrypt(ch.secrets_enc))
    except Exception:  # noqa: BLE001
        return {}


def set_secrets(ch: Channel, values: dict) -> None:
    """Atualiza só os segredos enviados; "" apaga."""
    cur = get_secrets(ch)
    for k, v in values.items():
        if k not in SECRET_KEYS or v is None:
            continue
        if v == "":
            cur.pop(k, None)
        else:
            cur[k] = str(v)
    ch.secrets_enc = encrypt(json.dumps(cur)) if cur else None


def missing(ch: Channel) -> list[str]:
    cfg_keys, sec_keys = REQUIRED.get(ch.kind, ([], []))
    sec = get_secrets(ch)
    out = [k for k in cfg_keys if not (ch.config or {}).get(k)]
    out += [k for k in sec_keys if not sec.get(k)]
    if ch.kind in META_KINDS and not get_settings().meta_app_secret:
        out.append("META_APP_SECRET (no .env, para validar os webhooks)")
    return out


def _graph(path: str) -> str:
    return f"https://graph.facebook.com/{get_settings().meta_graph_version}/{path.lstrip('/')}"


@dataclass
class Outgoing:
    to: str  # wa_id, PSID/IGSID ou endereço de email
    body: str | None = None
    template: dict | None = None  # {"name", "language", "params": [...]}
    attachments: list[tuple[str, str, bytes]] = field(default_factory=list)  # (nome, content-type, dados)
    subject: str | None = None
    in_reply_to: str | None = None
    tag: str | None = None  # Messenger/Instagram: HUMAN_AGENT fora das 24 h


# ---------------------------------------------------------------- WhatsApp Cloud API


def _wa_auth(ch: Channel) -> dict:
    return {"Authorization": f"Bearer {get_secrets(ch).get('access_token', '')}"}


def wa_send(ch: Channel, out: Outgoing) -> str:
    pnid = ch.config["phone_number_id"]
    url = _graph(f"{pnid}/messages")
    base = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": out.to}
    last_id = ""
    if out.template:
        t = out.template
        comps = []
        if t.get("params"):
            comps.append({"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in t["params"]]})
        body = {**base, "type": "template",
                "template": {"name": t["name"], "language": {"code": t.get("language") or "pt_PT"},
                             **({"components": comps} if comps else {})}}
        last_id = request("POST", url, headers=_wa_auth(ch), json=body)["messages"][0]["id"]
    for name, ctype, data in out.attachments:
        up = request("POST", _graph(f"{pnid}/media"), headers=_wa_auth(ch),
                     data={"messaging_product": "whatsapp", "type": ctype}, files={"file": (name, data, ctype)})
        kind = "image" if ctype.startswith("image/") else "document"
        media = {"id": up["id"], **({"filename": name} if kind == "document" else {})}
        if out.body and not out.template and not last_id:
            media["caption"] = out.body[:1024]
        last_id = request("POST", url, headers=_wa_auth(ch), json={**base, "type": kind, kind: media})["messages"][0]["id"]
    if out.body and not out.template and not out.attachments:
        body = {**base, "type": "text", "text": {"preview_url": False, "body": out.body[:4096]}}
        last_id = request("POST", url, headers=_wa_auth(ch), json=body)["messages"][0]["id"]
    return last_id


def wa_test(ch: Channel) -> str:
    d = request("GET", _graph(ch.config["phone_number_id"]), headers=_wa_auth(ch),
                params={"fields": "display_phone_number,verified_name,quality_rating"})
    return f"{d.get('verified_name') or ''} {d.get('display_phone_number') or ''}".strip() or "Ligação válida"


def wa_templates(ch: Channel) -> list[dict]:
    out: list[dict] = []
    url = _graph(f"{ch.config['waba_id']}/message_templates")
    params: dict | None = {"limit": 100, "fields": "name,language,category,status,components"}
    for _ in range(10):
        d = request("GET", url, headers=_wa_auth(ch), params=params)
        out.extend(d.get("data") or [])
        nxt = (d.get("paging") or {}).get("next")
        if not nxt:
            break
        url, params = nxt, None
    return out


def wa_download(ch: Channel, media_id: str, max_bytes: int) -> tuple[bytes, str]:
    meta = request("GET", _graph(media_id), headers=_wa_auth(ch))
    data, ctype = request_bytes("GET", meta["url"], max_bytes, headers=_wa_auth(ch))
    return data, meta.get("mime_type") or ctype


# ---------------------------------------------------------------- Messenger e Instagram (Facebook Login)


# Limites oficiais (Messenger: Attachment Upload API; Instagram: "Upload Media for Instagram Messaging").
META_IMAGE_MAX = 8 * 1024 * 1024
META_OTHER_MAX = 25 * 1024 * 1024
IG_TYPES = {
    "image": {"image/png", "image/jpeg", "image/gif"},
    "video": {"video/mp4", "video/ogg", "video/x-msvideo", "video/avi", "video/quicktime", "video/webm"},
    "audio": {"audio/aac", "audio/mp4", "audio/x-m4a", "audio/m4a", "audio/wav", "audio/x-wav", "video/mp4"},
    "file": {"application/pdf"},
}


def meta_attachment_type(ch_kind: str, ctype: str, size: int) -> str:
    """Tipo de anexo da Meta (image | video | audio | file) ou PlatformError se não for suportado."""
    ctype = (ctype or "").split(";")[0].strip().lower()
    kind = "image" if ctype.startswith("image/") else "video" if ctype.startswith("video/") else \
        "audio" if ctype.startswith("audio/") else "file"
    if ch_kind == "instagram" and ctype not in IG_TYPES[kind]:
        raise PlatformError("O Instagram só aceita imagens PNG/JPEG/GIF, PDF, áudio (AAC, M4A, WAV, MP4) e vídeo "
                            "(MP4, OGG, AVI, MOV, WEBM).")
    limit = META_IMAGE_MAX if kind == "image" else META_OTHER_MAX
    if size > limit:
        raise PlatformError(f"Anexo demasiado grande ({'8' if kind == 'image' else '25'} MB no máximo).")
    return kind


def _ascii_name(name: str) -> str:
    """A Meta não aceita nomes de ficheiro com caracteres não ASCII."""
    import unicodedata
    clean = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", clean).strip("._") or "anexo"
    return clean[:100]


def meta_send(ch: Channel, out: Outgoing) -> str:
    token = get_secrets(ch).get("page_access_token", "")
    page = ch.config["page_id"]
    base = {"recipient": {"id": out.to}}
    if out.tag:
        base.update({"messaging_type": "MESSAGE_TAG", "tag": out.tag})
    else:
        base["messaging_type"] = "RESPONSE"
    last_id = ""
    for name, ctype, data in out.attachments:
        kind = meta_attachment_type(ch.kind, ctype, len(data))
        form = {"message": json.dumps({"attachment": {"type": kind, "payload": {"is_reusable": True}}})}
        if ch.kind == "instagram":
            form["platform"] = "instagram"
        up = request("POST", _graph(f"{page}/message_attachments"), params={"access_token": token},
                     data=form, files={"filedata": (_ascii_name(name), data, ctype)})
        att_id = up.get("attachment_id")
        if not att_id:
            raise PlatformError("A Meta não devolveu o identificador do anexo.")
        # Messenger: o tipo do anexo; Instagram: MEDIA_SHARE com o attachment_id (documentação oficial).
        att_type = "MEDIA_SHARE" if ch.kind == "instagram" else kind
        d = request("POST", _graph(f"{page}/messages"), params={"access_token": token},
                    json={**base, "message": {"attachment": {"type": att_type, "payload": {"attachment_id": att_id}}}})
        last_id = d.get("message_id") or last_id
    if out.body:
        body = {**base, "message": {"text": out.body[:1000 if ch.kind == "instagram" else 2000]}}
        d = request("POST", _graph(f"{page}/messages"), params={"access_token": token}, json=body)
        last_id = d.get("message_id") or last_id
    return last_id


def meta_test(ch: Channel) -> str:
    target = ch.config.get("ig_account_id") if ch.kind == "instagram" else ch.config["page_id"]
    fields = "username" if ch.kind == "instagram" else "name"
    d = request("GET", _graph(target), params={"fields": fields,
                                                "access_token": get_secrets(ch).get("page_access_token", "")})
    return d.get("username") or d.get("name") or "Ligação válida"


def meta_profile(ch: Channel, user_id: str) -> str | None:
    """Nome público de quem escreveu (só leitura; usado apenas em modo de produção)."""
    fields = "name,username" if ch.kind == "instagram" else "first_name,last_name"
    try:
        d = request("GET", _graph(user_id), params={"fields": fields,
                                                     "access_token": get_secrets(ch).get("page_access_token", "")})
    except PlatformError:
        return None
    name = d.get("name") or " ".join(x for x in (d.get("first_name"), d.get("last_name")) if x)
    return (name or d.get("username") or "").strip() or None


# ---------------------------------------------------------------- Email (SMTP + IMAP)


def _ssl_ctx() -> ssl.SSLContext:
    return ssl.create_default_context()


def _smtp(cfg: dict, sec: dict):
    port = int(cfg.get("smtp_port") or 587)
    s = (smtplib.SMTP_SSL(cfg["smtp_host"], port, context=_ssl_ctx(), timeout=30) if port == 465
         else smtplib.SMTP(cfg["smtp_host"], port, timeout=30))
    if port != 465:
        s.starttls(context=_ssl_ctx())
    s.login(cfg.get("smtp_user") or cfg["address"], sec.get("smtp_password", ""))
    return s


def _imap(cfg: dict, sec: dict):
    m = imaplib.IMAP4_SSL(cfg["imap_host"], int(cfg.get("imap_port") or 993), ssl_context=_ssl_ctx(), timeout=30)
    m.login(cfg.get("imap_user") or cfg["address"], sec.get("imap_password", ""))
    return m


def email_send(ch: Channel, out: Outgoing) -> str:
    cfg, sec = ch.config or {}, get_secrets(ch)
    msg = EmailMessage()
    sender_name = cfg.get("from_name") or ch.name
    msg["From"] = f"{sender_name} <{cfg['address']}>"
    msg["To"] = out.to
    msg["Subject"] = out.subject or "(sem assunto)"
    mid = make_msgid(domain=cfg["address"].split("@")[-1])
    msg["Message-ID"] = mid
    if out.in_reply_to:
        msg["In-Reply-To"] = out.in_reply_to
        msg["References"] = out.in_reply_to
    msg.set_content(out.body or "")
    for name, ctype, data in out.attachments:
        main, _, sub = ctype.partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    try:
        s = _smtp(cfg, sec)
        try:
            s.send_message(msg)
        finally:
            s.quit()
    except (smtplib.SMTPException, OSError) as e:
        raise PlatformError(f"SMTP: {e.__class__.__name__}: {str(e)[:200]}") from e
    return mid


def email_test(ch: Channel) -> str:
    cfg, sec = ch.config or {}, get_secrets(ch)
    try:
        s = _smtp(cfg, sec)
        s.quit()
        m = _imap(cfg, sec)
        m.logout()
    except (smtplib.SMTPException, imaplib.IMAP4.error, OSError) as e:
        raise PlatformError(f"{e.__class__.__name__}: {str(e)[:200]}") from e
    return f"SMTP e IMAP válidos ({cfg.get('address')})"


@dataclass
class InboundEmail:
    uid: int
    from_addr: str
    from_name: str
    subject: str
    message_id: str | None
    body: str
    attachments: list[tuple[str, str, bytes]]


def _text_from(msg: email.message.EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = part.get_content()
    if part.get_content_type() == "text/html":
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<br\s*/?>|</p>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_email(uid: int, raw: bytes) -> InboundEmail:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, addr = parseaddr(str(msg.get("From", "")))
    atts = []
    for part in msg.iter_attachments():
        data = part.get_payload(decode=True) or b""
        atts.append((part.get_filename() or "anexo", part.get_content_type(), data))
    return InboundEmail(uid=uid, from_addr=addr.lower(), from_name=name, subject=str(msg.get("Subject", ""))[:300],
                        message_id=str(msg.get("Message-ID") or "")[:300] or None, body=_text_from(msg)[:20000],
                        attachments=atts)


def email_fetch_new(ch: Channel, max_messages: int = 50) -> list[InboundEmail]:
    """Lê a caixa de entrada por IMAP sem marcar como lido (BODY.PEEK). Na primeira leitura só regista o ponto de
    partida: não importa o histórico da caixa de correio."""
    cfg, sec = ch.config or {}, get_secrets(ch)
    first = "imap_last_uid" not in cfg
    last = int(cfg.get("imap_last_uid") or 0)
    out: list[InboundEmail] = []
    try:
        m = _imap(cfg, sec)
        try:
            m.select(cfg.get("imap_folder") or "INBOX", readonly=True)
            _typ, data = m.uid("search", None, f"UID {last + 1}:*" if last else "ALL")
            uids = sorted(int(x) for x in (data[0] or b"").split() if int(x) > last)
            if first:
                ch.config = {**cfg, "imap_last_uid": uids[-1] if uids else 0}
                return []
            for uid in uids[:max_messages]:
                _typ, parts = m.uid("fetch", str(uid), "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if raw:
                    out.append(parse_email(uid, raw))
            if uids:
                ch.config = {**cfg, "imap_last_uid": uids[:max_messages][-1]}
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass
    except (imaplib.IMAP4.error, OSError) as e:
        raise PlatformError(f"IMAP: {e.__class__.__name__}: {str(e)[:200]}") from e
    return out


# ---------------------------------------------------------------- Despacho


def send(ch: Channel, out: Outgoing) -> str:
    if ch.kind == "whatsapp":
        return wa_send(ch, out)
    if ch.kind in ("messenger", "instagram"):
        return meta_send(ch, out)
    if ch.kind == "email":
        return email_send(ch, out)
    raise PlatformError("Canal sem envio externo.")


def test_connection(ch: Channel) -> str:
    if ch.kind == "whatsapp":
        return wa_test(ch)
    if ch.kind in ("messenger", "instagram"):
        return meta_test(ch)
    if ch.kind == "email":
        return email_test(ch)
    return "O chat do website não precisa de ligação externa."
