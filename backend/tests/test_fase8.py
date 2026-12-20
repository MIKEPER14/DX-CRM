"""Fase 8: automações comerciais (workflows), prevenção de ciclos, follow-ups, alertas, notificações e relatórios
agendados. Nenhum teste envia mensagens reais nem chama endereços externos (SMTP e HTTP simulados)."""
import hashlib
import hmac
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, text

from app.db import system_session
from app.models import (
    MarketingMetric,
    Message,
    Notification,
    Opportunity,
    Role,
    Task,
    Tenant,
    WorkflowEvent,
    WorkflowRun,
)
from app.services import automation_events, automation_scans, platform_http
from app.services import channel_providers as prov
from app.services import workflows as wfs

from .conftest import client_for, make_tenant, make_user
from .test_fase3 import CONFIG
from .test_fase6 import FakeIMAP, FakeSMTP


@pytest.fixture(autouse=True)
def _clean():
    yield
    with system_session() as db:
        db.execute(text("DELETE FROM workflows"))
        db.execute(text("DELETE FROM workflow_events"))
        db.execute(text("DELETE FROM channels"))


def _graph(*blocks, edges=None):
    nodes = [{"id": "t", "type": "trigger", "position": {"x": 0, "y": 0}, "data": {}}]
    for i, b in enumerate(blocks):
        nodes.append({"id": b.pop("id", f"n{i}"), "type": b.pop("type", "action"),
                      "position": {"x": 0, "y": 100 * (i + 1)}, "data": b})
    if edges is None:
        ids = [n["id"] for n in nodes]
        edges = [{"source": a, "target": b} for a, b in zip(ids, ids[1:])]
    return {"nodes": nodes, "edges": edges}


def _wf(c, trigger, graph, *, config=None, mode="live", enabled=True, name="Teste"):
    r = c.post("/api/v1/workflows", json={"name": name, "trigger_type": trigger, "trigger_config": config or {},
                                          "graph": graph})
    assert r.status_code == 201, r.text
    w = r.json()
    if enabled or mode != "test":
        r = c.post(f"/api/v1/workflows/{w['id']}/state", json={"enabled": enabled, "mode": mode})
        assert r.status_code == 200, r.text
        w = r.json()
    return w


