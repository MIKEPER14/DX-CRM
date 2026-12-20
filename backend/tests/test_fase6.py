"""Fase 6: caixa de entrada omnicanal (WhatsApp, Messenger, Instagram, email, chat do website e agentes).

Nenhum teste fala com as plataformas reais: o HTTP passa por um simulador (MockTransport) e o SMTP/IMAP são
substituídos por objetos falsos. Verifica-se também que, em modo de teste, nada é enviado.
"""
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app.config import get_settings
from app.db import new_session, set_rls, system_session
from app.main import app
from app.models import Contact, Conversation, Lead, Opportunity, Role
from app.services import channel_providers as prov
from app.services import platform_http

from .conftest import client_for, make_user
from .test_fase5 import FakePlatforms

SECRET = "segredo-meta-teste"
VERIFY = "verificar-123"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _clean_channels():
    """Os IDs dos números/páginas são únicos em todo o CRM: cada teste começa sem canais."""
    yield
    with system_session() as db:
        db.execute(text("DELETE FROM channels"))


@pytest.fixture
def meta_env(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", VERIFY)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fake():
    f = FakePlatforms()
    n = {"i": 0}

    def wa_msg(req):
        n["i"] += 1
        return {"messaging_product": "whatsapp", "messages": [{"id": f"wamid.OUT{n['i']}"}]}

    f.add("POST", "https://graph.facebook.com/v27.0/1111111111/messages", wa_msg)
    f.add("GET", "https://graph.facebook.com/v27.0/1111111111",
          lambda r: {"display_phone_number": "+351 910 000 000", "verified_name": "Empresa Teste"})
    f.add("GET", "https://graph.facebook.com/v27.0/2222222222/message_templates", lambda r: {"data": [
        {"name": "confirmacao", "language": "pt_PT", "category": "UTILITY", "status": "APPROVED",
         "components": [{"type": "BODY", "text": "Olá {{1}}, até {{2}}."}]},
        {"name": "promo", "language": "pt_PT", "category": "MARKETING", "status": "APPROVED",
         "components": [{"type": "BODY", "text": "Novidades!"}]},
        {"name": "pendente", "language": "pt_PT", "category": "UTILITY", "status": "PENDING", "components": []}]})
    f.add("GET", "https://graph.facebook.com/v27.0/MEDIA1",
          lambda r: {"url": "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=MEDIA1",
                     "mime_type": "image/png"})
    f.add("GET", "https://lookaside.fbsbx.com/", lambda r: httpx.Response(200, content=PNG,
                                                                          headers={"content-type": "image/png"}))
    f.add("POST", "https://graph.facebook.com/v27.0/3333333333/messages",
          lambda r: {"recipient_id": "PSID1", "message_id": f"m_out{len(f.calls)}"})
    f.add("GET", "https://graph.facebook.com/v27.0/3333333333", lambda r: {"name": "Página Teste"})
    f.add("GET", "https://graph.facebook.com/v27.0/PSID1", lambda r: {"first_name": "Rita", "last_name": "Messenger"})
    platform_http.set_transport(httpx.MockTransport(f.handler))
    yield f
    platform_http.set_transport(None)


def _sig(raw: bytes) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()


def _hook(payload: dict):
    raw = json.dumps(payload).encode()
    return TestClient(app).post("/api/v1/public/meta/webhook", content=raw,
                                headers={"X-Hub-Signature-256": _sig(raw), "Content-Type": "application/json"})


def _wa_payload(pnid="1111111111", wa_id="351912000111", mid="wamid.IN1", body="Olá, quero um orçamento",
                name="Joana Teste", msg_type="text", extra=None):
    msg = {"from": wa_id, "id": mid, "timestamp": str(int(datetime.now(UTC).timestamp())), "type": msg_type}
    if msg_type == "text":
        msg["text"] = {"body": body}
    msg.update(extra or {})
    return {"object": "whatsapp_business_account", "entry": [{"id": "2222222222", "changes": [{"field": "messages",
            "value": {"messaging_product": "whatsapp", "metadata": {"phone_number_id": pnid},
                      "contacts": [{"wa_id": wa_id, "profile": {"name": name}}], "messages": [msg]}}]}]}


def _status_payload(wamid, status, pnid="1111111111"):
    return {"object": "whatsapp_business_account", "entry": [{"id": "2222222222", "changes": [{"field": "messages",
            "value": {"metadata": {"phone_number_id": pnid}, "statuses": [{"id": wamid, "status": status}]}}]}]}


def _wa_channel(c):
    r = c.post("/api/v1/channels", json={"kind": "whatsapp", "name": "WhatsApp Comercial",
                                         "config": {"phone_number_id": "1111111111", "waba_id": "2222222222"},
                                         "secrets": {"access_token": "EAAG-token-teste"}})
    assert r.status_code == 201, r.text
    return r.json()


def _set(conv_id, **values):
    with system_session() as db:
        db.execute(update(Conversation).where(Conversation.id == conv_id).values(**values))


def _conv_list(c, **params):
    r = c.get("/api/v1/inbox/conversations", params=params)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def test_webhook_meta_verificacao_e_assinatura(tenant_a, meta_env, fake):
    pub = TestClient(app)
    ok = pub.get("/api/v1/public/meta/webhook", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY,
                                                         "hub.challenge": "12345"})
    assert ok.status_code == 200 and ok.text == "12345"
    assert pub.get("/api/v1/public/meta/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "errado",
                                                           "hub.challenge": "1"}).status_code == 403
    c = client_for(tenant_a["admin_email"])
    _wa_channel(c)
    raw = json.dumps(_wa_payload()).encode()
    assert pub.post("/api/v1/public/meta/webhook", content=raw).status_code == 403  # sem assinatura
    assert pub.post("/api/v1/public/meta/webhook", content=raw,
                    headers={"X-Hub-Signature-256": "sha256=" + "0" * 64}).status_code == 403
    assert _conv_list(c) == []
    assert _hook(_wa_payload()).json() == {"received": 1}
    # Canal desconhecido: ignorado sem erro (a Meta não deve repetir)
    assert _hook(_wa_payload(pnid="9999999999", mid="wamid.X")).json() == {"received": 0}


