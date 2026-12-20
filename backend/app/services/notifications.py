"""Centro de notificações: alertas internos (nunca saem do CRM)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Notification, Role, User, UserTenantAccess

RECIPIENTS = {"owner": "Comercial responsável", "admins": "Administradores da empresa", "user": "Utilizador específico"}


def tenant_users(db: Session, tenant_id: uuid.UUID) -> list[User]:
    """Utilizadores ativos que trabalham nesta empresa (equipa do cliente e gestores de conta DX atribuídos)."""
    own = db.scalars(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True))).all()
    managers = db.scalars(select(User).join(UserTenantAccess, UserTenantAccess.user_id == User.id).where(
        UserTenantAccess.tenant_id == tenant_id, User.is_active.is_(True))).all()
    seen, out = set(), []
    for u in [*own, *managers]:
        if u.id not in seen:
            seen.add(u.id)
            out.append(u)
    return out


def admins(db: Session, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    return [u.id for u in tenant_users(db, tenant_id)
            if u.role in (Role.client_admin, Role.account_manager)]


def is_tenant_user(db: Session, tenant_id: uuid.UUID, user_id) -> bool:
    try:
        uid = uuid.UUID(str(user_id))
    except ValueError:
        return False
    return any(u.id == uid for u in tenant_users(db, tenant_id))


def resolve(db: Session, tenant_id: uuid.UUID, who: str, *, owner_id=None, user_id=None) -> list[uuid.UUID]:
    if who == "user" and user_id and is_tenant_user(db, tenant_id, user_id):
        return [uuid.UUID(str(user_id))]
    if who == "owner" and owner_id and is_tenant_user(db, tenant_id, owner_id):
        return [uuid.UUID(str(owner_id))]
    return admins(db, tenant_id)


def notify(db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID], title: str, *, body: str | None = None,
           link: str | None = None, kind: str = "workflow", severity: str = "info", workflow_id=None,
           is_demo: bool = False) -> int:
    n = 0
    for uid in dict.fromkeys(user_ids):
        db.add(Notification(tenant_id=tenant_id, user_id=uid, kind=kind, severity=severity, title=title[:200],
                            body=(body or None) and body[:4000], link=(link or None) and link[:300],
                            workflow_id=workflow_id, is_demo=is_demo))
        n += 1
    return n
