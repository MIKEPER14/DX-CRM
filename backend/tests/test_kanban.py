from .conftest import client_for


def _opp(c, email="k@cliente.example", **kw):
    r = c.post("/api/v1/leads", json={"first_name": "Kanban", "email": email, **kw})
    assert r.status_code == 201, r.text
    return c.get(f"/api/v1/opportunities/{r.json()['opportunity_id']}").json()


def test_mover_cartao_regista_historico(tenant_a):
    c = client_for(tenant_a["admin_email"])
    o = _opp(c)
    target = tenant_a["stages"][2]  # Contactada
    r = c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": str(target), "version": o["version"]})
    assert r.status_code == 200, r.text
    moved = r.json()
    assert moved["stage_id"] == str(target)
    assert moved["version"] == o["version"] + 1
    hist = c.get(f"/api/v1/opportunities/{o['id']}/history").json()
    assert any(h["type"] == "stage_changed" and h["data"]["to_stage"] == "Contactada" for h in hist)
    # A lead associada passa a "contactada"
    leads = c.get("/api/v1/leads", params={"search": "k@cliente.example"}).json()["items"]
    assert leads[0]["status"] == "contactada"


def test_conflito_de_versao(tenant_a):
    c = client_for(tenant_a["admin_email"])
    o = _opp(c, email="conflito@cliente.example")
    s1, s2 = tenant_a["stages"][1], tenant_a["stages"][2]
    assert c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": str(s1), "version": o["version"]}).status_code == 200
    r = c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": str(s2), "version": o["version"]})
    assert r.status_code == 409
    assert r.json()["detail"]["current"]["stage_id"] == str(s1)


def test_campos_obrigatorios_e_perda(tenant_a):
    c = client_for(tenant_a["admin_email"])
    o = _opp(c, email="perda@cliente.example")
    lost = tenant_a["stages"][9]
    r = c.post(f"/api/v1/opportunities/{o['id']}/move", json={"stage_id": str(lost), "version": o["version"]})
    assert r.status_code == 422
    assert "lost_reason" in r.json()["detail"]["missing_fields"]
    r = c.post(f"/api/v1/opportunities/{o['id']}/move",
               json={"stage_id": str(lost), "version": o["version"], "updates": {"lost_reason": "Preço"}})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "lost" and r.json()["lost_reason"] == "Preço"


def test_gerir_colunas(tenant_a):
    c = client_for(tenant_a["admin_email"])
    pid = tenant_a["pipeline_id"]
    r = c.post(f"/api/v1/pipelines/{pid}/stages", json={"name": "Nova fase", "color": "#123456", "probability": 33,
                                                         "position": 1})
    assert r.status_code == 201, r.text
    new_id = r.json()["id"]
    p = c.get(f"/api/v1/pipelines/{pid}").json()
    assert p["stages"][1]["name"] == "Nova fase"
    # Reordenar: mover a nova fase para o fim
    ids = [s["id"] for s in p["stages"]]
    ids.remove(new_id)
    ids.append(new_id)
    p = c.post(f"/api/v1/pipelines/{pid}/stages/reorder", json={"stage_ids": ids}).json()
    assert p["stages"][-1]["id"] == new_id
    # Editar
    r = c.patch(f"/api/v1/pipelines/{pid}/stages/{new_id}", json={"name": "Renomeada", "required_fields": ["value"]})
    assert r.json()["name"] == "Renomeada"
    # Arquivar com oportunidades exige transferência
    o = _opp(c, email="col@cliente.example")
    c.post(f"/api/v1/opportunities/{o['id']}/move",
           json={"stage_id": new_id, "version": o["version"], "updates": {"value": 1000}})
    r = c.post(f"/api/v1/pipelines/{pid}/stages/{new_id}/archive", json={})
    assert r.status_code == 409
    r = c.post(f"/api/v1/pipelines/{pid}/stages/{new_id}/archive",
               json={"transfer_to_stage_id": str(tenant_a["stages"][0])})
    assert r.status_code == 200 and r.json()["transferred"] == 1
    assert c.get(f"/api/v1/opportunities/{o['id']}").json()["stage_id"] == str(tenant_a["stages"][0])


def test_funis_criar_duplicar_arquivar(tenant_a):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/pipelines", json={"name": "Recrutamento"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert len(r.json()["stages"]) == 10
    d = c.post(f"/api/v1/pipelines/{pid}/duplicate").json()
    assert d["name"] == "Recrutamento (cópia)" and len(d["stages"]) == 10
    assert c.post(f"/api/v1/pipelines/{pid}/default").json()["is_default"] is True
    c.post(f"/api/v1/pipelines/{pid}/archive")
    names = [p["name"] for p in c.get("/api/v1/pipelines").json()]
    assert "Recrutamento" not in names
    assert any(p["is_default"] for p in c.get("/api/v1/pipelines").json())


def test_movimentacao_em_massa(tenant_a):
    c = client_for(tenant_a["admin_email"])
    ids = [_opp(c, email=f"massa{i}@cliente.example")["id"] for i in range(3)]
    target = str(tenant_a["stages"][3])
    prev = c.post("/api/v1/opportunities/bulk-move", json={"opportunity_ids": ids, "stage_id": target}).json()
    assert prev["movable"] == 3
    assert c.get(f"/api/v1/opportunities/{ids[0]}").json()["stage_id"] != target  # pré-visualização não altera
    done = c.post("/api/v1/opportunities/bulk-move",
                  json={"opportunity_ids": ids, "stage_id": target, "confirm": True}).json()
    assert done["moved"] == 3
    assert c.get(f"/api/v1/opportunities/{ids[0]}").json()["stage_id"] == target


def test_quadro_indicadores(tenant_a):
    c = client_for(tenant_a["admin_email"])
    _opp(c, email="board@cliente.example", budget=2000)
    b = c.get(f"/api/v1/opportunities/board/{tenant_a['pipeline_id']}").json()
    first = b["columns"][0]
    assert first["stats"]["count"] >= 1
    assert first["stats"]["weighted_value"] == round(first["stats"]["total_value"] * 0.05, 2)
