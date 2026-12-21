"""RGPD: exportação e eliminação (anonimização) de dados pessoais de um contacto e políticas de retenção.

Princípios:
- A exportação devolve tudo o que o CRM guarda sobre a pessoa, em JSON legível (direito de acesso e portabilidade).
- A eliminação anonimiza o contacto em vez de apagar a linha: os valores comerciais (oportunidades, propostas)
  continuam nos relatórios, mas deixam de identificar a pessoa. Ficheiros, mensagens e textos livres são apagados.
- As listas de exclusão de newsletters são mantidas: servem precisamente para nunca voltar a contactar a pessoa.
- A retenção está desligada por omissão e só corre quando um administrador a configura.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, delete, exists, func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Activity,
    AgentAction,
    AgentConversation,
    AiSuggestion,
    AuditLog,
    Contact,
    Conversation,
    ConversionEvent,
    DataErasure,
    Document,
    ExternalContactLink,
    Lead,
    Meeting,
    Message,
    NewsletterExclusion,
    Opportunity,
    OppStatus,
    PrivacySettings,
    Proposal,
    Task,
    TrackingTouch,
    WebhookEvent,
    WorkflowEvent,
    WorkflowRun,
)
from . import storage

# Chaves de retenção aceites (0 ou ausente = desligado).
RETENTION_KEYS = {
    "webhook_events_days": "Pedidos recebidos por webhook (conteúdo bruto)",
    "tracking_days": "Visitas e origens registadas pelo script de tracking",
    "automation_days": "Histórico de execuções e eventos das automações",
    "agent_actions_days": "Registo de ações dos agentes (API do Rafael)",
    "inactive_contacts_months": "Anonimizar contactos sem atividade nem oportunidades abertas",
}
MIN_DAYS = 30  # nunca menos de 30 dias, para evitar perdas por engano


def _plain(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "value"):  # Enum
        return v.value
    return v


def _row(obj, exclude: tuple[str, ...] = ()) -> dict:
    return {c.key: _plain(getattr(obj, c.key)) for c in obj.__mapper__.column_attrs
            if c.key not in exclude and not c.key.endswith("_enc") and c.key != "tenant_id"}


def export_contact(db: Session, contact: Contact) -> dict:
    cid = contact.id
    convs = db.scalars(select(Conversation).where(Conversation.contact_id == cid)).all()
    conv_ids = [c.id for c in convs]
    msgs = db.scalars(select(Message).where(Message.conversation_id.in_(conv_ids)).order_by(Message.created_at)).all() \
        if conv_ids else []
    exclusions = db.scalars(select(NewsletterExclusion).where(
        func.lower(NewsletterExclusion.email) == (contact.email or "").lower())).all() if contact.email else []

    def rows(model, order=None):
        q = select(model).where(model.contact_id == cid)
        if order is not None:
            q = q.order_by(order)
        return [_row(r) for r in db.scalars(q).all()]

    return {
        "formato": "DX-CRM exportação RGPD v1",
        "gerado_em": datetime.now(UTC).isoformat(),
        "contacto": _row(contact),
        "leads": rows(Lead, Lead.received_at),
        "oportunidades": rows(Opportunity, Opportunity.created_at),
        "atividades": rows(Activity, Activity.created_at),
        "tarefas": rows(Task, Task.created_at),
        "reunioes": rows(Meeting, Meeting.starts_at),
        "propostas": rows(Proposal, Proposal.created_at),
        "conversas": [_row(c) for c in convs],
        "mensagens": [_row(m) for m in msgs],
        "documentos": [_row(d, exclude=("storage_key",)) for d in
                       db.scalars(select(Document).where(Document.contact_id == cid)).all()],
        "origens_tracking": rows(TrackingTouch, TrackingTouch.occurred_at),
        "conversoes_enviadas": rows(ConversionEvent, ConversionEvent.occurred_at),
        "ligacoes_externas": rows(ExternalContactLink),
        "exclusoes_newsletter": [_row(e) for e in exclusions],
        "consentimento": {"marketing": contact.consent_marketing,
                          "registado_em": _plain(contact.consent_at)},
    }


def erase_contact(db: Session, contact: Contact, *, reason: str, user_id: uuid.UUID | None,
                  source: str = "pedido") -> dict:
    """Anonimiza o contacto e apaga os dados pessoais associados. Irreversível."""
    cid, tid = contact.id, contact.tenant_id
    counts: dict[str, int] = {}

    def run(name: str, stmt) -> None:
        counts[name] = db.execute(stmt).rowcount or 0

    # Ficheiros: apagar do disco e da base de dados.
    docs = db.scalars(select(Document).where(Document.contact_id == cid)).all()
    for d in docs:
        storage.delete(d.storage_key)
        db.delete(d)
    counts["documentos"] = len(docs)

    conv_ids = list(db.scalars(select(Conversation.id).where(Conversation.contact_id == cid)))
    if conv_ids:
        run("mensagens", update(Message).where(Message.conversation_id.in_(conv_ids))
            .values(body="[eliminado]", attachments=[], template=None))
        run("conversas", update(Conversation).where(Conversation.id.in_(conv_ids))
            .values(display_name=None, external_thread_id=func.concat("anonimizado-", Conversation.id), subject=None,
                    last_preview=None))
    run("leads", update(Lead).where(Lead.contact_id == cid)
        .values(message=None, attribution={}, qualification={}, form_name=None))
    run("oportunidades", update(Opportunity).where(Opportunity.contact_id == cid)
        .values(attribution={}, ai_qualification={}, next_action=None))
    run("atividades", update(Activity).where(Activity.contact_id == cid).values(data={"anonimizado": True}))
    run("tarefas", update(Task).where(Task.contact_id == cid).values(description=None))
    run("reunioes", update(Meeting).where(Meeting.contact_id == cid)
        .values(description=None, location=None, meeting_url=None, outcome=None))
    run("propostas", update(Proposal).where(Proposal.contact_id == cid).values(notes=None))
    run("automacoes", update(WorkflowRun).where(WorkflowRun.contact_id == cid).values(context={}))
    run("eventos_automacao", update(WorkflowEvent).where(WorkflowEvent.contact_id == cid).values(data={}))
    run("conversoes", update(ConversionEvent).where(ConversionEvent.contact_id == cid).values(payload={}))
    run("sugestoes_ia", delete(AiSuggestion).where(AiSuggestion.contact_id == cid))
    run("origens_tracking", delete(TrackingTouch).where(TrackingTouch.contact_id == cid))
    run("ligacoes_externas", delete(ExternalContactLink).where(ExternalContactLink.contact_id == cid))
    run("conversas_agente", delete(AgentConversation).where(AgentConversation.contact_id == cid))

    contact.first_name, contact.last_name = "Contacto", "anonimizado"
    for f in ("email", "phone", "whatsapp", "company_name", "nif", "website", "location", "postal_code", "notes",
              "first_source", "last_source", "consent_at"):
        setattr(contact, f, None)
    contact.tags, contact.custom, contact.consent_marketing = [], {}, False
    contact.anonymized_at = datetime.now(UTC)

    db.add(DataErasure(tenant_id=tid, contact_id=cid, reason=reason[:300], source=source, counts=counts,
                       requested_by=user_id))
    db.flush()
    return counts


# ---------------------------------------------------------------- retenção

def get_settings_row(db: Session, tenant_id: uuid.UUID) -> PrivacySettings:
    row = db.get(PrivacySettings, tenant_id)
    if not row:
        row = PrivacySettings(tenant_id=tenant_id, retention={}, last_result={})
        db.add(row)
        db.flush()
    return row


def clean_retention(values: dict) -> dict:
    out = {}
    for k, v in (values or {}).items():
        if k not in RETENTION_KEYS:
            raise ValueError(f"Política desconhecida: {k}")
        n = int(v or 0)
        if n < 0:
            raise ValueError("Os prazos não podem ser negativos.")
        if n:
            if k == "inactive_contacts_months" and n < 6:
                raise ValueError("Os contactos só podem ser anonimizados após pelo menos 6 meses sem atividade.")
            if k != "inactive_contacts_months" and n < MIN_DAYS:
                raise ValueError(f"O prazo mínimo é de {MIN_DAYS} dias.")
        out[k] = n
    return out


def _inactive_contacts_q(tenant_id: uuid.UUID, months: int):
    cutoff = datetime.now(UTC) - timedelta(days=30 * months)
    recent_activity = exists().where(Activity.contact_id == Contact.id, Activity.created_at >= cutoff)
    open_opp = exists().where(Opportunity.contact_id == Contact.id, Opportunity.status == OppStatus.open)
    return select(Contact.id).where(
        Contact.tenant_id == tenant_id, Contact.anonymized_at.is_(None), Contact.is_demo.is_(False),
        Contact.updated_at < cutoff, ~recent_activity, ~open_opp)


def _plan(tenant_id: uuid.UUID, r: dict) -> list[tuple[str, object, object]]:
    """(chave, modelo, condição) para as políticas em dias."""
    now = datetime.now(UTC)
    out = []
    if d := r.get("webhook_events_days"):
        out.append(("webhook_events_days", WebhookEvent,
                    and_(WebhookEvent.tenant_id == tenant_id, WebhookEvent.received_at < now - timedelta(days=d))))
    if d := r.get("tracking_days"):
        out.append(("tracking_days", TrackingTouch,
                    and_(TrackingTouch.tenant_id == tenant_id, TrackingTouch.occurred_at < now - timedelta(days=d))))
    if d := r.get("automation_days"):
        cut = now - timedelta(days=d)
        out.append(("automation_days", WorkflowRun,
                    and_(WorkflowRun.tenant_id == tenant_id, WorkflowRun.status != "running",
                         WorkflowRun.started_at < cut)))
        out.append(("automation_days", WorkflowEvent,
                    and_(WorkflowEvent.tenant_id == tenant_id, WorkflowEvent.status != "pending",
                         WorkflowEvent.created_at < cut)))
    if d := r.get("agent_actions_days"):
        out.append(("agent_actions_days", AgentAction,
                    and_(AgentAction.tenant_id == tenant_id, AgentAction.created_at < now - timedelta(days=d))))
    return out


def preview(db: Session, tenant_id: uuid.UUID, retention: dict) -> dict:
    counts: dict[str, int] = {k: 0 for k in RETENTION_KEYS}
    for key, model, cond in _plan(tenant_id, retention):
        counts[key] += db.scalar(select(func.count()).select_from(model).where(cond)) or 0
    if m := retention.get("inactive_contacts_months"):
        counts["inactive_contacts_months"] = db.scalar(
            select(func.count()).select_from(_inactive_contacts_q(tenant_id, m).subquery())) or 0
    return counts


def apply(db: Session, tenant_id: uuid.UUID, *, user_id: uuid.UUID | None = None) -> dict:
    row = get_settings_row(db, tenant_id)
    r = row.retention or {}
    result: dict[str, int] = {k: 0 for k in RETENTION_KEYS}
    for key, model, cond in _plan(tenant_id, r):
        result[key] += db.execute(delete(model).where(cond)).rowcount or 0
    if m := r.get("inactive_contacts_months"):
        for cid in list(db.scalars(_inactive_contacts_q(tenant_id, m).limit(500))):
            c = db.get(Contact, cid)
            if c:
                erase_contact(db, c, reason=f"Retenção: sem atividade há {m} meses", user_id=user_id,
                              source="retencao")
                result["inactive_contacts_months"] += 1
    row.last_run_at = datetime.now(UTC)
    row.last_result = result
    return result


def apply_audit_retention(db: Session) -> int:
    days = get_settings().audit_retention_days
    if days <= 0:
        return 0
    days = max(days, 180)  # o registo de auditoria guarda-se sempre pelo menos 6 meses
    cutoff = datetime.now(UTC) - timedelta(days=days)
    return db.execute(delete(AuditLog).where(AuditLog.created_at < cutoff)).rowcount or 0


def run_all(db: Session) -> dict:
    """Tarefa periódica (worker): aplica as políticas configuradas de todas as empresas."""
    out = {"tenants": 0, "audit": 0}
    tids = list(db.scalars(select(PrivacySettings.tenant_id)))
    for tid in tids:
        row = db.get(PrivacySettings, tid)
        if row and any((row.retention or {}).values()):
            apply(db, tid)
            out["tenants"] += 1
    out["audit"] = apply_audit_retention(db)
    return out
