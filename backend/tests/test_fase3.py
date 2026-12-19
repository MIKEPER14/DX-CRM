"""Fase 3: tarefas, reuniões, calendário, objetivos, rentabilidade e relatórios (PDF/Excel/CSV)."""
import base64
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from sqlalchemy import text

from app.db import new_session, set_rls
from app.models import Role
from app.routers.agenda import next_occurrence

from .conftest import client_for, make_user

LX = ZoneInfo("Europe/Lisbon")
PNG_1PX = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
)


def _lead(c, **kw):
    r = c.post("/api/v1/leads", json={"first_name": "Teste", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _iso(dt: datetime) -> str:
    return dt.isoformat()


# ---------- Tarefas ----------


def test_tarefas_criar_concluir_recorrencia_e_atrasos(tenant_a):
    c = client_for(tenant_a["admin_email"])
    lead = _lead(c, email="t1@x.example")
    past = datetime.now(LX) - timedelta(days=2)
    r = c.post("/api/v1/tasks", json={"title": "Ligar", "type": "chamada", "priority": "alta",
                                      "due_at": _iso(past), "contact_id": lead["contact_id"],
                                      "opportunity_id": lead["opportunity_id"]})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["overdue"] is True and t["contact_name"] and t["opportunity_title"]
    lst = c.get("/api/v1/tasks", params={"due": "overdue"}).json()
    assert lst["counts"]["overdue"] == 1 and lst["total"] == 1
    # Recorrente semanal: ao concluir cria a próxima ocorrência (mesma hora local)
    r = c.post("/api/v1/tasks", json={"title": "Relatório semanal", "due_at": _iso(past), "recurrence": "weekly"})
    rec = r.json()
    done = c.post(f"/api/v1/tasks/{rec['id']}/complete").json()
    assert done["status"] == "concluida" and done["next"]["status"] == "pendente"
    nxt = datetime.fromisoformat(done["next"]["due_at"]).astimezone(LX)
    assert nxt.date() == (past + timedelta(days=7)).astimezone(LX).date()
    assert nxt.hour == past.astimezone(LX).hour
    assert c.post(f"/api/v1/tasks/{rec['id']}/complete").status_code == 409
    # O histórico do contacto regista a criação da tarefa
    hist = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}/history").json()
    assert any(h["type"] == "task_created" for h in hist)
    # Validações
    assert c.post("/api/v1/tasks", json={"title": "x", "recurrence": "weekly"}).status_code == 422
    assert c.post("/api/v1/tasks", json={"title": "x", "type": "invalido"}).status_code == 422


def test_recorrencia_mensal_ajusta_fim_do_mes():
    d = datetime(2027, 1, 31, 9, 0, tzinfo=LX)
    assert next_occurrence(d, "monthly").date().isoformat() == "2027-02-28"
    # Mudança de hora (março): mantém 09:00 em Lisboa
    d = datetime(2027, 3, 27, 9, 0, tzinfo=LX)
    assert next_occurrence(d, "daily").astimezone(LX).hour == 9


def test_comercial_ve_so_as_suas_tarefas(tenant_a):
    tid = tenant_a["tenant_id"]
    admin = client_for(tenant_a["admin_email"])
    s1_id, s1 = make_user(Role.sales, tid)
    s2_id, s2 = make_user(Role.sales, tid)
    c1, c2 = client_for(s1), client_for(s2)
    t = admin.post("/api/v1/tasks", json={"title": "Para o comercial 1", "owner_id": str(s1_id)}).json()
    admin.post("/api/v1/tasks", json={"title": "Sem responsável"})
    assert {x["title"] for x in c1.get("/api/v1/tasks").json()["items"]} == {"Para o comercial 1", "Sem responsável"}
    assert {x["title"] for x in c2.get("/api/v1/tasks").json()["items"]} == {"Sem responsável"}
    assert c2.patch(f"/api/v1/tasks/{t['id']}", json={"title": "x"}).status_code == 404
    # Comercial não pode atribuir tarefas a outros
    assert c1.post("/api/v1/tasks", json={"title": "x", "owner_id": str(s2_id)}).status_code == 403
    # Comercial cria tarefa: fica atribuída a si
    mine = c1.post("/api/v1/tasks", json={"title": "Minha"}).json()
    assert mine["owner_id"] == str(s1_id)


def test_tarefas_e_reunioes_isoladas_entre_clientes(tenant_a, tenant_b):
    ca, cb = client_for(tenant_a["admin_email"]), client_for(tenant_b["admin_email"])
    lead = _lead(ca, email="iso@x.example")
    t = ca.post("/api/v1/tasks", json={"title": "Só A"}).json()
    start = datetime.now(LX) + timedelta(days=1)
    m = ca.post("/api/v1/meetings", json={"title": "Reunião A", "starts_at": _iso(start),
                                          "ends_at": _iso(start + timedelta(hours=1))}).json()
    assert cb.get("/api/v1/tasks").json()["total"] == 0
    assert cb.get("/api/v1/meetings").json() == []
    assert cb.patch(f"/api/v1/tasks/{t['id']}", json={"title": "x"}).status_code == 404
    assert cb.delete(f"/api/v1/meetings/{m['id']}").status_code == 404
    assert cb.get(f"/api/v1/meetings/{m['id']}/ics").status_code == 404
    # Não é possível ligar a um contacto de outro cliente
    assert cb.post("/api/v1/tasks", json={"title": "x", "contact_id": lead["contact_id"]}).status_code == 404
    # RLS ao nível da base de dados
    s = new_session()
    try:
        set_rls(s, tenant_ids=[tenant_b["tenant_id"]])
        for table in ("tasks", "meetings", "goals", "report_templates"):
            assert s.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"),
                             {"t": tenant_a["tenant_id"]}).scalar() == 0
    finally:
        s.close()


