from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import new_session, set_rls
from app.main import app
from app.models import Contact, Role

from .conftest import PASSWORD, client_for, make_user


def _create_lead(c, **kw):
    body = {"first_name": "Ana", "last_name": "Teste", "email": "ana@cliente.example", **kw}
    r = c.post("/api/v1/leads", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_login_errado_e_sessao():
    c = TestClient(app)
    c.headers["X-DX-CSRF"] = "1"
    r = c.post("/api/v1/auth/login", json={"email": "root@test.example", "password": "errada"})
    assert r.status_code == 401
    assert c.get("/api/v1/auth/me").status_code == 401
    r = c.post("/api/v1/auth/login", json={"email": "root@test.example", "password": "Teste12345abc"})
    assert r.status_code == 200
    assert r.json()["role"] == "super_admin"
    assert c.get("/api/v1/auth/me").status_code == 200
    c.post("/api/v1/auth/logout")
    c.cookies.clear()
    assert c.get("/api/v1/auth/me").status_code == 401


def test_csrf_exigido():
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"email": "root@test.example", "password": "Teste12345abc"})
    assert r.status_code == 403


def test_rate_limit_login():
    c = TestClient(app)
    c.headers["X-DX-CSRF"] = "1"
    codes = [c.post("/api/v1/auth/login", json={"email": "x@test.example", "password": "y"}).status_code
             for _ in range(12)]
    assert 429 in codes


def test_isolamento_entre_empresas(tenant_a, tenant_b):
    ca = client_for(tenant_a["admin_email"])
    cb = client_for(tenant_b["admin_email"])
    res = _create_lead(ca)
    # A empresa B não vê o contacto nem a oportunidade da empresa A
    assert cb.get(f"/api/v1/contacts/{res['contact_id']}").status_code == 404
    assert cb.get(f"/api/v1/opportunities/{res['opportunity_id']}").status_code == 404
    assert all(x["id"] != res["contact_id"] for x in cb.get("/api/v1/contacts").json()["items"])
    # Nem consegue forçar o cabeçalho de empresa
    cb.headers["X-DX-Tenant"] = str(tenant_a["tenant_id"])
    assert cb.get("/api/v1/contacts").status_code == 403
    # Nem mover um cartão de outra empresa
    del cb.headers["X-DX-Tenant"]
    r = cb.post(f"/api/v1/opportunities/{res['opportunity_id']}/move",
                json={"stage_id": str(tenant_a["stages"][1]), "version": 1})
    assert r.status_code == 404


def test_rls_na_base_de_dados(tenant_a, tenant_b):
    """Mesmo sem filtros da aplicação, a base de dados só devolve linhas da empresa autorizada."""
    ca = client_for(tenant_a["admin_email"])
    _create_lead(ca, email="rls@cliente.example")
    s = new_session()
    try:
        set_rls(s, tenant_ids=[tenant_b["tenant_id"]])
        rows = s.scalars(select(Contact).where(Contact.email == "rls@cliente.example")).all()
        assert rows == []
        set_rls(s, tenant_ids=[])
        assert s.execute(text("SELECT count(*) FROM contacts")).scalar() == 0
        set_rls(s, tenant_ids=[tenant_a["tenant_id"]])
        assert len(s.scalars(select(Contact).where(Contact.email == "rls@cliente.example")).all()) == 1
        # Escrever numa empresa não autorizada é recusado pela política WITH CHECK
        set_rls(s, tenant_ids=[tenant_b["tenant_id"]])
        s.add(Contact(tenant_id=tenant_a["tenant_id"], first_name="X"))
        try:
            s.flush()
            raise AssertionError("A política RLS devia ter recusado a inserção")
        except Exception as e:  # noqa: BLE001
            assert "row-level security" in str(e)
    finally:
        s.rollback()
        s.close()


def test_consulta_nao_escreve(tenant_a):
    _, email = make_user(Role.viewer, tenant_a["tenant_id"])
    c = client_for(email)
    assert c.get("/api/v1/contacts").status_code == 200
    r = c.post("/api/v1/leads", json={"first_name": "X", "email": "x@cliente.example"})
    assert r.status_code == 403


def test_gestor_de_conta_so_ve_clientes_atribuidos(tenant_a, tenant_b):
    root = client_for("root@test.example")
    r = root.post("/api/v1/users", json={
        "email": "gestor.teste@test.example", "name": "Gestor Teste", "role": "account_manager",
        "password": PASSWORD, "assigned_tenant_ids": [str(tenant_a["tenant_id"])]})
    assert r.status_code == 201, r.text
    _create_lead(client_for(tenant_b["admin_email"]), email="so.b@cliente.example")
    g = client_for("gestor.teste@test.example")
    names = [t["name"] for t in g.get("/api/v1/auth/me").json()["tenants"]]
    assert names == ["Empresa A"]
    emails = [x["email"] for x in g.get("/api/v1/contacts").json()["items"]]
    assert "so.b@cliente.example" not in emails
    g.headers["X-DX-Tenant"] = str(tenant_b["tenant_id"])
    assert g.get("/api/v1/contacts").status_code == 403


def test_comercial_ve_apenas_as_suas(tenant_a):
    uid, email = make_user(Role.sales, tenant_a["tenant_id"])
    other_uid, _ = make_user(Role.sales, tenant_a["tenant_id"])
    admin = client_for(tenant_a["admin_email"])
    mine = _create_lead(admin, email="minha@cliente.example", owner_id=str(uid))
    other = _create_lead(admin, email="outra@cliente.example", owner_id=str(other_uid))
    c = client_for(email)
    assert c.get(f"/api/v1/opportunities/{mine['opportunity_id']}").status_code == 200
    assert c.get(f"/api/v1/opportunities/{other['opportunity_id']}").status_code == 404


def test_cliente_nao_cria_super_admin(tenant_a):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/users", json={"email": "mau@test.example", "name": "Mau", "role": "super_admin",
                                      "password": PASSWORD})
    assert r.status_code == 403
