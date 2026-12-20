"""Agentes virtuais (Rafael): chaves de API, permissões e conversas assumidas por comerciais."""
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AgentConversation, AgentKey

SCOPES: dict[str, str] = {
    "leads:create": "Criar leads",
    "contacts:read": "Procurar contactos (email/telefone)",
    "contacts:update": "Atualizar contactos",
    "opportunities:qualify": "Qualificar oportunidades",
    "notes:create": "Adicionar notas",
    "score:update": "Atualizar o Lead Scoring",
    "opportunities:move": "Mover oportunidades no Kanban (só fases abertas)",
    "meetings:request": "Solicitar agendamentos",
    "tasks:create": "Criar tarefas",
    "contacts:assign": "Encaminhar contactos para comerciais",
    "inbox:reply": "Ler e responder às conversas transferidas para o agente (caixa de entrada)",
    "knowledge:read": "Pesquisar a base de conhecimento da empresa (módulo de IA)",
}
TOKEN_PREFIX = "dxa_"


def new_token() -> tuple[str, str, str]:
    """Devolve (token completo, prefixo público, hash). O token só é mostrado uma vez."""
    prefix = secrets.token_hex(4)
    token = f"{TOKEN_PREFIX}{prefix}_{secrets.token_urlsafe(32)}"
    return token, prefix, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_key(db: Session, token: str) -> AgentKey | None:
    if not token.startswith(TOKEN_PREFIX):
        return None
    try:
        prefix = token[len(TOKEN_PREFIX):].split("_", 1)[0]
    except IndexError:
        return None
    key = db.scalar(select(AgentKey).where(AgentKey.key_prefix == prefix))
    if not key or not key.is_active or not hmac.compare_digest(key.key_hash, hash_token(token)):
        return None
    return key


def contact_paused(db: Session, tenant_id: uuid.UUID, contact_id: uuid.UUID | None) -> bool:
    if not contact_id:
        return False
    return bool(db.scalar(select(AgentConversation.id).where(
        AgentConversation.tenant_id == tenant_id, AgentConversation.contact_id == contact_id,
        AgentConversation.paused.is_(True)).limit(1)))


def upsert_conversation(db: Session, tenant_id: uuid.UUID, agent: str, conversation_id: str,
                        contact_id: uuid.UUID | None, opportunity_id: uuid.UUID | None,
                        is_demo: bool = False) -> AgentConversation:
    conv = db.scalar(select(AgentConversation).where(
        AgentConversation.tenant_id == tenant_id, AgentConversation.agent == agent,
        AgentConversation.conversation_id == conversation_id))
    if conv is None:
        conv = AgentConversation(tenant_id=tenant_id, agent=agent, conversation_id=conversation_id[:200],
                                 contact_id=contact_id, opportunity_id=opportunity_id, is_demo=is_demo)
        db.add(conv)
        db.flush()
    else:
        conv.contact_id = conv.contact_id or contact_id
        conv.opportunity_id = opportunity_id or conv.opportunity_id
    return conv


def set_paused(db: Session, tenant_id: uuid.UUID, contact_id: uuid.UUID, paused: bool,
               user_id: uuid.UUID | None, is_demo: bool = False) -> int:
    convs = db.scalars(select(AgentConversation).where(
        AgentConversation.tenant_id == tenant_id, AgentConversation.contact_id == contact_id)).all()
    if not convs and paused:
        convs = [upsert_conversation(db, tenant_id, "rafael", f"contact:{contact_id}", contact_id, None, is_demo)]
    now = datetime.now(UTC)
    for c in convs:
        c.paused = paused
        c.paused_by = user_id if paused else None
        c.paused_at = now if paused else None
    return len(convs)