def test_whatsapp_lead_conversa_janela_modelos_modo_teste_e_producao(tenant_a, meta_env, fake):
    c = client_for(tenant_a["admin_email"])
    ch = _wa_channel(c)
    assert ch["mode"] == "test" and "access_token" not in json.dumps(ch["config"]) and ch["secrets_set"] == {
        "access_token": True}
    assert "EAAG" not in c.get("/api/v1/channels").text
    assert _hook(_wa_payload()).json() == {"received": 1}
    assert _hook(_wa_payload()).json() == {"received": 0}  # idempotente (mesmo ID)
    [conv] = _conv_list(c)
    assert conv["unread_count"] == 1 and conv["display_name"] == "Joana Teste" and conv["channel"]["kind"] == "whatsapp"
    with system_session() as db:
        contact = db.get(Contact, __import__("uuid").UUID(conv["contact_id"]))
        assert contact.phone == "+351912000111" and contact.whatsapp == "+351912000111"
        lead = db.scalar(select(Lead).where(Lead.contact_id == contact.id))
        assert lead.channel == "whatsapp"
        opp = db.get(Opportunity, __import__("uuid").UUID(conv["opportunity_id"]))
        assert opp.unread_messages == 1
    detail = c.get(f"/api/v1/inbox/conversations/{conv['id']}").json()
    assert detail["window"]["free_text"] and "modo de teste" in detail["mode_note"]
    assert c.post(f"/api/v1/inbox/conversations/{conv['id']}/read").status_code == 200
    assert _conv_list(c)[0]["unread_count"] == 0

    # Modo de teste: fica registada, nada é enviado à Meta
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"body": "Olá Joana!"})
    assert r.status_code == 201 and r.json()["status"] == "test"
    assert fake.find("POST", "/messages") == []
    # Nota interna
    n = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"kind": "note", "body": "Cliente VIP"})
    assert n.json()["direction"] == "note"

    # Produção: exige confirmação e teste de ligação
    assert c.post(f"/api/v1/channels/{ch['id']}/mode", json={"mode": "live"}).status_code == 400
    live = c.post(f"/api/v1/channels/{ch['id']}/mode", json={"mode": "live", "confirm": True})
    assert live.status_code == 200 and live.json()["mode"] == "live", live.text
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"body": "Proposta enviada."})
    assert r.json()["status"] == "sent"
    [sent] = fake.find("POST", "1111111111/messages")
    body = json.loads(sent.content)
    assert body["to"] == "351912000111" and body["text"]["body"] == "Proposta enviada."
    assert sent.headers["authorization"] == "Bearer EAAG-token-teste"
    _hook(_status_payload("wamid.OUT1", "delivered"))
    _hook(_status_payload("wamid.OUT1", "read"))
    _hook(_status_payload("wamid.OUT1", "delivered"))  # não regride
    msgs = c.get(f"/api/v1/inbox/conversations/{conv['id']}").json()["messages"]
    assert [m["status"] for m in msgs if m["direction"] == "out"] == ["test", "read"]

    # Fora das 24 h: só modelos aprovados
    _set(conv["id"], last_inbound_at=datetime.now(UTC) - timedelta(hours=30))
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"body": "Ainda aí?"})
    assert r.status_code == 422 and "24 h" in r.json()["detail"]
    tpl = {"name": "confirmacao", "language": "pt_PT", "params": ["Joana", "amanhã"]}
    assert c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"template": tpl}).status_code == 422
    assert c.post(f"/api/v1/channels/{ch['id']}/templates/sync").json() == {"synced": 3}
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"template": tpl})
    assert r.status_code == 201 and r.json()["status"] == "sent", r.text
    sent = json.loads(fake.find("POST", "1111111111/messages")[-1].content)
    assert sent["type"] == "template" and sent["template"]["components"][0]["parameters"][1]["text"] == "amanhã"
    assert c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages",
                  json={"template": {"name": "pendente"}}).status_code == 422
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"template": {"name": "promo"}})
    assert r.status_code == 422 and "consentimento" in r.json()["detail"]

    # Imagem recebida: descarregada (simulada) e guardada como documento do contacto
    assert _hook(_wa_payload(mid="wamid.IMG", msg_type="image",
                             extra={"image": {"id": "MEDIA1", "mime_type": "image/png", "caption": "Logótipo"}})
                 ).json() == {"received": 1}
    [img] = [m for m in c.get(f"/api/v1/inbox/conversations/{conv['id']}").json()["messages"] if m["attachments"]]
    assert img["body"] == "Logótipo" and img["attachments"][0]["document_id"]
    assert c.get(f"/api/v1/documents/{img['attachments'][0]['document_id']}/download").content == PNG

    # Pedido de exclusão: STOP bloqueia novos envios
    _hook(_wa_payload(mid="wamid.STOP", body="STOP"))
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"template": tpl})
    assert r.status_code == 422 and "não ser contactado" in r.json()["detail"]
    with system_session() as db:
        assert db.get(Contact, __import__("uuid").UUID(conv["contact_id"])).consent_marketing is False


