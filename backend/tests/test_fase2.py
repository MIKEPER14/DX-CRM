"""Fase 2: empresas, campos personalizados, permissões por funil, importação e exportação."""
import io
import json

from openpyxl import Workbook, load_workbook
from sqlalchemy import text

from app.db import new_session, set_rls
from app.models import Role

from .conftest import client_for, make_user


def _lead(c, **kw):
    r = c.post("/api/v1/leads", json={"first_name": "Teste", **kw})
    assert r.status_code == 201, r.text
    return r.json()


# ---------- Empresas ----------


def test_empresa_criada_a_partir_da_lead_e_sem_duplicar(tenant_a):
    c = client_for(tenant_a["admin_email"])
    a = _lead(c, email="a@acme.example", company_name="ACME Lda")
    b = _lead(c, email="b@acme.example", company_name="acme lda")
    companies = c.get("/api/v1/companies").json()
    assert companies["total"] == 1
    co = companies["items"][0]
    assert co["contacts_count"] == 2 and co["open_opportunities"] == 2
    detail = c.get(f"/api/v1/companies/{co['id']}").json()
    assert {x["id"] for x in detail["contacts"]} == {a["contact_id"], b["contact_id"]}
    # Renomear a empresa atualiza o nome apresentado nos contactos
    r = c.patch(f"/api/v1/companies/{co['id']}", json={"name": "ACME Portugal Lda"})
    assert r.status_code == 200, r.text
    assert c.get(f"/api/v1/contacts/{a['contact_id']}").json()["contact"]["company_name"] == "ACME Portugal Lda"
    # Nome duplicado é recusado
    assert c.post("/api/v1/companies", json={"name": "acme portugal lda"}).status_code == 409


def test_eliminar_empresa_so_sem_contactos(tenant_a):
    c = client_for(tenant_a["admin_email"])
    lead = _lead(c, email="x@beta.example", company_name="Beta SA")
    co = c.get("/api/v1/companies").json()["items"][0]
    assert c.delete(f"/api/v1/companies/{co['id']}").status_code == 409
    r = c.patch(f"/api/v1/contacts/{lead['contact_id']}", json={"clear_company": True})
    assert r.status_code == 200 and r.json()["company_id"] is None
    assert c.delete(f"/api/v1/companies/{co['id']}").status_code == 200
    # O contacto continua a existir
    assert c.get(f"/api/v1/contacts/{lead['contact_id']}").status_code == 200


def test_empresas_isoladas_entre_clientes(tenant_a, tenant_b):
    ca, cb = client_for(tenant_a["admin_email"]), client_for(tenant_b["admin_email"])
    r = ca.post("/api/v1/companies", json={"name": "Só da A"})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert cb.get("/api/v1/companies").json()["total"] == 0
    assert cb.get(f"/api/v1/companies/{cid}").status_code == 404
    assert cb.patch(f"/api/v1/companies/{cid}", json={"name": "x"}).status_code == 404
    # Também ao nível da base de dados (RLS)
    db = new_session()
    try:
        set_rls(db, tenant_ids=[tenant_b["tenant_id"]])
        assert db.execute(text("SELECT count(*) FROM companies WHERE id = :i"), {"i": cid}).scalar() == 0
        assert db.execute(text("SELECT count(*) FROM custom_fields")).scalar() == 0
        set_rls(db, tenant_ids=[tenant_a["tenant_id"]])
        assert db.execute(text("SELECT count(*) FROM companies WHERE id = :i"), {"i": cid}).scalar() == 1
    finally:
        db.rollback()
        db.close()


def test_ligar_contacto_de_outra_empresa_recusado(tenant_a, tenant_b):
    ca, cb = client_for(tenant_a["admin_email"]), client_for(tenant_b["admin_email"])
    co_b = cb.post("/api/v1/companies", json={"name": "Empresa da B"}).json()
    lead = _lead(ca, email="l@a.example")
    r = ca.patch(f"/api/v1/contacts/{lead['contact_id']}", json={"company_id": co_b["id"]})
    assert r.status_code == 422


