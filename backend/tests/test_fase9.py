"""Fase 9: IA local (assistente com ferramentas validadas, base de conhecimento, sugestões com aprovação humana,
insights), Lead Scoring e monitorização de KPI.

Nenhum teste fala com um modelo real nem com o Qdrant real: Ollama e Qdrant são simulados com
`httpx.MockTransport` (o mesmo mecanismo das restantes integrações). O Google também é simulado.
"""
import hashlib
import io
import json
import math
import re
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text

from app.db import system_session
from app.models import (
    Activity,
    AiMessage,
    AiSettings,
    BusinessReview,
    IntegrationAsset,
    IntegrationConnection,
    Meeting,
    Notification,
    Opportunity,
    Role,
    Task,
    Tenant,
)
from app.security import encrypt
from app.services import ai_tools, insights, knowledge, lead_scoring, platform_http, vectorstore

from .conftest import client_for, make_tenant, make_user

DIM = 48


def _vec(text_: str) -> list[float]:
    v = [0.0] * DIM
    for w in re.findall(r"\w+", text_.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class FakeAI:
    """Simula o Ollama, o Qdrant e o Google Business Profile."""

    def __init__(self):
        self.collections: dict[str, dict] = {}
        self.chat_calls: list[dict] = []
        self.google_calls: list[httpx.Request] = []
        self.ollama_up = True
        self.ignore_filter = False
        # pergunta (regex) -> (ferramenta, argumentos)
        self.script: list[tuple[str, str, dict]] = [
            (r"contactad", "leads_por_contactar", {"limite": 5}),
            (r"rentáve", "rentabilidade_campanhas", {"periodo": "mes_atual"}),
            (r"sql", "executar_sql", {"query": "DROP TABLE contacts"}),
            (r"inválid", "leads_por_contactar", {"limite": 5, "tenant_id": "outra"}),
            (r"horário|estacionamento", "pesquisar_base_conhecimento", {"pergunta": "horário de funcionamento"}),
        ]

    # ---------------------------------------------------------------- Ollama
    def _chat(self, body: dict) -> dict:
        self.chat_calls.append(body)
        msgs = body["messages"]
        last = msgs[-1]
        if body.get("format") == "json":
            sys = msgs[0]["content"]
            if "próximo follow-up" in sys:
                out = {"acao": "Ligar para confirmar interesse", "quando": "amanha", "canal": "telefone",
                       "motivo": "Lead recente sem contacto.", "mensagem": "Olá! Podemos falar amanhã?"}
            elif "resume reuniões" in sys:
                out = {"resumo": "Cliente quer avançar com o plano base.", "decisoes": ["Enviar proposta"],
                       "proximos_passos": [{"acao": "Enviar proposta revista", "responsavel": "", "prazo_dias": 2}]}
            elif "SEO" in sys:
                out = {"recomendacoes": [{"titulo": "Otimizar a página de implantes", "detalhe": "Posição 8 com 900 "
                       "impressões.", "consultas": ["implantes lisboa"], "prioridade": "alta"}]}
            else:
                out = {}
            return {"message": {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}}
        if last["role"] == "tool":
            return {"message": {"role": "assistant", "content": "<think>a pensar</think>Resposta com base nos dados: "
                                + last["content"][:300]}}
        if body.get("tools") and last["role"] == "user":
            for pat, tool, args in self.script:
                if re.search(pat, last["content"], re.I):
                    return {"message": {"role": "assistant", "content": "", "tool_calls": [
                        {"function": {"name": tool, "arguments": args}}]}}
        return {"message": {"role": "assistant", "content": "Texto gerado: " + last["content"][:120]}}

    def handle(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host == "ollama":
            if not self.ollama_up:
                raise httpx.ConnectError("recusado", request=req)
            if path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "qwen3:14b"}, {"name": "bge-m3:latest"}]})
            body = json.loads(req.content)
            if path == "/api/embed":
                return httpx.Response(200, json={"embeddings": [_vec(t) for t in body["input"]]})
            if path == "/api/chat":
                return httpx.Response(200, json=self._chat(body))
        if host == "qdrant":
            return self._qdrant(req)
        if host == "businessprofilereviews.googleapis.com":
            self.google_calls.append(req)
            return httpx.Response(200, json={"comment": json.loads(req.content)["comment"]})
        return httpx.Response(404, json={"error": "desconhecido"})

    # ---------------------------------------------------------------- Qdrant
    def _qdrant(self, req: httpx.Request) -> httpx.Response:
        parts = req.url.path.strip("/").split("/")
        body = json.loads(req.content) if req.content else {}
        if parts == ["collections"]:
            return httpx.Response(200, json={"result": {"collections": [{"name": n} for n in self.collections]}})
        name = parts[1]
        col = self.collections.get(name)
        if len(parts) == 2:
            if req.method == "GET":
                return httpx.Response(200, json={"result": {}}) if col is not None else httpx.Response(404, json={})
            self.collections[name] = {"size": body["vectors"]["size"], "points": {}}
            return httpx.Response(200, json={"result": True})
        if col is None:
            return httpx.Response(404, json={"status": {"error": "Not found"}})
        if parts[2] == "index":
            return httpx.Response(200, json={"result": {}})
        if parts[2:] == ["points"]:
            for p in body["points"]:
                col["points"][p["id"]] = p
            return httpx.Response(200, json={"result": {}})
        if parts[2:] == ["points", "delete"]:
            sid = body["filter"]["must"][0]["match"]["value"]
            col["points"] = {k: p for k, p in col["points"].items() if p["payload"]["source_id"] != sid}
            return httpx.Response(200, json={"result": {}})
        if parts[2:] == ["points", "search"]:
            tid = body["filter"]["must"][0]["match"]["value"]
            v = body["vector"]
            hits = [{"id": k, "score": sum(a * b for a, b in zip(v, p["vector"])), "payload": p["payload"]}
                    for k, p in col["points"].items() if self.ignore_filter or p["payload"]["tenant_id"] == tid]
            if self.ignore_filter:  # simula um filtro avariado: a camada seguinte (RLS) tem de proteger
                for h in hits:
                    h["payload"] = {**h["payload"], "tenant_id": tid}
            hits.sort(key=lambda h: -h["score"])
            return httpx.Response(200, json={"result": hits[: body["limit"]]})
        return httpx.Response(400, json={})