def test_messenger_instagram_regras_da_meta(tenant_a, meta_env, fake):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/channels", json={"kind": "messenger", "name": "Página", "config": {"page_id": "3333333333"},
                                         "secrets": {"page_access_token": "EAAP-pagina"}})
    assert r.status_code == 201, r.text
    ch = r.json()
    ig = c.post("/api/v1/channels", json={"kind": "instagram", "name": "IG",
                                          "config": {"page_id": "3333333333", "ig_account_id": "4444444444"},
                                          "secrets": {"page_access_token": "EAAP-pagina"}})
    assert ig.status_code == 201, ig.text
    assert c.post(f"/api/v1/channels/{ch['id']}/mode", json={"mode": "live", "confirm": True}).status_code == 200
    now = int(datetime.now(UTC).timestamp() * 1000)
    page = {"object": "page", "entry": [{"id": "3333333333", "time": now, "messaging": [
        {"sender": {"id": "PSID1"}, "recipient": {"id": "3333333333"}, "timestamp": now,
         "message": {"mid": "m_1", "text": "Olá, fazem lojas online?"}},
        {"sender": {"id": "3333333333"}, "recipient": {"id": "PSID1"}, "timestamp": now,
         "message": {"mid": "m_echo", "text": "eco", "is_echo": True}}]}]}
    assert _hook(page).json() == {"received": 1}
    insta = {"object": "instagram", "entry": [{"id": "4444444444", "time": now, "messaging": [
        {"sender": {"id": "IGSID9"}, "recipient": {"id": "4444444444"}, "timestamp": now,
         "message": {"mid": "ig_1", "text": "Preço?"}}]}]}
    assert _hook(insta).json() == {"received": 1}
    convs = {x["channel"]["kind"]: x for x in _conv_list(c)}
    assert convs["messenger"]["display_name"] == "Rita Messenger"  # perfil lido em produção
    assert convs["instagram"]["channel"]["mode"] == "test"
    cid = convs["messenger"]["id"]
    assert c.post(f"/api/v1/inbox/conversations/{cid}/messages", json={"body": "Sim!"}).json()["status"] == "sent"
    sent = fake.find("POST", "3333333333/messages")[-1]
    assert json.loads(sent.content)["messaging_type"] == "RESPONSE" and "access_token=EAAP-pagina" in str(sent.url)
    # Entre 24 h e 7 dias: só respostas humanas, com a etiqueta HUMAN_AGENT
    _set(cid, last_inbound_at=datetime.now(UTC) - timedelta(days=3))
    assert c.post(f"/api/v1/inbox/conversations/{cid}/messages", json={"body": "Ainda precisa?"}).status_code == 201
    body = json.loads(fake.find("POST", "3333333333/messages")[-1].content)
    assert body["messaging_type"] == "MESSAGE_TAG" and body["tag"] == "HUMAN_AGENT"
    _set(cid, last_inbound_at=datetime.now(UTC) - timedelta(days=8))
    assert c.post(f"/api/v1/inbox/conversations/{cid}/messages", json={"body": "Olá?"}).status_code == 422
    # Instagram em teste: o anexo fica registado mas nada é enviado (anexos suportados desde a Fase 7)
    att = c.post("/api/v1/inbox/attachments", data={"conversation_id": convs["instagram"]["id"]},
                 files={"file": ("logo.png", PNG, "image/png")})
    assert att.status_code == 201
    r = c.post(f"/api/v1/inbox/conversations/{convs['instagram']['id']}/messages",
               json={"body": "Veja", "attachment_ids": [att.json()["document_id"]]})
    assert r.status_code == 201 and r.json()["status"] == "test"
    assert len(fake.find("POST", "/messages")) == 2 and not fake.find("POST", "message_attachments")


