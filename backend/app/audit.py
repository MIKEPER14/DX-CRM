import uuid

from sqlalchemy.orm import Session

from .models import Activity, AuditLog


def audit(db: Session, action: str, *, user_id=None, tenant_id=None, entity=None, entity_id=None, data=None, ip=None):
    db.add(
        AuditLog(
            action=action,
            user_id=user_id,
            tenant_id=tenant_id,
            entity=entity,
            entity_id=str(entity_id) if entity_id else None,
            data=data or {},
            ip=ip,
        )
    )


def activity(
    db: Session,
    type_: str,
    *,
    tenant_id: uuid.UUID,
    contact_id=None,
    opportunity_id=None,
    user_id=None,
    data=None,
    is_demo: bool = False,
    created_at=None,
):
    a = Activity(
        type=type_,
        tenant_id=tenant_id,
        contact_id=contact_id,
        opportunity_id=opportunity_id,
        user_id=user_id,
        data=data or {},
        is_demo=is_demo,
    )
    if created_at is not None:
        a.created_at = created_at
    db.add(a)
    if tenant_id is not None:
        from .services.automation_events import from_activity

        from_activity(db, type_, tenant_id=tenant_id, contact_id=contact_id, opportunity_id=opportunity_id,
                      data=data, is_demo=is_demo)
    return a