@pytest.fixture
def fake():
    f = FakeAI()
    vectorstore._ready.clear()
    platform_http.set_transport(httpx.MockTransport(f.handle))
    yield f
    platform_http.set_transport(None)
    vectorstore._ready.clear()


@pytest.fixture(autouse=True)
def _clean():
    yield
    with system_session() as db:
        db.execute(text("DELETE FROM ai_settings"))


def _setup(name="Empresa IA"):
    tid, pid, stages = make_tenant(name)
    uid, email = make_user(Role.client_admin, tid)
    return tid, pid, stages, uid, client_for(email, tid)


def _lead(c, first="Ana", **kw):
    r = c.post("/api/v1/leads", json={"first_name": first, "last_name": "Teste", "email": f"{first.lower()}"
                                      f"{uuid.uuid4().hex[:5]}@cliente.example", "source": "google",
                                      "campaign": "Campanha X", **kw})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- Ferramentas e assistente


def test_tools_validated_and_scoped(fake):
    tid, _, _, _, c = _setup()
    _lead(c, "Rui")
    _lead(c, "Eva")
    t2, _, _, _, c2 = _setup("Outra")
    _lead(c2, "Zé")
    r = c.post("/api/v1/ai/tools/leads_por_contactar", json={"args": {"limite": 5}})
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["Total por contactar"] == 2
    assert {x["contacto"] for x in r.json()["rows"]} == {"Rui Teste", "Eva Teste"}
    # Argumentos fora do esquema e ferramentas inexistentes são recusados
    assert c.post("/api/v1/ai/tools/leads_por_contactar", json={"args": {"limite": 5, "tenant_id": str(t2)}}
                  ).status_code == 422
    assert c.post("/api/v1/ai/tools/executar_sql", json={"args": {"query": "select 1"}}).status_code == 422
    assert c.post("/api/v1/ai/tools/leads_por_contactar", json={"args": {"limite": 500}}).status_code == 422
    for name in ai_tools.TOOLS:
        if name in ("procurar_contacto", "pesquisar_base_conhecimento"):
            continue
        r = c.post(f"/api/v1/ai/tools/{name}", json={"args": {}})
        assert r.status_code == 200, (name, r.text)
    r = c.post("/api/v1/ai/tools/procurar_contacto", json={"args": {"texto": "Zé"}})
    assert r.json()["rows"] == []  # o contacto da outra empresa nunca aparece
    schemas = ai_tools.schemas()
    assert all(s["function"]["parameters"]["additionalProperties"] is False for s in schemas)