class FakeSMTP:
    sent: list = []

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


def _raw_email(uid, subject="Pedido de orçamento", frm="Bruno Email <bruno@cliente.example>"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, "geral@empresa.example", subject
    m["Message-ID"] = f"<msg{uid}@cliente.example>"
    m.set_content(f"Olá, gostava de um orçamento. ({uid})")
    m.add_attachment(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", maintype="application", subtype="pdf",
                     filename="briefing.pdf")
    return m.as_bytes()


class FakeIMAP:
    mailbox: dict = {}

    def select(self, folder, readonly=False):
        assert readonly is True  # nunca altera a caixa de correio
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        if cmd == "search":
            return "OK", [" ".join(str(u) for u in sorted(FakeIMAP.mailbox)).encode()]
        assert "PEEK" in args[1]  # não marca como lido
        u = int(args[0])
        return "OK", [(f"{u} (BODY[] {{1}}".encode(), FakeIMAP.mailbox[u]), b")"]

    def logout(self):
        pass


def test_email_leitura_imap_e_resposta_smtp(tenant_a, monkeypatch):
    FakeSMTP.sent, FakeIMAP.mailbox = [], {7: _raw_email(7)}
    monkeypatch.setattr(prov, "_smtp", lambda cfg, sec: FakeSMTP())
    monkeypatch.setattr(prov, "_imap", lambda cfg, sec: FakeIMAP())
    c = client_for(tenant_a["admin_email"])
    cfg = {"address": "Geral@Empresa.example", "smtp_host": "smtp.empresa.example", "smtp_port": 587,
           "smtp_user": "geral", "imap_host": "imap.empresa.example", "imap_port": 993, "imap_user": "geral",
           "create_leads": True}
    r = c.post("/api/v1/channels", json={"kind": "email", "name": "Geral", "config": cfg,
                                         "secrets": {"smtp_password": "x1", "imap_password": "x2"}})
    assert r.status_code == 201, r.text
    ch = r.json()
    assert ch["external_id"] == "geral@empresa.example"
    first = c.post(f"/api/v1/channels/{ch['id']}/poll").json()
    assert first["imported"] == 0 and "ponto de partida" in first["message"]  # não importa o histórico
    FakeIMAP.mailbox[8] = _raw_email(8)
    assert c.post(f"/api/v1/channels/{ch['id']}/poll").json()["imported"] == 1
    assert c.post(f"/api/v1/channels/{ch['id']}/poll").json()["imported"] == 0
    [conv] = _conv_list(c, kind="email")
    assert conv["subject"] == "Pedido de orçamento" and conv["contact_id"]
    detail = c.get(f"/api/v1/inbox/conversations/{conv['id']}").json()
    assert detail["messages"][0]["attachments"][0]["filename"] == "briefing.pdf"
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"body": "Obrigado, segue proposta."})
    assert r.json()["status"] == "test" and FakeSMTP.sent == []  # modo de teste
    assert c.post(f"/api/v1/channels/{ch['id']}/mode", json={"mode": "live", "confirm": True}).status_code == 200
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"body": "Em anexo."})
    assert r.json()["status"] == "sent"
    [msg] = FakeSMTP.sent
    assert msg["To"] == "bruno@cliente.example" and msg["Subject"] == "Re: Pedido de orçamento"
    assert msg["In-Reply-To"] == "<msg8@cliente.example>"


