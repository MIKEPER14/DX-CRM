"""Receção e normalização de leads (webhooks, formulários, Rafael, manual).

Regras:
- Contacto deduplicado por email e, na falta deste, por telefone normalizado.
- Cada entrada cria um registo Lead (com a sua atribuição), exceto eventos repetidos (idempotência).
- Só é criada uma nova oportunidade se o contacto não tiver já uma oportunidade aberta no funil
  de destino: um contacto que passa do website para o WhatsApp ou para o Rafael não duplica o negócio.
"""
import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import activity
from ..models import (
    Contact,
    Lead,
    LeadStatus,
    Opportunity,
    OppStatus,
    Pipeline,
    Stage,
    StageKind,
    Webhook,
)
from .companies import find_or_create_company, link_contact
from .tracking import attach_contact, link_visitor

ATTRIBUTION_KEYS = [
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
    "gclid",
    "gbraid",
    "wbraid",
    "fbclid",
    "landing_page",
    "referrer",
    "campaign_id",
    "ad_id",
    "adset_id",
    "form_id",
    "conversion_at",
]

RAFAEL_KEYS = [
    "business_area",
    "need",
    "runs_ads",
    "budget_eur",
    "urgency",
    "company_size",
    "decision_maker",
    "meeting",
    "lead_score",
    "commercial_summary",
    "recommended_services",
    "next_action",
    "conversation_id",
    "conversation_history",
]

# Sinónimos comuns em formulários (WordPress, Elementor, CF7, Gravity Forms, Meta Lead Ads...).
ALIASES: dict[str, list[str]] = {
    "first_name": ["first_name", "firstname", "nome", "primeiro_nome", "your-first-name", "fname"],
    "last_name": ["last_name", "lastname", "apelido", "sobrenome", "your-last-name", "lname"],
    "full_name": ["name", "full_name", "nome_completo", "your-name", "fullname", "nome completo"],
    "email": ["email", "e-mail", "your-email", "email_address", "correio_eletronico", "mail"],
    "phone": ["phone", "telefone", "telemovel", "telemóvel", "your-phone", "phone_number", "tel", "mobile",
              "contacto", "whatsapp"],
    "company_name": ["company", "empresa", "company_name", "your-company", "organizacao"],
    "website": ["website", "site", "url", "your-website"],
    "message": ["message", "mensagem", "your-message", "comments", "comentarios", "observacoes"],
    "service": ["service", "servico", "serviço", "servico_pretendido", "interesse"],
    "budget": ["budget", "orcamento", "orçamento", "budget_eur"],
    "location": ["location", "localidade", "cidade", "city"],
    "postal_code": ["postal_code", "codigo_postal", "cp", "zip"],
    "nif": ["nif", "vat", "nipc"],
    "sector": ["sector", "setor", "setor_atividade", "business_area"],
    "consent": ["consent", "consentimento", "rgpd", "gdpr", "acceptance", "your-consent", "privacy"],
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class IngestError(ValueError):
    pass


@dataclass
class IngestResult:
    contact_id: uuid.UUID
    lead_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    contact_created: bool
    opportunity_created: bool
    normalized: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "contact_id": str(self.contact_id) if self.contact_id else None,
            "lead_id": str(self.lead_id) if self.lead_id else None,
            "opportunity_id": str(self.opportunity_id) if self.opportunity_id else None,
            "contact_created": self.contact_created,
            "opportunity_created": self.opportunity_created,
        }


def _get_path(payload: dict, path: str):
    cur = payload
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _flatten_lower(payload: dict) -> dict:
    """Chaves em minúsculas, incluindo um nível de aninhamento (ex.: fields.email)."""
    out = {}
    for k, v in payload.items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                out.setdefault(str(k2).lower().strip(), v2)
        else:
            out[str(k).lower().strip()] = v
    # Meta Lead Ads: field_data = [{"name": "email", "values": ["x"]}]
    fd = payload.get("field_data")
    if isinstance(fd, list):
        for item in fd:
            if isinstance(item, dict) and "name" in item:
                vals = item.get("values") or []
                out.setdefault(str(item["name"]).lower(), vals[0] if vals else None)
    return out