# ---------- Campos personalizados ----------


def test_campos_personalizados_validacao_e_formula(tenant_a):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/custom-fields", json={"entity": "opportunity", "label": "Mensalidade", "type": "currency"})
    assert r.status_code == 201, r.text
    assert r.json()["key"] == "mensalidade"
    assert c.post("/api/v1/custom-fields", json={"entity": "opportunity", "label": "Meses",
                                                 "type": "number"}).status_code == 201
    r = c.post("/api/v1/custom-fields", json={"entity": "opportunity", "label": "Total", "type": "formula",
                                              "formula": "mensalidade * meses"})
    assert r.status_code == 201, r.text
    # Fórmulas perigosas ou com campos desconhecidos são recusadas
    for bad in ("__import__('os')", "mensalidade ** 2", "desconhecido + 1", "open('x')"):
        r = c.post("/api/v1/custom-fields", json={"entity": "opportunity", "label": f"Mau {bad}",
                                                  "key": "mau", "type": "formula", "formula": bad})
        assert r.status_code == 422, bad
    lead = _lead(c, email="cf@cliente.example")
    o = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}").json()
    r = c.patch(f"/api/v1/opportunities/{o['id']}",
                json={"version": o["version"], "custom": {"mensalidade": "99,50", "meses": 12}})
    assert r.status_code == 200, r.text
    o = c.get(f"/api/v1/opportunities/{o['id']}").json()
    assert o["custom"]["mensalidade"] == 99.5
    assert o["custom"]["total"] == 1194.0
    # Tipo errado é recusado com mensagem por campo
    r = c.patch(f"/api/v1/opportunities/{o['id']}", json={"version": o["version"], "custom": {"meses": "abc"}})
    assert r.status_code == 422
    assert "meses" in r.json()["detail"]["field_errors"]
    # Campo usado numa fórmula não pode ser arquivado
    fid = next(f["id"] for f in o["fields"] if f["key"] == "meses")
    assert c.post(f"/api/v1/custom-fields/{fid}/archive").status_code == 409


def test_campos_lista_ordem_e_ocultar(tenant_a):
    c = client_for(tenant_a["admin_email"])
    assert c.post("/api/v1/custom-fields", json={"entity": "contact", "label": "Origem interna",
                                                 "type": "select"}).status_code == 422  # sem opções
    f1 = c.post("/api/v1/custom-fields", json={"entity": "contact", "label": "Origem interna", "type": "select",
                                               "options": ["Feira", "Parceiro"]}).json()
    f2 = c.post("/api/v1/custom-fields", json={"entity": "contact", "label": "Interesses", "type": "multiselect",
                                               "options": ["SEO", "Ads", "Web"]}).json()
    r = c.post("/api/v1/custom-fields/reorder", json={"entity": "contact", "field_ids": [f2["id"], f1["id"]]})
    assert r.status_code == 200
    assert [f["key"] for f in c.get("/api/v1/custom-fields", params={"entity": "contact"}).json()] == [
        "interesses", "origem_interna"]
    assert c.patch(f"/api/v1/custom-fields/{f1['id']}", json={"hidden": True}).json()["hidden"] is True
    lead = _lead(c, email="lista@cliente.example")
    r = c.patch(f"/api/v1/contacts/{lead['contact_id']}",
                json={"custom": {"origem_interna": "Feira", "interesses": ["SEO", "Web"]}})
    assert r.status_code == 200, r.text
    assert r.json()["custom"] == {"origem_interna": "Feira", "interesses": ["SEO", "Web"]}
    r = c.patch(f"/api/v1/contacts/{lead['contact_id']}", json={"custom": {"interesses": ["TV"]}})
    assert r.status_code == 422


