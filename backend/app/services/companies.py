"""Empresas (contas B2B): ligação de contactos por nome, sem duplicar."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Company, Contact

LIMITS = {"nif": 20, "website": 300, "sector": 120, "location": 200, "postal_code": 20, "email": 320,
          "phone": 40}


def find_or_create_company(db: Session, tenant_id: uuid.UUID, name: str | None, *, is_demo: bool = False,
                           defaults: dict | None = None) -> Company | None:
    name = (name or "").strip()[:200]
    if not name:
        return None
    co = db.scalar(select(Company).where(Company.tenant_id == tenant_id,
                                         func.lower(Company.name) == name.lower()).limit(1))
    if co is None:
        extra = {k: str(v)[:LIMITS[k]] for k, v in (defaults or {}).items() if v and k in LIMITS}
        co = Company(tenant_id=tenant_id, name=name, is_demo=is_demo, tags=[], custom={}, **extra)
        db.add(co)
        db.flush()
    return co


def link_contact(contact: Contact, company: Company | None) -> None:
    contact.company_id = company.id if company else None
    contact.company_name = company.name if company else None
