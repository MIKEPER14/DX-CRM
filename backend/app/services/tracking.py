"""Tracking próprio do DX-CRM: visitas (touches) e ligação à lead quando o visitante converte.

O script público (`/api/v1/public/track.js`) só envia dados depois do consentimento do visitante
(quando o site o exige) e guarda um identificador anónimo (`dx_visitor_id`). Quando o mesmo visitante
preenche um formulário, a lead recebe a primeira e a última origem registadas.
"""
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Contact, TrackingTouch

VISITOR_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
# Parâmetros aceites do URL/landing (para além dos UTMs).
TOUCH_KEYS = [
    "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term",
    "gclid", "gbraid", "wbraid", "fbclid", "campaign_id", "ad_id", "adset_id",
    "landing_page", "referrer",
]
LOOKBACK_DAYS = 90


def valid_visitor(v) -> str | None:
    if not v:
        return None
    s = str(v).strip()
    return s if VISITOR_RE.match(s) else None


def clean_attribution(raw: dict) -> dict:
    out = {}
    for k in TOUCH_KEYS:
        v = raw.get(k)
        if v in (None, ""):
            continue
        out[k] = str(v).strip()[:500]
    return out


def _summary(t: TrackingTouch) -> dict:
    a = t.attribution or {}
    return {
        "source": t.source,
        "utm_campaign": a.get("utm_campaign"),
        "utm_medium": a.get("utm_medium"),
        "landing_page": a.get("landing_page"),
        "referrer": a.get("referrer"),
        "at": t.occurred_at.isoformat() if t.occurred_at else None,
    }


def link_visitor(db: Session, tenant_id: uuid.UUID, visitor_id: str | None) -> dict | None:
    """Devolve {first, last, attribution, source} das visitas recentes deste visitante (ou None)."""
    vid = valid_visitor(visitor_id)
    if not vid:
        return None
    since = datetime.now(UTC) - timedelta(days=LOOKBACK_DAYS)
    touches = db.scalars(
        select(TrackingTouch)
        .where(TrackingTouch.tenant_id == tenant_id, TrackingTouch.visitor_id == vid, TrackingTouch.occurred_at >= since)
        .order_by(TrackingTouch.occurred_at)
    ).all()
    if not touches:
        return {"visitor_id": vid, "touches": []}
    first, last = touches[0], touches[-1]
    return {
        "visitor_id": vid,
        "touches": touches,
        "first": _summary(first),
        "last": _summary(last),
        "first_source": first.source,
        "last_source": last.source,
        "last_attribution": dict(last.attribution or {}),
    }


def attach_contact(touches: list[TrackingTouch], contact: Contact) -> None:
    for t in touches:
        if t.contact_id is None:
            t.contact_id = contact.id
