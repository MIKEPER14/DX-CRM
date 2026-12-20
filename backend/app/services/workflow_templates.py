"""Modelos de workflows prontos a usar (criados desativados e em modo de teste)."""
from __future__ import annotations


def _layout(blocks: list[dict], edges: list[tuple]) -> dict:
    nodes = []
    for i, b in enumerate(blocks):
        x = b.pop("x", 0)
        nodes.append({"id": b.pop("id"), "type": b.pop("type"), "position": {"x": 250 + x, "y": 40 + i * 140},
                      "data": b})
    out = []
    for e in edges:
        s, t, *h = e
        out.append({"id": f"e-{s}-{t}", "source": s, "target": t, **({"sourceHandle": h[0]} if h else {})})
    return {"nodes": nodes, "edges": out}


def _trigger():
    return {"id": "t", "type": "trigger", "label": ""}


TEMPLATES: dict[str, dict] = {
    "nova_lead_contacto": {
        "name": "Nova lead: contactar em 1 hora",
        "description": "Cria uma tarefa de chamada para o comercial e avisa-o no centro de notificações.",
        "category": "workflow", "trigger_type": "lead.created",
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "create_task", "label": "",
             "params": {"title": "Contactar {{contact.name}}", "type": "chamada", "priority": "alta",
                        "due_in_hours": 1, "assign": "owner"}},
            {"id": "a2", "type": "action", "action": "notify", "label": "",
             "params": {"title": "Nova lead: {{contact.name}}", "body": "Origem: {{opportunity.source}}",
                        "recipients": "owner", "severity": "info"}},
        ], [("t", "a1"), ("a1", "a2")]),
    },
    "follow_up_48h": {
        "name": "Follow-up: sem resposta há 48 horas",
        "description": "Se a lead tiver consentimento, envia um email (modo de teste do canal) e cria tarefa de "
                       "follow-up; senão, só cria a tarefa.",
        "category": "follow_up", "trigger_type": "opportunity.no_response", "trigger_config": {"hours": 48},
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "c1", "type": "condition", "logic": "and", "label": "Tem consentimento e email?",
             "rules": [{"field": "consent", "op": "eq", "value": "true"}, {"field": "has_email", "op": "eq",
                                                                            "value": "true"}]},
            {"id": "a1", "type": "action", "action": "send_email", "label": "", "x": -180,
             "params": {"subject": "Ainda podemos ajudar?",
                        "body": "Olá {{contact.first_name}},\n\nFicou com alguma dúvida sobre a nossa proposta? "
                                "Estamos disponíveis para ajudar.\n\nCumprimentos,\n{{owner.name}}",
                        "require_consent": True}},
            {"id": "a2", "type": "action", "action": "create_task", "label": "",
             "params": {"title": "Follow-up: {{contact.name}}", "type": "chamada", "priority": "media",
                        "due_in_hours": 4, "assign": "owner"}},
        ], [("t", "c1"), ("c1", "a1", "yes"), ("c1", "a2", "no"), ("a1", "a2")]),
    },
    "negocio_ganho": {
        "name": "Negócio ganho: celebrar e marcar cliente",
        "description": "Adiciona a tag «cliente» ao contacto e avisa os administradores.",
        "category": "workflow", "trigger_type": "opportunity.won",
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "add_tag", "label": "",
             "params": {"tag": "cliente", "target": "contact"}},
            {"id": "a2", "type": "action", "action": "notify", "label": "",
             "params": {"title": "Negócio ganho: {{opportunity.title}}", "body": "Valor: {{opportunity.value}}",
                        "recipients": "admins", "severity": "success"}},
        ], [("t", "a1"), ("a1", "a2")]),
    },
    "negocio_perdido_reativar": {
        "name": "Negócio perdido: reativar daqui a 90 dias",
        "description": "Aguarda 90 dias e cria uma tarefa para voltar a contactar.",
        "category": "follow_up", "trigger_type": "opportunity.lost",
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "w1", "type": "wait", "amount": 90, "unit": "days", "label": ""},
            {"id": "a1", "type": "action", "action": "create_task", "label": "",
             "params": {"title": "Reativar {{contact.name}}", "type": "chamada", "priority": "baixa",
                        "due_in_hours": 24, "assign": "owner"}},
        ], [("t", "w1"), ("w1", "a1")]),
    },
    "avaliacao_negativa": {
        "name": "Avaliação Google negativa",
        "description": "Avaliações de 1 a 3 estrelas geram um alerta para os administradores.",
        "category": "alerta", "trigger_type": "review.created", "trigger_config": {"max_rating": 3},
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "notify", "label": "",
             "params": {"title": "Avaliação de {{review.rating}}★ no Google",
                        "body": "{{review.reviewer}}: {{review.comment}}", "recipients": "admins",
                        "severity": "warning"}},
        ], [("t", "a1")]),
    },
    "lead_quente": {
        "name": "Lead quente (Lead Scoring ≥ 70)",
        "description": "Sobe a prioridade e avisa o comercial quando o Lead Scoring ultrapassa 70.",
        "category": "workflow", "trigger_type": "lead_score.changed", "trigger_config": {"min_score": 70},
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "update_field", "label": "",
             "params": {"field": "priority", "value": "alta"}},
            {"id": "a2", "type": "action", "action": "notify", "label": "",
             "params": {"title": "Lead quente: {{contact.name}}", "recipients": "owner", "severity": "warning"}},
        ], [("t", "a1"), ("a1", "a2")]),
    },
    "alerta_marketing": {
        "name": "Alertas de marketing",
        "description": "Avisa os administradores sobre campanhas sem conversões, aumento do custo por conversão, "
                       "quebras de tráfego e falhas de sincronização.",
        "category": "alerta", "trigger_type": "marketing.alert", "trigger_config": {"threshold_pct": 30},
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "notify", "label": "",
             "params": {"title": "Alerta de marketing", "body": "{{event.message}}", "recipients": "admins",
                        "severity": "warning"}},
        ], [("t", "a1")]),
    },
    "coluna_entrada_tarefa": {
        "name": "Coluna: ao entrar, criar tarefa",
        "description": "Quando um cartão entra nesta coluna, cria uma tarefa para o comercial.",
        "category": "coluna", "trigger_type": "opportunity.stage_changed", "needs_stage": True,
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "create_task", "label": "",
             "params": {"title": "{{stage.name}}: {{contact.name}}", "type": "tarefa", "priority": "media",
                        "due_in_hours": 24, "assign": "owner"}},
        ], [("t", "a1")]),
    },
    "coluna_tempo_excedido": {
        "name": "Coluna: alerta de tempo máximo excedido",
        "description": "Avisa o comercial quando um cartão fica nesta coluna mais tempo do que o definido.",
        "category": "coluna", "trigger_type": "opportunity.stage_overdue", "needs_stage": True,
        "graph": lambda p: _layout([
            _trigger(),
            {"id": "a1", "type": "action", "action": "notify", "label": "",
             "params": {"title": "Cartão parado em «{{stage.name}}»",
                        "body": "{{opportunity.title}} está há demasiado tempo nesta coluna.",
                        "recipients": "owner", "severity": "warning"}},
        ], [("t", "a1")]),
    },
}


def catalog() -> list[dict]:
    return [{"key": k, "name": v["name"], "description": v["description"], "category": v["category"],
             "trigger_type": v["trigger_type"], "needs_stage": bool(v.get("needs_stage"))}
            for k, v in TEMPLATES.items()]
