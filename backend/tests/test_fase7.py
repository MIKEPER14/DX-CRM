"""Fase 7: planos e módulos por cliente, newsletters (Brevo, Mailchimp, Klaviyo), Infinity Response e anexos Meta.

Nenhum teste fala com plataformas reais: todo o HTTP passa por `platform_http` com um MockTransport.
"""
import base64
import hashlib
import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import system_session
from app.main import app
from app.models import Contact, ExternalContactLink, Lead, LeadStatus, Role, Tenant
from app.services import platform_http

from .conftest import client_for, make_user
from .test_fase4 import _agent
from .test_fase5 import FakePlatforms
from .test_fase6 import PNG, _hook, meta_env  # noqa: F401 — fixture reutilizada


@pytest.fixture
def fake():
    f = FakePlatforms()
    platform_http.set_transport(httpx.MockTransport(f.handler))
    yield f
    platform_http.set_transport(None)


@pytest.fixture(autouse=True)
def _clean_channels():
    yield
    with system_session() as db:
        db.execute(text("DELETE FROM channels"))


def _super():
    _, email = make_user(Role.super_admin)
    return client_for(email)


def _lead(c, **kw):
    r = c.post("/api/v1/leads", json={"first_name": "Teste", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _contacts(tenant_id, **filters):
    with system_session() as db:
        q = select(Contact).where(Contact.tenant_id == tenant_id)
        for k, v in filters.items():
            q = q.where(getattr(Contact, k) == v)
        return [(c.id, c.email, c.tags, c.consent_marketing) for c in db.scalars(q)]


def _set_consent(tenant_id, email, value):
    with system_session() as db:
        db.execute(text("UPDATE contacts SET consent_marketing = :v WHERE tenant_id = :t AND email = :e"),
                   {"v": value, "t": tenant_id, "e": email})


# ---------------------------------------------------------------- planos e módulos


def test_planos_e_modulos_bloqueiam_menu_e_backend(tenant_a, tenant_b):
    sa = _super()
    tid = str(tenant_a["tenant_id"])
    c = client_for(tenant_a["admin_email"])
    # Empresas sem plano escolhido mantêm todos os módulos.
    me = c.get("/api/v1/auth/me").json()
    assert "comunicacoes" in me["tenants"][0]["modules"] and "infinity" in me["tenants"][0]["modules"]
    wh = c.post("/api/v1/webhooks", json={"name": "WP", "pipeline_id": str(tenant_a["pipeline_id"]),
                                          "stage_id": str(tenant_a["stages"][0])}).json()
    key, ag = _agent(c, tenant_a, ["contacts:read"])
    assert ag.get("/api/v1/agent/me").status_code == 200

    # Só o Super Administrador altera planos e módulos.
    assert c.patch(f"/api/v1/tenants/{tid}", json={"plan": "premium"}).status_code == 403
    assert c.patch(f"/api/v1/tenants/{tid}", json={"modules": ["crm"]}).status_code == 403
    cat = sa.get("/api/v1/tenants/plans").json()
    assert [p["key"] for p in cat["plans"]] == ["base", "pro", "premium"]
    r = sa.patch(f"/api/v1/tenants/{tid}", json={"plan": "base"})
    assert r.status_code == 200 and r.json()["plan"] == "base" and r.json()["restricted"]
    assert r.json()["modules"] == ["crm", "tarefas", "captacao"]
    assert sa.patch(f"/api/v1/tenants/{tid}", json={"modules": ["crm", "voar"]}).status_code == 422

    me = c.get("/api/v1/auth/me").json()
    assert me["tenants"][0]["modules"] == ["crm", "tarefas", "captacao"] and me["tenants"][0]["plan"] == "base"
    # Núcleo e módulos contratados funcionam; os restantes são recusados pelo backend.
    assert c.get("/api/v1/leads").status_code == 200
    assert c.get("/api/v1/tasks").status_code == 200
    for url in ("/api/v1/inbox/conversations", "/api/v1/channels", "/api/v1/proposals", "/api/v1/marketing/overview",
                "/api/v1/newsletters/connections", "/api/v1/reports/catalog", "/api/v1/agents/keys",
                "/api/v1/conversions/settings", "/api/v1/infinity"):
        r = c.get(url)
        assert r.status_code == 403, url
        assert r.json()["detail"]["code"] == "module_not_contracted"
    # API do agente (Rafael) também fica bloqueada.
    r = ag.get("/api/v1/agent/me")
    assert r.status_code == 403 and r.json()["detail"]["module"] == "agentes"
    # Webhook de captação continua (módulo contratado).
    pub = TestClient(app)
    hook = f"/api/v1/hooks/{wh['url'].rsplit('/', 1)[1]}"
    assert pub.post(hook, headers={"X-DX-Webhook-Token": wh["secret"]},
                    json={"email": "lead@x.example", "name": "Lia"}).status_code in (200, 201)

    # Plano personalizado: só núcleo + comunicações; a captação deixa de aceitar leads.
    r = sa.patch(f"/api/v1/tenants/{tid}", json={"plan": "personalizado", "modules": ["comunicacoes"]})
    assert r.json()["plan"] == "personalizado" and r.json()["modules"] == ["crm", "comunicacoes"]
    assert c.get("/api/v1/inbox/conversations").status_code == 200
    assert c.get("/api/v1/tasks").status_code == 403
    assert pub.post(hook, headers={"X-DX-Webhook-Token": wh["secret"]}, json={"email": "z@x.example"}).status_code == 403
    # Outra empresa não é afetada e o cliente só vê a sua empresa na lista.
    cb = client_for(tenant_b["admin_email"])
    assert cb.get("/api/v1/tasks").status_code == 200
    names = [t["name"] for t in c.get("/api/v1/tenants").json()]
    assert names == ["Empresa A"]
    assert c.patch(f"/api/v1/tenants/{tenant_b['tenant_id']}", json={"name": "Outra"}).status_code == 403
    # Super Administrador em vista global não é limitado; com a empresa selecionada vê o que o cliente vê.
    assert sa.get("/api/v1/tasks").status_code == 200
    sa.headers["X-DX-Tenant"] = tid
    assert sa.get("/api/v1/tasks").status_code == 403
    # Voltar a "sem restrições".
    del sa.headers["X-DX-Tenant"]
    assert sa.patch(f"/api/v1/tenants/{tid}", json={"plan": "standard"}).json()["restricted"] is False
    assert c.get("/api/v1/tasks").status_code == 200
    audit = sa.get("/api/v1/audit").json()
    items = audit["items"] if isinstance(audit, dict) else audit
    assert any(a["action"] == "tenant_plan_changed" for a in items)


# ---------------------------------------------------------------- newsletters


def _brevo_routes(f):
    f.add("GET", "https://api.brevo.com/v3/account", lambda r: {"companyName": "Cliente Teste", "email": "x@y.example"})
    f.add("GET", "https://api.brevo.com/v3/contacts/lists", lambda r: {"count": 2, "lists": [
        {"id": 7, "name": "Clientes", "uniqueSubscribers": 120}, {"id": 8, "name": "Leads", "uniqueSubscribers": 30}]})
    f.add("GET", "https://api.brevo.com/v3/emailCampaigns", lambda r: {"count": 1, "campaigns": [
        {"id": 55, "name": "Newsletter dezembro", "subject": "Novidades", "status": "sent",
         "sentDate": "2026-12-01T10:00:00Z", "createdAt": "2026-11-30T10:00:00Z",
         "statistics": {"globalStats": {"sent": 1000, "delivered": 980, "uniqueViews": 392, "viewed": 500,
                                        "uniqueClicks": 49, "clickers": 49, "unsubscriptions": 3, "hardBounces": 12,
                                        "softBounces": 8, "complaints": 1, "trackableViews": 400, "opensRate": 40,
                                        "appleMppOpens": 0}}}]})
    f.add("POST", "https://api.brevo.com/v3/contacts", lambda r: httpx.Response(201, json={"id": 1}))


def test_newsletter_brevo_estatisticas_consentimento_e_exclusoes(tenant_a, fake):
    _brevo_routes(fake)
    c = client_for(tenant_a["admin_email"])
    for i, (email, consent) in enumerate([("ana@x.example", True), ("bruno@x.example", True),
                                          ("carla@x.example", False), ("dario@x.example", None)]):
        _lead(c, email=email, first_name=f"P{i}")
        _set_consent(tenant_a["tenant_id"], email, consent)
    r = c.post("/api/v1/newsletters/connections", json={"provider": "brevo", "secrets": {"api_key": "xkeysib-teste"}})
    assert r.status_code == 201 and r.json()["secrets_set"] == ["api_key"] and "xkeysib" not in r.text
    cid = r.json()["id"]
    t = c.post(f"/api/v1/newsletters/connections/{cid}/test").json()
    assert t["ok"] and fake.find("GET", "/v3/account")[0].headers["api-key"] == "xkeysib-teste"
    s = c.post(f"/api/v1/newsletters/connections/{cid}/sync").json()
    assert s["ok"], s
    camp = c.get("/api/v1/newsletters/campaigns").json()
    row = camp["items"][0]
    assert row["recipients"] == 1000 and row["delivered"] == 980 and row["opens_unique"] == 392
    assert row["bounces"] == 20 and row["open_rate"] == 0.4 and row["revenue"] is None  # sem dados inventados
    assert camp["totals"]["campaigns"] == 1 and len(c.get("/api/v1/newsletters/lists").json()) == 2
    q = fake.find("GET", "/v3/emailCampaigns")[0].url.params
    assert q["status"] == "sent" and q["statistics"] == "globalStats"

    # Exclusões: manual, por ficheiro e exportação.
    assert c.post("/api/v1/newsletters/exclusions", json={"email": "Bruno@x.example"}).status_code == 201
    assert c.post("/api/v1/newsletters/exclusions", json={"email": "bruno@x.example"}).status_code == 409
    csv = "email\nnovo@x.example\ninvalido\n".encode()
    imp = c.post("/api/v1/newsletters/exclusions/import", files={"file": ("excl.csv", csv, "text/csv")}).json()
    assert imp == {"added": 1, "invalid": 1, "total": 2}
    assert "bruno@x.example" in c.get("/api/v1/newsletters/exclusions/export").text

    aud = c.get("/api/v1/newsletters/audience").json()
    assert aud["eligible"] == 1 and aud["skipped_excluded"] == 1 and aud["skipped_no_consent"] == 2

    # Modo de teste: nada é enviado à plataforma.
    p = c.post("/api/v1/newsletters/push", json={"connection_id": cid, "list_id": "7"}).json()
    assert p["status"] == "simulated" and p["eligible"] == 1 and not fake.find("POST", "/v3/contacts")
    # Produção exige confirmação; depois só o contacto com consentimento e não excluído é enviado.
    assert c.post(f"/api/v1/newsletters/connections/{cid}/mode", json={"mode": "live"}).status_code == 400
    assert c.post(f"/api/v1/newsletters/connections/{cid}/mode", json={"mode": "live", "confirm": True}).json()["mode"] == "live"
    assert c.post("/api/v1/newsletters/push", json={"connection_id": cid, "list_id": "7"}).status_code == 400
    p = c.post("/api/v1/newsletters/push", json={"connection_id": cid, "list_id": "7", "confirm": True}).json()
    assert p["status"] == "done" and p["sent"] == 1
    calls = fake.find("POST", "/v3/contacts")
    assert len(calls) == 1
    body = json.loads(calls[0].content)
    assert body["email"] == "ana@x.example" and body["listIds"] == [7] and body["updateEnabled"] is True
    assert c.post("/api/v1/newsletters/push", json={"connection_id": cid, "list_id": "999", "confirm": True}).status_code == 422
    # Nova chave: volta a modo de teste.
    r = c.patch(f"/api/v1/newsletters/connections/{cid}", json={"secrets": {"api_key": "xkeysib-nova"}}).json()
    assert r["mode"] == "test" and r["status"] == "pending"


def test_newsletter_mailchimp_e_klaviyo(tenant_a, fake):
    fake.add("GET", "https://us21.api.mailchimp.com/3.0/ping", lambda r: {"health_status": "Everything's Chimpy!"})
    fake.add("GET", "https://us21.api.mailchimp.com/3.0/lists", lambda r: {"lists": [
        {"id": "abc123", "name": "Audiência", "stats": {"member_count": 500}}], "total_items": 1})
    fake.add("GET", "https://us21.api.mailchimp.com/3.0/reports", lambda r: {"reports": [
        {"id": "r1", "campaign_title": "Black Friday", "subject_line": "-30%", "send_time": "2026-11-28T09:00:00+00:00",
         "emails_sent": 2000, "unsubscribed": 4, "bounces": {"hard_bounces": 10, "soft_bounces": 10},
         "opens": {"opens_total": 900, "unique_opens": 700, "open_rate": 0.357},
         "clicks": {"clicks_total": 150, "unique_clicks": 120, "click_rate": 0.061},
         "ecommerce": {"total_orders": 9, "total_revenue": 1234.5}, "list_id": "abc123"}], "total_items": 1})
    fake.add("PUT", "https://us21.api.mailchimp.com/3.0/lists/abc123/members/", lambda r: {"id": "x", "status": "subscribed"})
    c = client_for(tenant_a["admin_email"])
    _lead(c, email="Marta@x.example", first_name="Marta")
    _set_consent(tenant_a["tenant_id"], "marta@x.example", True)
    mc = c.post("/api/v1/newsletters/connections", json={"provider": "mailchimp",
                                                          "secrets": {"api_key": "0123abcd-us21"}}).json()
    assert c.post(f"/api/v1/newsletters/connections/{mc['id']}/sync").json()["ok"]
    call = fake.find("GET", "/3.0/reports")[0]
    assert call.headers["authorization"] == "Basic " + base64.b64encode(b"dxcrm:0123abcd-us21").decode()
    row = c.get("/api/v1/newsletters/campaigns", params={"connection_id": mc["id"]}).json()["items"][0]
    assert row["revenue"] == 1234.5 and row["conversions"] == 9 and row["delivered"] == 1980 and row["bounces"] == 20
    c.post(f"/api/v1/newsletters/connections/{mc['id']}/mode", json={"mode": "live", "confirm": True})
    p = c.post("/api/v1/newsletters/push", json={"connection_id": mc["id"], "list_id": "abc123", "confirm": True}).json()
    assert p["sent"] == 1
    put = fake.find("PUT", "/members/")[0]
    assert str(put.url).split("?")[0].endswith(hashlib.md5(b"marta@x.example").hexdigest())
    body = json.loads(put.content)
    assert body["status_if_new"] == "subscribed" and "status" not in body  # não reativa quem se descadastrou

    # Klaviyo: o relatório exige a métrica de conversão; sem ela a sincronização não inventa números.
    fake.add("GET", "https://a.klaviyo.com/api/lists", lambda r: {"data": [{"id": "Y6nRLr", "type": "list",
                                                                            "attributes": {"name": "Newsletter"}}],
                                                                  "links": {"next": None}})
    fake.add("POST", "https://a.klaviyo.com/api/campaign-values-reports", lambda r: {"data": {
        "type": "campaign-values-report", "attributes": {"results": [
            {"groupings": {"campaign_id": "C1", "campaign_message_id": "M1", "send_channel": "email"},
             "statistics": {"recipients": 300, "delivered": 295, "opens_unique": 120, "clicks_unique": 15,
                            "unsubscribe_uniques": 1, "bounced": 5, "spam_complaints": 0, "open_rate": 0.4068,
                            "click_rate": 0.0508, "conversions": 2, "conversion_value": 180.0}}]}}})
    fake.add("GET", "https://a.klaviyo.com/api/campaigns", lambda r: {"data": [
        {"id": "C1", "type": "campaign", "attributes": {"definition": {"name": "Campanha Natal"}}}]})
    fake.add("POST", "https://a.klaviyo.com/api/profile-subscription-bulk-create-jobs", lambda r: httpx.Response(202))
    kl = c.post("/api/v1/newsletters/connections", json={"provider": "klaviyo", "secrets": {"api_key": "pk_teste"}}).json()
    s = c.post(f"/api/v1/newsletters/connections/{kl['id']}/sync").json()
    assert not s["ok"] and "métrica de conversão" in s["message"]
    c.patch(f"/api/v1/newsletters/connections/{kl['id']}", json={"config": {"conversion_metric_id": "RESQ6t"}})
    assert c.post(f"/api/v1/newsletters/connections/{kl['id']}/sync").json()["ok"]
    rep = fake.find("POST", "campaign-values-reports")[-1]
    assert rep.headers["revision"] == "2026-10-15" and rep.headers["authorization"] == "Klaviyo-API-Key pk_teste"
    assert json.loads(rep.content)["data"]["attributes"]["conversion_metric_id"] == "RESQ6t"
    row = c.get("/api/v1/newsletters/campaigns", params={"connection_id": kl["id"]}).json()["items"][0]
    assert row["name"] == "Campanha Natal" and row["revenue"] == 180.0 and row["opens_unique"] == 120
    c.post(f"/api/v1/newsletters/connections/{kl['id']}/mode", json={"mode": "live", "confirm": True})
    p = c.post("/api/v1/newsletters/push", json={"connection_id": kl["id"], "list_id": "Y6nRLr", "confirm": True}).json()
    assert p["sent"] == 1
    job = json.loads(fake.find("POST", "profile-subscription-bulk-create-jobs")[0].content)["data"]
    assert job["relationships"]["list"]["data"]["id"] == "Y6nRLr"
    prof = job["attributes"]["profiles"]["data"][0]["attributes"]
    assert prof["subscriptions"]["email"]["marketing"]["consent"] == "SUBSCRIBED"
    # Ligações demo nunca comunicam com plataformas.
    with system_session() as db:
        db.execute(text("UPDATE newsletter_connections SET is_demo = true WHERE id = :i"), {"i": kl["id"]})
    assert c.post(f"/api/v1/newsletters/connections/{kl['id']}/sync").status_code == 422


# ---------------------------------------------------------------- Infinity Response


def _infinity_routes(f, store):
    def search(req):
        body = json.loads(req.content)
        assert body["locationId"] == "LOC123" and req.headers["version"] == "v3"
        assert req.headers["authorization"] == "Bearer pit-teste"
        if body["pageLimit"] == 1:
            return {"contacts": [], "total": len(store)}
        start = (body["page"] - 1) * body["pageLimit"]
        return {"contacts": store[start:start + body["pageLimit"]], "total": len(store)}

    def upsert(req):
        body = json.loads(req.content)
        f.upserts.append(body)
        return httpx.Response(201, json={"new": True, "contact": {"id": f"ext-{body.get('email')}"}})

    f.upserts = []
    f.add("POST", "https://services.leadconnectorhq.com/contacts/search", search)
    f.add("POST", "https://services.leadconnectorhq.com/contacts/upsert", upsert)


def test_infinity_response_api_ficheiros_webhook_e_ciclos(tenant_a, fake):
    store = [{"id": "ir-1", "firstName": "Inês", "lastName": "Remota", "email": "ines@x.example", "phone": "+351911111111",
              "tags": ["vip", "dx-qualificada"]},
             {"id": "ir-2", "firstName": "Rui", "email": "rui@x.example", "tags": []}]
    _infinity_routes(fake, store)
    c = client_for(tenant_a["admin_email"])
    _lead(c, email="ines@x.example", first_name="Inês")
    _lead(c, email="local@x.example", first_name="Local")
    cfg = c.get("/api/v1/infinity").json()
    assert cfg["mode"] == "test" and cfg["token_set"] is False and cfg["webhook_secret"] is None
    assert "Token de integração privada" in cfg["missing"]
    # Sem credenciais: pendente, sem chamadas.
    assert c.post("/api/v1/infinity/pull").status_code == 422 and not fake.calls
    cfg = c.put("/api/v1/infinity", json={"location_id": "LOC123", "token": "pit-teste"}).json()
    assert cfg["token_set"] and "pit-teste" not in json.dumps(cfg)
    assert c.post("/api/v1/infinity/test").json()["ok"]

    # Importar: Inês já existia (sem duplicado), Rui é novo; etiqueta de estado atualiza a lead.
    res = c.post("/api/v1/infinity/pull").json()
    assert res == {"created": 1, "updated": 1, "unchanged": 0, "skipped": 0}
    rows = {e: tags for _, e, tags, _ in _contacts(tenant_a["tenant_id"])}
    assert set(rows) == {"ines@x.example", "local@x.example", "rui@x.example"} and rows["ines@x.example"] == ["vip"]
    with system_session() as db:
        st = db.scalar(select(Lead.status).join(Contact, Contact.id == Lead.contact_id).where(
            Contact.email == "ines@x.example", Contact.tenant_id == tenant_a["tenant_id"]))
    assert st == LeadStatus.qualificada
    assert c.post("/api/v1/infinity/pull").json()["unchanged"] == 2  # repetir não altera nada

    # Enviar em modo de teste: só conta. O que acabou de chegar não é reenviado (sem ciclos).
    p = c.post("/api/v1/infinity/push", json={}).json()
    assert p["mode"] == "test" and p["would_send"] == 1 and p["unchanged"] == 2 and not fake.upserts
    c.post("/api/v1/infinity/mode", json={"mode": "live", "confirm": True})
    assert c.post("/api/v1/infinity/push", json={}).status_code == 400
    p = c.post("/api/v1/infinity/push", json={"confirm": True}).json()
    assert p["sent"] == 1 and p["unchanged"] == 2 and len(fake.upserts) == 1
    up = fake.upserts[0]
    assert up["locationId"] == "LOC123" and up["email"] == "local@x.example" and "dx-nova" in up["tags"]
    p = c.post("/api/v1/infinity/push", json={"confirm": True}).json()
    assert p["sent"] == 0 and p["unchanged"] == 3  # nada mudou
    with system_session() as db:
        assert db.scalar(select(ExternalContactLink).where(ExternalContactLink.external_id == "ext-local@x.example"))

    # Webhook autorizado (workflow da Infinity Response).
    secret = c.post("/api/v1/infinity/webhook/reveal").json()["webhook_secret"]
    url = "/api/v1/public/infinity/" + cfg["webhook_url"].rsplit("/", 1)[1]
    pub = TestClient(app)
    assert pub.post(url, json={"email": "w@x.example"}).status_code == 401
    r = pub.post(url, headers={"X-DX-Webhook-Token": secret},
                 json={"contact_id": "ir-9", "first_name": "Wanda", "email": "w@x.example", "tags": "evento, quente"})
    assert r.status_code == 200 and r.json()["result"] == "created"
    assert pub.post(url, headers={"X-DX-Webhook-Token": secret},
                    json={"contact_id": "ir-9", "email": "w@x.example", "tags": "evento, quente"}).json()["result"] == "unchanged"
    assert c.post("/api/v1/infinity/push", json={"confirm": True}).json()["sent"] == 0  # não devolve o que recebeu

    # Ficheiros: exportação com etiquetas de estado e importação com mapeamento de colunas.
    exp = c.get("/api/v1/infinity/export").text
    assert exp.lstrip("\ufeff").splitlines()[0].startswith("Contact Id,First Name,Last Name,Email")
    assert "ext-local@x.example" in exp
    csv = "Contact Id,First Name,Email,Tags\nir-50,Zé,ze@x.example,feira\n,Sem,,\n".encode()
    imp = c.post("/api/v1/infinity/import", files={"file": ("ir.csv", csv, "text/csv")}).json()
    assert imp["created"] == 1 and imp["skipped"] == 1
    bad = "Nome;Morada\nX;Y\n".encode()
    assert c.post("/api/v1/infinity/import", files={"file": ("x.csv", bad, "text/csv")}).status_code == 422


# ---------------------------------------------------------------- anexos Messenger e Instagram


def test_anexos_messenger_e_instagram(tenant_a, meta_env, fake):  # noqa: F811
    fake.add("POST", "https://graph.facebook.com/v27.0/3333333333/message_attachments",
             lambda r: {"attachment_id": "ATT1"})
    fake.add("POST", "https://graph.facebook.com/v27.0/3333333333/messages",
             lambda r: {"recipient_id": "X", "message_id": f"m_out{len(fake.calls)}"})
    fake.add("GET", "https://graph.facebook.com/v27.0/3333333333", lambda r: {"name": "Página Teste"})
    fake.add("GET", "https://graph.facebook.com/v27.0/4444444444", lambda r: {"username": "conta_ig"})
    fake.add("GET", "https://graph.facebook.com/v27.0/PSID1", lambda r: {"first_name": "Rita"})
    fake.add("GET", "https://graph.facebook.com/v27.0/IGSID9", lambda r: {"username": "ig_user"})
    c = client_for(tenant_a["admin_email"])
    chans = {}
    for kind, cfg in [("messenger", {"page_id": "3333333333"}),
                      ("instagram", {"page_id": "3333333333", "ig_account_id": "4444444444"})]:
        r = c.post("/api/v1/channels", json={"kind": kind, "name": kind, "config": cfg,
                                             "secrets": {"page_access_token": "EAAP-pagina"}})
        assert r.status_code == 201, r.text
        chans[kind] = r.json()
        assert c.post(f"/api/v1/channels/{r.json()['id']}/mode", json={"mode": "live", "confirm": True}).status_code == 200
    now = int(datetime.now(UTC).timestamp() * 1000)
    _hook({"object": "page", "entry": [{"id": "3333333333", "time": now, "messaging": [
        {"sender": {"id": "PSID1"}, "recipient": {"id": "3333333333"}, "timestamp": now,
         "message": {"mid": "m_1", "text": "Olá"}}]}]})
    _hook({"object": "instagram", "entry": [{"id": "4444444444", "time": now, "messaging": [
        {"sender": {"id": "IGSID9"}, "recipient": {"id": "4444444444"}, "timestamp": now,
         "message": {"mid": "ig_1", "text": "Olá"}}]}]})
    convs = {x["channel"]["kind"]: x for x in c.get("/api/v1/inbox/conversations").json()["items"]}
    assert c.get(f"/api/v1/inbox/conversations/{convs['messenger']['id']}").json()["attachments_supported"]

    def upload(conv, name, data, ctype):
        r = c.post("/api/v1/inbox/attachments", data={"conversation_id": conv}, files={"file": (name, data, ctype)})
        assert r.status_code == 201, r.text
        return r.json()["document_id"]

    # Messenger: upload (filedata) e envio por attachment_id; o texto segue numa mensagem própria.
    doc = upload(convs["messenger"]["id"], "orçamento logótipo.png", PNG, "image/png")
    r = c.post(f"/api/v1/inbox/conversations/{convs['messenger']['id']}/messages",
               json={"body": "Segue a imagem", "attachment_ids": [doc]})
    assert r.status_code == 201 and r.json()["status"] == "sent", r.text
    up = fake.find("POST", "message_attachments")[0]
    assert b'name="filedata"; filename="orcamento_logotipo.png"' in up.content  # nome só com ASCII
    assert b'"type": "image"' in up.content and b"platform" not in up.content
    sends = [json.loads(x.content) for x in fake.find("POST", "3333333333/messages")]
    assert sends[0]["message"]["attachment"] == {"type": "image", "payload": {"attachment_id": "ATT1"}}
    assert sends[1]["message"]["text"] == "Segue a imagem"

    # Instagram: plataforma "instagram" no upload e MEDIA_SHARE no envio.
    doc = upload(convs["instagram"]["id"], "foto.png", PNG, "image/png")
    r = c.post(f"/api/v1/inbox/conversations/{convs['instagram']['id']}/messages", json={"attachment_ids": [doc]})
    assert r.status_code == 201 and r.json()["status"] == "sent", r.text
    up = fake.find("POST", "message_attachments")[-1]
    assert b'name="platform"' in up.content and b"instagram" in up.content
    last = json.loads(fake.find("POST", "3333333333/messages")[-1].content)
    assert last["message"]["attachment"] == {"type": "MEDIA_SHARE", "payload": {"attachment_id": "ATT1"}}
    # PDF é suportado no Instagram (as restantes regras estão no teste unitário seguinte).
    pdf = upload(convs["instagram"]["id"], "proposta.pdf", b"%PDF-1.4\n" + b"0" * 100, "application/pdf")
    r = c.post(f"/api/v1/inbox/conversations/{convs['instagram']['id']}/messages", json={"attachment_ids": [pdf]})
    assert r.status_code == 201 and r.json()["status"] == "sent"


def test_regras_de_anexos_meta():
    from app.services.channel_providers import PlatformError, meta_attachment_type
    assert meta_attachment_type("messenger", "application/zip", 100) == "file"
    assert meta_attachment_type("instagram", "image/jpeg", 100) == "image"
    with pytest.raises(PlatformError):
        meta_attachment_type("instagram", "application/zip", 100)
    with pytest.raises(PlatformError):
        meta_attachment_type("messenger", "image/png", 9 * 1024 * 1024)
    assert meta_attachment_type("messenger", "video/mp4", 20 * 1024 * 1024) == "video"


def test_demo_fase7_marcada_e_planos(tenant_a):
    from app.db import new_session, set_rls
    from app.models import NewsletterCampaign
    from app.services.demo import has_demo, remove_demo, seed_demo
    db = new_session()
    try:
        set_rls(db, bypass=True)
        if has_demo(db):
            remove_demo(db)
        seed_demo(db, "Demo!2026-teste")
        db.commit()
        set_rls(db, bypass=True)
        demo_ids = list(db.scalars(select(Tenant.id).where(Tenant.is_demo.is_(True))))
        rows = db.scalars(select(NewsletterCampaign).where(NewsletterCampaign.tenant_id.in_(demo_ids))).all()
        assert rows and all(r.is_demo for r in rows)
        plans = [t.plan for t in db.scalars(select(Tenant).where(Tenant.is_demo.is_(True)).order_by(Tenant.slug))]
        assert plans[-1] == "pro" and plans[-2] == "base"
        remove_demo(db)
        db.commit()
    finally:
        db.close()