def test_comercial_nao_gere_campos(tenant_a):
    _, email = make_user(Role.sales, tenant_a["tenant_id"])
    c = client_for(email)
    assert c.post("/api/v1/custom-fields", json={"entity": "contact", "label": "X", "type": "text"}).status_code == 403
    assert c.get("/api/v1/custom-fields").status_code == 200


# ---------- Permissões por funil e responsável por coluna ----------


def test_permissoes_por_funil(tenant_a):
    admin = client_for(tenant_a["admin_email"])
    uid1, email1 = make_user(Role.sales, tenant_a["tenant_id"])
    _, email2 = make_user(Role.sales, tenant_a["tenant_id"])
    p = admin.post("/api/v1/pipelines", json={"name": "Recrutamento"}).json()
    r = admin.patch(f"/api/v1/pipelines/{p['id']}", json={"allowed_user_ids": [str(uid1)]})
    assert r.status_code == 200 and r.json()["allowed_user_ids"] == [str(uid1)]
    lead = _lead(admin, email="rec@cliente.example", pipeline_id=p["id"])
    s1, s2 = client_for(email1), client_for(email2)
    assert any(x["id"] == p["id"] for x in s1.get("/api/v1/pipelines").json())
    assert not any(x["id"] == p["id"] for x in s2.get("/api/v1/pipelines").json())
    assert s2.get(f"/api/v1/opportunities/board/{p['id']}").status_code == 404
    assert s2.get(f"/api/v1/opportunities/{lead['opportunity_id']}").status_code == 404
    assert s1.get(f"/api/v1/opportunities/{lead['opportunity_id']}").status_code == 200
    assert s2.post("/api/v1/leads", json={"email": "z@z.example", "pipeline_id": p["id"]}).status_code == 404
    # Utilizador de outra empresa não pode ser autorizado
    outsider, _ = make_user(Role.sales)
    assert admin.patch(f"/api/v1/pipelines/{p['id']}", json={"allowed_user_ids": [str(outsider)]}).status_code == 422


def test_responsavel_automatico_da_coluna(tenant_a):
    c = client_for(tenant_a["admin_email"])
    uid, _ = make_user(Role.sales, tenant_a["tenant_id"])
    pid, stage = tenant_a["pipeline_id"], tenant_a["stages"][2]
    r = c.patch(f"/api/v1/pipelines/{pid}/stages/{stage}", json={"default_owner_id": str(uid)})
    assert r.status_code == 200 and r.json()["default_owner_id"] == str(uid)
    lead = _lead(c, email="resp@cliente.example")
    o = c.get(f"/api/v1/opportunities/{lead['opportunity_id']}").json()
    assert o["owner_id"] is None
    moved = c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": str(stage), "version": o["version"]})
    assert moved.status_code == 200 and moved.json()["owner_id"] == str(uid)


# ---------- Importação e exportação ----------


CSV = (
    "Nome;Apelido;Email;Telemóvel;Empresa;Como nos conheceu;Valor\n"
    "Ana;Silva;ana@imp.example;912345678;Imp Lda;Google;1500\n"
    "Rui;Costa;rui@imp.example;;Imp Lda;Feira;\n"
    "Sem;Contacto;;;;;\n"
    "Ana;Silva;ANA@imp.example;;;;\n"
)


def _upload(c, url, content: bytes, name="contactos.csv", **form):
    return c.post(url, files={"file": (name, content, "text/csv")}, data=form)