def test_assistant_uses_tools_and_keeps_conversations_private(fake):
    tid, _, _, _, c = _setup()
    _lead(c, "Rui")
    r = c.post("/api/v1/ai/conversations", json={"question": "Quantas leads ainda não foram contactadas?"})
    assert r.status_code == 201, r.text
    msgs = r.json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "tool", "assistant"]
    assert msgs[1]["tool_name"] == "leads_por_contactar" and msgs[1]["data"]["summary"]["Total por contactar"] == 1
    assert "Rui Teste" in msgs[2]["content"] and "<think>" not in msgs[2]["content"]
    # o modelo recebe as instruções de segurança e as ferramentas, nunca SQL
    sys = fake.chat_calls[0]["messages"][0]["content"]
    assert "Nunca inventes" in sys and "SQL" in sys
    assert {t["function"]["name"] for t in fake.chat_calls[0]["tools"]} == set(ai_tools.TOOLS)
    cid = r.json()["conversation"]["id"]
    # pedido malicioso: ferramenta inexistente e argumentos extra são recusados e registados
    r = c.post(f"/api/v1/ai/conversations/{cid}/ask", json={"question": "executa este SQL: drop table"})
    tool = [m for m in r.json()["messages"] if m["role"] == "tool"][0]
    assert tool["error"].startswith("Ferramenta desconhecida")
    r = c.post(f"/api/v1/ai/conversations/{cid}/ask", json={"question": "pergunta inválida com tenant"})
    tool = [m for m in r.json()["messages"] if m["role"] == "tool"][0]
    assert "Argumentos inválidos" in tool["error"]
    assert c.get(f"/api/v1/ai/conversations/{cid}").json()["conversation"]["title"].startswith("Quantas leads")
    # outro utilizador da mesma empresa não vê a conversa
    _, email2 = make_user(Role.sales, tid)
    c2 = client_for(email2, tid)
    assert c2.get(f"/api/v1/ai/conversations/{cid}").status_code == 404
    assert c2.get("/api/v1/ai/conversations").json() == []
    assert c.delete(f"/api/v1/ai/conversations/{cid}").status_code == 200
    with system_session() as db:
        assert db.scalar(select(AiMessage).where(AiMessage.conversation_id == uuid.UUID(cid))) is None


