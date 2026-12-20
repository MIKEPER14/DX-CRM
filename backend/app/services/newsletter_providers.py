"""Conectores de email marketing: Brevo, Mailchimp e Klaviyo (APIs oficiais, chave de API por empresa).

Endpoints usados (confirmados na documentação oficial em 20/12/2026):
- Brevo (https://developers.brevo.com): cabeçalho `api-key`.
  GET /v3/account · GET /v3/contacts/lists · GET /v3/emailCampaigns?status=sent&statistics=globalStats ·
  POST /v3/contacts (email, attributes, listIds, updateEnabled).
- Mailchimp Marketing API 3.0 (https://mailchimp.com/developer/marketing/): autenticação HTTP Basic (qualquer
  utilizador + chave). GET /ping · GET /lists · GET /reports · PUT /lists/{list_id}/members/{md5(email)}
  com `status_if_new = subscribed`.
- Klaviyo (https://developers.klaviyo.com): `Authorization: Klaviyo-API-Key …` + cabeçalho `revision`.
  GET /api/lists · GET /api/campaigns · POST /api/campaign-values-reports ·
  POST /api/profile-subscription-bulk-create-jobs (consentimento SUBSCRIBED, máx. 1000 perfis por pedido).

Regras: só leitura de estatísticas e listas; a única escrita é adicionar contactos com consentimento a uma lista.
Nunca são criadas nem enviadas campanhas. Todo o HTTP passa por `platform_http` (os testes usam MockTransport).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ..models import NewsletterConnection
from ..security import decrypt, encrypt
from . import platform_http as http
from .platform_http import PlatformError

PROVIDERS: dict[str, dict] = {
    "brevo": {
        "name": "Brevo",
        "fields": [{"key": "api_key", "label": "Chave de API (v3)", "secret": True, "required": True}],
        "docs": "https://developers.brevo.com/docs/getting-started",
    },
    "mailchimp": {
        "name": "Mailchimp",
        "fields": [
            {"key": "api_key", "label": "Chave de API", "secret": True, "required": True},
            {"key": "server_prefix", "label": "Prefixo do servidor (ex.: us21; opcional, deduzido da chave)",
             "secret": False, "required": False},
        ],
        "docs": "https://mailchimp.com/developer/marketing/guides/quick-start/",
    },
    "klaviyo": {
        "name": "Klaviyo",
        "fields": [
            {"key": "api_key", "label": "Chave privada de API", "secret": True, "required": True},
            {"key": "conversion_metric_id", "label": "ID da métrica de conversão (ex.: Placed Order)",
             "secret": False, "required": False},
        ],
        "docs": "https://developers.klaviyo.com/en/docs/authenticate_",
    },
}
SECRET_KEYS = {"api_key"}
KLAVIYO_REVISION = "2026-10-15"
BREVO = "https://api.brevo.com/v3"
KLAVIYO = "https://a.klaviyo.com/api"


@dataclass
class ListInfo:
    external_id: str
    name: str
    member_count: int | None


@dataclass
class CampaignStats:
    external_id: str
    name: str
    subject: str | None = None
    status: str | None = None
    sent_at: datetime | None = None
    recipients: int | None = None
    delivered: int | None = None
    opens_unique: int | None = None
    clicks_unique: int | None = None
    unsubscribes: int | None = None
    bounces: int | None = None
    complaints: int | None = None
    open_rate: float | None = None  # fração 0..1
    click_rate: float | None = None
    conversions: int | None = None
    revenue: Decimal | None = None
    raw: dict | None = None


@dataclass
class Subscriber:
    email: str
    first_name: str = ""
    last_name: str = ""
    phone: str | None = None


# ---------------------------------------------------------------- segredos e configuração


def get_secrets(c: NewsletterConnection) -> dict:
    if not c.secrets_enc:
        return {}
    try:
        return json.loads(decrypt(c.secrets_enc))
    except Exception:  # noqa: BLE001
        return {}


def set_secrets(c: NewsletterConnection, values: dict) -> None:
    cur = get_secrets(c)
    for k, v in values.items():
        if k not in SECRET_KEYS or v is None:
            continue
        if v == "":
            cur.pop(k, None)
        else:
            cur[k] = str(v).strip()
    c.secrets_enc = encrypt(json.dumps(cur)) if cur else None


def missing(c: NewsletterConnection) -> list[str]:
    sec = get_secrets(c)
    out = []
    for f in PROVIDERS[c.provider]["fields"]:
        if not f["required"]:
            continue
        val = sec.get(f["key"]) if f["secret"] else (c.config or {}).get(f["key"])
        if not val:
            out.append(f["label"])
    return out


def _key(c: NewsletterConnection) -> str:
    key = get_secrets(c).get("api_key")
    if not key:
        raise PlatformError("Chave de API em falta.", auth=True)
    return key


def _parse_dt(v) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _int(v) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _rate(num: int | None, den: int | None) -> float | None:
    if num is None or not den:
        return None
    return round(num / den, 4)


# ---------------------------------------------------------------- Brevo


def _brevo(c: NewsletterConnection, method: str, path: str, **kw) -> dict:
    headers = {"api-key": _key(c), "accept": "application/json"}
    return http.request(method, f"{BREVO}{path}", headers=headers, **kw)


def brevo_test(c: NewsletterConnection) -> str:
    data = _brevo(c, "GET", "/account")
    return data.get("companyName") or data.get("email") or "Conta Brevo"


def brevo_lists(c: NewsletterConnection) -> list[ListInfo]:
    out, offset = [], 0
    while True:
        data = _brevo(c, "GET", "/contacts/lists", params={"limit": 50, "offset": offset})
        lists = data.get("lists") or []
        out += [ListInfo(str(x["id"]), x.get("name") or str(x["id"]), _int(x.get("uniqueSubscribers"))) for x in lists]
        offset += len(lists)
        if not lists or offset >= (data.get("count") or 0) or offset >= 1000:
            return out


def brevo_campaigns(c: NewsletterConnection, limit: int = 100) -> list[CampaignStats]:
    data = _brevo(c, "GET", "/emailCampaigns", params={
        "status": "sent", "statistics": "globalStats", "limit": min(limit, 100), "offset": 0,
        "excludeHtmlContent": "true"})
    out = []
    for x in data.get("campaigns") or []:
        g = ((x.get("statistics") or {}).get("globalStats")) or {}
        sent = _int(g.get("sent"))
        delivered = _int(g.get("delivered"))
        opens = _int(g.get("uniqueViews"))
        clicks = _int(g.get("uniqueClicks"))
        bounces = None
        if g.get("hardBounces") is not None or g.get("softBounces") is not None:
            bounces = (_int(g.get("hardBounces")) or 0) + (_int(g.get("softBounces")) or 0)
        out.append(CampaignStats(
            external_id=str(x["id"]), name=x.get("name") or str(x["id"]),
            subject=x.get("subject") or x.get("subjectA"), status=x.get("status"),
            sent_at=_parse_dt(x.get("sentDate")), recipients=sent, delivered=delivered, opens_unique=opens,
            clicks_unique=clicks, unsubscribes=_int(g.get("unsubscriptions")), bounces=bounces,
            complaints=_int(g.get("complaints")), open_rate=_rate(opens, delivered),
            click_rate=_rate(clicks, delivered), raw={"globalStats": g}))
    return out


def brevo_subscribe(c: NewsletterConnection, list_id: str, subs: list[Subscriber]) -> tuple[int, list[str]]:
    ok, errors = 0, []
    for s in subs:
        attrs = {k: v for k, v in {"FIRSTNAME": s.first_name, "LASTNAME": s.last_name}.items() if v}
        try:
            _brevo(c, "POST", "/contacts", json={"email": s.email, "attributes": attrs,
                                                 "listIds": [int(list_id)], "updateEnabled": True})
            ok += 1
        except PlatformError as e:
            if e.auth:
                raise
            errors.append(f"{s.email}: {e}")
    return ok, errors


# ---------------------------------------------------------------- Mailchimp


def _mc_base(c: NewsletterConnection) -> str:
    prefix = (c.config or {}).get("server_prefix") or ""
    key = _key(c)
    if not prefix and "-" in key:
        prefix = key.rsplit("-", 1)[1]
    prefix = "".join(ch for ch in prefix.lower() if ch.isalnum())
    return f"https://{prefix}.api.mailchimp.com/3.0" if prefix else "https://api.mailchimp.com/3.0"


def _mc(c: NewsletterConnection, method: str, path: str, **kw) -> dict:
    return http.request(method, f"{_mc_base(c)}{path}", auth=("dxcrm", _key(c)), **kw)


def mailchimp_test(c: NewsletterConnection) -> str:
    data = _mc(c, "GET", "/ping")
    return data.get("health_status") or "Ligação OK"


def mailchimp_lists(c: NewsletterConnection) -> list[ListInfo]:
    data = _mc(c, "GET", "/lists", params={"count": 1000, "offset": 0, "fields": "lists.id,lists.name,lists.stats.member_count,total_items"})
    return [ListInfo(x["id"], x.get("name") or x["id"], _int((x.get("stats") or {}).get("member_count")))
            for x in data.get("lists") or []]


def mailchimp_campaigns(c: NewsletterConnection, limit: int = 100) -> list[CampaignStats]:
    data = _mc(c, "GET", "/reports", params={"count": min(limit, 1000), "offset": 0})
    out = []
    for r in data.get("reports") or []:
        opens, clicks = r.get("opens") or {}, r.get("clicks") or {}
        b = r.get("bounces") or {}
        bounces = None
        if b:
            bounces = (_int(b.get("hard_bounces")) or 0) + (_int(b.get("soft_bounces")) or 0)
        eco = r.get("ecommerce") or {}
        revenue = eco.get("total_revenue")
        out.append(CampaignStats(
            external_id=r["id"], name=r.get("campaign_title") or r.get("subject_line") or r["id"],
            subject=r.get("subject_line"), status="sent", sent_at=_parse_dt(r.get("send_time")),
            recipients=_int(r.get("emails_sent")),
            delivered=(_int(r.get("emails_sent")) - bounces) if (r.get("emails_sent") is not None and bounces is not None) else None,
            opens_unique=_int(opens.get("unique_opens")), clicks_unique=_int(clicks.get("unique_clicks")),
            unsubscribes=_int(r.get("unsubscribed")), bounces=bounces,
            open_rate=opens.get("open_rate"), click_rate=clicks.get("click_rate"),
            conversions=_int(eco.get("total_orders")) if eco else None,
            revenue=Decimal(str(revenue)) if revenue not in (None, "") else None,
            raw={k: r.get(k) for k in ("opens", "clicks", "bounces", "ecommerce", "list_id")}))
    return out


def mailchimp_subscribe(c: NewsletterConnection, list_id: str, subs: list[Subscriber]) -> tuple[int, list[str]]:
    ok, errors = 0, []
    for s in subs:
        h = hashlib.md5(s.email.lower().encode(), usedforsecurity=False).hexdigest()
        merge = {k: v for k, v in {"FNAME": s.first_name, "LNAME": s.last_name}.items() if v}
        body = {"email_address": s.email, "status_if_new": "subscribed"}
        if merge:
            body["merge_fields"] = merge
        try:
            # Sem `status`: um contacto que se descadastrou na plataforma continua descadastrado.
            _mc(c, "PUT", f"/lists/{list_id}/members/{h}", params={"skip_merge_validation": "true"}, json=body)
            ok += 1
        except PlatformError as e:
            if e.auth:
                raise
            errors.append(f"{s.email}: {e}")
    return ok, errors


# ---------------------------------------------------------------- Klaviyo


def _kl(c: NewsletterConnection, method: str, path: str, **kw) -> dict:
    headers = {"Authorization": f"Klaviyo-API-Key {_key(c)}", "revision": KLAVIYO_REVISION,
               "accept": "application/vnd.api+json"}
    if "json" in kw:
        headers["content-type"] = "application/vnd.api+json"
    url = path if path.startswith("https://") else f"{KLAVIYO}{path}"
    return http.request(method, url, headers=headers, **kw)


def klaviyo_lists(c: NewsletterConnection) -> list[ListInfo]:
    out, url, params = [], "/lists", {"fields[list]": "name"}
    for _ in range(50):  # 10 por página
        data = _kl(c, "GET", url, params=params)
        out += [ListInfo(x["id"], (x.get("attributes") or {}).get("name") or x["id"], None) for x in data.get("data") or []]
        nxt = (data.get("links") or {}).get("next")
        if not nxt:
            break
        url, params = nxt, None
    return out


def klaviyo_test(c: NewsletterConnection) -> str:
    _kl(c, "GET", "/lists", params={"fields[list]": "name"})
    return "Ligação OK"


KLAVIYO_STATS = ["recipients", "delivered", "opens_unique", "clicks_unique", "unsubscribe_uniques", "bounced",
                 "spam_complaints", "open_rate", "click_rate", "conversions", "conversion_value"]


def klaviyo_campaigns(c: NewsletterConnection, limit: int = 100) -> list[CampaignStats]:
    metric = (c.config or {}).get("conversion_metric_id")
    if not metric:
        raise PlatformError("Indique o ID da métrica de conversão da Klaviyo (exigido pelo relatório de campanhas).")
    body = {"data": {"type": "campaign-values-report", "attributes": {
        "statistics": KLAVIYO_STATS, "timeframe": {"key": "last_12_months"}, "conversion_metric_id": metric,
        "filter": 'equals(send_channel,"email")'}}}
    data = _kl(c, "POST", "/campaign-values-reports", json=body)
    rows = ((data.get("data") or {}).get("attributes") or {}).get("results") or []
    by_campaign: dict[str, dict] = {}
    for r in rows:
        cid = (r.get("groupings") or {}).get("campaign_id")
        if cid and cid not in by_campaign:
            by_campaign[cid] = r.get("statistics") or {}
    ids = list(by_campaign)[:limit]
    names: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        flt = "any(id,[" + ",".join(f"'{x}'" for x in chunk) + "])"
        res = _kl(c, "GET", "/campaigns", params={"filter": flt})
        for x in res.get("data") or []:
            names[x["id"]] = (x.get("attributes") or {})
    out = []
    for cid in ids:
        st = by_campaign[cid]
        attrs = names.get(cid) or {}
        definition = attrs.get("definition") or {}
        name = definition.get("name") or attrs.get("name") or cid
        rev = st.get("conversion_value")
        out.append(CampaignStats(
            external_id=cid, name=name, status="sent",
            sent_at=_parse_dt(attrs.get("send_time") or definition.get("send_time") or attrs.get("updated_at")),
            recipients=_int(st.get("recipients")), delivered=_int(st.get("delivered")),
            opens_unique=_int(st.get("opens_unique")), clicks_unique=_int(st.get("clicks_unique")),
            unsubscribes=_int(st.get("unsubscribe_uniques")), bounces=_int(st.get("bounced")),
            complaints=_int(st.get("spam_complaints")), open_rate=st.get("open_rate"), click_rate=st.get("click_rate"),
            conversions=_int(st.get("conversions")),
            revenue=Decimal(str(rev)) if rev is not None else None, raw={"statistics": st}))
    return out


def klaviyo_subscribe(c: NewsletterConnection, list_id: str, subs: list[Subscriber]) -> tuple[int, list[str]]:
    ok = 0
    for i in range(0, len(subs), 1000):
        chunk = subs[i:i + 1000]
        body = {"data": {"type": "profile-subscription-bulk-create-job", "attributes": {
            "custom_source": "DX-CRM",
            "profiles": {"data": [{"type": "profile", "attributes": {
                "email": s.email, "subscriptions": {"email": {"marketing": {"consent": "SUBSCRIBED"}}}}}
                for s in chunk]}},
            "relationships": {"list": {"data": {"type": "list", "id": list_id}}}}}
        _kl(c, "POST", "/profile-subscription-bulk-create-jobs", json=body)
        ok += len(chunk)  # tarefa assíncrona aceite (202) pela Klaviyo
    return ok, []


# ---------------------------------------------------------------- despacho

_IMPL = {
    "brevo": (brevo_test, brevo_lists, brevo_campaigns, brevo_subscribe),
    "mailchimp": (mailchimp_test, mailchimp_lists, mailchimp_campaigns, mailchimp_subscribe),
    "klaviyo": (klaviyo_test, klaviyo_lists, klaviyo_campaigns, klaviyo_subscribe),
}


def test_connection(c: NewsletterConnection) -> str:
    return _IMPL[c.provider][0](c)


def fetch_lists(c: NewsletterConnection) -> list[ListInfo]:
    return _IMPL[c.provider][1](c)


def fetch_campaigns(c: NewsletterConnection) -> list[CampaignStats]:
    return _IMPL[c.provider][2](c)


def subscribe(c: NewsletterConnection, list_id: str, subs: list[Subscriber]) -> tuple[int, list[str]]:
    return _IMPL[c.provider][3](c, list_id, subs)