def normalize_phone(raw) -> str | None:
    if raw in (None, ""):
        return None
    s = str(raw).strip()
    plus = s.startswith("+") or s.startswith("00")
    digits = re.sub(r"\D", "", s)
    if s.startswith("00"):
        digits = digits[2:]
    if not digits:
        return None
    if not plus and len(digits) == 9 and digits[0] in "239":
        return "+351" + digits  # número português sem indicativo
    return "+" + digits if (plus or len(digits) > 9) else digits


def _clean(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v if x not in (None, ""))
    s = str(v).strip()
    return s[:2000] or None


def _truthy(v) -> bool | None:
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("1", "true", "sim", "yes", "on", "aceito", "accepted", "y"):
        return True
    if s in ("0", "false", "nao", "não", "no", "off", "n"):
        return False
    return bool(s)


def infer_source(attr: dict, fallback: str | None) -> str:
    src = (attr.get("utm_source") or "").lower()
    medium = (attr.get("utm_medium") or "").lower()
    if attr.get("gclid") or attr.get("gbraid") or attr.get("wbraid") or (src == "google" and medium in ("cpc", "ppc", "paid")):
        return "google_ads"
    if attr.get("fbclid") or src in ("facebook", "instagram", "meta", "fb", "ig"):
        return "meta_ads" if medium in ("cpc", "paid", "paid_social", "ads") or attr.get("ad_id") else "meta_organico"
    if src in ("linkedin",):
        return "linkedin_ads" if medium in ("cpc", "paid", "paid_social") else "linkedin_organico"
    if src in ("newsletter", "brevo", "mailchimp", "klaviyo") or medium == "email":
        return "email"
    if src:
        return src[:80]
    if fallback:
        return fallback
    ref = (attr.get("referrer") or "").lower()
    if "google." in ref or "bing." in ref:
        return "organico"
    return "direto" if not ref else "referencia"


def normalize(payload: dict, mapping: dict | None = None) -> dict:
    """Converte um payload arbitrário nos campos do CRM."""
    mapping = mapping or {}
    flat = _flatten_lower(payload)

    def pick(field_name: str):
        if field_name in mapping and mapping[field_name]:
            v = _get_path(payload, mapping[field_name])
            if v is None:
                v = flat.get(str(mapping[field_name]).lower())
            if v not in (None, ""):
                return v
        for alias in ALIASES.get(field_name, [field_name]):
            if flat.get(alias) not in (None, ""):
                return flat[alias]
        return None

    first, last = _clean(pick("first_name")), _clean(pick("last_name"))
    full = _clean(pick("full_name"))
    if full and not first:
        parts = full.split()
        first, last = parts[0], " ".join(parts[1:]) or last
    email = _clean(pick("email"))
    email = email.lower() if email else None
    if email and not EMAIL_RE.match(email):
        email = None
    phone = normalize_phone(pick("phone"))
    if not email and not phone:
        raise IngestError("A lead precisa de pelo menos um email válido ou um telefone.")

    attribution = {}
    for k in ATTRIBUTION_KEYS:
        v = _clean(mapping.get(k) and _get_path(payload, mapping[k])) or _clean(flat.get(k))
        if v:
            attribution[k] = v[:500]
    if "landing_page" not in attribution and flat.get("page_url"):
        attribution["landing_page"] = _clean(flat["page_url"])

    qualification = {k: flat[k] for k in RAFAEL_KEYS if k in flat and flat[k] not in (None, "")}
    budget_raw = pick("budget")
    budget = None
    if budget_raw not in (None, ""):
        try:
            budget = Decimal(re.sub(r"[^\d.,]", "", str(budget_raw)).replace(",", "."))
        except InvalidOperation:
            budget = None
    score = qualification.get("lead_score")
    try:
        score = max(0, min(100, int(float(score)))) if score is not None else None
    except (TypeError, ValueError):
        score = None
    tags = flat.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    return {
        "first_name": (first or "")[:120],
        "last_name": (last or "")[:120],
        "email": email,
        "phone": phone,
        "company_name": _clean(pick("company_name")),
        "website": _clean(pick("website")),
        "message": _clean(pick("message")),
        "service": _clean(pick("service")),
        "location": _clean(pick("location")),
        "postal_code": _clean(pick("postal_code")),
        "nif": _clean(pick("nif")),
        "sector": _clean(pick("sector")),
        "consent": _truthy(pick("consent")),
        "budget": budget,
        "attribution": attribution,
        "qualification": qualification,
        "lead_score": score,
        "campaign": attribution.get("utm_campaign") or _clean(flat.get("campaign") or flat.get("campaign_name")),
        "tags": tags if isinstance(tags, list) else [],
        "source_hint": _clean(flat.get("source")),
        "visitor_id": _clean(flat.get("dx_visitor_id") or flat.get("dx_vid")),
        "channel_hint": _clean(flat.get("channel")),
    }


