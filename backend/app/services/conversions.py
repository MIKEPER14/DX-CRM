"""Conversões offline (Google Ads) e Conversions API (Meta): preparação, validação, deduplicação e envio.

Em modo de teste os eventos são apenas preparados e validados. Em modo de produção ficam na fila ("queued") e são
enviados pelo agendador ou pelo botão "Enviar agora", com a conta Google Ads ligada por OAuth e o token da
Conversions API da Meta. Nunca há envio sem consentimento de marketing do contacto.
"""
import hashlib
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Contact,
    ConversionEvent,
    ConversionSettings,
    IntegrationAsset,
    IntegrationConnection,
    Milestone,
    Opportunity,
    Stage,
    StageKind,
)
from ..security import decrypt
from .platform_http import PlatformError, request
from .modules import tenant_has

MAX_ATTEMPTS = 5

EVENT_LABELS = {"qualified": "Lead qualificada", "won": "Negócio ganho"}
PLATFORM_LABELS = {"google_ads": "Google Ads (conversões offline)", "meta": "Meta Conversions API"}


def sha256_norm(v: str | None, kind: str) -> str | None:
    if not v:
        return None
    s = v.strip().lower() if kind == "email" else re.sub(r"\D", "", v)
    if kind == "phone" and len(s) == 9 and s[0] in "29":
        s = "351" + s  # número português sem indicativo: a Meta exige o código do país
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
            "consent": {"ad_user_data": "GRANTED"},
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
    return "queued", "Na fila para envio à plataforma.", payload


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




# ---------------------------------------------------------------- Envio real (modo de produção)


def google_ads_asset(db: Session, tenant_id, customer_id: str | None) -> IntegrationAsset | None:
    if not customer_id:
        return None
    return db.scalar(select(IntegrationAsset).where(IntegrationAsset.tenant_id == tenant_id,
                                                    IntegrationAsset.kind == "ads_customer",
                                                    IntegrationAsset.external_id == customer_id))


def live_problems(db: Session, s: ConversionSettings) -> list[str]:
    """O que falta para o modo de produção. Lista vazia = pode enviar."""
    out = []
    if not (s.google_enabled or s.meta_enabled):
        out.append("Ative pelo menos uma plataforma.")
    if s.google_enabled:
        if not get_settings().google_ads_developer_token:
            out.append("Google Ads: falta o developer token da aplicação (GOOGLE_ADS_DEVELOPER_TOKEN).")
        a = google_ads_asset(db, s.tenant_id, s.google_customer_id)
        conn = db.get(IntegrationConnection, a.connection_id) if a else None
        if not a or not conn or conn.status != "active":
            out.append("Google Ads: ligue a conta Google em Integrações e escolha a conta de anúncios.")
        if not (s.google_action_qualified or s.google_action_won):
            out.append("Google Ads: escolha pelo menos uma ação de conversão.")
    if s.meta_enabled:
        if not s.meta_pixel_id:
            out.append("Meta: indique o ID do pixel / conjunto de dados.")
        if not s.meta_capi_token_enc:
            out.append("Meta: indique o token da Conversions API (Gestor de Eventos).")
    return out


def _google_action(token: str, a: IntegrationAsset, action: str) -> str:
    if action.startswith("customers/"):
        return action
    from .connectors import ads_search  # import tardio (evita ciclo)

    safe = action.replace("'", "\\'")
    rows = ads_search(token, a.external_id, (a.settings or {}).get("login_customer_id"),
                      "SELECT conversion_action.resource_name FROM conversion_action "
                      f"WHERE conversion_action.name = '{safe}' AND conversion_action.status = 'ENABLED'")
    if not rows:
        raise PlatformError(f"Ação de conversão «{action}» não encontrada ou inativa no Google Ads.")
    return rows[0]["conversionAction"]["resourceName"]


def _send_google(db: Session, s: ConversionSettings, ev: ConversionEvent) -> dict:
    from .connectors import _ads, _ads_headers
    from .oauth import access_token

    a = google_ads_asset(db, s.tenant_id, s.google_customer_id)
    conn = db.get(IntegrationConnection, a.connection_id) if a else None
    if not a or not conn:
        raise PlatformError("Conta Google Ads não ligada.")
    token = access_token(db, conn)
    p = ev.payload
    conv = {"conversionAction": _google_action(token, a, p["conversion_action"]),
            "conversionDateTime": p["conversion_date_time"], "orderId": p["order_id"],
            "consent": {"adUserData": "GRANTED"}}
    for k in ("gclid", "gbraid", "wbraid"):
        if p.get(k):
            conv[k] = p[k]
    if p.get("conversion_value") is not None:
        conv["conversionValue"] = p["conversion_value"]
        conv["currencyCode"] = p.get("currency_code", "EUR")
    res = request("POST", _ads(f"customers/{a.external_id}:uploadClickConversions"),
                  headers=_ads_headers(token, (a.settings or {}).get("login_customer_id")),
                  json={"conversions": [conv], "partialFailure": True})
    if res.get("partialFailureError"):
        raise PlatformError(str(res["partialFailureError"].get("message") or "Conversão recusada pelo Google Ads.")[:400])
    return {"results": res.get("results")}


def _send_meta(s: ConversionSettings, ev: ConversionEvent) -> dict:
    if not s.meta_capi_token_enc:
        raise PlatformError("Falta o token da Conversions API.")
    import json as _json

    data = {"data": _json.dumps(ev.payload["data"]), "access_token": decrypt(s.meta_capi_token_enc)}
    if s.meta_test_event_code:
        data["test_event_code"] = s.meta_test_event_code
    url = f"https://graph.facebook.com/{get_settings().meta_graph_version}/{ev.payload['pixel_id']}/events"
    res = request("POST", url, data=data)
    return {"events_received": res.get("events_received"), "fbtrace_id": res.get("fbtrace_id"),
            "test_event_code": s.meta_test_event_code}


def send_pending(db: Session, tenant_id=None, limit: int = 50) -> dict:
    """Envia os eventos em fila das empresas em modo de produção. Devolve contagens."""
    q = select(ConversionEvent).where(ConversionEvent.status == "queued").order_by(ConversionEvent.occurred_at).limit(limit)
    if tenant_id:
        q = q.where(ConversionEvent.tenant_id == tenant_id)
    counts = {"sent": 0, "error": 0, "waiting": 0}
    settings: dict = {}
    for ev in db.scalars(q).all():
        s = settings.get(ev.tenant_id) or db.scalar(select(ConversionSettings).where(
            ConversionSettings.tenant_id == ev.tenant_id))
        settings[ev.tenant_id] = s
        if not s or s.mode != "live" or ev.is_demo or not tenant_has(db, ev.tenant_id, "conversoes"):
            counts["waiting"] += 1
            continue
        ev.attempts = (ev.attempts or 0) + 1
        try:
            ev.response = _send_google(db, s, ev) if ev.platform == "google_ads" else _send_meta(s, ev)
            ev.status, ev.reason, ev.sent_at = "sent", "Enviado à plataforma.", datetime.now(UTC)
            counts["sent"] += 1
        except PlatformError as e:
            ev.reason = str(e)[:300]
            if ev.attempts >= MAX_ATTEMPTS:
                ev.status = "error"
                counts["error"] += 1
            else:
                counts["waiting"] += 1
        db.flush()
    return counts