def test_importacao_csv_simulacao_e_gravacao(tenant_a):
    c = client_for(tenant_a["admin_email"])
    c.post("/api/v1/custom-fields", json={"entity": "contact", "label": "Como nos conheceu", "type": "select",
                                          "options": ["Google", "Recomendação"]})
    prev = _upload(c, "/api/v1/import/contacts/preview", CSV.encode("utf-8"))
    assert prev.status_code == 200, prev.text
    p = prev.json()
    assert p["total_rows"] == 4
    assert p["suggested_mapping"]["Email"] == "email"
    assert p["suggested_mapping"]["Telemóvel"] == "phone"
    assert p["suggested_mapping"]["Como nos conheceu"] == "custom:como_nos_conheceu"
    mapping = json.dumps(p["suggested_mapping"])
    # Simulação: nada é gravado
    r = _upload(c, "/api/v1/import/contacts", CSV.encode(), mapping=mapping, dry_run="true",
                pipeline_id=str(tenant_a["pipeline_id"]))
    assert r.status_code == 200, r.text
    sim = r.json()
    assert sim["dry_run"] is True
    assert sim["created"] == 1 and sim["updated"] == 1  # 4.ª linha = mesmo email da 1.ª
    errors = {e["row"]: e["message"] for e in sim["errors"]}
    assert 4 in errors  # sem email nem telefone
    assert 3 in errors and "Como nos conheceu" in errors[3]  # opção "Feira" inválida
    assert c.get("/api/v1/contacts").json()["total"] == 0
    # Gravação
    r = _upload(c, "/api/v1/import/contacts", CSV.encode(), mapping=mapping, dry_run="false",
                pipeline_id=str(tenant_a["pipeline_id"]), tags="importado")
    res = r.json()
    assert res["created"] == 1 and res["opportunities_created"] == 1
    contacts = c.get("/api/v1/contacts").json()["items"]
    assert len(contacts) == 1 and contacts[0]["company_name"] == "Imp Lda"
    assert contacts[0]["custom"] == {"como_nos_conheceu": "Google"} and "importado" in contacts[0]["tags"]
    opp = c.get("/api/v1/opportunities").json()["items"][0]
    assert opp["value"] == 1500


def test_importacao_excel_sem_funil(tenant_a):
    c = client_for(tenant_a["admin_email"])
    wb = Workbook()
    ws = wb.active
    ws.append(["Nome completo", "E-mail", "Cidade"])
    ws.append(["Maria Excel", "maria@xlsx.example", "Porto"])
    buf = io.BytesIO()
    wb.save(buf)
    r = c.post("/api/v1/import/contacts", files={"file": ("lista.xlsx", buf.getvalue(), "application/octet-stream")},
               data={"mapping": json.dumps({"Nome completo": "full_name", "E-mail": "email", "Cidade": "location"}),
                     "dry_run": "false"})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1 and r.json()["opportunities_created"] == 0
    item = c.get("/api/v1/contacts").json()["items"][0]
    assert (item["first_name"], item["last_name"], item["location"]) == ("Maria", "Excel", "Porto")
    assert c.get("/api/v1/opportunities").json()["total"] == 0


def test_importacao_recusa_formato_e_consulta(tenant_a):
    c = client_for(tenant_a["admin_email"])
    r = _upload(c, "/api/v1/import/contacts/preview", b"x", name="malware.exe")
    assert r.status_code == 422
    _, email = make_user(Role.viewer, tenant_a["tenant_id"])
    v = client_for(email)
    assert _upload(v, "/api/v1/import/contacts/preview", CSV.encode()).status_code == 403


def test_exportacao_csv_e_excel(tenant_a, tenant_b):
    c = client_for(tenant_a["admin_email"])
    _lead(c, email="exp@cliente.example", company_name="=HYPERLINK(\"http://x\")")
    client_for(tenant_b["admin_email"]).post("/api/v1/leads", json={"email": "outra@b.example"})
    r = c.get("/api/v1/export/contacts", params={"format": "csv"})
    assert r.status_code == 200
    body = r.content.decode("utf-8-sig")
    assert "exp@cliente.example" in body and "outra@b.example" not in body
    assert "'=HYPERLINK" in body  # proteção contra injeção de fórmulas
    r = c.get("/api/v1/export/opportunities", params={"format": "xlsx"})
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws.cell(1, 1).value == "Título" and ws.max_row == 2
    r = c.get("/api/v1/export/companies", params={"format": "csv"})
    assert r.status_code == 200 and "HYPERLINK" in r.content.decode("utf-8-sig")