def _lead(c, email, **kw):
    r = c.post("/api/v1/leads", json={"first_name": "Rita", "email": email, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _runs(c, **params):
    return c.get("/api/v1/workflows/runs", params=params).json()


def _drain():
    for _ in range(10):
        if wfs.process_pending() == 0:
            break


def test_validacao_do_grafo(tenant_a):
    c = client_for(tenant_a["admin_email"])
    base = {"name": "X1", "trigger_type": "lead.created"}
    # Ciclo dentro do grafo
    g = _graph({"id": "a", "action": "add_tag", "params": {"tag": "x"}},
               {"id": "b", "action": "add_tag", "params": {"tag": "y"}},
               edges=[{"source": "t", "target": "a"}, {"source": "a", "target": "b"}, {"source": "b", "target": "a"}])
    r = c.post("/api/v1/workflows", json={**base, "graph": g})
    assert r.status_code == 422 and "ciclos" in r.json()["detail"]
    # Sem gatilho
    r = c.post("/api/v1/workflows", json={**base, "graph": {"nodes": [], "edges": []}})
    assert r.status_code == 422
    # Webhook sem HTTPS ou para rede interna
    for url in ("http://exemplo.example/x", "https://127.0.0.1/x", "https://10.0.0.5/hook", "https://localhost/x"):
        r = c.post("/api/v1/workflows", json={**base, "graph": _graph({"action": "webhook", "params": {"url": url}})})
        assert r.status_code == 422, url
    # Ação desconhecida e condição inválida
    assert c.post("/api/v1/workflows", json={**base, "graph": _graph({"action": "apagar_tudo"})}).status_code == 422
    bad = _graph({"type": "condition", "rules": [{"field": "sql", "op": "eq", "value": "1"}]})
    assert c.post("/api/v1/workflows", json={**base, "graph": bad}).status_code == 422
    # Gatilho desconhecido
    r = c.post("/api/v1/workflows", json={**base, "trigger_type": "x.y", "graph": _graph()})
    assert r.status_code == 422
    # Comercial não pode criar automações
    _, sales = make_user(Role.sales, tenant_a["tenant_id"])
    cs = client_for(sales)
    assert cs.post("/api/v1/workflows", json={**base, "graph": _graph()}).status_code == 403
    assert cs.get("/api/v1/workflows").status_code == 200
    cat = c.get("/api/v1/workflows/catalog").json()
    assert len(cat["triggers"]) == 12 and {"create_task", "send_email", "webhook", "move_card"} <= {
        a["key"] for a in cat["actions"]}
    assert cat["pipelines"] and cat["users"]


def test_nova_lead_condicoes_e_acoes(tenant_a):
    c = client_for(tenant_a["admin_email"])
    g = _graph(
        {"id": "c", "type": "condition", "logic": "and",
         "rules": [{"field": "source", "op": "eq", "value": "google"}, {"field": "consent", "op": "eq",
                                                                       "value": "true"}]},
        {"id": "a1", "action": "create_task", "params": {"title": "Ligar a {{contact.name}}", "due_in_hours": 2,
                                                         "priority": "alta"}},
        {"id": "a2", "action": "add_tag", "params": {"tag": "google-quente", "target": "contact"}},
        {"id": "a3", "action": "notify", "params": {"title": "Nova lead {{contact.first_name}}",
                                                    "recipients": "admins"}},
        {"id": "a4", "action": "add_tag", "params": {"tag": "outra-origem"}},
        edges=[{"source": "t", "target": "c"}, {"source": "c", "sourceHandle": "yes", "target": "a1"},
               {"source": "a1", "target": "a2"}, {"source": "a2", "target": "a3"},
               {"source": "c", "sourceHandle": "no", "target": "a4"}])
    w = _wf(c, "lead.created", g)
    sim = _wf(c, "lead.created", _graph({"action": "create_task", "params": {"title": "Simulada"}}), mode="test",
              name="Em teste")
    hot = _lead(c, "rita@cliente.example", source="google", consent=True)
    cold = _lead(c, "joao@cliente.example", source="facebook")
    _drain()
    runs = _runs(c, workflow_id=w["id"])
    assert len(runs) == 2 and all(r["status"] == "completed" for r in runs)
    with system_session() as db:
        tasks = db.scalars(select(Task).where(Task.tenant_id == tenant_a["tenant_id"])).all()
        assert [t.title for t in tasks] == ["Ligar a Rita"]  # a do workflow em teste não foi criada
        assert tasks[0].priority == "alta" and str(tasks[0].opportunity_id) == hot["opportunity_id"]
        o_cold = db.get(Opportunity, cold["opportunity_id"])
        assert "outra-origem" in o_cold.tags
        n = db.scalars(select(Notification).where(Notification.tenant_id == tenant_a["tenant_id"])).all()
        assert [x.title for x in n] == ["Nova lead Rita"]
    srun = _runs(c, workflow_id=sim["id"])
    assert len(srun) == 2 and srun[0]["mode"] == "test"
    assert srun[0]["steps"][-1]["status"] == "simulated" and "Criaria a tarefa" in srun[0]["steps"][-1]["detail"]
    # Notificações do administrador
    notes = c.get("/api/v1/notifications").json()
    assert notes["unread"] == 1 and notes["items"][0]["title"] == "Nova lead Rita"


def test_prevencao_de_ciclos(tenant_a):
    c = client_for(tenant_a["admin_email"])
    s = [str(x) for x in tenant_a["stages"]]
    a, b = s[2], s[3]
    _wf(c, "opportunity.stage_changed", _graph({"action": "move_card", "params": {"stage_id": b}}),
        config={"stage_id": a}, name="A para B")
    _wf(c, "opportunity.stage_changed", _graph({"action": "move_card", "params": {"stage_id": a}}),
        config={"stage_id": b}, name="B para A")
    o = c.get(f"/api/v1/opportunities/{_lead(c, 'ciclo@cliente.example')['opportunity_id']}").json()
    r = c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": a, "version": o["version"]})
    assert r.status_code == 200
    _drain()
    runs = _runs(c, opportunity_id=o["id"])
    statuses = sorted(r["status"] for r in runs)
    assert statuses == ["blocked", "completed", "completed"], statuses
    blocked = next(r for r in runs if r["status"] == "blocked")
    assert "Ciclo detetado" in blocked["error"]
    with system_session() as db:
        assert db.scalar(select(WorkflowEvent.id).where(WorkflowEvent.status == "pending")) is None
        # Terminou em A: A→B (workflow 1), B→A (workflow 2), workflow 1 bloqueado.
        assert str(db.get(Opportunity, o["id"]).stage_id) == a


def test_profundidade_maxima(tenant_a):
    with system_session() as db:
        db.add(WorkflowEvent(tenant_id=tenant_a["tenant_id"], type="lead.created", depth=wfs.MAX_DEPTH + 1,
                             data={}, status="pending"))
    c = client_for(tenant_a["admin_email"])
    w = _wf(c, "lead.created", _graph({"action": "notify", "params": {"title": "x"}}))
    _drain()
    [run] = _runs(c, workflow_id=w["id"])
    assert run["status"] == "blocked" and "demasiado longa" in run["error"]


def test_aguardar_e_retomar_e_ganho(tenant_a):
    c = client_for(tenant_a["admin_email"])
    won = str(tenant_a["stages"][-2])
    w = _wf(c, "opportunity.won", _graph({"type": "wait", "amount": 2, "unit": "days"},
                                         {"action": "create_task", "params": {"title": "Pedir testemunho"}}))
    o = c.get(f"/api/v1/opportunities/{_lead(c, 'ganho@cliente.example')['opportunity_id']}").json()
    r = c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": won, "version": o["version"],
                                                              "updates": {"value": 1500}})
    assert r.status_code == 200, r.text
    _drain()
    [run] = _runs(c, workflow_id=w["id"])
    assert run["status"] == "waiting" and run["resume_at"]
    assert wfs.resume_due() == 0  # ainda não chegou a hora
    with system_session() as db:
        db.get(WorkflowRun, run["id"]).resume_at = datetime.now(UTC) - timedelta(minutes=1)
    assert wfs.resume_due() == 1
    run = c.get(f"/api/v1/workflows/runs/{run['id']}").json()
    assert run["status"] == "completed"
    with system_session() as db:
        assert db.scalar(select(Task.title).where(Task.opportunity_id == o["id"])) == "Pedir testemunho"
    # Cancelar uma execução em espera
    o2 = c.get(f"/api/v1/opportunities/{_lead(c, 'ganho2@cliente.example')['opportunity_id']}").json()
    c.post(f"/api/v1/opportunities/{o2['id']}/move", json={"stage_id": won, "version": o2["version"],
                                                           "updates": {"value": 10}})
    _drain()
    waiting = _runs(c, status="waiting")
    assert len(waiting) == 1
    assert c.post(f"/api/v1/workflows/runs/{waiting[0]['id']}/cancel").json()["status"] == "cancelled"


