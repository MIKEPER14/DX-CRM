"""Motor de automações comerciais (workflows).

Um workflow tem um gatilho e um grafo de blocos ligados entre si (formato do React Flow):
- `trigger`: início (o tipo de gatilho e os filtros ficam no próprio workflow);
- `condition`: regras ligadas por E/Ou, com saídas «sim» (Se) e «não» (Senão);
- `action`: uma das ações do catálogo `ACTIONS`;
- `wait`: aguardar um período (a execução fica em espera e o worker retoma-a).

Segurança e controlo:
- modo de teste: as ações são apenas simuladas e registadas no histórico (nada é alterado nem enviado);
- envios de email/WhatsApp passam sempre por `inbox.send_message` (modo de teste do canal, consentimento, janela
  de 24 h, demo nunca envia) e exigem consentimento de marketing por omissão;
- webhooks de saída: só HTTPS, nunca para endereços internos, assinados com HMAC, simulados em demo/teste;
- prevenção de ciclos: grafo sem ciclos, profundidade máxima da cadeia de eventos, um workflow não volta a correr
  na mesma cadeia e limite de execuções por workflow/oportunidade por hora;
- cada ação corre num savepoint: se falhar, as suas alterações são revertidas e a execução fica «falhada».
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
import socket
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import activity
from ..models import (
    Channel,
    Contact,
    CustomField,
    Lead,
    Opportunity,
    OppStatus,
    Pipeline,
    Role,
    Stage,
    Task,
    Tenant,
    User,
    Workflow,
    WorkflowEvent,
    WorkflowRun,
)
from ..security import decrypt, encrypt, random_token
from . import notifications as notif
from .automation_events import Chain, in_chain, suppressed
from .modules import tenant_has

TZ = ZoneInfo("Europe/Lisbon")
MAX_NODES = 60
MAX_STEPS = 80
MAX_DEPTH = 5
MAX_RUNS_PER_HOUR = 20  # por workflow e oportunidade/contacto
MAX_WAIT_DAYS = 180

# ---------------------------------------------------------------- Catálogo

TRIGGERS: dict[str, dict] = {
    "lead.created": {"label": "Nova lead", "group": "CRM",
                     "config": ["pipeline_id", "source"]},
    "opportunity.stage_changed": {"label": "Alteração de coluna Kanban", "group": "Kanban",
                                  "config": ["pipeline_id", "from_stage_id", "stage_id"]},
    "message.received": {"label": "Nova mensagem", "group": "Comunicações", "config": ["channel"]},
    "lead_score.changed": {"label": "Alteração de Lead Scoring", "group": "CRM", "config": ["min_score"]},
    "meeting.scheduled": {"label": "Reunião agendada", "group": "Agenda", "config": []},
    "proposal.sent": {"label": "Proposta enviada", "group": "Vendas", "config": []},
    "opportunity.won": {"label": "Negócio ganho", "group": "Kanban", "config": ["pipeline_id"]},
    "opportunity.lost": {"label": "Negócio perdido", "group": "Kanban", "config": ["pipeline_id"]},
    "opportunity.no_response": {"label": "Ausência de resposta", "group": "Follow-up",
                                "config": ["hours", "pipeline_id", "stage_id"],
                                "help": "Oportunidade aberta sem qualquer interação (mensagens, notas) há X horas."},
    "review.created": {"label": "Nova avaliação Google", "group": "Marketing", "config": ["max_rating"]},
    "opportunity.stage_overdue": {"label": "Tempo máximo na coluna excedido", "group": "Kanban",
                                  "config": ["pipeline_id", "stage_id", "days"],
                                  "help": "Usa o «tempo máximo» da coluna, ou o número de dias indicado."},
    "marketing.alert": {"label": "Alerta de marketing", "group": "Marketing", "config": ["kinds", "threshold_pct"],
                        "help": "Campanhas sem conversões, aumento do custo por conversão, quebra de tráfego ou "
                                "falhas de sincronização (verificação diária)."},
}
MARKETING_ALERTS = {
    "no_conversions": "Campanha com investimento e sem conversões (7 dias)",
    "cpa_increase": "Aumento do custo por conversão (7 dias vs. 7 anteriores)",
    "traffic_drop": "Quebra de tráfego no Google Analytics (7 dias vs. 7 anteriores)",
    "sync_failure": "Falha de sincronização de uma plataforma (24 h)",
}

ACTIONS: dict[str, dict] = {
    "create_task": {"label": "Criar tarefa", "module": "tarefas"},
    "notify": {"label": "Enviar notificação"},
    "send_email": {"label": "Enviar email autorizado", "module": "comunicacoes", "external": True},
    "send_whatsapp": {"label": "Enviar WhatsApp autorizado", "module": "comunicacoes", "external": True},
    "activate_agent": {"label": "Ativar agente virtual", "module": "agentes"},
    "add_tag": {"label": "Adicionar tag"},
    "remove_tag": {"label": "Remover tag"},
    "change_owner": {"label": "Alterar responsável"},
    "move_card": {"label": "Mover cartão Kanban"},
    "update_field": {"label": "Atualizar campo"},
    "webhook": {"label": "Executar webhook", "external": True},
    "create_opportunity": {"label": "Criar oportunidade"},
}
UPDATABLE_FIELDS = {
    "priority": "Prioridade (baixa/media/alta)",
    "lead_score": "Lead Scoring (0 a 100)",
    "value": "Valor potencial (EUR)",
    "next_action": "Próxima ação",
    "next_action_in_days": "Data da próxima ação (daqui a N dias)",
    "expected_close_in_days": "Data prevista de fecho (daqui a N dias)",
    "campaign": "Campanha",
    "source": "Origem",
}

# Campo -> (rótulo, tipo). Tipos: number | text | list | bool | date
CONDITION_FIELDS: dict[str, tuple[str, str]] = {
    "value": ("Valor potencial", "number"),
    "lead_score": ("Lead Scoring", "number"),
    "source": ("Origem", "text"),
    "campaign": ("Campanha", "text"),
    "tags": ("Tags", "list"),
    "owner_id": ("Comercial responsável", "text"),
    "status": ("Estado do negócio (open/won/lost)", "text"),
    "lead_status": ("Estado da lead", "text"),
    "stage_id": ("Coluna do Kanban", "text"),
    "pipeline_id": ("Funil", "text"),
    "priority": ("Prioridade", "text"),
    "consent": ("Consentimento de marketing", "bool"),
    "has_email": ("Tem email", "bool"),
    "has_phone": ("Tem telefone", "bool"),
    "channel": ("Canal da mensagem", "text"),
    "rating": ("Classificação da avaliação (1 a 5)", "number"),
    "days_in_stage": ("Dias na coluna atual", "number"),
    "date": ("Data (AAAA-MM-DD)", "date"),
    "hour": ("Hora (0 a 23, Lisboa)", "number"),
    "weekday": ("Dia da semana (1 = segunda … 7 = domingo)", "number"),
}
OPERATORS = {
    "eq": "igual a", "neq": "diferente de", "gt": "superior a", "gte": "superior ou igual a",
    "lt": "inferior a", "lte": "inferior ou igual a", "contains": "contém", "not_contains": "não contém",
    "empty": "está vazio", "not_empty": "está preenchido", "in": "é um de (separados por vírgula)",
    "between": "entre (ex.: 9-18)",
}


class WorkflowError(HTTPException):
    def __init__(self, message: str):
        super().__init__(422, message)


class ActionError(Exception):
    pass


# ---------------------------------------------------------------- Validação


def _graph_maps(graph: dict) -> tuple[dict, dict]:
    nodes = {str(n.get("id")): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    nxt: dict[tuple[str, str], str] = {}
    for e in graph.get("edges") or []:
        if not isinstance(e, dict):
            continue
        handle = e.get("sourceHandle") or "out"
        nxt[(str(e.get("source")), str(handle))] = str(e.get("target"))
    return nodes, nxt


def _num(v, name: str, lo: float | None = None, hi: float | None = None) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise WorkflowError(f"{name}: indique um número.") from None
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise WorkflowError(f"{name}: valor fora do intervalo permitido.")
    return x


def check_webhook_url(url: str, *, resolve: bool = False) -> str:
    u = urlparse((url or "").strip())
    if u.scheme != "https" or not u.hostname:
        raise WorkflowError("O webhook tem de usar um endereço HTTPS válido.")
    host = u.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        raise WorkflowError("Não é permitido chamar endereços internos.")
    try:
        ip = ipaddress.ip_address(host)
        addrs = [ip]
    except ValueError:
        addrs = [ipaddress.ip_address(a) for a in resolve_host(host)] if resolve else []
    for ip in addrs:
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast \
                or ip.is_unspecified:
            raise WorkflowError("Não é permitido chamar endereços internos ou privados.")
    return url.strip()


def resolve_host(host: str) -> list[str]:
    """Resolve o nome (substituído nos testes)."""
    try:
        return list({i[4][0] for i in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
    except OSError as e:
        raise ActionError(f"Não foi possível resolver {host}.") from e


def validate_trigger(db: Session, tenant_id: uuid.UUID, trigger_type: str, cfg: dict) -> dict:
    if trigger_type not in TRIGGERS:
        raise WorkflowError("Gatilho desconhecido.")
    allowed = set(TRIGGERS[trigger_type]["config"])
    out = {}
    for k, v in (cfg or {}).items():
        if k not in allowed or v in (None, "", []):
            continue
        if k in ("pipeline_id", "stage_id", "from_stage_id"):
            try:
                uid = uuid.UUID(str(v))
            except ValueError:
                raise WorkflowError("Funil ou coluna inválidos.") from None
            model = Pipeline if k == "pipeline_id" else Stage
            row = db.get(model, uid)
            if not row or row.tenant_id != tenant_id:
                raise WorkflowError("Funil ou coluna inválidos.")
            out[k] = str(uid)
        elif k == "hours":
            out[k] = int(_num(v, "Horas sem resposta", 1, 24 * 60))
        elif k == "days":
            out[k] = int(_num(v, "Dias", 1, 365))
        elif k == "min_score":
            out[k] = int(_num(v, "Lead Scoring mínimo", 0, 100))
        elif k == "max_rating":
            out[k] = int(_num(v, "Classificação máxima", 1, 5))
        elif k == "threshold_pct":
            out[k] = int(_num(v, "Variação (%)", 5, 500))
        elif k == "kinds":
            kinds = [x for x in (v if isinstance(v, list) else [v]) if x in MARKETING_ALERTS]
            if kinds:
                out[k] = kinds
        else:
            out[k] = str(v)[:120]
    if trigger_type == "opportunity.no_response":
        out.setdefault("hours", 48)
    if out.get("stage_id") and out.get("pipeline_id"):
        st = db.get(Stage, uuid.UUID(out["stage_id"]))
        if str(st.pipeline_id) != out["pipeline_id"]:
            raise WorkflowError("A coluna não pertence ao funil escolhido.")
    return out


def _check_action(db: Session, tenant_id: uuid.UUID, action: str, p: dict) -> dict:
    if action not in ACTIONS:
        raise WorkflowError("Ação desconhecida.")
    label = ACTIONS[action]["label"]
    p = dict(p or {})

    def text(key, maxlen, required=False):
        v = str(p.get(key) or "").strip()
        if required and not v:
            raise WorkflowError(f"{label}: preencha «{key}».")
        return v[:maxlen]

    if action == "create_task":
        return {"title": text("title", 200, True), "description": text("description", 2000),
                "due_in_hours": _num(p.get("due_in_hours", 24), "Prazo (horas)", 0, 24 * 365),
                "priority": p.get("priority") if p.get("priority") in ("baixa", "media", "alta") else "media",
                "type": p.get("type") if p.get("type") in ("tarefa", "chamada", "email", "lembrete") else "tarefa",
                "assign": p.get("assign") if p.get("assign") in ("owner", "user") else "owner",
                "user_id": _user(db, tenant_id, p.get("user_id")) if p.get("assign") == "user" else None}
    if action == "notify":
        return {"title": text("title", 200, True), "body": text("body", 2000),
                "recipients": p.get("recipients") if p.get("recipients") in notif.RECIPIENTS else "owner",
                "user_id": _user(db, tenant_id, p.get("user_id")) if p.get("recipients") == "user" else None,
                "severity": p.get("severity") if p.get("severity") in ("info", "warning", "error", "success")
                else "info"}
    if action in ("send_email", "send_whatsapp"):
        kind = "email" if action == "send_email" else "whatsapp"
        ch_id = p.get("channel_id")
        if ch_id:
            ch = db.get(Channel, _uuid(ch_id))
            if not ch or ch.tenant_id != tenant_id or ch.kind != kind:
                raise WorkflowError(f"{label}: canal inválido.")
        out = {"channel_id": str(ch_id) if ch_id else None, "require_consent": p.get("require_consent", True) is not False}
        if kind == "email":
            out |= {"subject": text("subject", 200, True), "body": text("body", 10000, True)}
        else:
            out |= {"template_name": text("template_name", 120), "language": text("language", 10) or "pt_PT",
                    "params": [str(x)[:300] for x in (p.get("params") or [])][:10], "body": text("body", 4000)}
            if not out["template_name"] and not out["body"]:
                raise WorkflowError(f"{label}: indique um modelo aprovado (recomendado) ou um texto.")
        return out
    if action == "activate_agent":
        return {}
    if action in ("add_tag", "remove_tag"):
        tag = text("tag", 60, True)
        return {"tag": tag, "target": p.get("target") if p.get("target") in ("opportunity", "contact") else "opportunity"}
    if action == "change_owner":
        mode = p.get("mode") if p.get("mode") in ("user", "round_robin") else "user"
        if mode == "user":
            return {"mode": mode, "user_id": _user(db, tenant_id, p.get("user_id"), required=True)}
        ids = [_user(db, tenant_id, u, required=True) for u in (p.get("user_ids") or [])][:20]
        if not ids:
            raise WorkflowError(f"{label}: escolha pelo menos um utilizador.")
        return {"mode": mode, "user_ids": ids}
    if action == "move_card":
        st = db.get(Stage, _uuid(p.get("stage_id")))
        if not st or st.tenant_id != tenant_id or st.archived:
            raise WorkflowError(f"{label}: escolha a coluna de destino.")
        return {"stage_id": str(st.id)}
    if action == "update_field":
        field = str(p.get("field") or "")
        if field.startswith("custom."):
            key = field[7:]
            if not db.scalar(select(CustomField.id).where(CustomField.tenant_id == tenant_id,
                                                          CustomField.entity == "opportunity", CustomField.key == key,
                                                          CustomField.archived.is_(False))):
                raise WorkflowError(f"{label}: campo personalizado desconhecido.")
        elif field not in UPDATABLE_FIELDS:
            raise WorkflowError(f"{label}: campo não permitido.")
        value = p.get("value")
        if field == "priority" and value not in ("baixa", "media", "alta"):
            raise WorkflowError(f"{label}: prioridade inválida.")
        if field == "lead_score":
            value = int(_num(value, "Lead Scoring", 0, 100))
        if field == "value":
            value = _num(value, "Valor", 0, 1e12)
        if field in ("next_action_in_days", "expected_close_in_days"):
            value = int(_num(value, "Dias", 0, 3650))
        return {"field": field, "value": value if isinstance(value, (int, float)) else str(value or "")[:300]}
    if action == "webhook":
        return {"url": check_webhook_url(str(p.get("url") or "")),
                "include_contact": p.get("include_contact", True) is not False}
    if action == "create_opportunity":
        pl = db.get(Pipeline, _uuid(p.get("pipeline_id")))
        if not pl or pl.tenant_id != tenant_id or pl.archived:
            raise WorkflowError(f"{label}: escolha o funil.")
        st_id = p.get("stage_id")
        if st_id:
            st = db.get(Stage, _uuid(st_id))
            if not st or st.pipeline_id != pl.id:
                raise WorkflowError(f"{label}: a coluna não pertence ao funil.")
        return {"pipeline_id": str(pl.id), "stage_id": str(st_id) if st_id else None,
                "title": text("title", 200) or "{{contact.name}}",
                "value": _num(p.get("value") or 0, "Valor", 0, 1e12)}
    return {}


def _uuid(v) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(v))
    except (TypeError, ValueError):
        return None


def _user(db: Session, tenant_id: uuid.UUID, user_id, required: bool = False) -> str | None:
    if not user_id:
        if required:
            raise WorkflowError("Escolha o utilizador.")
        return None
    if not notif.is_tenant_user(db, tenant_id, user_id):
        raise WorkflowError("Utilizador inválido para esta empresa.")
    return str(user_id)


def validate_graph(db: Session, tenant_id: uuid.UUID, graph: dict) -> dict:
    if not isinstance(graph, dict):
        raise WorkflowError("Grafo inválido.")
    raw_nodes = graph.get("nodes") or []
    if len(raw_nodes) > MAX_NODES:
        raise WorkflowError(f"Máximo de {MAX_NODES} blocos por workflow.")
    nodes, out_nodes = {}, []
    for n in raw_nodes:
        nid, ntype = str(n.get("id") or ""), n.get("type")
        if not nid or len(nid) > 80 or nid in nodes:
            raise WorkflowError("Identificadores de blocos inválidos ou repetidos.")
        if ntype not in ("trigger", "condition", "action", "wait"):
            raise WorkflowError("Tipo de bloco desconhecido.")
        data = n.get("data") or {}
        if ntype == "condition":
            rules = []
            for r in (data.get("rules") or [])[:20]:
                f, op = r.get("field"), r.get("op")
                if f not in CONDITION_FIELDS or op not in OPERATORS:
                    raise WorkflowError("Condição com campo ou operador inválido.")
                if (CONDITION_FIELDS[f][1] == "bool" and op not in ("empty", "not_empty")
                        and str(r.get("value")).lower() not in ("true", "false", "1", "0", "sim", "não", "nao")):
                    raise WorkflowError(f"Escolha Sim ou Não na regra «{CONDITION_FIELDS[f][0]}».")
                rules.append({"field": f, "op": op, "value": r.get("value") if not isinstance(r.get("value"), (dict, list))
                              else str(r.get("value"))})
            if not rules:
                raise WorkflowError("Cada condição precisa de pelo menos uma regra.")
            data = {"logic": "or" if data.get("logic") == "or" else "and", "rules": rules,
                    "label": str(data.get("label") or "")[:120]}
        elif ntype == "action":
            action = data.get("action")
            data = {"action": action, "params": _check_action(db, tenant_id, action, data.get("params") or {}),
                    "label": str(data.get("label") or "")[:120]}
        elif ntype == "wait":
            unit = data.get("unit") if data.get("unit") in ("minutes", "hours", "days") else "hours"
            amount = _num(data.get("amount", 1), "Aguardar", 1, {"minutes": 60 * 24, "hours": 24 * MAX_WAIT_DAYS,
                                                                  "days": MAX_WAIT_DAYS}[unit])
            data = {"amount": int(amount), "unit": unit, "label": str(data.get("label") or "")[:120]}
        else:
            data = {"label": str(data.get("label") or "")[:120]}
        pos = n.get("position") or {}
        node = {"id": nid, "type": ntype, "position": {"x": float(pos.get("x") or 0), "y": float(pos.get("y") or 0)},
                "data": data}
        nodes[nid] = node
        out_nodes.append(node)
    triggers = [n for n in out_nodes if n["type"] == "trigger"]
    if len(triggers) != 1:
        raise WorkflowError("O workflow tem de ter exatamente um bloco de gatilho.")
    edges, seen = [], set()
    for e in graph.get("edges") or []:
        s, t = str(e.get("source") or ""), str(e.get("target") or "")
        if s not in nodes or t not in nodes or s == t:
            raise WorkflowError("Ligação inválida entre blocos.")
        handle = e.get("sourceHandle") or "out"
        if nodes[s]["type"] == "condition":
            if handle not in ("yes", "no"):
                raise WorkflowError("As condições ligam pelas saídas «Sim» e «Não».")
        else:
            handle = "out"
        if nodes[t]["type"] == "trigger":
            raise WorkflowError("Não é possível ligar a um gatilho.")
        if (s, handle) in seen:
            raise WorkflowError("Cada saída de um bloco só pode ligar a um bloco seguinte.")
        seen.add((s, handle))
        edges.append({"id": str(e.get("id") or f"e-{s}-{handle}-{t}")[:120], "source": s, "target": t,
                      **({"sourceHandle": handle} if handle != "out" else {})})
    # Sem ciclos dentro do grafo.
    adj: dict[str, list[str]] = {}
    for e in edges:
        adj.setdefault(e["source"], []).append(e["target"])
    state: dict[str, int] = {}

    def dfs(u: str) -> None:
        state[u] = 1
        for v in adj.get(u, []):
            if state.get(v) == 1:
                raise WorkflowError("O workflow não pode ter ciclos (um bloco não pode voltar a um bloco anterior).")
            if state.get(v) is None:
                dfs(v)
        state[u] = 2

    for nid in nodes:
        if state.get(nid) is None:
            dfs(nid)
    return {"nodes": out_nodes, "edges": edges}


def graph_summary(graph: dict) -> dict:
    nodes = graph.get("nodes") or []
    return {"nodes": len(nodes), "actions": [n["data"].get("action") for n in nodes if n.get("type") == "action"],
            "has_external": any(n.get("type") == "action" and ACTIONS.get(n["data"].get("action"), {}).get("external")
                                for n in nodes)}


def new_secret() -> str:
    return encrypt(random_token(32))


def secret_of(wf: Workflow) -> str:
    if not wf.secret_encrypted:
        wf.secret_encrypted = new_secret()
    return decrypt(wf.secret_encrypted)


# ---------------------------------------------------------------- Factos e condições


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Subject:
    tenant: Tenant
    opportunity: Opportunity | None
    contact: Contact | None
    event: dict


def load_subject(db: Session, tenant_id: uuid.UUID, opportunity_id, contact_id, event: dict) -> Subject:
    o = db.get(Opportunity, opportunity_id) if opportunity_id else None
    if o and o.tenant_id != tenant_id:
        o = None
    c = db.get(Contact, contact_id) if contact_id else None
    if c is None and o is not None:
        c = db.get(Contact, o.contact_id)
    if c and c.tenant_id != tenant_id:
        c = None
    return Subject(db.get(Tenant, tenant_id), o, c, event or {})


def facts(db: Session, s: Subject) -> dict:
    o, c, ev = s.opportunity, s.contact, s.event
    lead = None
    if c:
        lead = db.scalar(select(Lead).where(Lead.contact_id == c.id).order_by(Lead.received_at.desc()).limit(1))
    now = _now().astimezone(TZ)
    tags = [t.lower() for t in [*(o.tags if o else []), *(c.tags if c else [])]]
    days = None
    if o and o.stage_entered_at:
        days = (_now() - o.stage_entered_at).days
    return {
        "value": float(o.value or 0) if o else None,
        "lead_score": o.lead_score if o else (lead.lead_score if lead else None),
        "source": (o.source if o else None) or (lead.source if lead else None) or (c.last_source if c else None)
        or ev.get("source"),
        "campaign": (o.campaign if o else None) or (lead.campaign if lead else None) or ev.get("campaign"),
        "tags": tags,
        "owner_id": str(o.owner_id) if o and o.owner_id else "",
        "status": o.status.value if o else "",
        "lead_status": lead.status.value if lead else "",
        "stage_id": str(o.stage_id) if o else "",
        "pipeline_id": str(o.pipeline_id) if o else "",
        "priority": o.priority if o else "",
        "consent": c.consent_marketing if c else None,
        "has_email": bool(c and c.email),
        "has_phone": bool(c and (c.phone or c.whatsapp)),
        "channel": ev.get("channel") or "",
        "rating": ev.get("rating"),
        "days_in_stage": days,
        "date": now.date().isoformat(),
        "hour": now.hour,
        "weekday": now.isoweekday(),
    }


def _as_bool(v) -> bool | None:
    if isinstance(v, bool) or v is None:
        return v
    s = str(v).strip().lower()
    if s in ("true", "sim", "1", "yes", "verdadeiro"):
        return True
    if s in ("false", "nao", "não", "0", "no", "falso"):
        return False
    return None


def eval_rule(f: dict, rule: dict) -> bool:
    field, op, target = rule["field"], rule["op"], rule.get("value")
    kind = CONDITION_FIELDS[field][1]
    actual = f.get(field)
    if op == "empty":
        return actual in (None, "", []) or (kind == "list" and not actual)
    if op == "not_empty":
        return not (actual in (None, "", []))
    if kind == "list":
        items = actual or []
        want = str(target or "").strip().lower()
        if op in ("contains", "eq", "in"):
            wants = [w.strip() for w in want.split(",") if w.strip()] if op == "in" else [want]
            return any(w in items for w in wants)
        if op in ("not_contains", "neq"):
            return want not in items
        return False
    if kind == "bool":
        a, t = _as_bool(actual), _as_bool(target)
        if op == "eq":
            return a is t if t is not None else a is None
        if op == "neq":
            return a is not t
        return False
    if kind == "number":
        if actual is None:
            return False
        try:
            a = float(actual)
            if op == "between":
                lo, hi = [float(x) for x in str(target).replace(" ", "").split("-", 1)]
                return lo <= a <= hi
            if op == "in":
                return a in [float(x) for x in str(target).split(",") if x.strip()]
            t = float(target)
        except (TypeError, ValueError):
            return False
        return {"eq": a == t, "neq": a != t, "gt": a > t, "gte": a >= t, "lt": a < t, "lte": a <= t}.get(op, False)
    a = str(actual or "").strip().lower()
    t = str(target if target is not None else "").strip().lower()
    if op == "in":
        return a in [x.strip() for x in t.split(",") if x.strip()]
    if op == "between" and kind == "date":
        lo, _, hi = t.partition(" a ")
        return lo.strip() <= a <= hi.strip()
    return {"eq": a == t, "neq": a != t, "contains": t in a, "not_contains": t not in a,
            "gt": a > t, "gte": a >= t, "lt": a < t, "lte": a <= t}.get(op, False)


def eval_condition(f: dict, data: dict) -> bool:
    results = [eval_rule(f, r) for r in data.get("rules") or []]
    return any(results) if data.get("logic") == "or" else all(results)


def trigger_matches(wf: Workflow, ev: WorkflowEvent, s: Subject) -> bool:
    cfg = wf.trigger_config or {}
    d = ev.data or {}
    o = s.opportunity
    if cfg.get("pipeline_id") and (not o or str(o.pipeline_id) != cfg["pipeline_id"]):
        return False
    if wf.trigger_type == "opportunity.stage_changed":
        if cfg.get("stage_id") and d.get("to_stage_id") != cfg["stage_id"]:
            return False
        if cfg.get("from_stage_id") and d.get("from_stage_id") != cfg["from_stage_id"]:
            return False
    elif cfg.get("stage_id") and (not o or str(o.stage_id) != cfg["stage_id"]):
        return False
    if cfg.get("source") and str(d.get("source") or "").lower() != cfg["source"].lower():
        return False
    if cfg.get("channel") and d.get("channel") != cfg["channel"]:
        return False
    if cfg.get("min_score") is not None:
        to, frm = d.get("to"), d.get("from")
        if to is None or to < cfg["min_score"] or (frm is not None and frm >= cfg["min_score"]):
            return False  # só quando ultrapassa o limiar
    if cfg.get("max_rating") is not None and (d.get("rating") is None or d["rating"] > cfg["max_rating"]):
        return False
    if cfg.get("kinds") and d.get("kind") not in cfg["kinds"]:
        return False
    return True


# ---------------------------------------------------------------- Modelos de texto

_VAR = re.compile(r"\{\{\s*([a-z_]+(?:\.[a-z_]+)?)\s*\}\}")


def variables(db: Session, s: Subject) -> dict:
    o, c, ev = s.opportunity, s.contact, s.event
    owner = db.get(User, o.owner_id) if o and o.owner_id else None
    stage = db.get(Stage, o.stage_id) if o else None
    return {
        "contact.first_name": c.first_name if c else "", "contact.last_name": c.last_name if c else "",
        "contact.name": c.full_name if c else "", "contact.email": (c.email or "") if c else "",
        "contact.phone": (c.phone or "") if c else "", "contact.company": (c.company_name or "") if c else "",
        "opportunity.title": o.title if o else "",
        "opportunity.value": (f"{float(o.value or 0):,.2f} €".replace(",", " ").replace(".", ",") if o else ""),
        "opportunity.source": (o.source or "") if o else "", "stage.name": stage.name if stage else "",
        "owner.name": owner.name if owner else "", "company.name": s.tenant.name if s.tenant else "",
        "event.preview": str(ev.get("preview") or ""), "event.message": str(ev.get("message") or ""),
        "review.rating": str(ev.get("rating") or ""), "review.comment": str(ev.get("comment") or ""),
        "review.reviewer": str(ev.get("reviewer") or ""),
        "today": datetime.now(TZ).strftime("%d/%m/%Y"),
    }


def render(text: str, vars_: dict) -> str:
    return _VAR.sub(lambda m: str(vars_.get(m.group(1), "")), text or "")


TEMPLATE_VARIABLES = ["contact.first_name", "contact.last_name", "contact.name", "contact.email", "contact.phone",
                      "contact.company", "opportunity.title", "opportunity.value", "opportunity.source", "stage.name",
                      "owner.name", "company.name", "event.preview", "event.message", "review.rating",
                      "review.comment", "review.reviewer", "today"]


# ---------------------------------------------------------------- Ações


@dataclass
class ActionCtx:
    db: Session
    wf: Workflow
    run: WorkflowRun
    s: Subject
    vars: dict
    simulate: bool

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.wf.tenant_id

    @property
    def demo(self) -> bool:
        return bool(self.wf.is_demo or (self.s.tenant and self.s.tenant.is_demo))

    def need_opp(self) -> Opportunity:
        if not self.s.opportunity:
            raise ActionError("Este evento não tem oportunidade associada.")
        return self.s.opportunity

    def need_contact(self) -> Contact:
        if not self.s.contact:
            raise ActionError("Este evento não tem contacto associado.")
        return self.s.contact


def _a_create_task(a: ActionCtx, p: dict) -> str:
    o, c = a.s.opportunity, a.s.contact
    if not o and not c:
        raise ActionError("Sem contacto nem oportunidade para associar a tarefa.")
    title = render(p["title"], a.vars)[:200] or "Tarefa automática"
    owner = uuid.UUID(p["user_id"]) if p.get("assign") == "user" and p.get("user_id") else (o.owner_id if o else None)
    due = _now() + timedelta(hours=float(p.get("due_in_hours") or 0))
    if a.simulate:
        return f"Criaria a tarefa «{title}» para {due.astimezone(TZ):%d/%m/%Y %H:%M}."
    t = Task(tenant_id=a.tenant_id, title=title, description=render(p.get("description") or "", a.vars) or None,
             type=p.get("type") or "tarefa", priority=p.get("priority") or "media", due_at=due, owner_id=owner,
             contact_id=c.id if c else None, opportunity_id=o.id if o else None, is_demo=a.demo)
    a.db.add(t)
    a.db.flush()
    return f"Tarefa «{title}» criada."


def _a_notify(a: ActionCtx, p: dict) -> str:
    o = a.s.opportunity
    users = notif.resolve(a.db, a.tenant_id, p.get("recipients") or "owner", owner_id=o.owner_id if o else None,
                          user_id=p.get("user_id"))
    title = render(p["title"], a.vars)[:200]
    if a.simulate:
        return f"Enviaria a notificação «{title}» a {len(users)} utilizador(es)."
    link = f"/contactos?ficha={a.s.contact.id}" if a.s.contact else None
    n = notif.notify(a.db, a.tenant_id, users, title, body=render(p.get("body") or "", a.vars), link=link,
                     kind="workflow", severity=p.get("severity") or "info", workflow_id=a.wf.id, is_demo=a.demo)
    return f"Notificação enviada a {n} utilizador(es) do CRM."


def _channel(a: ActionCtx, kind: str, channel_id: str | None) -> Channel:
    q = select(Channel).where(Channel.tenant_id == a.tenant_id, Channel.kind == kind, Channel.enabled.is_(True))
    if channel_id:
        q = q.where(Channel.id == uuid.UUID(channel_id))
    ch = a.db.scalar(q.order_by(Channel.created_at))
    if not ch:
        raise ActionError(f"Não há nenhum canal de {'email' if kind == 'email' else 'WhatsApp'} ativo.")
    return ch


def _a_send(a: ActionCtx, p: dict, kind: str) -> str:
    from .inbox import SendError, send_message, start_conversation

    c = a.need_contact()
    if p.get("require_consent", True) and c.consent_marketing is not True:
        raise ActionError("Contacto sem consentimento de marketing: mensagem não enviada.")
    ch = _channel(a, kind, p.get("channel_id"))
    if a.simulate:
        dest = c.email if kind == "email" else (c.whatsapp or c.phone)
        what = f"modelo «{p['template_name']}»" if p.get("template_name") else "mensagem"
        return f"Enviaria {what} por {ch.name} para {dest or '(sem contacto)'} (simulação)."
    try:
        conv = start_conversation(a.db, ch, c)
        if kind == "email":
            if not conv.subject:
                conv.subject = render(p["subject"], a.vars)[:300]
            m = send_message(a.db, conv, sender="automation", body=render(p["body"], a.vars))
        elif p.get("template_name"):
            m = send_message(a.db, conv, sender="automation",
                             template={"name": p["template_name"], "language": p.get("language") or "pt_PT",
                                       "params": [render(x, a.vars) for x in p.get("params") or []]})
        else:
            m = send_message(a.db, conv, sender="automation", body=render(p["body"], a.vars))
    except SendError as e:
        raise ActionError(str(e)) from None
    if m.status == "failed":
        raise ActionError(f"A plataforma recusou o envio: {m.error}")
    if m.status == "test":
        return f"Mensagem registada no CRM em modo de teste do canal {ch.name} (não enviada à plataforma)."
    return f"Mensagem enviada por {ch.name}."


def _a_activate_agent(a: ActionCtx, p: dict) -> str:  # noqa: ARG001
    from .agents import set_paused

    c = a.need_contact()
    if a.simulate:
        return "Retomaria o agente virtual para este contacto."
    n = set_paused(a.db, a.tenant_id, c.id, False, None, a.demo)
    activity(a.db, "agent_activated", tenant_id=a.tenant_id, contact_id=c.id,
             opportunity_id=a.s.opportunity.id if a.s.opportunity else None,
             data={"workflow": a.wf.name, "conversations": n}, is_demo=a.demo)
    return "Agente virtual ativo para este contacto." if n else "O agente não tinha conversas em pausa."


def _a_tag(a: ActionCtx, p: dict, add: bool) -> str:
    tag = render(p["tag"], a.vars)[:60]
    target = a.s.opportunity if p.get("target") != "contact" and a.s.opportunity else a.need_contact()
    tags = list(target.tags or [])
    if add and tag in tags or (not add and tag not in tags):
        return f"Tag «{tag}» {'já existia' if add else 'não existia'}."
    if a.simulate:
        return f"{'Adicionaria' if add else 'Removeria'} a tag «{tag}»."
    target.tags = [*tags, tag] if add else [t for t in tags if t != tag]
    if isinstance(target, Opportunity):
        target.version += 1
    return f"Tag «{tag}» {'adicionada' if add else 'removida'}."


def _a_change_owner(a: ActionCtx, p: dict) -> str:
    o = a.need_opp()
    if p.get("mode") == "round_robin":
        ids = p["user_ids"]
        uid = ids[(a.wf.run_count or 0) % len(ids)]
    else:
        uid = p["user_id"]
    if not notif.is_tenant_user(a.db, a.tenant_id, uid):
        raise ActionError("O utilizador escolhido já não tem acesso a esta empresa.")
    user = a.db.get(User, uuid.UUID(uid))
    if a.simulate:
        return f"Atribuiria a oportunidade a {user.name}."
    old = o.owner_id
    o.owner_id = user.id
    o.version += 1
    activity(a.db, "updated", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
             data={"owner_id": {"from": str(old) if old else None, "to": str(user.id)}, "workflow": a.wf.name},
             is_demo=a.demo)
    return f"Responsável alterado para {user.name}."


def _a_move(a: ActionCtx, p: dict) -> str:
    from ..routers.opportunities import apply_stage_change

    o = a.need_opp()
    target = a.db.get(Stage, uuid.UUID(p["stage_id"]))
    if not target or target.archived or target.pipeline_id != o.pipeline_id:
        raise ActionError("A coluna de destino não pertence ao funil desta oportunidade.")
    if o.stage_id == target.id:
        return f"A oportunidade já está em «{target.name}»."
    if a.simulate:
        return f"Moveria o cartão para «{target.name}»."
    a.db.flush()
    a.db.refresh(o, with_for_update=True)
    shim = SimpleNamespace(db=a.db, user=SimpleNamespace(id=None, role=Role.client_admin))
    try:
        apply_stage_change(shim, o, target, reason=f"Automação: {a.wf.name}")
    except HTTPException as e:
        detail = e.detail if isinstance(e.detail, dict) else {"message": str(e.detail)}
        labels = ", ".join((detail.get("labels") or {}).values())
        raise ActionError(f"{detail.get('message')}{' (' + labels + ')' if labels else ''}") from None
    return f"Cartão movido para «{target.name}»."


def _a_update_field(a: ActionCtx, p: dict) -> str:
    o = a.need_opp()
    field, value = p["field"], p.get("value")
    if isinstance(value, str):
        value = render(value, a.vars)
    label = UPDATABLE_FIELDS.get(field, field)
    if a.simulate:
        return f"Atualizaria «{label}» para «{value}»."
    old = None
    if field.startswith("custom."):
        key = field[7:]
        old = (o.custom or {}).get(key)
        o.custom = {**(o.custom or {}), key: value}
        changes = {"custom": {"fields": [key]}}
    else:
        attr = {"next_action_in_days": "next_action_at", "expected_close_in_days": "expected_close_date"}.get(field, field)
        old = getattr(o, attr)
        if field == "next_action_in_days":
            value = _now() + timedelta(days=int(value))
        elif field == "expected_close_in_days":
            value = datetime.now(TZ).date() + timedelta(days=int(value))
        elif field == "value":
            try:
                value = Decimal(str(value))
            except InvalidOperation:
                raise ActionError("Valor inválido.") from None
        elif field == "lead_score":
            value = max(0, min(100, int(value)))
        setattr(o, attr, value)
        changes = {attr: {"from": str(old) if old is not None else None, "to": str(value)}}
    o.version += 1
    activity(a.db, "updated", tenant_id=a.tenant_id, contact_id=o.contact_id, opportunity_id=o.id,
             data={**changes, "workflow": a.wf.name}, is_demo=a.demo)
    return f"«{label}» atualizado."


def webhook_payload(a: ActionCtx, p: dict) -> dict:
    o, c = a.s.opportunity, a.s.contact
    body = {"event": a.run.trigger_type, "workflow": {"id": str(a.wf.id), "name": a.wf.name},
            "run_id": str(a.run.id), "sent_at": _now().isoformat(), "tenant": a.s.tenant.name if a.s.tenant else None}
    if o:
        body["opportunity"] = {"id": str(o.id), "title": o.title, "value": float(o.value or 0),
                               "stage_id": str(o.stage_id), "status": o.status.value, "owner_id":
                               str(o.owner_id) if o.owner_id else None, "tags": list(o.tags or [])}
    if c and p.get("include_contact", True):
        body["contact"] = {"id": str(c.id), "name": c.full_name, "email": c.email, "phone": c.phone,
                           "consent_marketing": c.consent_marketing}
    return body


def _a_webhook(a: ActionCtx, p: dict) -> str:
    from .platform_http import PlatformError, request

    url = p["url"]
    if a.simulate or a.demo:
        return f"Chamaria o webhook {urlparse(url).hostname} (simulação{' — dados de demonstração' if a.demo else ''})."
    try:
        check_webhook_url(url, resolve=True)
    except WorkflowError as e:
        raise ActionError(str(e.detail)) from None
    raw = json.dumps(webhook_payload(a, p), ensure_ascii=False, separators=(",", ":")).encode()
    sig = hmac.new(secret_of(a.wf).encode(), raw, hashlib.sha256).hexdigest()
    try:
        request("POST", url, content=raw, headers={"Content-Type": "application/json", "X-DX-Event": a.run.trigger_type,
                                                   "X-DX-Signature": f"sha256={sig}",
                                                   "X-DX-Delivery": str(a.run.id)})
    except PlatformError as e:
        raise ActionError(f"Webhook falhou: {e}") from None
    return f"Webhook {urlparse(url).hostname} chamado com sucesso."


def _a_create_opp(a: ActionCtx, p: dict) -> str:
    c = a.need_contact()
    pl = a.db.get(Pipeline, uuid.UUID(p["pipeline_id"]))
    stages = [s for s in pl.stages if not s.archived] if pl else []
    if not stages:
        raise ActionError("Funil sem colunas.")
    stage = next((s for s in stages if str(s.id) == p.get("stage_id")), stages[0])
    title = render(p.get("title") or "{{contact.name}}", a.vars)[:200] or c.full_name
    if a.simulate:
        return f"Criaria a oportunidade «{title}» em «{pl.name} › {stage.name}»."
    pos = a.db.scalar(select(func.max(Opportunity.position)).where(Opportunity.stage_id == stage.id)) or 0
    o = Opportunity(tenant_id=a.tenant_id, contact_id=c.id, pipeline_id=pl.id, stage_id=stage.id, title=title,
                    value=Decimal(str(p.get("value") or 0)), owner_id=stage.default_owner_id,
                    status=OppStatus(stage.kind.value), source=c.last_source or c.first_source,
                    position=pos + 1000, is_demo=a.demo)
    a.db.add(o)
    a.db.flush()
    activity(a.db, "created", tenant_id=a.tenant_id, contact_id=c.id, opportunity_id=o.id,
             data={"stage": stage.name, "workflow": a.wf.name}, is_demo=a.demo)
    return f"Oportunidade «{title}» criada em «{stage.name}»."


HANDLERS = {
    "create_task": _a_create_task,
    "notify": _a_notify,
    "send_email": lambda a, p: _a_send(a, p, "email"),
    "send_whatsapp": lambda a, p: _a_send(a, p, "whatsapp"),
    "activate_agent": _a_activate_agent,
    "add_tag": lambda a, p: _a_tag(a, p, True),
    "remove_tag": lambda a, p: _a_tag(a, p, False),
    "change_owner": _a_change_owner,
    "move_card": _a_move,
    "update_field": _a_update_field,
    "webhook": _a_webhook,
    "create_opportunity": _a_create_opp,
}


# ---------------------------------------------------------------- Execução


def _step(run: WorkflowRun, node: dict | None, status: str, detail: str) -> None:
    label = ""
    if node:
        d = node.get("data") or {}
        label = d.get("label") or {
            "trigger": TRIGGERS.get(run.trigger_type, {}).get("label", "Gatilho"),
            "condition": "Condição",
            "wait": "Aguardar",
            "action": ACTIONS.get(d.get("action"), {}).get("label", "Ação"),
        }.get(node.get("type"), "")
    run.steps = [*(run.steps or []), {"node_id": node.get("id") if node else None,
                                      "type": node.get("type") if node else None, "label": label,
                                      "status": status, "detail": detail[:1000],
                                      "at": _now().isoformat(timespec="seconds")}]


def _wait_delta(data: dict) -> timedelta:
    return {"minutes": timedelta(minutes=data["amount"]), "hours": timedelta(hours=data["amount"]),
            "days": timedelta(days=data["amount"])}[data["unit"]]


def _wait_text(data: dict) -> str:
    unit = {"minutes": "minuto(s)", "hours": "hora(s)", "days": "dia(s)"}[data["unit"]]
    return f"{data['amount']} {unit}"


def start_node(graph: dict) -> str | None:
    return next((n["id"] for n in graph.get("nodes") or [] if n.get("type") == "trigger"), None)


def execute(db: Session, wf: Workflow, run: WorkflowRun, s: Subject) -> WorkflowRun:
    """Executa (ou retoma) uma execução até terminar ou ficar em espera."""
    nodes, nxt = _graph_maps(wf.graph or {})
    simulate = run.mode != "live"
    vars_ = variables(db, s)
    current = run.next_node_id
    if current is None:
        trig = start_node(wf.graph or {})
        _step(run, nodes.get(trig), "ok", "Gatilho recebido" + (" (execução de teste manual)" if run.manual else ""))
        current = nxt.get((trig, "out"))
    chain = Chain(run.chain_id or run.id, run.depth, [*(run.chain_workflows or []), str(wf.id)])
    steps = 0
    with in_chain(chain):
        while current:
            steps += 1
            node = nodes.get(current)
            if node is None or steps > MAX_STEPS:
                run.status, run.error = "failed", "Limite de passos atingido ou bloco inexistente."
                _step(run, node, "error", run.error)
                break
            ntype, data = node["type"], node.get("data") or {}
            if ntype == "condition":
                ok = eval_condition(facts(db, s), data)
                _step(run, node, "ok", "Condição verdadeira → Sim" if ok else "Condição falsa → Não (Senão)")
                current = nxt.get((current, "yes" if ok else "no"))
                continue
            if ntype == "wait":
                follow = nxt.get((current, "out"))
                if simulate or run.manual:
                    _step(run, node, "simulated", f"Aguardaria {_wait_text(data)} (em teste continua de imediato).")
                    current = follow
                    continue
                run.status, run.next_node_id = "waiting", follow
                run.resume_at = _now() + _wait_delta(data)
                _step(run, node, "waiting", f"Aguarda {_wait_text(data)} — retoma a "
                                            f"{run.resume_at.astimezone(TZ):%d/%m/%Y %H:%M}.")
                if follow is None:
                    run.status, run.next_node_id, run.resume_at = "completed", None, None
                    run.finished_at = _now()
                return run
            if ntype == "action":
                action = data.get("action")
                spec = ACTIONS.get(action) or {}
                if spec.get("module") and not tenant_has(db, wf.tenant_id, spec["module"]):
                    run.status, run.error = "failed", f"«{spec['label']}» exige um módulo não contratado."
                    _step(run, node, "error", run.error)
                    break
                ctx = ActionCtx(db, wf, run, s, vars_, simulate)
                sp = db.begin_nested()
                try:
                    detail = HANDLERS[action](ctx, data.get("params") or {})
                    sp.commit()
                except ActionError as e:
                    sp.rollback()
                    run.status, run.error = "failed", str(e)[:1000]
                    _step(run, node, "error", run.error)
                    break
                except Exception as e:  # noqa: BLE001 — erro inesperado fica registado e não bloqueia a fila
                    sp.rollback()
                    run.status, run.error = "failed", f"Erro interno: {e.__class__.__name__}"
                    _step(run, node, "error", run.error)
                    break
                _step(run, node, "simulated" if simulate else "ok", detail)
                current = nxt.get((current, "out"))
                continue
            current = nxt.get((current, "out"))
    if run.status in ("running", "waiting") and not current:
        run.status = "completed"
    run.next_node_id, run.resume_at = (None, None) if run.status != "waiting" else (run.next_node_id, run.resume_at)
    run.finished_at = _now() if run.status != "waiting" else None
    return run


def _bump(wf: Workflow, run: WorkflowRun) -> None:
    wf.last_run_at = _now()
    if run.status == "failed":
        wf.error_count = (wf.error_count or 0) + 1
        wf.last_error = run.error
    else:
        wf.last_error = None if run.status == "completed" else wf.last_error


def _blocked(db: Session, wf: Workflow, ev: WorkflowEvent, reason: str) -> WorkflowRun:
    run = WorkflowRun(tenant_id=wf.tenant_id, workflow_id=wf.id, event_id=ev.id, trigger_type=ev.type,
                      contact_id=ev.contact_id, opportunity_id=ev.opportunity_id, status="blocked", mode=wf.mode,
                      context={"event": ev.data or {}}, chain_id=ev.chain_id, depth=ev.depth,
                      chain_workflows=ev.chain_workflows or [], error=reason, is_demo=wf.is_demo,
                      steps=[{"node_id": None, "type": "trigger", "label": "Proteção contra ciclos",
                              "status": "blocked", "detail": reason, "at": _now().isoformat(timespec="seconds")}],
                      finished_at=_now())
    db.add(run)
    return run


def handle_event(db: Session, ev: WorkflowEvent) -> list[WorkflowRun]:
    """Executa os workflows ativos que correspondem a um evento (a sessão já está limitada à empresa)."""
    q = select(Workflow).where(Workflow.tenant_id == ev.tenant_id, Workflow.enabled.is_(True))
    q = q.where(Workflow.id == ev.workflow_id) if ev.workflow_id else q.where(Workflow.trigger_type == ev.type)
    wfs = db.scalars(q.order_by(Workflow.created_at)).all()
    if not wfs:
        return []
    s = load_subject(db, ev.tenant_id, ev.opportunity_id, ev.contact_id, ev.data or {})
    runs = []
    for wf in wfs:
        if not trigger_matches(wf, ev, s):
            continue
        if ev.depth > MAX_DEPTH:
            runs.append(_blocked(db, wf, ev, f"Cadeia de automações demasiado longa (mais de {MAX_DEPTH} níveis): "
                                             "execução bloqueada para evitar um ciclo infinito."))
            continue
        if str(wf.id) in (ev.chain_workflows or []):
            runs.append(_blocked(db, wf, ev, "Ciclo detetado: este workflow já foi executado nesta cadeia de eventos."))
            continue
        entity = ev.opportunity_id or ev.contact_id
        if entity is not None:
            since = _now() - timedelta(hours=1)
            col = WorkflowRun.opportunity_id if ev.opportunity_id else WorkflowRun.contact_id
            recent = db.scalar(select(func.count()).select_from(WorkflowRun).where(
                WorkflowRun.workflow_id == wf.id, col == entity, WorkflowRun.started_at >= since,
                WorkflowRun.status != "blocked"))
            if recent >= MAX_RUNS_PER_HOUR:
                runs.append(_blocked(db, wf, ev, f"Limite de {MAX_RUNS_PER_HOUR} execuções por hora para o mesmo "
                                                 "registo atingido."))
                continue
        run = WorkflowRun(tenant_id=wf.tenant_id, workflow_id=wf.id, event_id=ev.id, trigger_type=ev.type,
                          contact_id=s.contact.id if s.contact else ev.contact_id,
                          opportunity_id=s.opportunity.id if s.opportunity else ev.opportunity_id,
                          status="running", mode=wf.mode, context={"event": ev.data or {}},
                          chain_id=ev.chain_id or ev.id, depth=ev.depth, chain_workflows=ev.chain_workflows or [],
                          is_demo=wf.is_demo)
        db.add(run)
        db.flush()
        execute(db, wf, run, s)
        wf.run_count = (wf.run_count or 0) + 1
        _bump(wf, run)
        if run.status == "failed":
            _notify_failure(db, wf, run)
        runs.append(run)
    return runs


def _notify_failure(db: Session, wf: Workflow, run: WorkflowRun) -> None:
    """Avisa quem ativou o workflow (no máximo uma vez por hora por workflow)."""
    from ..models import Notification

    since = _now() - timedelta(hours=1)
    if db.scalar(select(Notification.id).where(Notification.workflow_id == wf.id, Notification.kind == "sistema",
                                               Notification.created_at >= since).limit(1)):
        return
    users = [u for u in [wf.activated_by, wf.created_by] if u and notif.is_tenant_user(db, wf.tenant_id, u)]
    notif.notify(db, wf.tenant_id, users or notif.admins(db, wf.tenant_id), f"Falha no workflow «{wf.name}»",
                 body=run.error, link=f"/workflows/{wf.id}?execucao={run.id}", kind="sistema", severity="error",
                 workflow_id=wf.id, is_demo=wf.is_demo)


def resume(db: Session, run: WorkflowRun) -> WorkflowRun:
    wf = db.get(Workflow, run.workflow_id)
    if not wf or not wf.enabled:
        run.status, run.finished_at = "cancelled", _now()
        _step(run, None, "cancelled", "Workflow desativado durante a espera.")
        return run
    if not tenant_has(db, wf.tenant_id, "automacoes"):
        run.status, run.finished_at = "cancelled", _now()
        _step(run, None, "cancelled", "Módulo de automações não contratado.")
        return run
    s = load_subject(db, run.tenant_id, run.opportunity_id, run.contact_id, (run.context or {}).get("event") or {})
    run.status, run.resume_at = "running", None
    _step(run, None, "ok", "Espera terminada: execução retomada.")
    execute(db, wf, run, s)
    _bump(wf, run)
    if run.status == "failed":
        _notify_failure(db, wf, run)
    return run


def test_run(db: Session, wf: Workflow, *, opportunity_id=None, contact_id=None, event: dict | None = None,
             user_id=None) -> WorkflowRun:
    """«Testar agora»: simula o workflow para um registo escolhido. Nada é alterado nem enviado."""
    s = load_subject(db, wf.tenant_id, opportunity_id, contact_id, event or {})
    run = WorkflowRun(tenant_id=wf.tenant_id, workflow_id=wf.id, trigger_type=wf.trigger_type,
                      contact_id=s.contact.id if s.contact else None,
                      opportunity_id=s.opportunity.id if s.opportunity else None, status="running", mode="test",
                      manual=True, context={"event": event or {}, "by": str(user_id) if user_id else None},
                      is_demo=wf.is_demo)
    db.add(run)
    db.flush()
    with suppressed():
        execute(db, wf, run, s)
    return run


# ---------------------------------------------------------------- Worker (fila persistente)


def process_pending(limit: int = 200) -> int:
    """Processa eventos pendentes (um por transação; `SKIP LOCKED` permite vários workers)."""
    from ..db import new_session, set_rls

    db = new_session()
    n = 0
    try:
        while n < limit:
            ev_id = None
            try:
                with db.begin():
                    set_rls(db, bypass=True)
                    ev = db.scalar(select(WorkflowEvent).where(WorkflowEvent.status == "pending")
                                   .order_by(WorkflowEvent.created_at).limit(1).with_for_update(skip_locked=True))
                    if ev is None:
                        break
                    ev_id = ev.id
                    n += 1
                    if tenant_has(db, ev.tenant_id, "automacoes"):
                        set_rls(db, tenant_ids=[ev.tenant_id])
                        handle_event(db, ev)
                    ev.status, ev.processed_at = "done", _now()
            except Exception as e:  # noqa: BLE001
                db.rollback()
                if ev_id is None:
                    raise
                with db.begin():
                    set_rls(db, bypass=True)
                    ev = db.get(WorkflowEvent, ev_id)
                    if ev:
                        ev.status, ev.error, ev.processed_at = "error", f"{e.__class__.__name__}: {e}"[:500], _now()
    finally:
        db.close()
    return n


def resume_due(limit: int = 200) -> int:
    from ..db import new_session, set_rls

    db = new_session()
    n = 0
    try:
        while n < limit:
            with db.begin():
                set_rls(db, bypass=True)
                run = db.scalar(select(WorkflowRun).where(WorkflowRun.status == "waiting",
                                                          WorkflowRun.resume_at <= _now())
                                .order_by(WorkflowRun.resume_at).limit(1).with_for_update(skip_locked=True))
                if run is None:
                    break
                n += 1
                set_rls(db, tenant_ids=[run.tenant_id])
                try:
                    with db.begin_nested():
                        resume(db, run)
                except Exception as e:  # noqa: BLE001
                    run.status, run.error, run.finished_at = "failed", f"Erro interno: {e.__class__.__name__}", _now()
    finally:
        db.close()
    return n


def run_out(run: WorkflowRun, wf_name: str | None = None) -> dict:
    return {"id": str(run.id), "workflow_id": str(run.workflow_id), "workflow_name": wf_name,
            "trigger_type": run.trigger_type, "trigger_label": TRIGGERS.get(run.trigger_type, {}).get("label"),
            "status": run.status, "mode": run.mode, "manual": run.manual,
            "contact_id": str(run.contact_id) if run.contact_id else None,
            "opportunity_id": str(run.opportunity_id) if run.opportunity_id else None,
            "steps": run.steps or [], "error": run.error, "depth": run.depth,
            "resume_at": run.resume_at.isoformat() if run.resume_at else None,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None, "is_demo": run.is_demo}


def today() -> date:
    return datetime.now(TZ).date()
