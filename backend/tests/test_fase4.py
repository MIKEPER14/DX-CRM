"""Fase 4: tracking, formulários alojados, API do Rafael, conversões offline, propostas e documentos."""
import re

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import new_session, set_rls
from app.main import app
from app.models import Role

from .conftest import client_for, make_user

ORIGIN = "https://www.cliente-demo.pt"
QUALIFIED, WON = 4, 8  # posições no funil por omissão


def _lead(c, **kw):
    r = c.post("/api/v1/leads", json={"first_name": "Teste", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _move(c, opp_id, stage_id, **updates):
    o = c.get(f"/api/v1/opportunities/{opp_id}").json()
    return c.post(f"/api/v1/opportunities/{opp_id}/move",
                  json={"stage_id": str(stage_id), "version": o["version"], "updates": updates})


# ---------------------------------------------------------------- Tracking


def test_tracking_consentimento_dominios_e_ligacao_a_lead(tenant_a, tenant_b):
    c = client_for(tenant_a["admin_email"])
    site = c.post("/api/v1/tracking/sites", json={"name": "Site", "allowed_domains": ["https://cliente-demo.pt/"]}).json()
    assert site["allowed_domains"] == ["cliente-demo.pt"] and site["require_consent"] is True
    assert site["public_key"] in site["snippet"]
    pub = TestClient(app)
    assert pub.get("/api/v1/public/track.js").status_code == 200
    assert pub.get(f"/api/v1/public/t/{site['public_key']}/config").json() == {"require_consent": True}
    url = f"/api/v1/public/t/{site['public_key']}/collect"
    body = {"visitor_id": "vis_abcdef123456", "consent": {"analytics": True, "ads": True},
            "attribution": {"utm_source": "google", "utm_medium": "cpc", "utm_campaign": "Inverno",
                            "gclid": "Cj0KCQ-teste", "landing_page": "https://cliente-demo.pt/promo",
                            "evil": "<script>"}}
    import json as _j
    # Domínio não autorizado
    assert pub.post(url, content=_j.dumps(body), headers={"Origin": "https://outro.example"}).status_code == 403
    # Sem consentimento: aceite mas nada é guardado
    nc = {**body, "consent": {"analytics": False}}
    assert pub.post(url, content=_j.dumps(nc), headers={"Origin": ORIGIN}).status_code == 204
    assert c.get("/api/v1/tracking/touches").json() == []
    # Com consentimento analítico mas sem publicidade: identificadores de clique descartados
    ads_off = {**body, "visitor_id": "vis_semads_0001", "consent": {"analytics": True, "ads": False}}
    assert pub.post(url, content=_j.dumps(ads_off), headers={"Origin": ORIGIN}).status_code == 204
    assert pub.post(url, content=_j.dumps(body), headers={"Origin": ORIGIN}).status_code == 204
    touches = c.get("/api/v1/tracking/touches").json()
    assert len(touches) == 2
    with_ads = [t for t in touches if t["attribution"].get("gclid")]
    assert len(with_ads) == 1 and "evil" not in with_ads[0]["attribution"] and with_ads[0]["source"] == "google_ads"
    # Visitante converte num formulário (webhook) sem UTMs: a lead herda a origem do tracking
    wh = c.post("/api/v1/webhooks", json={"name": "WP", "pipeline_id": str(tenant_a["pipeline_id"]),
                                          "stage_id": str(tenant_a["stages"][0])}).json()
    r = pub.post(f"/api/v1/hooks/{wh['url'].rsplit('/', 1)[1]}", headers={"X-DX-Webhook-Token": wh["secret"]},
                 json={"email": "visitante@x.example", "name": "Vera Visitante", "dx_visitor_id": "vis_abcdef123456"})
    assert r.status_code == 200, r.text
    opp = c.get(f"/api/v1/opportunities/{r.json()['opportunity_id']}").json()
    assert opp["source"] == "google_ads" and opp["campaign"] == "Inverno"
    assert opp["attribution"]["first_touch"]["source"] == "google_ads"
    assert opp["attribution"]["gclid"] == "Cj0KCQ-teste"
    linked = [t for t in c.get("/api/v1/tracking/touches").json() if t["contact_name"]]
    assert len(linked) == 1
    # Isolamento: outro cliente não vê sites nem visitas
    cb = client_for(tenant_b["admin_email"])
    assert cb.get("/api/v1/tracking/sites").json() == [] and cb.get("/api/v1/tracking/touches").json() == []
    assert cb.put(f"/api/v1/tracking/sites/{site['id']}", json={"name": "x"}).status_code == 404
    # Visitante inválido e site inexistente
    bad = {**body, "visitor_id": "x"}
    assert pub.post(url, content=_j.dumps(bad), headers={"Origin": ORIGIN}).status_code == 422
    assert pub.post("/api/v1/public/t/naoexiste/collect", content="{}").status_code == 404


# ---------------------------------------------------------------- Formulários


def _form_body(t, **kw):
    return {"name": "Contacto", "title": "Fale connosco", "pipeline_id": str(t["pipeline_id"]),
            "stage_id": str(t["stages"][0]), "consent_text": "Aceito a política de privacidade.",
            "fields": [{"key": "name", "label": "Nome", "type": "text", "required": True},
                       {"key": "email", "label": "Email", "type": "email", "required": True},
                       {"key": "servico", "label": "Serviço", "type": "select", "options": ["SEO", "Google Ads"]}],
            "default_tags": ["formulario"], "allowed_domains": ["cliente-demo.pt"], **kw}


def test_formulario_alojado_validacao_consentimento_e_antispam(tenant_a):
    c = client_for(tenant_a["admin_email"])
    # Validações do construtor
    bad = _form_body(tenant_a, fields=[{"key": "name", "label": "Nome"}])
    assert c.post("/api/v1/forms", json=bad).status_code == 422  # precisa de email ou telefone
    assert c.post("/api/v1/forms", json=_form_body(tenant_a, redirect_url="javascript:alert(1)")).status_code == 422
    f = c.post("/api/v1/forms", json=_form_body(tenant_a)).json()
    assert f["embed_code"].startswith("<script") and f["public_key"] in f["page_url"]
    pub = TestClient(app)
    page = pub.get(f"/api/v1/public/forms/{f['public_key']}?utm_source=facebook&utm_medium=paid&fbclid=FB1")
    assert page.status_code == 200 and "Fale connosco" in page.text
    assert "frame-ancestors 'self' https://cliente-demo.pt" in page.headers["content-security-policy"]
    # o script de ajuste de altura tem de ser JavaScript válido (regressão: chaveta a mais)
    assert "scrollHeight},'*')};window" in page.text
    assert "x-frame-options" not in {k.lower() for k in page.headers}
    sid = re.search(r"name='_sid' value='([^']+)'", page.text).group(1)
    assert pub.get(f"/api/v1/public/forms/{f['public_key']}/embed.js").status_code == 200
    submit = f"/api/v1/public/forms/{f['public_key']}/submit"
    base = {"name": "Rita Forms", "email": "rita@x.example", "servico": "SEO", "utm_source": "facebook",
            "utm_medium": "paid", "fbclid": "FB1", "_sid": sid}
    # Sem consentimento
    r = pub.post(submit, data=base)
    assert r.status_code == 422 and "aceite" in r.text
    # Opção inválida
    assert pub.post(submit, data={**base, "consent": "sim", "servico": "Outro"}).status_code == 422
    # Anti-spam: campo armadilha → resposta de sucesso, nada criado
    r = pub.post(submit, data={**base, "consent": "sim", "dx_hp": "bot"})
    assert r.status_code == 200 and c.get("/api/v1/leads").json()["total"] == 0
    # Envio válido (repetido = 1 só lead)
    r = pub.post(submit, data={**base, "consent": "sim"})
    assert r.status_code == 200 and "Obrigado" in r.text
    pub.post(submit, data={**base, "consent": "sim"})
    leads = c.get("/api/v1/leads").json()
    assert leads["total"] == 1
    lead = leads["items"][0]
    assert lead["source"] == "meta_ads" and lead["form_name"] == "Contacto"
    assert "Serviço: SEO" in (lead["message"] or "")
    contact = c.get(f"/api/v1/contacts/{lead['contact_id']}").json()["contact"]
    assert contact["consent_marketing"] is True and "formulario" in contact["tags"]
    assert c.get("/api/v1/forms").json()[0]["submissions"] == 1
    # Formulário desativado deixa de estar disponível
    c.put(f"/api/v1/forms/{f['id']}", json=_form_body(tenant_a, is_active=False))
    assert pub.get(f"/api/v1/public/forms/{f['public_key']}").status_code == 404
    dup = c.post(f"/api/v1/forms/{f['id']}/duplicate").json()
    assert dup["is_active"] is False and dup["public_key"] != f["public_key"]


# ---------------------------------------------------------------- API do Rafael


def _agent(c, t, scopes, **kw):
    r = c.post("/api/v1/agents/keys", json={"name": "Rafael", "scopes": scopes, **kw})
    assert r.status_code == 201, r.text
    k = r.json()
    cli = TestClient(app)
    cli.headers["Authorization"] = f"Bearer {k['token']}"
    return k, cli


def test_api_rafael_permissoes_acoes_e_registo(tenant_a, tenant_b):
    c = client_for(tenant_a["admin_email"])
    s_id, s_email = make_user(Role.sales, tenant_a["tenant_id"])
    key, ag = _agent(c, tenant_a, ["leads:create", "opportunities:qualify", "notes:create", "opportunities:move",
                                   "tasks:create", "meetings:request", "contacts:read", "contacts:assign"],
                     stage_id=str(tenant_a["stages"][1]), pipeline_id=str(tenant_a["pipeline_id"]))
    assert key["token"].startswith("dxa_") and "token" not in c.get("/api/v1/agents/keys").json()[0]
    # Sem token / token errado
    assert TestClient(app).get("/api/v1/agent/me").status_code == 401
    assert TestClient(app).get("/api/v1/agent/me", headers={"Authorization": "Bearer dxa_x_y"}).status_code == 401
    assert ag.get("/api/v1/agent/me").json()["scopes"]
    r = ag.post("/api/v1/agent/leads", json={"name": "Carlos Chat", "phone": "912345678", "need": "Google Ads",
                                             "budget_eur": 800, "lead_score": 80, "conversation_id": "conv-1"})
    assert r.status_code == 201, r.text
    lead = r.json()
    opp = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}").json()
    assert opp["stage_id"] == str(tenant_a["stages"][1])
    assert opp["lead_score"] is None  # sem permissão score:update o score é ignorado
    # Qualificar, nota, tarefa, pedido de reunião
    r = ag.post(f"/api/v1/agent/opportunities/{opp['id']}/qualify",
                json={"qualification": {"urgency": "alta", "commercial_summary": "Quer começar já", "x": 1}})
    assert r.status_code == 200 and r.json()["agent_paused"] is False
    assert ag.post(f"/api/v1/agent/opportunities/{opp['id']}/qualify",
                   json={"qualification": {"urgency": "alta"}, "lead_score": 90}).status_code == 403
    assert ag.post(f"/api/v1/agent/opportunities/{opp['id']}/notes", json={"text": "Cliente simpático"}).status_code == 201
    assert ag.post("/api/v1/agent/tasks", json={"title": "Enviar portefólio", "opportunity_id": opp["id"]}).status_code == 201
    mr = ag.post("/api/v1/agent/meeting-requests", json={"opportunity_id": opp["id"],
                                                          "preferred_times": ["2027-01-05T10:00:00+00:00"]})
    assert mr.status_code == 201
    tasks = c.get("/api/v1/tasks").json()["items"]
    assert {t["title"] for t in tasks} >= {"Enviar portefólio", "Agendar reunião com Carlos Chat"}
    # Mover: só para fases abertas
    assert ag.post(f"/api/v1/agent/opportunities/{opp['id']}/move",
                   json={"stage_id": str(tenant_a["stages"][WON])}).status_code == 403
    r = ag.post(f"/api/v1/agent/opportunities/{opp['id']}/move", json={"stage_name": "lead qualificada"})
    assert r.status_code == 200 and r.json()["stage"] == "Lead Qualificada"
    # Encaminhar para comercial
    r = ag.post(f"/api/v1/agent/opportunities/{opp['id']}/assign", json={"owner_id": str(s_id)})
    assert r.status_code == 200 and r.json()["owner_id"] == str(s_id)
    # Permissão em falta (score:update) é recusada e registada
    assert ag.post(f"/api/v1/agent/opportunities/{opp['id']}/score", json={"lead_score": 50}).status_code == 403
    # O comercial assume a conversa: o agente fica em pausa e não pode mover
    cs = client_for(s_email)
    st = cs.post(f"/api/v1/contacts/{lead['contact_id']}/agent", json={"paused": True})
    assert st.status_code == 200 and st.json()["paused"] is True
    assert ag.get("/api/v1/agent/conversations/conv-1").json()["paused"] is True
    assert ag.post(f"/api/v1/agent/opportunities/{opp['id']}/move", json={"stage_name": "Contactada"}).status_code == 409
    assert ag.get("/api/v1/agent/contacts/lookup", params={"phone": "912 345 678"}).json()["agent_paused"] is True
    cs.post(f"/api/v1/contacts/{lead['contact_id']}/agent", json={"paused": False})
    assert ag.get("/api/v1/agent/conversations/conv-1").json()["paused"] is False
    # Registo de ações
    acts = c.get("/api/v1/agents/actions").json()
    statuses = {(a["action"], a["status"]) for a in acts}
    assert ("opportunities.score", "denied") in statuses and ("leads.create", "ok") in statuses
    assert ("opportunities.move", "error") in statuses
    hist = c.get(f"/api/v1/opportunities/{opp['id']}/history").json()
    assert {"agent_qualified", "note", "meeting_requested", "stage_changed", "agent_assigned"} <= {h["type"] for h in hist}
    # Isolamento: a chave de A não vê dados de B; B não vê chaves de A
    cb = client_for(tenant_b["admin_email"])
    lb = _lead(cb, email="b@x.example")
    assert ag.post(f"/api/v1/agent/opportunities/{lb['opportunity_id']}/notes", json={"text": "x"}).status_code == 404
    assert cb.get("/api/v1/agents/keys").json() == []
    # Chave desativada / rodada deixa de funcionar
    new = c.post(f"/api/v1/agents/keys/{key['id']}/rotate").json()
    assert ag.get("/api/v1/agent/me").status_code == 401
    ag.headers["Authorization"] = f"Bearer {new['token']}"
    assert ag.get("/api/v1/agent/me").status_code == 200
    # Comercial não gere chaves
    assert cs.get("/api/v1/agents/keys").status_code == 403


# ---------------------------------------------------------------- Conversões


def test_conversoes_consentimento_deduplicacao_e_modo_teste(tenant_a):
    c = client_for(tenant_a["admin_email"])
    assert c.put("/api/v1/conversions/settings", json={"mode": "live"}).status_code == 422
    assert c.put("/api/v1/conversions/settings", json={"google_customer_id": "123"}).status_code == 422
    r = c.put("/api/v1/conversions/settings", json={
        "google_enabled": True, "google_customer_id": "123-456-7890", "google_action_qualified": "Lead qualificada",
        "google_action_won": "Venda", "meta_enabled": True, "meta_pixel_id": "123456789"})
    assert r.status_code == 200 and r.json()["google_customer_id"] == "1234567890"
    st = tenant_a["stages"]
    # Com consentimento e gclid
    hook = c.post("/api/v1/webhooks", json={"name": "Ads", "pipeline_id": str(tenant_a["pipeline_id"]),
                                            "stage_id": str(st[0])}).json()
    pub = TestClient(app)
    r = pub.post(f"/api/v1/hooks/{hook['url'].rsplit('/', 1)[1]}", headers={"X-DX-Webhook-Token": hook["secret"]},
                 json={"email": "Conv@X.example", "name": "Com Consent", "gclid": "GCLID1", "consent": "sim"})
    opp_id = r.json()["opportunity_id"]
    assert _move(c, opp_id, st[QUALIFIED]).status_code == 200
    assert _move(c, opp_id, st[WON], value=1500).status_code == 200
    # Reabrir e voltar a ganhar não duplica eventos
    _move(c, opp_id, st[2])
    _move(c, opp_id, st[WON])
    ev = c.get("/api/v1/conversions/events").json()
    mine = [e for e in ev if e["opportunity_id"] == opp_id]
    assert len(mine) == 4  # 2 eventos x 2 plataformas
    g_won = next(e for e in mine if e["platform"] == "google_ads" and e["event"] == "won")
    assert g_won["status"] == "test" and g_won["payload"]["gclid"] == "GCLID1"
    assert g_won["payload"]["conversion_value"] == 1500 and g_won["payload"]["currency_code"] == "EUR"
    m_won = next(e for e in mine if e["platform"] == "meta" and e["event"] == "won")
    import hashlib
    assert m_won["payload"]["data"][0]["user_data"]["em"] == [hashlib.sha256(b"conv@x.example").hexdigest()]
    assert m_won["payload"]["data"][0]["event_id"] == f"{opp_id}:won"
    # Sem consentimento: evento registado como ignorado, sem dados pessoais
    lead = _lead(c, email="semconsent@x.example")
    _move(c, lead["opportunity_id"], st[QUALIFIED])
    skipped = [e for e in c.get("/api/v1/conversions/events").json() if e["opportunity_id"] == lead["opportunity_id"]]
    assert skipped and all(e["status"] == "skipped" and e["payload"] == {} for e in skipped)
    # Pré-visualização sem gravar
    pv = c.post("/api/v1/conversions/preview", json={"opportunity_id": opp_id, "event": "won"}).json()
    assert {x["platform"] for x in pv["results"]} == {"google_ads", "meta"}


# ---------------------------------------------------------------- Propostas


def test_propostas_totais_estados_pdf_e_permissoes(tenant_a, tenant_b):
    c = client_for(tenant_a["admin_email"])
    lead = _lead(c, email="prop@x.example", first_name="Paula")
    body = {"opportunity_id": lead["opportunity_id"], "title": "Gestão de Google Ads",
            "items": [{"description": "Setup", "quantity": 1, "unit_price": 500, "vat_rate": 23},
                      {"description": "Gestão mensal", "quantity": 3, "unit_price": 400, "discount_pct": 10,
                       "vat_rate": 23}]}
    assert c.post("/api/v1/proposals", json={**body, "items": [{"description": "x", "quantity": 1,
                                                                 "unit_price": 1, "vat_rate": 21}]}).status_code == 422
    p = c.post("/api/v1/proposals", json=body).json()
    assert re.match(r"PROP-\d{4}-0001", p["number"])
    # 500 + 1200 - 120 = 1580; IVA 23% = 363,40; total 1943,40
    assert p["subtotal"] == 1700 and p["discount_total"] == 120 and p["vat_total"] == 363.4 and p["total"] == 1943.4
    p2 = c.post(f"/api/v1/proposals/{p['id']}/duplicate").json()
    assert p2["number"].endswith("0002")
    assert c.patch(f"/api/v1/proposals/{p['id']}", json={"title": "Novo título"}).json()["title"] == "Novo título"
    assert c.post(f"/api/v1/proposals/{p['id']}/status", json={"status": "aceite"}).status_code == 409
    sent = c.post(f"/api/v1/proposals/{p['id']}/status", json={"status": "enviada"}).json()
    assert sent["status"] == "enviada" and sent["sent_at"]
    assert c.patch(f"/api/v1/proposals/{p['id']}", json={"title": "x"}).status_code == 409
    assert c.delete(f"/api/v1/proposals/{p['id']}").status_code == 409
    acc = c.post(f"/api/v1/proposals/{p['id']}/status", json={"status": "aceite", "note": "Assinada"}).json()
    assert acc["status"] == "aceite" and acc["decision_note"] == "Assinada"
    pdf = c.get(f"/api/v1/proposals/{p['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    lst = c.get("/api/v1/proposals").json()
    assert lst["total"] == 2 and lst["summary"]["aceite"]["count"] == 1
    hist = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}/history").json()
    assert {"proposal_created", "proposal_sent", "proposal_accepted"} <= {h["type"] for h in hist}
    # Expirada (validade passada)
    p3 = c.post("/api/v1/proposals", json={**body, "issue_date": "2026-01-01", "valid_until": "2026-01-31"}).json()
    c.post(f"/api/v1/proposals/{p3['id']}/status", json={"status": "enviada"})
    assert c.get(f"/api/v1/proposals/{p3['id']}").json()["effective_status"] == "expirada"
    assert c.get("/api/v1/proposals", params={"status": "expirada"}).json()["total"] == 1
    # Isolamento e consulta
    cb = client_for(tenant_b["admin_email"])
    assert cb.get(f"/api/v1/proposals/{p['id']}").status_code == 404
    assert cb.get("/api/v1/proposals").json()["total"] == 0
    _, v_email = make_user(Role.viewer, tenant_a["tenant_id"])
    cv = client_for(v_email)
    assert cv.get("/api/v1/proposals").json()["total"] == 3
    assert cv.post("/api/v1/proposals", json=body).status_code == 403
    assert c.delete(f"/api/v1/proposals/{p2['id']}").json() == {"ok": True}


# ---------------------------------------------------------------- Documentos


PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def test_documentos_validacao_download_campo_ficheiros_e_isolamento(tenant_a, tenant_b):
    c = client_for(tenant_a["admin_email"])
    lead = _lead(c, email="doc@x.example")
    up = lambda name, data, **f: c.post("/api/v1/documents", files={"file": (name, data)},  # noqa: E731
                                         data={"contact_id": lead["contact_id"], **f})
    # Extensão proibida e conteúdo que não corresponde à extensão
    assert up("virus.exe", b"MZ....").status_code == 422
    assert up("falso.pdf", b"<html>").status_code == 422
    assert up("vazio.pdf", b"").status_code == 422
    r = up("../../Contrato assinado.pdf", PDF_BYTES, category="Contrato")
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["filename"] == "Contrato assinado.pdf" and d["category"] == "Contrato"
    dl = c.get(f"/api/v1/documents/{d['id']}/download")
    assert dl.status_code == 200 and dl.content == PDF_BYTES
    assert dl.headers["content-disposition"].startswith("attachment") and "sandbox" in dl.headers["content-security-policy"]
    assert len(c.get("/api/v1/documents", params={"contact_id": lead["contact_id"]}).json()) == 1
    # Documento ligado à oportunidade aparece também na ficha do contacto
    c.post("/api/v1/documents", files={"file": ("nota.txt", b"ola")}, data={"opportunity_id": lead["opportunity_id"]})
    assert len(c.get("/api/v1/documents", params={"contact_id": lead["contact_id"]}).json()) == 2
    # Campo personalizado do tipo Ficheiros
    fld = c.post("/api/v1/custom-fields", json={"entity": "contact", "label": "Contrato", "type": "file"})
    assert fld.status_code == 201, fld.text
    key = fld.json()["key"]
    r = c.patch(f"/api/v1/contacts/{lead['contact_id']}", json={"custom": {key: [d["id"]]}})
    assert r.status_code == 200 and r.json()["custom"][key] == [d["id"]]
    # Isolamento: B não vê nem descarrega; não pode referenciar ficheiros de A
    cb = client_for(tenant_b["admin_email"])
    assert cb.get(f"/api/v1/documents/{d['id']}/download").status_code == 404
    lb = _lead(cb, email="docb@x.example")
    fb = cb.post("/api/v1/custom-fields", json={"entity": "contact", "label": "Anexo", "type": "file"}).json()
    assert cb.patch(f"/api/v1/contacts/{lb['contact_id']}", json={"custom": {fb["key"]: [d["id"]]}}).status_code == 422
    s = new_session()
    try:
        set_rls(s, tenant_ids=[tenant_b["tenant_id"]])
        for table in ("documents", "proposals", "tracking_sites", "tracking_touches", "lead_forms", "agent_keys",
                      "agent_actions", "agent_conversations", "conversion_settings", "conversion_events"):
            assert s.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"),
                             {"t": tenant_a["tenant_id"]}).scalar() == 0
    finally:
        s.close()
    # Eliminar
    assert c.delete(f"/api/v1/documents/{d['id']}").json() == {"ok": True}
    assert c.get(f"/api/v1/documents/{d['id']}/download").status_code == 404