def test_testar_agora_nao_altera_nada(tenant_a):
    c = client_for(tenant_a["admin_email"])
    lead = _lead(c, "teste@cliente.example")
    g = _graph({"action": "update_field", "params": {"field": "priority", "value": "alta"}},
               {"action": "add_tag", "params": {"tag": "vip"}},
               {"action": "move_card", "params": {"stage_id": str(tenant_a["stages"][3])}})
    w = _wf(c, "lead_score.changed", g, enabled=False, mode="test")
    r = c.post(f"/api/v1/workflows/{w['id']}/test", json={"opportunity_id": lead["opportunity_id"]})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["manual"] and run["status"] == "completed"
    assert [s["status"] for s in run["steps"]] == ["ok", "simulated", "simulated", "simulated"]
    o = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}").json()
    assert o["priority"] == "media" and "vip" not in o["tags"] and o["stage_id"] == str(tenant_a["stages"][0])


def test_lead_scoring_so_ao_ultrapassar_limiar(tenant_a):
    c = client_for(tenant_a["admin_email"])
    w = _wf(c, "lead_score.changed", _graph({"action": "update_field", "params": {"field": "priority",
                                                                                   "value": "alta"}}),
            config={"min_score": 70})
    o = c.get(f"/api/v1/opportunities/{_lead(c, 'score@cliente.example')['opportunity_id']}").json()
    o = c.patch(f"/api/v1/opportunities/{o['id']}", json={"version": o["version"], "lead_score": 50}).json()
    o = c.patch(f"/api/v1/opportunities/{o['id']}", json={"version": o["version"], "lead_score": 80}).json()
    o = c.patch(f"/api/v1/opportunities/{o['id']}", json={"version": o["version"], "lead_score": 90}).json()
    _drain()
    runs = _runs(c, workflow_id=w["id"])
    assert len(runs) == 1 and runs[0]["status"] == "completed"
    assert c.get(f"/api/v1/opportunities/{o['id']}").json()["priority"] == "alta"