def test_chat_do_website_dominios_lead_e_respostas(tenant_a):
    c = client_for(tenant_a["admin_email"])
    ch = c.post("/api/v1/channels", json={"kind": "webchat", "name": "Site",
                                          "config": {"allowed_domains": "https://www.cliente.pt/, outro.pt"}}).json()
    assert ch["external_id"].startswith("dxc_") and ch["config"]["allowed_domains"] == ["www.cliente.pt", "outro.pt"]
    assert 'data-chat="' + ch["external_id"] in ch["snippet"]
    assert c.post(f"/api/v1/channels/{ch['id']}/mode", json={"mode": "live", "confirm": True}).status_code == 422
    pub = TestClient(app)
    base = f"/api/v1/public/chat/{ch['external_id']}"
    good = {"Origin": "https://www.cliente.pt"}
    assert pub.get(base + "/config", headers={"Origin": "https://mau.example"}).status_code == 403
    assert pub.get(base + "/config", headers=good).json()["title"] == "Fale connosco"
    assert pub.get("/api/v1/public/chat.js").status_code == 200
    token = "a" * 32
    assert pub.post(base + "/messages", json={"token": token, "text": "Olá"},
                    headers={"Origin": "https://mau.example"}).status_code == 403
    assert pub.post(base + "/messages", json={"token": "curto", "text": "Olá"}, headers=good).status_code == 422
    r = pub.post(base + "/messages", json={"token": token, "text": "Olá, têm disponibilidade?"}, headers=good)
    assert r.status_code == 200 and r.json()["message"]["from"] == "visitor"
    [conv] = _conv_list(c, kind="webchat")
    assert conv["contact_id"] is None  # sem email/telefone ainda não há lead
    pub.post(base + "/messages", json={"token": token, "text": "O meu email é este", "email": "vis@cliente.pt",
                                       "name": "Vera Visitante"}, headers=good)
    conv = _conv_list(c, kind="webchat")[0]
    assert conv["contact_id"] and conv["opportunity_id"] and conv["unread_count"] == 2
    r = c.post(f"/api/v1/inbox/conversations/{conv['id']}/messages", json={"body": "Olá Vera! Temos sim."})
    assert r.json()["status"] == "sent"
    msgs = pub.get(base + "/messages", params={"token": token}, headers=good).json()["messages"]
    assert [m["from"] for m in msgs] == ["visitor", "visitor", "team"] and msgs[-1]["text"] == "Olá Vera! Temos sim."
    # Outro visitante não vê esta conversa
    assert pub.get(base + "/messages", params={"token": "b" * 32}, headers=good).json() == {"messages": []}
    assert pub.post("/api/v1/public/chat/dxc_inexistente/messages", json={"token": token, "text": "x"},
                    headers=good).status_code == 404