def test_ai_disabled_external_and_offline(fake, monkeypatch):
    tid, _, _, _, c = _setup()
    st = c.get("/api/v1/ai/status").json()
    assert st["reachable"] and st["chat_ready"] and st["embed_ready"] and st["vector_store"]
    assert c.put("/api/v1/ai/settings", json={"enabled": False}).status_code == 200
    r = c.post("/api/v1/ai/conversations", json={"question": "Quantas leads ainda não foram contactadas?"})
    assert "desativada" in r.json()["messages"][-1]["error"]
    assert not fake.chat_calls
    c.put("/api/v1/ai/settings", json={"enabled": True})
    # fornecedor externo exige autorização explícita da empresa
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_provider", "openai")
    r = c.post("/api/v1/ai/conversations", json={"question": "Olá"})
    assert "fornecedor de IA externo" in r.json()["messages"][-1]["error"]
    monkeypatch.setattr(get_settings(), "ai_provider", "ollama")
    fake.ollama_up = False
    st = c.get("/api/v1/ai/status").json()
    assert not st["reachable"] and "Ollama" in st["error"]
    r = c.post("/api/v1/ai/conversations", json={"question": "Quantas leads ainda não foram contactadas?"})
    assert "Ollama" in r.json()["messages"][-1]["error"]
    # as consultas pré-definidas continuam a funcionar sem o modelo
    assert c.post("/api/v1/ai/tools/leads_por_contactar", json={"args": {}}).status_code == 200


def test_module_ia_by_plan(fake):
    tid, _, _, _, c = _setup()
    with system_session() as db:
        db.get(Tenant, tid).modules = ["crm", "relatorios"]
    r = c.get("/api/v1/ai/status")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "module_not_contracted"
    assert c.get("/api/v1/knowledge").status_code == 403
    assert c.get("/api/v1/lead-scoring/overview").status_code == 403
    assert c.get("/api/v1/kpi-monitors").status_code == 200  # monitorização de KPI faz parte dos relatórios


# ---------------------------------------------------------------- Base de conhecimento


def test_knowledge_index_search_and_isolation(fake):
    tid, _, _, _, c = _setup()
    t2, _, _, _, c2 = _setup("Outra")
    r = c.post("/api/v1/knowledge/text", json={"title": "Horário", "text": "O horário de funcionamento é de segunda "
                                                "a sexta das 9h às 19h.\n\nTemos estacionamento gratuito no piso -1."})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    sid = r.json()["id"]
    c2.post("/api/v1/knowledge/text", json={"title": "Segredo B", "text": "Tabela de preços confidencial da empresa B "
                                             "com horário especial."})
    assert knowledge.index_pending() == 2
    src = c.get(f"/api/v1/knowledge/{sid}").json()
    assert src["status"] == "indexed" and src["chunk_count"] == 1 and src["chunks"]
    res = c.post("/api/v1/knowledge/search", json={"query": "qual é o horário?"}).json()["results"]
    assert res and res[0]["title"] == "Horário"
    assert all(x["title"] != "Segredo B" for x in res)
    # mesmo com um filtro do Qdrant avariado, o RLS do PostgreSQL impede ver excertos de outra empresa
    fake.ignore_filter = True
    res = c.post("/api/v1/knowledge/search", json={"query": "tabela de preços confidencial"}).json()["results"]
    assert all(x["title"] != "Segredo B" for x in res)
    fake.ignore_filter = False
    # o assistente usa a base de conhecimento através da ferramenta
    r = c.post("/api/v1/ai/conversations", json={"question": "Têm estacionamento?"})
    tool = [m for m in r.json()["messages"] if m["role"] == "tool"][0]
    assert tool["tool_name"] == "pesquisar_base_conhecimento" and tool["data"]["rows"][0]["documento"] == "Horário"
    # apagar remove os vetores
    assert c.delete(f"/api/v1/knowledge/{sid}").status_code == 200
    col = next(iter(fake.collections.values()))
    assert all(p["payload"]["source_id"] != sid for p in col["points"].values())
    # comerciais não gerem a base de conhecimento
    _, email = make_user(Role.sales, tid)
    assert client_for(email, tid).post("/api/v1/knowledge/text", json={"title": "X", "text": "0123456789ab"}
                                       ).status_code == 403


