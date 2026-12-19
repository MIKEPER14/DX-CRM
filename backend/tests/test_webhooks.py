from fastapi.testclient import TestClient

from app.main import app
from app.services.ingest import infer_source, normalize, normalize_phone

from .conftest import client_for


def _webhook(c, t, **kw):
    body = {"name": "Site", "pipeline_id": str(t["pipeline_id"]), "stage_id": str(t["stages"][0]),
            "default_tags": ["site"], **kw}
    r = c.post("/api/v1/webhooks", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_normalizacao():
    assert normalize_phone("912 345 678") == "+351912345678"
    assert normalize_phone("00351 912345678") == "+351912345678"
    d = normalize({"your-name": "Rui Costa", "your-email": "RUI@Exemplo.PT", "utm_source": "google",
                   "utm_medium": "cpc", "gclid": "abc"})
    assert d["first_name"] == "Rui" and d["last_name"] == "Costa" and d["email"] == "rui@exemplo.pt"
    assert infer_source(d["attribution"], None) == "google_ads"
    meta = normalize({"field_data": [{"name": "email", "values": ["m@x.pt"]}], "leadgen_id": "1"})
    assert meta["email"] == "m@x.pt"


def test_receber_lead_idempotencia_e_deduplicacao(tenant_a):
    c = client_for(tenant_a["admin_email"])
    w = _webhook(c, tenant_a)
    pub = TestClient(app)
    url = f"/api/v1/hooks/{w['url'].rsplit('/', 1)[1]}"
    payload = {"name": "Sara Lopes", "email": "sara@cliente.example", "phone": "912000111", "utm_source": "google",
               "utm_medium": "cpc", "utm_campaign": "Pesquisa", "gclid": "g1", "event_id": "evt-1"}
    assert pub.post(url, json=payload).status_code == 401  # sem token
    r1 = pub.post(url, json=payload, headers={"X-DX-Webhook-Token": w["secret"]})
    assert r1.status_code == 200 and r1.json()["status"] == "processed", r1.text
    # Mesmo evento repetido: idempotente
    r2 = pub.post(url, json=payload, headers={"X-DX-Webhook-Token": w["secret"]})
    assert r2.json()["status"] == "duplicate"
    # Mesma pessoa a falar depois pelo WhatsApp (outro evento): nova lead, mesma oportunidade
    r3 = pub.post(f"{url}?token={w['secret']}", data={"telefone": "+351 912 000 111", "mensagem": "Olá",
                                                      "channel": "whatsapp", "event_id": "evt-2"})
    assert r3.status_code == 200, r3.text
    assert r3.json()["contact_id"] == r1.json()["contact_id"]
    assert r3.json()["opportunity_id"] == r1.json()["opportunity_id"]
    assert r3.json()["opportunity_created"] is False
    ficha = c.get(f"/api/v1/contacts/{r1.json()['contact_id']}").json()
    assert len(ficha["leads"]) == 2 and len(ficha["opportunities"]) == 1
    assert ficha["opportunities"][0]["source"] == "google_ads"
    assert {lead["channel"] for lead in ficha["leads"]} == {"website", "whatsapp"}


def test_rafael_qualificacao(tenant_a):
    c = client_for(tenant_a["admin_email"])
    w = _webhook(c, tenant_a, kind="rafael", channel="chat", name="Rafael")
    pub = TestClient(app)
    r = pub.post(f"/api/v1/hooks/{w['url'].rsplit('/', 1)[1]}", headers={"X-DX-Webhook-Token": w["secret"]}, json={
        "name": "Paulo Dias", "email": "paulo@cliente.example", "lead_score": 82, "need": "Google Ads",
        "budget_eur": "1500", "conversation_id": "conv-9", "commercial_summary": "Quer campanhas."})
    assert r.status_code == 200, r.text
    o = c.get(f"/api/v1/opportunities/{r.json()['opportunity_id']}").json()
    assert o["lead_score"] == 82 and o["ai_qualification"]["conversation_id"] == "conv-9"
    assert o["value"] == 1500.0


def test_teste_nao_cria_registos(tenant_a):
    c = client_for(tenant_a["admin_email"])
    w = _webhook(c, tenant_a, name="Teste")
    before = c.get("/api/v1/contacts").json()["total"]
    r = c.post(f"/api/v1/webhooks/{w['id']}/test", json={"payload": {"email": "t@cliente.example"}})
    assert r.json()["ok"] is True
    assert c.get("/api/v1/contacts").json()["total"] == before
    r = c.post(f"/api/v1/webhooks/{w['id']}/test", json={"payload": {"nome": "Sem contacto"}})
    assert r.json()["ok"] is False


def test_webhook_de_outra_empresa_nao_aceita_funil_alheio(tenant_a, tenant_b):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/webhooks", json={"name": "X", "pipeline_id": str(tenant_b["pipeline_id"]),
                                         "stage_id": str(tenant_b["stages"][0])})
    assert r.status_code in (404, 422)
