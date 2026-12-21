"""Conversão de modelos para dicionários JSON da API."""
from datetime import UTC, datetime

from .models import Contact, Lead, Opportunity, Pipeline, Stage


def _iso(v):
    return v.isoformat() if v else None


def days_since(dt: datetime | None) -> float | None:
    if not dt:
        return None
    return round((datetime.now(UTC) - dt).total_seconds() / 86400, 1)


def stage_out(s: Stage) -> dict:
    return {
        "id": str(s.id),
        "pipeline_id": str(s.pipeline_id),
        "name": s.name,
        "color": s.color,
        "position": s.position,
        "kind": s.kind.value,
        "milestone": s.milestone.value if s.milestone else None,
        "probability": s.probability,
        "max_days": s.max_days,
        "required_fields": s.required_fields or [],
        "loss_reasons": s.loss_reasons or [],
        "default_owner_id": str(s.default_owner_id) if s.default_owner_id else None,
        "archived": s.archived,
    }


def pipeline_out(p: Pipeline, include_stages: bool = True) -> dict:
    d = {
        "id": str(p.id),
        "tenant_id": str(p.tenant_id),
        "name": p.name,
        "is_default": p.is_default,
        "archived": p.archived,
        "card_fields": p.card_fields or [],
        "allowed_user_ids": p.allowed_user_ids or [],
        "is_demo": p.is_demo,
    }
    if include_stages:
        d["stages"] = [stage_out(s) for s in p.stages if not s.archived]
    return d


def contact_out(c: Contact) -> dict:
    return {
        "id": str(c.id),
        "tenant_id": str(c.tenant_id),
        "first_name": c.first_name,
        "last_name": c.last_name,
        "full_name": c.full_name,
        "anonymized_at": c.anonymized_at.isoformat() if c.anonymized_at else None,
        "email": c.email,
        "phone": c.phone,
        "whatsapp": c.whatsapp,
        "company_id": str(c.company_id) if c.company_id else None,
        "company_name": c.company_name,
        "nif": c.nif,
        "website": c.website,
        "location": c.location,
        "postal_code": c.postal_code,
        "sector": c.sector,
        "tags": c.tags or [],
        "notes": c.notes,
        "custom": c.custom or {},
        "consent_marketing": c.consent_marketing,
        "consent_at": _iso(c.consent_at),
        "first_source": c.first_source,
        "last_source": c.last_source,
        "is_demo": c.is_demo,
        "created_at": _iso(c.created_at),
    }


def opportunity_out(o: Opportunity, owners: dict | None = None, stage: Stage | None = None) -> dict:
    stage = stage or o.stage
    c = o.contact
    overdue = False
    if stage and stage.max_days is not None and stage.kind.value == "open":
        overdue = (days_since(o.stage_entered_at) or 0) > stage.max_days
    if o.next_action_at and o.status.value == "open" and o.next_action_at < datetime.now(UTC):
        overdue = True
    return {
        "id": str(o.id),
        "tenant_id": str(o.tenant_id),
        "title": o.title,
        "contact_id": str(o.contact_id),
        "contact_name": c.full_name if c else None,
        "company_id": str(c.company_id) if c and c.company_id else None,
        "company_name": c.company_name if c else None,
        "email": c.email if c else None,
        "phone": c.phone if c else None,
        "pipeline_id": str(o.pipeline_id),
        "stage_id": str(o.stage_id),
        "value": float(o.value or 0),
        "weighted_value": round(float(o.value or 0) * (stage.probability if stage else 0) / 100, 2),
        "owner_id": str(o.owner_id) if o.owner_id else None,
        "owner_name": (owners or {}).get(o.owner_id),
        "status": o.status.value,
        "source": o.source,
        "campaign": o.campaign,
        "priority": o.priority,
        "lead_score": o.lead_score,
        "tags": o.tags or [],
        "lost_reason": o.lost_reason,
        "next_action": o.next_action,
        "next_action_at": _iso(o.next_action_at),
        "expected_close_date": _iso(o.expected_close_date),
        "unread_messages": o.unread_messages,
        "position": o.position,
        "stage_entered_at": _iso(o.stage_entered_at),
        "days_in_stage": days_since(o.stage_entered_at),
        "last_interaction_at": _iso(o.last_interaction_at),
        "closed_at": _iso(o.closed_at),
        "overdue": overdue,
        "attribution": o.attribution or {},
        "custom": o.custom or {},
        "ai_qualification": o.ai_qualification or {},
        "version": o.version,
        "is_demo": o.is_demo,
        "created_at": _iso(o.created_at),
    }


def lead_out(lead: Lead, owners: dict | None = None) -> dict:
    c = lead.contact
    return {
        "id": str(lead.id),
        "tenant_id": str(lead.tenant_id),
        "contact_id": str(lead.contact_id),
        "contact_name": c.full_name if c else None,
        "email": c.email if c else None,
        "phone": c.phone if c else None,
        "company_name": c.company_name if c else None,
        "opportunity_id": str(lead.opportunity_id) if lead.opportunity_id else None,
        "status": lead.status.value,
        "source": lead.source,
        "channel": lead.channel,
        "agent": lead.agent,
        "campaign": lead.campaign,
        "form_name": lead.form_name,
        "message": lead.message,
        "service": lead.service,
        "budget": float(lead.budget) if lead.budget is not None else None,
        "attribution": lead.attribution or {},
        "qualification": lead.qualification or {},
        "lead_score": lead.lead_score,
        "owner_id": str(lead.owner_id) if lead.owner_id else None,
        "owner_name": (owners or {}).get(lead.owner_id),
        "received_at": _iso(lead.received_at),
        "first_contacted_at": _iso(lead.first_contacted_at),
        "lost_reason": lead.lost_reason,
        "is_demo": lead.is_demo,
    }