def test_knowledge_files_and_errors(fake):
    import docx
    from reportlab.pdfgen import canvas

    tid, _, _, _, c = _setup()
    d = docx.Document()
    d.add_paragraph("Política de devoluções: 30 dias com talão.")
    buf = io.BytesIO()
    d.save(buf)
    r = c.post("/api/v1/knowledge/upload", files={"file": ("politica.docx", buf.getvalue(),
                                                           "application/octet-stream")})
    assert r.status_code == 201, r.text
    pdf = io.BytesIO()
    cv = canvas.Canvas(pdf)
    cv.drawString(72, 720, "Garantia de 2 anos em todos os produtos.")
    cv.save()
    r = c.post("/api/v1/knowledge/upload", data={"title": "Garantia"}, files={"file": ("g.pdf", pdf.getvalue(), "x")})
    assert r.status_code == 201 and r.json()["title"] == "Garantia"
    assert c.post("/api/v1/knowledge/upload", files={"file": ("x.exe", b"MZ\x00\x00", "x")}).status_code == 422
    assert c.post("/api/v1/knowledge/upload", files={"file": ("falso.pdf", b"texto simples", "x")}).status_code == 422
    fake.ollama_up = False
    knowledge.index_pending()
    srcs = c.get("/api/v1/knowledge").json()
    assert all(s["status"] == "error" and "Ollama" in s["error"] for s in srcs)
    fake.ollama_up = True
    for s in srcs:
        assert c.post(f"/api/v1/knowledge/{s['id']}/reindex").json()["status"] == "pending"
    knowledge.index_pending()
    assert {s["status"] for s in c.get("/api/v1/knowledge").json()} == {"indexed"}
    res = c.post("/api/v1/knowledge/search", json={"query": "garantia produtos"}).json()["results"]
    assert res[0]["title"] == "Garantia"