def _email_channel(c, mode="test"):
    cfg = {"address": "geral@empresa.example", "smtp_host": "smtp.empresa.example", "smtp_port": 587,
           "smtp_user": "geral", "imap_host": "imap.empresa.example", "imap_port": 993, "imap_user": "geral"}
    ch = c.post("/api/v1/channels", json={"kind": "email", "name": "Geral", "config": cfg,
                                          "secrets": {"smtp_password": "x1", "imap_password": "x2"}}).json()
    if mode == "live":
        assert c.post(f"/api/v1/channels/{ch['id']}/mode", json={"mode": "live", "confirm": True}).status_code == 200
    return ch


def test_email_autorizado_respeita_consentimento_e_modo_do_canal(tenant_a, monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(prov, "_smtp", lambda cfg, sec: FakeSMTP())
    c = client_for(tenant_a["admin_email"])
    _email_channel(c)
    w = _wf(c, "lead.created", _graph({"action": "send_email", "params": {
        "subject": "Obrigado pelo contacto", "body": "Olá {{contact.first_name}}, obrigado!"}}))
    ok = _lead(c, "com@cliente.example", consent=True)
    no = _lead(c, "sem@cliente.example")
    _drain()
    runs = {r["contact_id"]: r for r in _runs(c, workflow_id=w["id"])}
    assert runs[ok["contact_id"]]["status"] == "completed"
    assert "modo de teste do canal" in runs[ok["contact_id"]]["steps"][-1]["detail"]
    assert runs[no["contact_id"]]["status"] == "failed" and "consentimento" in runs[no["contact_id"]]["error"]
    assert FakeSMTP.sent == []  # canal em modo de teste: nada sai do CRM
    with system_session() as db:
        m = db.scalar(select(Message).where(Message.sender == "automation"))
        assert m.status == "test" and m.body == "Olá Rita, obrigado!"
        # Falha notificada a quem ativou o workflow (uma vez)
        assert db.scalar(select(Notification.title).where(Notification.kind == "sistema")).startswith("Falha")


def test_webhook_assinado_so_em_producao(tenant_a, monkeypatch):
    calls = []

    def handler(request: httpx.Request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    platform_http.set_transport(httpx.MockTransport(handler))
    monkeypatch.setattr(wfs, "resolve_host", lambda host: ["93.184.216.34"])
    try:
        c = client_for(tenant_a["admin_email"])
        g = _graph({"action": "webhook", "params": {"url": "https://hooks.parceiro.example/dx"}})
        test_wf = _wf(c, "lead.created", g, mode="test", name="Teste")
        live = _wf(c, "lead.created", g, name="Produção")
        _lead(c, "hook@cliente.example")
        _drain()
        assert len(calls) == 1
        req = calls[0]
        secret = c.get(f"/api/v1/workflows/{live['id']}/secret").json()["secret"]
        assert req.headers["X-DX-Signature"] == "sha256=" + hmac.new(secret.encode(), req.content,
                                                                     hashlib.sha256).hexdigest()
        body = json.loads(req.content)
        assert body["event"] == "lead.created" and body["contact"]["email"] == "hook@cliente.example"
        assert _runs(c, workflow_id=test_wf["id"])[0]["steps"][-1]["status"] == "simulated"
        # Endereço que resolve para a rede interna é recusado no momento do envio
        monkeypatch.setattr(wfs, "resolve_host", lambda host: ["10.1.2.3"])
        _lead(c, "hook2@cliente.example")
        _drain()
        failed = [r for r in _runs(c, workflow_id=live["id"]) if r["status"] == "failed"]
        assert len(failed) == 1 and "internos" in failed[0]["error"] and len(calls) == 1
    finally:
        platform_http.set_transport(None)


def test_follow_up_sem_resposta_e_coluna_parada(tenant_a):
    c = client_for(tenant_a["admin_email"])
    first = str(tenant_a["stages"][0])
    fu = _wf(c, "opportunity.no_response", _graph({"action": "create_task", "params": {"title": "Follow-up"}}),
             config={"hours": 24})
    col = c.post("/api/v1/workflows/from-template", json={"template": "coluna_tempo_excedido", "stage_id": first})
    assert col.status_code == 201, col.text
    col = col.json()
    assert col["trigger_config"]["stage_id"] == first and col["category"] == "coluna"
    assert len(c.get("/api/v1/workflows", params={"stage_id": first}).json()) == 1
    c.post(f"/api/v1/workflows/{col['id']}/state", json={"enabled": True, "mode": "live"})
    old = _lead(c, "parado@cliente.example")
    _lead(c, "recente@cliente.example")
    with system_session() as db:
        o = db.get(Opportunity, old["opportunity_id"])
        o.last_interaction_at = datetime.now(UTC) - timedelta(hours=30)
        o.stage_entered_at = datetime.now(UTC) - timedelta(days=3)  # coluna «Nova Lead» tem máximo de 1 dia
    with system_session() as db:
        assert automation_scans.scan_no_response(db) == 1
        assert automation_scans.scan_stage_overdue(db) == 1
    with system_session() as db:  # sem repetições
        assert automation_scans.scan_no_response(db) == 0
        assert automation_scans.scan_stage_overdue(db) == 0
    _drain()
    [r1] = _runs(c, workflow_id=fu["id"])
    [r2] = _runs(c, workflow_id=col["id"])
    assert r1["status"] == r2["status"] == "completed" and r1["opportunity_id"] == old["opportunity_id"]
    titles = [n["title"] for n in c.get("/api/v1/notifications").json()["items"]]
    assert "Cartão parado em «Nova Lead»" in titles


def test_alertas_de_marketing_e_avaliacoes(tenant_a):
    c = client_for(tenant_a["admin_email"])
    w = c.post("/api/v1/workflows/from-template", json={"template": "alerta_marketing"}).json()
    c.post(f"/api/v1/workflows/{w['id']}/state", json={"enabled": True, "mode": "live"})
    rv = c.post("/api/v1/workflows/from-template", json={"template": "avaliacao_negativa"}).json()
    c.post(f"/api/v1/workflows/{rv['id']}/state", json={"enabled": True, "mode": "live"})
    today = wfs.today()
    with system_session() as db:
        for d in range(1, 6):
            db.add(MarketingMetric(tenant_id=tenant_a["tenant_id"], day=today - timedelta(days=d),
                                   platform="google_ads", campaign="Pesquisa Marca", spend=Decimal("30"),
                                   impressions=1000, clicks=40, conversions=0))
    with system_session() as db:
        assert automation_scans.scan_marketing(db) >= 1
        assert automation_scans.scan_marketing(db) == 0  # uma vez por dia
    with system_session() as db:
        for rating in (5, 2):
            automation_events.emit(db, tenant_a["tenant_id"], "review.created",
                                   data={"rating": rating, "comment": "Atendimento lento", "reviewer": "Ana"})
    _drain()
    notes = [n["title"] + " " + (n["body"] or "") for n in c.get("/api/v1/notifications").json()["items"]]
    assert any("Pesquisa Marca" in n and "sem conversões" in n for n in notes)
    assert sum("Avaliação de" in n for n in notes) == 1 and any("2★" in n for n in notes)


def test_notificacoes_isoladas_e_leitura(tenant_a, tenant_b):
    a = client_for(tenant_a["admin_email"])
    b = client_for(tenant_b["admin_email"])
    _wf(a, "lead.created", _graph({"action": "notify", "params": {"title": "Olá", "recipients": "admins"}}))
    _lead(a, "n1@cliente.example")
    _lead(a, "n2@cliente.example")
    _drain()
    assert a.get("/api/v1/notifications/count").json()["unread"] == 2
    assert b.get("/api/v1/notifications").json() == {"items": [], "unread": 0}
    nid = a.get("/api/v1/notifications").json()["items"][0]["id"]
    assert b.post(f"/api/v1/notifications/{nid}/read").status_code == 404
    assert a.post(f"/api/v1/notifications/{nid}/read").status_code == 200
    assert a.get("/api/v1/notifications/count").json()["unread"] == 1
    assert a.post("/api/v1/notifications/read-all").json()["updated"] == 1
    # Workflows e execuções de outra empresa não são visíveis
    assert b.get("/api/v1/workflows").json() == [] and b.get("/api/v1/workflows/runs").json() == []


def test_modulo_automacoes_por_plano(tenant_a):
    c = client_for(tenant_a["admin_email"])
    w = _wf(c, "lead.created", _graph({"action": "add_tag", "params": {"tag": "auto"}}))
    with system_session() as db:
        t = db.get(Tenant, tenant_a["tenant_id"])
        t.plan, t.modules = "base", ["crm", "tarefas", "captacao"]
    try:
        r = c.get("/api/v1/workflows")
        assert r.status_code == 403 and r.json()["detail"]["module"] == "automacoes"
        lead = _lead(c, "plano@cliente.example")
        _drain()
        assert "auto" not in c.get(f"/api/v1/opportunities/{lead['opportunity_id']}").json()["tags"]
        assert c.get("/api/v1/notifications").status_code == 200  # notificações são do núcleo
    finally:
        with system_session() as db:
            t = db.get(Tenant, tenant_a["tenant_id"])
            t.plan, t.modules = "standard", None
    assert _runs(c, workflow_id=w["id"]) == []


def test_relatorio_agendado(tenant_a, tenant_b, monkeypatch):
    FakeSMTP.sent, FakeIMAP.mailbox = [], {}
    monkeypatch.setattr(prov, "_smtp", lambda cfg, sec: FakeSMTP())
    monkeypatch.setattr(prov, "_imap", lambda cfg, sec: FakeIMAP())
    c = client_for(tenant_a["admin_email"])
    tpl = c.post("/api/v1/reports/templates", json={"name": "Mensal", "config": CONFIG}).json()
    me = c.get("/api/v1/auth/me").json()["id"]
    other = make_user(Role.client_admin, tenant_b["tenant_id"])[0]
    body = {"template_id": tpl["id"], "name": "Semanal", "frequency": "weekly", "weekday": 0, "hour": 8,
            "format": "pdf", "recipient_ids": [me]}
    assert c.post("/api/v1/reports/schedules", json={**body, "recipient_ids": [str(other)]}).status_code == 422
    r = c.post("/api/v1/reports/schedules", json=body)
    assert r.status_code == 201, r.text
    s = r.json()
    nxt = datetime.fromisoformat(s["next_run_at"]).astimezone(wfs.TZ)
    assert s["mode"] == "test" and nxt.weekday() == 0 and nxt.hour == 8 and nxt > datetime.now(UTC)
    d = c.post(f"/api/v1/reports/schedules/{s['id']}/run").json()
    assert d["status"] == "test" and d["filename"].endswith(".pdf") and FakeSMTP.sent == []
    pdf = c.get(f"/api/v1/reports/schedules/deliveries/{d['id']}/download")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    # Produção autorizada + canal de email em produção => envio (SMTP simulado), só para utilizadores do CRM
    _email_channel(c, mode="live")
    assert c.post(f"/api/v1/reports/schedules/{s['id']}/mode", json={"mode": "live"}).status_code == 200
    with system_session() as db:
        db.execute(text("UPDATE report_schedules SET next_run_at = now() - interval '1 minute'"))
    from app.services.report_schedules import run_due

    assert run_due() == 1
    [msg] = FakeSMTP.sent
    assert msg["Subject"] == "Relatório: Semanal" and msg["To"].endswith("@test.example")
    hist = c.get(f"/api/v1/reports/schedules/{s['id']}/deliveries").json()
    assert [h["status"] for h in hist] == ["sent", "test"]
    s2 = c.get("/api/v1/reports/schedules").json()["items"][0]
    assert datetime.fromisoformat(s2["next_run_at"]) > datetime.now(UTC)
    # Outra empresa não vê nem descarrega
    b = client_for(tenant_b["admin_email"])
    assert b.get("/api/v1/reports/schedules").json()["items"] == []
    assert b.get(f"/api/v1/reports/schedules/deliveries/{d['id']}/download").status_code == 404


def test_dados_demo_com_workflows(monkeypatch):
    from app.services.demo import remove_demo, seed_demo

    with system_session() as db:
        remove_demo(db)
        seed_demo(db, "Demo12345test")
    with system_session() as db:
        ids = [t.id for t in db.scalars(select(Tenant).where(Tenant.is_demo.is_(True)))]
        assert db.scalar(text("SELECT count(*) FROM workflow_events")) == 0  # histórico demo não dispara eventos
        n = db.scalar(text("SELECT count(*) FROM workflows WHERE is_demo"))
        assert n >= 6 * (len(ids) - 1)  # a empresa com plano Base não tem automações
        runs = db.scalars(select(WorkflowRun).where(WorkflowRun.tenant_id.in_(ids))).all()
        assert runs and all(r.manual and r.mode == "test" for r in runs)
    with system_session() as db:
        remove_demo(db)


def test_proxima_execucao_mensal():
    from app.models import ReportSchedule
    from app.services.report_schedules import next_run

    s = ReportSchedule(frequency="monthly", day_of_month=31, hour=9, weekday=0)
    after = datetime(2027, 2, 10, 12, tzinfo=UTC)
    r = next_run(s, after).astimezone(wfs.TZ)
    assert (r.date(), r.hour) == (date(2027, 2, 28), 9)  # fevereiro não tem dia 31