def test_agente_virtual_transferencia_resposta_e_devolucao(tenant_a, meta_env, fake):
    from .test_fase4 import _agent

    c = client_for(tenant_a["admin_email"])
    _wa_channel(c)
    _hook(_wa_payload(wa_id="351913000222", mid="wamid.AG1", name="Paulo Agente"))
    [conv] = _conv_list(c)
    _, no_scope = _agent(c, tenant_a, ["leads:create"])
    assert no_scope.get("/api/v1/agent/inbox/conversations").status_code == 403
    _, ag = _agent(c, tenant_a, ["inbox:reply"])
    assert ag.get("/api/v1/agent/inbox/conversations").json() == {"conversations": []}
    assert ag.post(f"/api/v1/agent/inbox/conversations/{conv['id']}/messages",
                   json={"body": "Olá"}).status_code == 409  # está com um humano
    r = c.patch(f"/api/v1/inbox/conversations/{conv['id']}", json={"handled_by": "agent"})
    assert r.status_code == 200 and r.json()["handled_by"] == "agent" and r.json()["agent_paused"] is False
    [item] = ag.get("/api/v1/agent/inbox/conversations").json()["conversations"]
    assert item["id"] == conv["id"] and item["unread_count"] == 1
    hist = ag.get(f"/api/v1/agent/inbox/conversations/{conv['id']}/messages").json()
    assert hist["can_reply"] and hist["messages"][0]["body"] == "Olá, quero um orçamento"
    r = ag.post(f"/api/v1/agent/inbox/conversations/{conv['id']}/messages", json={"body": "Olá Paulo, sou o Rafael."})
    assert r.status_code == 201 and r.json()["status"] == "test" and r.json()["sender"] == "agent"
    assert fake.find("POST", "/messages") == []
    # Fora das 24 h o agente não pode responder (nem com HUMAN_AGENT)
    _set(conv["id"], last_inbound_at=datetime.now(UTC) - timedelta(hours=26))
    assert ag.post(f"/api/v1/agent/inbox/conversations/{conv['id']}/messages", json={"body": "?"}).status_code == 422
    # O agente devolve a conversa a um comercial
    assert ag.post(f"/api/v1/agent/inbox/conversations/{conv['id']}/handoff",
                   json={"reason": "Pede reunião"}).json()["handled_by"] == "human"
    d = c.get(f"/api/v1/inbox/conversations/{conv['id']}").json()
    assert d["handled_by"] == "human" and d["unread_count"] >= 1 and "Pede reunião" in d["messages"][-1]["body"]
    # Comercial assume: o agente fica em pausa
    c.patch(f"/api/v1/inbox/conversations/{conv['id']}", json={"handled_by": "agent"})
    d = c.patch(f"/api/v1/inbox/conversations/{conv['id']}", json={"handled_by": "human"}).json()
    assert d["agent_paused"] is True
    assert ag.post(f"/api/v1/agent/inbox/conversations/{conv['id']}/messages", json={"body": "x"}).status_code == 409