# ---------- Reuniões ----------


def test_reunioes_calendario_ics_e_indicador(tenant_a):
    c = client_for(tenant_a["admin_email"])
    lead = _lead(c, email="m1@x.example", first_name="Ana")
    start = (datetime.now(LX) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    r = c.post("/api/v1/meetings", json={"title": "Diagnóstico; inicial", "starts_at": _iso(start),
                                         "ends_at": _iso(start + timedelta(minutes=45)),
                                         "opportunity_id": lead["opportunity_id"],
                                         "meeting_url": "https://meet.example/abc"})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["contact_id"] == lead["contact_id"] and m["status"] == "agendada"
    day = start.date()
    rng = c.get("/api/v1/meetings", params={"date_from": day.isoformat(), "date_to": day.isoformat()}).json()
    assert [x["id"] for x in rng] == [m["id"]]
    ics = c.get(f"/api/v1/meetings/{m['id']}/ics")
    assert ics.status_code == 200 and ics.headers["content-type"].startswith("text/calendar")
    assert "BEGIN:VEVENT" in ics.text and "SUMMARY:Diagnóstico\\; inicial" in ics.text
    assert "\r\n" in ics.text
    # Indicador "Reuniões agendadas" do dashboard
    today = datetime.now(LX).date().isoformat()
    k = c.get("/api/v1/dashboard/summary", params={"date_from": today, "date_to": today}).json()["kpis"]
    assert k["meetings"] == 1
    # Marcar como realizada fica no histórico
    r = c.patch(f"/api/v1/meetings/{m['id']}", json={"status": "realizada", "outcome": "Correu bem"})
    assert r.status_code == 200 and r.json()["status"] == "realizada"
    hist = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}/history").json()
    assert {"meeting_scheduled", "meeting_status"} <= {h["type"] for h in hist}
    # Validações
    bad = c.post("/api/v1/meetings", json={"title": "x", "starts_at": _iso(start), "ends_at": _iso(start)})
    assert bad.status_code == 422
    bad = c.post("/api/v1/meetings", json={"title": "x", "starts_at": _iso(start),
                                           "ends_at": _iso(start + timedelta(hours=1)),
                                           "meeting_url": "javascript:alert(1)"})
    assert bad.status_code == 422


def test_consulta_nao_cria_tarefas(tenant_a):
    _, email = make_user(Role.viewer, tenant_a["tenant_id"])
    v = client_for(email)
    assert v.get("/api/v1/tasks").status_code == 200
    assert v.post("/api/v1/tasks", json={"title": "x"}).status_code == 403


