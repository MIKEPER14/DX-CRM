"""Conversões offline (Google Ads) e Conversions API (Meta): preparação, validação e deduplicação.

Nesta fase os eventos são apenas preparados e validados (modo de teste). O envio real exige
credenciais das plataformas (Fase 5) e nunca acontece sem consentimento do contacto.
"""
import hashlib
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Contact, ConversionEvent, ConversionSettings, Milestone, Opportunity, Stage, StageKind

EVENT_LABELS = {"qualified": "Lead qualificada", "won": "Negócio ganho"}
PLATFORM_LABELS = {"google_ads": "Google Ads (conversões offline)", "meta": "Meta Conversions API"}


def sha256_norm(v: str | None, kind: str) -> str | None:
    if not v:
        return None
    s = v.strip().lower() if kind == "email" else re.sub(r"\D", "", v)
    return hashlib.sha256(s.encode()).hexdigest() if s else None


def event_for_stage(stage: Stage) -> str | None:
    if stage.kind == StageKind.won:
        return "won"
    if stage.kind == StageKind.open and stage.milestone == Milestone.qualified:
        return "qualified"
    return None


def build(platform: str, event: str, s: ConversionSettings, o: Opportunity, c: Contact | None,
          when: datetime) -> tuple[str, str | None, dict]:
    """Devolve (estado, motivo, payload) sem gravar nada."""
    attr = o.attribution or {}
    key = f"{o.id}:{event}"
    value = float(o.value or 0) if event == "won" else None
    if not c or c.consent_marketing is not True:
        return "skipped", "Sem consentimento de marketing do contacto.", {}
    if platform == "google_ads":
        action = s.google_action_won if event == "won" else s.google_action_qualified
        click = {k: attr[k] for k in ("gclid", "gbraid", "wbraid") if attr.get(k)}
        if not action:
            return "skipped", "Ação de conversão do Google Ads não configurada para este evento.", {}
        if not click:
            return "skipped", "A oportunidade não tem identificador de clique Google (gclid/gbraid/wbraid).", {}
        payload = {
            "customer_id": s.google_customer_id,
            "conversion_action": action,
            **dict(list(click.items())[:1]),
            "conversion_date_time": when.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S+00:00"),
            "order_id": key,
            **({"conversion_value": value, "currency_code": "EUR"} if value is not None else {}),
        }
    else:
        if not s.meta_pixel_id:
            return "skipped", "Pixel / conjunto de dados da Meta não configurado.", {}
        user_data = {}
        if (em := sha256_norm(c.email, "email")):
            user_data["em"] = [em]
        if (ph := sha256_norm(c.phone or c.whatsapp, "phone")):
            user_data["ph"] = [ph]
        if attr.get("fbclid"):
            user_data["fbc"] = f"fb.1.{int(when.timestamp() * 1000)}.{attr['fbclid']}"
        if not user_data:
            return "skipped", "Sem dados para correspondência (email, telefone ou fbclid).", {}
        payload = {
            "pixel_id": s.meta_pixel_id,
            "data": [{
                "event_name": s.meta_event_won if event == "won" else s.meta_event_qualified,
                "event_time": int(when.timestamp()),
                "event_id": key,
                "action_source": "system_generated",
                "user_data": user_data,
                **({"custom_data": {"value": value, "currency": "EUR"}} if value is not None else {}),
            }],
        }
    if s.mode == "test":
        return "test", "Modo de teste: evento preparado e validado, não enviado.", payload
    return "pending_credentials", "Envio real pendente: credenciais da plataforma não configuradas (Fase 5).", payload


def enabled_platforms(s: ConversionSettings | None) -> list[str]:
    if not s:
        return []
    return [p for p, on in (("google_ads", s.google_enabled), ("meta", s.meta_enabled)) if on]


def on_stage_change(db: Session, o: Opportunity, target: Stage, when: datetime | None = None) -> list[ConversionEvent]:
    event = event_for_stage(target)
    if not event:
        return []
    s = db.scalar(select(ConversionSettings).where(ConversionSettings.tenant_id == o.tenant_id))
    platforms = enabled_platforms(s)
    if not platforms:
        return []
    when = when or datetime.now(UTC)
    c = db.get(Contact, o.contact_id)
    created = []
    for platform in platforms:
        key = f"{o.id}:{event}"
        exists = db.scalar(select(ConversionEvent.id).where(
            ConversionEvent.tenant_id == o.tenant_id, ConversionEvent.platform == platform,
            ConversionEvent.event_key == key))
        if exists:
            continue  # deduplicação: cada evento de cada oportunidade é preparado uma única vez
        status, reason, payload = build(platform, event, s, o, c, when)
        ev = ConversionEvent(tenant_id=o.tenant_id, platform=platform, event=event, event_key=key,
                             opportunity_id=o.id, contact_id=o.contact_id,
                             value=o.value if event == "won" else None, status=status, reason=reason,
                             payload=payload, is_demo=o.is_demo)
        try:
            with db.begin_nested():
                db.add(ev)
                db.flush()
            created.append(ev)
        except IntegrityError:
            pass
    return created


def preview(db: Session, o: Opportunity, event: str, s: ConversionSettings) -> list[dict]:
    c = db.get(Contact, o.contact_id)
    out = []
    for platform in ("google_ads", "meta"):
        status, reason, payload = build(platform, event, s, o, c, datetime.now(UTC))
        out.append({"platform": platform, "enabled": platform in enabled_platforms(s), "status": status,
                    "reason": reason, "payload": payload})
    return out