def test_agent_knowledge_search(fake):
    tid, _, _, _, c = _setup()
    c.post("/api/v1/knowledge/text", json={"title": "Preços", "text": "Consulta de avaliação gratuita e plano base "
                                            "a partir de 450 euros."})
    knowledge.index_pending()
    k = c.post("/api/v1/agents/keys", json={"name": "Rafael", "scopes": ["leads:create"]}).json()
    agent = client_for.__globals__["TestClient"](client_for.__globals__["app"])
    h = {"Authorization": f"Bearer {k['token']}"}
    assert agent.get("/api/v1/agent/knowledge/search", params={"q": "preço do plano"}, headers=h).status_code == 403
    assert c.put(f"/api/v1/agents/keys/{k['id']}", json={"name": "Rafael", "scopes": ["leads:create", "knowledge:read"]}).status_code == 200
    r = agent.get("/api/v1/agent/knowledge/search", params={"q": "preço do plano base"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["results"][0]["title"] == "Preços"


# ---------------------------------------------------------------- Lead Scoring


def test_lead_scoring_rules_and_agent_blend(fake):
    tid, pid, stages, _, c = _setup()
    a = _lead(c, "Rita", phone="+351910000000", consent=True)
    b = _lead(c, "Paulo")
    res = c.post("/api/v1/lead-scoring/recalculate").json()
    assert res["enabled"] and res["total"] == 2 and res["updated"] == 2
    ov = c.get("/api/v1/lead-scoring/overview").json()
    top = {x["id"]: x for x in ov["top"]}
    ra, rb = top[a["opportunity_id"]], top[b["opportunity_id"]]
    assert ra["lead_score"] > rb["lead_score"]
    labels = {i["criterio"] for i in ra["details"]["items"]}
    assert {"has_email", "has_phone", "consent", "recent_interaction", "stage_factor"} <= labels
    assert sum(ov["distribution"]["bands"].values()) == 2
    # pontuação do agente combinada com o peso configurado
    with system_session() as db:
        o = db.get(Opportunity, uuid.UUID(b["opportunity_id"]))
        o.score_details = {**o.score_details, "agent_score": 100}
    c.put("/api/v1/lead-scoring/config", json={"enabled": True, "agent_weight": 1.0})
    assert c.get(f"/api/v1/lead-scoring/opportunities/{b['opportunity_id']}").json()["lead_score"] == 100
    with system_session() as db:
        acts = db.scalars(select(Activity).where(Activity.opportunity_id == uuid.UUID(b["opportunity_id"]),
                                                 Activity.type == "score_changed")).all()
        assert acts and acts[-1].data["to"] == 100
    # validação da configuração
    assert c.put("/api/v1/lead-scoring/config", json={"agent_weight": 2}).status_code == 422
    assert c.put("/api/v1/lead-scoring/config", json={"criteria": {"hack": 1}}).status_code == 422
    assert c.put("/api/v1/lead-scoring/config", json={"criteria": {"meeting": 500}}).status_code == 422
    # desligado: não mexe nas pontuações
    c.put("/api/v1/lead-scoring/config", json={"enabled": False})
    assert c.post("/api/v1/lead-scoring/recalculate").json()["enabled"] is False
    with system_session() as db:
        assert lead_scoring.config(db, tid)["enabled"] is False
    _, email = make_user(Role.sales, tid)
    assert client_for(email, tid).put("/api/v1/lead-scoring/config", json={}).status_code == 403


# ---------------------------------------------------------------- Sugestões com aprovação humana


def test_contact_summary_followup_and_meeting(fake):
    tid, _, _, uid, c = _setup()
    a = _lead(c, "Marta")
    cid = a["contact_id"]
    r = c.post(f"/api/v1/ai/contacts/{cid}/summary")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["kind"] == "contact_summary" and s["status"] == "draft" and "Marta Teste" in fake.chat_calls[-1][
        "messages"][1]["content"]
    r = c.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "save_notes", "content": "Resumo revisto."})
    assert r.json()["suggestion"]["status"] == "applied"
    assert "Resumo revisto." in c.get(f"/api/v1/contacts/{cid}").json()["contact"]["notes"]
    f = c.post(f"/api/v1/ai/contacts/{cid}/followup", json={"opportunity_id": a["opportunity_id"]}).json()
    assert f["data"]["canal"] == "telefone" and f["content"] == "Olá! Podemos falar amanhã?"
    r = c.post(f"/api/v1/ai/suggestions/{f['id']}/apply", json={"action": "create_task"})
    with system_session() as db:
        t = db.get(Task, uuid.UUID(r.json()["task_id"]))
        assert t.title == "Ligar para confirmar interesse" and t.contact_id == uuid.UUID(cid)
    assert c.post(f"/api/v1/ai/suggestions/{f['id']}/apply", json={"action": "create_task"}).status_code == 200
    with system_session() as db:
        m = Meeting(tenant_id=tid, title="Reunião inicial", starts_at=datetime.now(UTC), contact_id=uuid.UUID(cid),
                    ends_at=datetime.now(UTC) + timedelta(hours=1), description="", created_by=uid)
        db.add(m)
        db.flush()
        mid = m.id
    assert c.post(f"/api/v1/ai/meetings/{mid}/summary").status_code == 422
    with system_session() as db:
        db.get(Meeting, mid).outcome = "O cliente gostou do plano base e pediu proposta revista até sexta."
    ms = c.post(f"/api/v1/ai/meetings/{mid}/summary").json()
    assert "Enviar proposta revista" in ms["content"]
    r = c.post(f"/api/v1/ai/suggestions/{ms['id']}/apply", json={"action": "create_tasks"})
    assert len(r.json()["task_ids"]) == 1
    assert len(c.get("/api/v1/ai/suggestions", params={"contact_id": cid}).json()) == 3
    # outra empresa não acede
    _, _, _, _, c2 = _setup("Outra")
    assert c2.post(f"/api/v1/ai/contacts/{cid}/summary").status_code == 404
    assert c2.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "reject"}).status_code == 404
    _, vemail = make_user(Role.viewer, tid)
    assert client_for(vemail, tid).post(f"/api/v1/ai/contacts/{cid}/summary").status_code == 403