def test_permissoes_isolamento_e_respostas_rapidas(tenant_a, tenant_b, meta_env, fake):
    c = client_for(tenant_a["admin_email"])
    ch = _wa_channel(c)
    cb = client_for(tenant_b["admin_email"])
    dup = cb.post("/api/v1/channels", json={"kind": "whatsapp", "name": "Cópia",
                                            "config": {"phone_number_id": "1111111111", "waba_id": "5"}})
    assert dup.status_code in (409, 422)
    _hook(_wa_payload(wa_id="351914000001", mid="wamid.P1", name="Cliente Um"))
    _hook(_wa_payload(wa_id="351914000002", mid="wamid.P2", name="Cliente Dois"))
    convs = _conv_list(c)
    assert len(convs) == 2
    # Outra empresa não vê nada
    assert _conv_list(cb) == [] and cb.get(f"/api/v1/inbox/conversations/{convs[0]['id']}").status_code == 404
    s = new_session()
    try:
        set_rls(s, tenant_ids=[tenant_b["tenant_id"]])
        for table in ("channels", "conversations", "messages", "quick_replies", "message_templates"):
            assert s.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"),
                             {"t": tenant_a["tenant_id"]}).scalar() == 0
    finally:
        s.close()
    # Comercial: vê as suas e as sem responsável; não vê as de outro comercial
    s1_id, s1 = make_user(Role.sales, tenant_a["tenant_id"])
    s2_id, s2 = make_user(Role.sales, tenant_a["tenant_id"])
    _set(convs[0]["id"], assigned_user_id=s1_id)
    with system_session() as db:
        db.execute(update(Opportunity).where(Opportunity.id == __import__("uuid").UUID(convs[0]["opportunity_id"]))
                   .values(owner_id=s1_id))
    c1, c2 = client_for(s1), client_for(s2)
    assert {x["id"] for x in _conv_list(c1)} == {convs[0]["id"], convs[1]["id"]}
    assert {x["id"] for x in _conv_list(c2)} == {convs[1]["id"]}
    assert c2.get(f"/api/v1/inbox/conversations/{convs[0]['id']}").status_code == 404
    assert c2.patch(f"/api/v1/inbox/conversations/{convs[1]['id']}",
                    json={"assigned_user_id": str(s1_id)}).status_code == 403
    assert c2.patch(f"/api/v1/inbox/conversations/{convs[1]['id']}",
                    json={"assigned_user_id": str(s2_id)}).json()["assigned_user_name"]
    assert c1.get("/api/v1/channels").status_code == 403  # configuração só para administradores
    # Consulta: lê mas não responde
    _, v = make_user(Role.viewer, tenant_a["tenant_id"])
    cv = client_for(v)
    assert cv.get("/api/v1/inbox/counts").json()["unread"] == 2
    assert cv.post(f"/api/v1/inbox/conversations/{convs[1]['id']}/messages", json={"body": "x"}).status_code == 403
    # Respostas rápidas
    r = c.post("/api/v1/inbox/quick-replies", json={"shortcut": "ola", "title": "Olá", "body": "Olá! Como podemos ajudar?"})
    assert r.status_code == 201
    assert c.post("/api/v1/inbox/quick-replies", json={"shortcut": "ola", "title": "x", "body": "y"}).status_code == 409
    assert [q["shortcut"] for q in c1.get("/api/v1/inbox/quick-replies").json()] == ["ola"]
    assert cb.get("/api/v1/inbox/quick-replies").json() == []
    assert c1.post("/api/v1/inbox/quick-replies", json={"shortcut": "x", "title": "x", "body": "y"}).status_code == 403
    # Histórico de comunicações e eliminação protegida
    hist = c.get("/api/v1/inbox/messages", params={"kind": "whatsapp"}).json()
    assert hist["total"] == 2 and hist["items"][0]["channel"]["kind"] == "whatsapp"
    assert c.delete(f"/api/v1/channels/{ch['id']}").status_code == 409
    assert c.patch(f"/api/v1/channels/{ch['id']}", json={"enabled": False}).json()["enabled"] is False
    assert _hook(_wa_payload(wa_id="351914000003", mid="wamid.P3")).json() == {"received": 0}  # desativado
    cat = {i["key"]: i for i in c.get("/api/v1/integrations/catalog").json()}
    assert cat["whatsapp"]["status"] == "available" and cat["webchat"]["status"] == "available"
