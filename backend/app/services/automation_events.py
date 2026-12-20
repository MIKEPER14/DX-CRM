"""Eventos de automação (gatilhos dos workflows) e fila persistente.

Os gatilhos são gerados a partir do histórico (`audit.activity`), que já é escrito em todos os caminhos relevantes
(formulários, webhooks, Kanban, agentes, caixa de entrada, propostas, reuniões), e por verificações periódicas do
worker (ausência de resposta, tempo máximo na coluna, avaliações Google, alertas de marketing).

Só se grava um evento quando a empresa tem pelo menos um workflow ativo para esse gatilho. Cada evento leva a
cadeia de execução que o originou (`chain_id`, profundidade e workflows já executados), para evitar ciclos.
"""
from __future__ import annotations

import contextvars
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Workflow, WorkflowEvent


@dataclass
class Chain:
    chain_id: uuid.UUID
    depth: int
    workflows: list[str] = field(default_factory=list)


_chain: contextvars.ContextVar[Chain | None] = contextvars.ContextVar("dx_automation_chain", default=None)
_suppress: contextvars.ContextVar[bool] = contextvars.ContextVar("dx_automation_suppress", default=False)


@contextmanager
def in_chain(chain: Chain):
    """Eventos emitidos dentro deste bloco pertencem à cadeia indicada (ações de um workflow)."""
    token = _chain.set(chain)
    try:
        yield
    finally:
        _chain.reset(token)


@contextmanager
def suppressed():
    """Não gerar eventos (ex.: dados de demonstração, simulações)."""
    token = _suppress.set(True)
    try:
        yield
    finally:
        _suppress.reset(token)


def has_active(db: Session, tenant_id: uuid.UUID, event_type: str) -> bool:
    return db.scalar(select(Workflow.id).where(Workflow.tenant_id == tenant_id, Workflow.enabled.is_(True),
                                               Workflow.trigger_type == event_type).limit(1)) is not None


def emit(db: Session, tenant_id: uuid.UUID, event_type: str, *, contact_id=None, opportunity_id=None,
         data: dict | None = None, is_demo: bool = False) -> WorkflowEvent | None:
    if _suppress.get() or not tenant_id or not has_active(db, tenant_id, event_type):
        return None
    ch = _chain.get()
    ev = WorkflowEvent(
        tenant_id=tenant_id, type=event_type, contact_id=contact_id, opportunity_id=opportunity_id,
        data=_jsonable(data or {}), is_demo=is_demo, status="pending",
        chain_id=ch.chain_id if ch else None, depth=(ch.depth + 1) if ch else 0,
        chain_workflows=list(ch.workflows) if ch else [],
    )
    db.add(ev)
    return ev


def _jsonable(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out[k] = _jsonable(v)
        elif isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
        elif isinstance(v, (list, tuple)):
            out[k] = [x if isinstance(x, (str, int, float, bool)) or x is None else str(x) for x in v]
        else:
            out[k] = str(v)
    return out


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def from_activity(db: Session, type_: str, *, tenant_id, contact_id, opportunity_id, data: dict | None,
                  is_demo: bool) -> None:
    """Traduz uma entrada do histórico nos gatilhos correspondentes."""
    data = data or {}
    events: list[tuple[str, dict]] = []
    if type_ == "lead_received":
        events.append(("lead.created", data))
    elif type_ == "stage_changed":
        events.append(("opportunity.stage_changed", data))
        if data.get("to_kind") == "won":
            events.append(("opportunity.won", data))
        elif data.get("to_kind") == "lost":
            events.append(("opportunity.lost", data))
    elif type_ == "message_received":
        events.append(("message.received", data))
    elif type_ == "meeting_scheduled":
        events.append(("meeting.scheduled", data))
    elif type_ == "proposal_sent":
        events.append(("proposal.sent", data))
    elif type_ == "score_changed":
        events.append(("lead_score.changed", {"from": data.get("from"), "to": data.get("to"), "by": "regras"}))
    elif type_ == "agent_scored":
        events.append(("lead_score.changed", {"from": data.get("from"), "to": data.get("to"), "by": "agente"}))
    elif type_ in ("updated", "agent_qualified") and opportunity_id:
        ls = data.get("lead_score")
        if isinstance(ls, dict) and "to" in ls:
            events.append(("lead_score.changed", {"from": _int(ls.get("from")), "to": _int(ls.get("to"))}))
        elif type_ == "agent_qualified" and ls is not None:
            events.append(("lead_score.changed", {"to": _int(ls), "by": "agente"}))
    for ev_type, payload in events:
        emit(db, tenant_id, ev_type, contact_id=contact_id, opportunity_id=opportunity_id, data=payload,
             is_demo=is_demo)