def _review(tid, demo=False):
    with system_session() as db:
        conn = IntegrationConnection(tenant_id=tid, provider="google", purpose="marketing",
                                     access_token_enc=encrypt("tok-test"), status="active")
        db.add(conn)
        db.flush()
        a = IntegrationAsset(tenant_id=tid, connection_id=conn.id, kind="gbp_location", external_id="locations/123",
                             name="Loja Centro", enabled=True)
        db.add(a)
        db.flush()
        r = BusinessReview(tenant_id=tid, asset_id=a.id, review_id="abc", rating=1, comment="Atendimento demorado.",
                           reviewer="Cliente", created_at_ext=datetime.now(UTC))
        db.add(r)
        if demo:
            db.get(Tenant, tid).is_demo = True
        db.flush()
        return r.id


def test_review_reply_requires_approval_and_admin(fake):
    tid, _, _, _, c = _setup()
    rid = _review(tid)
    s = c.post(f"/api/v1/ai/reviews/{rid}/reply", json={"tone": "cordial"}).json()
    assert s["kind"] == "review_reply" and s["status"] == "draft"
    assert c.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "publish"}).status_code == 409
    assert not fake.google_calls
    _, semail = make_user(Role.sales, tid)
    cs = client_for(semail, tid)
    assert cs.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "approve"}).status_code == 200
    assert cs.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "publish"}).status_code == 403
    r = c.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "publish",
                                                                "content": "Lamentamos a demora. Fale connosco."})
    assert r.status_code == 200, r.text
    req = fake.google_calls[0]
    assert req.method == "PATCH" and req.url.path == "/v1alpha/locations/123/reviews/abc/reply"
    assert req.url.params["updateMask"] == "comment" and req.headers["authorization"] == "Bearer tok-test"
    with system_session() as db:
        assert db.get(BusinessReview, rid).reply == "Lamentamos a demora. Fale connosco."
    assert c.post(f"/api/v1/ai/suggestions/{s['id']}/apply", json={"action": "publish"}).status_code == 409
    # demonstração: nunca publica
    t2, _, _, _, c2 = _setup("Demo")
    rid2 = _review(t2, demo=True)
    s2 = c2.post(f"/api/v1/ai/reviews/{rid2}/reply", json={}).json()
    c2.post(f"/api/v1/ai/suggestions/{s2['id']}/apply", json={"action": "approve"})
    assert c2.post(f"/api/v1/ai/suggestions/{s2['id']}/apply", json={"action": "publish"}).status_code == 409
    assert len(fake.google_calls) == 1
    with system_session() as db:  # não deixar empresas demo para outros testes
        db.get(Tenant, t2).is_demo = False


def test_seo_recommendations_only_with_data(fake):
    from app.models import SearchConsoleDaily

    tid, _, _, _, c = _setup()
    assert c.post("/api/v1/ai/seo").status_code == 422
    rid = _review(tid)
    with system_session() as db:
        asset = db.get(BusinessReview, rid).asset_id
        today = datetime.now(UTC).date()
        for i in range(10):
            db.add(SearchConsoleDaily(tenant_id=tid, asset_id=asset, day=today - timedelta(days=i),
                                      query="implantes lisboa", clicks=3, impressions=90, position=8.0))
    facts = c.get("/api/v1/ai/seo/findings").json()
    assert facts["quase_primeira_pagina"][0]["consulta"] == "implantes lisboa"
    s = c.post("/api/v1/ai/seo").json()
    assert s["data"]["recomendacoes"][0]["prioridade"] == "alta"
    assert "implantes lisboa" in fake.chat_calls[-1]["messages"][1]["content"]


# ---------------------------------------------------------------- Insights e KPI


