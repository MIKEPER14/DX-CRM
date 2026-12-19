from datetime import date, timedelta

from app.services import metrics as m

from .conftest import client_for


def test_formulas_sem_divisao_por_zero():
    assert m.cpl(100, 0) is None
    assert m.cpl(100, 4) == 25
    assert m.cpa(100, 0) is None
    assert m.roas(500, 100) == 5
    assert m.roas(500, 0) is None
    assert m.conversion_rate(2, 8) == 25
    assert m.conversion_rate(0, 0) is None
    assert m.weighted_value(1000, 45) == 450
    assert m.cac(1000, 0) is None
    assert m.delta_pct(120, 100) == 20


def test_dashboard_sem_dados_de_marketing(tenant_a):
    c = client_for(tenant_a["admin_email"])
    c.post("/api/v1/leads", json={"first_name": "Dash", "email": "dash@cliente.example"})
    today = date.today()
    r = c.get("/api/v1/dashboard/summary", params={"date_from": (today - timedelta(days=6)).isoformat(),
                                                   "date_to": today.isoformat()})
    assert r.status_code == 200, r.text
    k = r.json()["kpis"]
    assert k["new_leads"] >= 1
    assert k["marketing"] is None  # nunca inventar métricas
    ch = c.get("/api/v1/dashboard/charts", params={"date_from": (today - timedelta(days=6)).isoformat(),
                                                   "date_to": today.isoformat()}).json()
    assert len(ch["leads_daily"]) == 7
    assert ch["funnel"][0]["stage"] == "Nova Lead"


def test_layouts(tenant_a):
    c = client_for(tenant_a["admin_email"])
    d = c.post("/api/v1/dashboard/layouts", json={"name": "Comercial", "layout": [{"id": "kpi", "w": 3}]}).json()
    d["layout"].append({"id": "chart", "w": 6})
    assert len(c.put(f"/api/v1/dashboard/layouts/{d['id']}", json=d).json()["layout"]) == 2
    assert len(c.get("/api/v1/dashboard/layouts").json()) == 1


def test_demo_criar_e_remover():
    root = client_for("root@test.example")
    r = root.post("/api/v1/demo/seed")
    assert r.status_code == 200, r.text
    assert r.json()["leads"] == 200
    tenants = root.get("/api/v1/tenants").json()
    assert sum(1 for t in tenants if t["is_demo"]) == 5
    assert root.post("/api/v1/demo/remove", json={}).status_code == 400
    r = root.post("/api/v1/demo/remove", json={"confirm": True})
    assert r.json()["tenants_removed"] == 5
    assert not any(t["is_demo"] for t in root.get("/api/v1/tenants").json())
    assert any(not t["is_demo"] for t in root.get("/api/v1/tenants").json())  # dados reais intactos