# ---------- Objetivos e rentabilidade ----------


def test_objetivos_progresso_e_permissoes(tenant_a):
    c = client_for(tenant_a["admin_email"])
    for i in range(3):
        _lead(c, email=f"g{i}@x.example")
    month = datetime.now(LX).date().replace(day=15)
    r = c.post("/api/v1/goals", json={"metric": "new_leads", "period_type": "month",
                                      "period_start": month.isoformat(), "target": 6})
    assert r.status_code == 201, r.text
    g = r.json()
    assert g["period_start"].endswith("-01") and g["actual"] == 3 and g["progress_pct"] == 50.0
    assert c.post("/api/v1/goals", json={"metric": "new_leads", "period_type": "month",
                                         "period_start": month.isoformat(), "target": 9}).status_code == 409
    assert c.post("/api/v1/goals", json={"metric": "inventada", "period_type": "month",
                                         "period_start": month.isoformat(), "target": 1}).status_code == 422
    _, s_email = make_user(Role.sales, tenant_a["tenant_id"])
    s = client_for(s_email)
    assert s.post("/api/v1/goals", json={"metric": "won_deals", "period_type": "month",
                                         "period_start": month.isoformat(), "target": 1}).status_code == 403
    assert any(x["id"] == g["id"] for x in s.get("/api/v1/goals").json())


def test_rentabilidade_cruza_investimento_e_crm(tenant_a):
    from app.db import system_session
    from app.models import MarketingMetric

    c = client_for(tenant_a["admin_email"])
    today = datetime.now(LX).date()
    with system_session() as db:
        db.add(MarketingMetric(tenant_id=tenant_a["tenant_id"], day=today, platform="google_ads",
                               campaign="Campanha X", spend=100, impressions=1000, clicks=50, conversions=7))
    _lead(c, email="p1@x.example", source="google_ads", campaign="Campanha X")
    _lead(c, email="p2@x.example", source="google_ads", campaign="Campanha X")
    r = c.get("/api/v1/bi/profitability", params={"date_from": today.isoformat(), "date_to": today.isoformat()})
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["rows"] if x["campaign"] == "Campanha X")
    assert row["spend"] == 100 and row["leads"] == 2 and row["cpl"] == 50
    assert row["won"] == 0 and row["cpa"] is None and row["roas"] == 0


# ---------- Relatórios ----------

CONFIG = {
    "period": {"preset": "30d"},
    "compare": "previous",
    "blocks": [
        {"type": "kpis", "keys": ["new_leads", "won_deals", "revenue", "marketing.cpl"]},
        {"type": "chart", "chart": "leads_daily"},
        {"type": "chart", "chart": "leads_by_source"},
        {"type": "table", "table": "won_deals"},
        {"type": "table", "table": "profitability"},
        {"type": "table", "table": "goals"},
        {"type": "text", "title": "Análise", "text": "=1+1 Comentário com acentuação: ação, €."},
    ],
}


def test_relatorio_templates_e_exportacoes(tenant_a):
    c = client_for(tenant_a["admin_email"])
    _lead(c, email="r1@x.example")
    r = c.post("/api/v1/reports/run", json={"name": "Mensal", "config": CONFIG})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["tenants"][0]["kpis"]["new_leads"] == 1 and rep["compare"]
    assert len(rep["tenants"][0]["charts"]["leads_daily"]) == 30
    # Template com logótipo
    r = c.post("/api/v1/reports/templates", json={"name": "Mensal", "config": CONFIG, "logo": PNG_1PX})
    assert r.status_code == 201, r.text
    tpl = r.json()
    assert c.get("/api/v1/reports/templates").json()[0]["id"] == tpl["id"]
    # PDF
    r = c.post("/api/v1/reports/export", params={"format": "pdf"},
               json={"name": "Mensal", "config": CONFIG, "template_id": tpl["id"]})
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) > 2000
    # Excel: folhas por bloco, texto protegido contra fórmulas
    r = c.post("/api/v1/reports/export", params={"format": "xlsx"}, json={"name": "Mensal", "config": CONFIG})
    wb = load_workbook(io.BytesIO(r.content))
    assert "Resumo" in wb.sheetnames and "Indicadores" in wb.sheetnames
    resumo = [row for row in wb["Resumo"].iter_rows(values_only=True)]
    assert any(row[1] and str(row[1]).startswith("'=1+1") for row in resumo)
    # CSV
    r = c.post("/api/v1/reports/export", params={"format": "csv"}, json={"name": "Mensal", "config": CONFIG})
    body = r.content.decode("utf-8-sig")
    assert "Novas leads" in body and ";" in body