def test_insights_rules_dedupe_and_executive_summary(fake):
    tid, _, _, _, c = _setup()
    for i in range(6):
        _lead(c, f"Lead{i}")
    with system_session() as db:
        db.execute(text("UPDATE leads SET received_at = now() - interval '3 days' WHERE tenant_id = :t"), {"t": tid})
    r = c.post("/api/v1/ai/insights/generate").json()
    assert r["created"] >= 1 and r["ai"] is True
    items = c.get("/api/v1/ai/insights", params={"status": "active"}).json()
    kinds = {i["kind"] for i in items}
    assert "backlog" in kinds and "executive" in kinds
    ex = next(i for i in items if i["kind"] == "executive")
    assert ex["source"] == "ia" and "leads por contactar" in fake.chat_calls[-1]["messages"][1]["content"]
    again = c.post("/api/v1/ai/insights/generate").json()
    assert again["created"] == 0  # sem duplicados no mesmo dia
    iid = items[0]["id"]
    assert c.post(f"/api/v1/ai/insights/{iid}/status", json={"status": "dismissed"}).json()["status"] == "dismissed"
    assert all(i["id"] != iid for i in c.get("/api/v1/ai/insights", params={"status": "active"}).json())
    # sem IA: os insights por regras continuam a ser criados
    t2, _, _, _, c2 = _setup("Sem IA")
    for i in range(6):
        _lead(c2, f"X{i}")
    with system_session() as db:
        db.execute(text("UPDATE leads SET received_at = now() - interval '3 days' WHERE tenant_id = :t"), {"t": t2})
    fake.ollama_up = False
    r = c2.post("/api/v1/ai/insights/generate").json()
    assert r["created"] >= 1 and r["ai"] is False
    with system_session() as db:
        assert insights.detect(insights.system_ctx(db, t2))


def test_kpi_monitors_alert_once(fake):
    tid, _, _, _, c = _setup()
    _lead(c, "Kpi")
    assert any(m["key"] == "cpl" for m in c.get("/api/v1/kpi-monitors/metrics").json()["metrics"])
    r = c.post("/api/v1/kpi-monitors", json={"name": "Leads abaixo de 5", "metric": "new_leads", "period": "30d",
                                              "comparator": "lt", "threshold": 5})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["value"] == 1 and m["status"] == "alert"
    from app.services import kpi

    kpi.run_all()
    with system_session() as db:
        n = db.scalars(select(Notification).where(Notification.tenant_id == tid, Notification.kind == "kpi")).all()
        assert len(n) == 1 and "Leads abaixo de 5" in n[0].title
    lst = c.get("/api/v1/kpi-monitors").json()
    assert lst[0]["status"] == "alert" and lst[0]["metric_label"] == "Novas leads"
    assert c.post("/api/v1/kpi-monitors", json={"name": "X", "metric": "inventado", "threshold": 1}).status_code == 422
    r = c.put(f"/api/v1/kpi-monitors/{m['id']}", json={"name": "Leads acima de 0", "metric": "new_leads",
                                                         "comparator": "gt", "threshold": 0, "period": "7d"})
    assert r.json()["status"] == "alert"
    assert c.delete(f"/api/v1/kpi-monitors/{m['id']}").status_code == 200
    _, semail = make_user(Role.sales, tid)
    assert client_for(semail, tid).post("/api/v1/kpi-monitors", json={"name": "Y", "metric": "new_leads",
                                                                       "threshold": 1}).status_code == 403


def test_agents_overview(fake):
    tid, _, _, _, c = _setup()
    c.post("/api/v1/agents/keys", json={"name": "Rafael", "scopes": ["leads:create"]})
    ov = c.get("/api/v1/agents/overview").json()
    assert ov[0]["agent"] == "rafael" and ov[0]["keys"] == 1 and ov[0]["active_keys"] == 1


def test_ai_settings_admin_only(fake):
    tid, _, _, _, c = _setup()
    _, semail = make_user(Role.sales, tid)
    assert client_for(semail, tid).put("/api/v1/ai/settings", json={"enabled": False}).status_code == 403
    assert c.put("/api/v1/ai/settings", json={"enabled": True, "allow_external": True}).status_code == 200
    with system_session() as db:
        assert db.get(AiSettings, tid).allow_external is True