def idempotency_key(payload: dict, header_key: str | None) -> str:
    if header_key:
        return header_key[:200]
    for k in ("event_id", "leadgen_id", "lead_id", "submission_id", "entry_id", "id"):
        if payload.get(k) not in (None, ""):
            return f"{k}:{payload[k]}"[:200]
    raw = json.dumps(payload, sort_keys=True, default=str).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def find_contact(db: Session, tenant_id: uuid.UUID, email: str | None, phone: str | None) -> Contact | None:
    if email:
        c = db.scalar(select(Contact).where(Contact.tenant_id == tenant_id, func.lower(Contact.email) == email))
        if c:
            return c
    if phone:
        return db.scalar(
            select(Contact).where(Contact.tenant_id == tenant_id, (Contact.phone == phone) | (Contact.whatsapp == phone))
        )
    return None


def ingest_lead(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    data: dict,
    pipeline: Pipeline,
    stage: Stage,
    source: str | None = None,
    channel: str = "website",
    agent: str | None = None,
    form_name: str | None = None,
    webhook: Webhook | None = None,
    owner_id: uuid.UUID | None = None,
    extra_tags: list[str] | None = None,
    user_id: uuid.UUID | None = None,
    is_demo: bool = False,
    received_at: datetime | None = None,
) -> IngestResult:
    now = received_at or datetime.now(UTC)
    attribution = dict(data.get("attribution") or {})
    # Tracking DX: completar a atribuição com as visitas registadas deste visitante.
    visit = link_visitor(db, tenant_id, data.get("visitor_id"))
    own_signal = any(attribution.get(k) for k in ("utm_source", "gclid", "gbraid", "wbraid", "fbclid"))
    if visit and visit.get("touches"):
        for k, v in visit["last_attribution"].items():
            attribution.setdefault(k, v)
        attribution["visitor_id"] = visit["visitor_id"]
        attribution["first_touch"] = visit["first"]
        attribution["last_touch"] = visit["last"]
    acquisition = infer_source(attribution, source or data.get("source_hint"))
    if visit and visit.get("touches") and not own_signal:
        acquisition = visit["last_source"]
    if not data.get("campaign") and attribution.get("utm_campaign"):
        data = {**data, "campaign": attribution["utm_campaign"]}
    channel = data.get("channel_hint") or channel
    tags = list(dict.fromkeys([*(extra_tags or []), *(data.get("tags") or [])]))[:20]

    contact = find_contact(db, tenant_id, data.get("email"), data.get("phone"))
    created = contact is None
    if contact is None:
        contact = Contact(
            tenant_id=tenant_id,
            first_name=data.get("first_name") or "",
            last_name=data.get("last_name") or "",
            email=data.get("email"),
            phone=data.get("phone"),
            first_source=(visit or {}).get("first_source") or acquisition,
            is_demo=is_demo,
            tags=tags,
        )
        db.add(contact)
    else:
        # Completar apenas campos vazios; nunca sobrescrever dados já existentes.
        for k in ("first_name", "last_name", "email", "phone"):
            if not getattr(contact, k) and data.get(k):
                setattr(contact, k, data[k])
        contact.tags = list(dict.fromkeys([*(contact.tags or []), *tags]))[:30]
    for k in ("website", "location", "postal_code", "nif", "sector"):
        if data.get(k) and not getattr(contact, k):
            setattr(contact, k, data[k][:20] if k in ("nif", "postal_code") else data[k][:200])
    if data.get("company_name") and not contact.company_id:
        company = find_or_create_company(db, tenant_id, data["company_name"], is_demo=is_demo,
                                         defaults={"website": data.get("website"), "nif": (data.get("nif") or "")[:20],
                                                   "sector": data.get("sector"), "location": data.get("location")})
        link_contact(contact, company)
    if channel == "whatsapp" and data.get("phone") and not contact.whatsapp:
        contact.whatsapp = data["phone"]
    if data.get("consent") is not None:
        contact.consent_marketing = data["consent"]
        contact.consent_at = now
    contact.last_source = acquisition
    db.flush()
    if visit and visit.get("touches"):
        attach_contact(visit["touches"], contact)

    opp = db.scalar(
        select(Opportunity)
        .where(
            Opportunity.contact_id == contact.id,
            Opportunity.pipeline_id == pipeline.id,
            Opportunity.status == OppStatus.open,
        )
        .order_by(Opportunity.created_at.desc())
    )
    opp_created = False
    if opp is None:
        max_pos = db.scalar(select(func.max(Opportunity.position)).where(Opportunity.stage_id == stage.id)) or 0
        title = contact.company_name or contact.full_name
        if data.get("service"):
            title = f"{title} · {data['service']}"
        opp = Opportunity(
            tenant_id=tenant_id,
            contact_id=contact.id,
            pipeline_id=pipeline.id,
            stage_id=stage.id,
            title=title[:200],
            value=data.get("budget") or Decimal(0),
            owner_id=owner_id,
            status=OppStatus(stage.kind.value) if stage.kind != StageKind.open else OppStatus.open,
            source=acquisition,
            campaign=data.get("campaign"),
            lead_score=data.get("lead_score"),
            tags=tags,
            position=max_pos + 1000,
            stage_entered_at=now,
            last_interaction_at=now,
            attribution={**attribution, "source": acquisition, "channel": channel, "agent": agent},
            ai_qualification=data.get("qualification") or {},
            is_demo=is_demo,
        )
        opp.created_at = now
        db.add(opp)
        db.flush()
        opp_created = True
        activity(db, "created", tenant_id=tenant_id, contact_id=contact.id, opportunity_id=opp.id, user_id=user_id,
                 data={"stage": stage.name, "source": acquisition, "channel": channel}, is_demo=is_demo,
                 created_at=now)
    else:
        opp.last_interaction_at = now
        if data.get("qualification"):
            opp.ai_qualification = {**(opp.ai_qualification or {}), **data["qualification"]}
        if data.get("lead_score") is not None:
            opp.lead_score = data["lead_score"]
        opp.tags = list(dict.fromkeys([*(opp.tags or []), *tags]))[:30]
        opp.version += 1

    lead = Lead(
        tenant_id=tenant_id,
        contact_id=contact.id,
        opportunity_id=opp.id,
        webhook_id=webhook.id if webhook else None,
        status=LeadStatus.nova,
        source=acquisition,
        channel=channel,
        agent=agent,
        campaign=data.get("campaign"),
        form_name=form_name,
        message=data.get("message"),
        service=data.get("service"),
        budget=data.get("budget"),
        attribution=attribution,
        qualification=data.get("qualification") or {},
        lead_score=data.get("lead_score"),
        owner_id=owner_id or opp.owner_id,
        is_demo=is_demo,
    )
    lead.received_at = now
    db.add(lead)
    db.flush()
    activity(
        db,
        "lead_received",
        tenant_id=tenant_id,
        contact_id=contact.id,
        opportunity_id=opp.id,
        user_id=user_id,
        data={"lead_id": str(lead.id), "source": acquisition, "channel": channel, "agent": agent,
              "form": form_name, "new_opportunity": opp_created},
        is_demo=is_demo,
        created_at=now,
    )
    return IngestResult(contact.id, lead.id, opp.id, created, opp_created, data)