def test_relatorio_validacoes(tenant_a):
    c = client_for(tenant_a["admin_email"])
    bad = {**CONFIG, "blocks": [{"type": "kpis", "keys": ["nao_existe"]}]}
    assert c.post("/api/v1/reports/run", json={"config": bad}).status_code == 422
    bad = {**CONFIG, "blocks": [{"type": "chart", "chart": "x"}]}
    assert c.post("/api/v1/reports/run", json={"config": bad}).status_code == 422
    # Logótipo que não é imagem
    fake = "data:image/png;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode()
    assert c.post("/api/v1/reports/templates", json={"name": "x", "config": CONFIG, "logo": fake}).status_code == 422
    big = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 400_000).decode()
    assert c.post("/api/v1/reports/templates", json={"name": "x", "config": CONFIG, "logo": big}).status_code == 422


def test_relatorio_varios_clientes_so_com_acesso(tenant_a, tenant_b):
    ca = client_for(tenant_a["admin_email"])
    cb = client_for(tenant_b["admin_email"])
    _lead(ca, email="ma@x.example")
    _lead(cb, email="mb1@x.example")
    _lead(cb, email="mb2@x.example")
    # Administrador do cliente não pode incluir outro cliente
    r = ca.post("/api/v1/reports/run", json={"config": CONFIG,
                                             "tenant_ids": [str(tenant_a["tenant_id"]), str(tenant_b["tenant_id"])]})
    assert r.status_code == 403
    # Gestor de conta com acesso às duas empresas
    from app.db import system_session
    from app.models import UserTenantAccess

    gid, gemail = make_user(Role.account_manager)
    with system_session() as db:
        db.add_all([UserTenantAccess(user_id=gid, tenant_id=tenant_a["tenant_id"]),
                    UserTenantAccess(user_id=gid, tenant_id=tenant_b["tenant_id"])])
    g = client_for(gemail, tenant_a["tenant_id"])
    clients = {x["id"] for x in g.get("/api/v1/reports/clients").json()}
    assert clients == {str(tenant_a["tenant_id"]), str(tenant_b["tenant_id"])}
    r = g.post("/api/v1/reports/run", json={"config": CONFIG,
                                            "tenant_ids": [str(tenant_a["tenant_id"]), str(tenant_b["tenant_id"])]})
    assert r.status_code == 200, r.text
    got = {t["tenant_name"]: t["kpis"]["new_leads"] for t in r.json()["tenants"]}
    assert got == {"Empresa A": 1, "Empresa B": 2}
    # Depois do relatório, o pedido seguinte continua limitado à empresa ativa
    assert g.get("/api/v1/tasks").status_code == 200
    # Gestor sem acesso a um terceiro cliente
    from .conftest import make_tenant

    t3, _, _ = make_tenant("Empresa C")
    r = g.post("/api/v1/reports/run", json={"config": CONFIG, "tenant_ids": [str(t3)]})
    assert r.status_code == 403


def test_comparacao_personalizada(tenant_a):
    c = client_for(tenant_a["admin_email"])
    _lead(c, email="cmp@x.example")
    today = datetime.now(LX).date()
    r = c.get("/api/v1/dashboard/summary", params={
        "date_from": today.isoformat(), "date_to": today.isoformat(), "compare": "custom",
        "compare_from": (today - timedelta(days=60)).isoformat(),
        "compare_to": (today - timedelta(days=31)).isoformat()})
    assert r.status_code == 200, r.text
    assert r.json()["compare"]["from"] == (today - timedelta(days=60)).isoformat()
    r = c.get("/api/v1/dashboard/summary", params={
        "date_from": today.isoformat(), "date_to": today.isoformat(), "compare": "custom"})
    assert r.status_code == 422
