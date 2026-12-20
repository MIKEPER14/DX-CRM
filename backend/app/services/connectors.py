"""Conectores de leitura às APIs oficiais: descoberta de contas/recursos e sincronização de dados diários.

Só leitura: nenhum conector altera campanhas, orçamentos, páginas ou fichas. Versões das APIs configuráveis no `.env`.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    AnalyticsDaily,
    BusinessMetricDaily,
    BusinessReview,
    IntegrationAsset,
    IntegrationConnection,
    MarketingMetric,
    SearchConsoleDaily,
    SocialDaily,
    SyncRun,
)
from .automation_events import emit as emit_event
from .oauth import access_token

log = logging.getLogger("dx.connectors")
from .platform_http import PlatformError, request

KIND_LABELS = {
    "ga4_property": "Google Analytics 4",
    "ads_customer": "Google Ads",
    "gsc_site": "Search Console",
    "gbp_location": "Business Profile",
    "meta_ad_account": "Meta Ads",
    "fb_page": "Página do Facebook",
    "ig_account": "Instagram",
}
PROVIDER_KINDS = {
    "google": ["ga4_property", "ads_customer", "gsc_site", "gbp_location"],
    "meta": ["meta_ad_account", "fb_page", "ig_account"],
}
GBP_METRICS = [
    "BUSINESS_IMPRESSIONS_DESKTOP_MAPS", "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH",
    "BUSINESS_IMPRESSIONS_MOBILE_MAPS", "BUSINESS_IMPRESSIONS_MOBILE_SEARCH",
    "CALL_CLICKS", "WEBSITE_CLICKS", "BUSINESS_DIRECTION_REQUESTS", "BUSINESS_CONVERSATIONS",
]
STARS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}
# Ações agregadas da Meta contadas como conversões (evita somar variantes duplicadas do mesmo evento).
META_CONVERSION_ACTIONS = {"lead", "purchase"}


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _meta(path: str) -> str:
    return f"https://graph.facebook.com/{get_settings().meta_graph_version}/{path.lstrip('/')}"


def _ads(path: str) -> str:
    return f"https://googleads.googleapis.com/{get_settings().google_ads_api_version}/{path.lstrip('/')}"


def _ads_headers(token: str, login_customer_id: str | None) -> dict:
    s = get_settings()
    if not s.google_ads_developer_token:
        raise PlatformError("Falta o developer token do Google Ads (GOOGLE_ADS_DEVELOPER_TOKEN no .env).")
    h = {**_auth(token), "developer-token": s.google_ads_developer_token}
    if login_customer_id:
        h["login-customer-id"] = login_customer_id
    return h


def ads_search(token: str, customer_id: str, login_id: str | None, query: str) -> list[dict]:
    """GAQL via searchStream; devolve todas as linhas."""
    batches = request("POST", _ads(f"customers/{customer_id}/googleAds:searchStream"),
                      headers=_ads_headers(token, login_id), json={"query": query})
    rows: list[dict] = []
    for b in batches if isinstance(batches, list) else [batches]:
        rows.extend(b.get("results") or [])
    return rows


def _paged(url: str, params: dict | None = None, headers: dict | None = None, key: str = "data",
           max_pages: int = 20) -> list[dict]:
    out: list[dict] = []
    for _ in range(max_pages):
        d = request("GET", url, params=params, headers=headers)
        out.extend(d.get(key) or [])
        nxt = (d.get("paging") or {}).get("next")
        if nxt:  # Meta: URL completo da página seguinte
            url, params = nxt, None
            continue
        token = d.get("nextPageToken")
        if token:
            params = {**(params or {}), "pageToken": token}
            continue
        break
    return out


# ---------------------------------------------------------------- Descoberta


def _discover_google(token: str) -> tuple[list[dict], list[str]]:
    found: list[dict] = []
    errors: list[str] = []
    try:
        for acc in _paged("https://analyticsadmin.googleapis.com/v1beta/accountSummaries", {"pageSize": 200},
                          _auth(token), key="accountSummaries"):
            for p in acc.get("propertySummaries") or []:
                found.append({"kind": "ga4_property", "external_id": p["property"],
                              "name": p.get("displayName") or p["property"], "parent_id": acc.get("displayName")})
    except PlatformError as e:
        errors.append(f"Google Analytics: {e}")
    try:
        for site in request("GET", "https://www.googleapis.com/webmasters/v3/sites",
                            headers=_auth(token)).get("siteEntry") or []:
            if site.get("permissionLevel") != "siteUnverifiedUser":
                found.append({"kind": "gsc_site", "external_id": site["siteUrl"], "name": site["siteUrl"],
                              "parent_id": None, "settings": {"permission": site.get("permissionLevel")}})
    except PlatformError as e:
        errors.append(f"Search Console: {e}")
    try:
        accounts = _paged("https://mybusinessaccountmanagement.googleapis.com/v1/accounts", {"pageSize": 20},
                          _auth(token), key="accounts", max_pages=5)
        for a in accounts:
            for loc in _paged(f"https://mybusinessbusinessinformation.googleapis.com/v1/{a['name']}/locations",
                              {"pageSize": 100, "readMask": "name,title,storefrontAddress"}, _auth(token),
                              key="locations", max_pages=5):
                addr = (loc.get("storefrontAddress") or {}).get("locality")
                found.append({"kind": "gbp_location", "external_id": loc["name"],
                              "name": f"{loc.get('title') or loc['name']}{f' · {addr}' if addr else ''}",
                              "parent_id": a["name"], "settings": {"account": a["name"]}})
    except PlatformError as e:
        errors.append(f"Business Profile: {e}")
    if get_settings().google_ads_developer_token:
        try:
            found.extend(_discover_ads(token))
        except PlatformError as e:
            errors.append(f"Google Ads: {e}")
    else:
        errors.append("Google Ads: falta o developer token (GOOGLE_ADS_DEVELOPER_TOKEN).")
    return found, errors


def _discover_ads(token: str) -> list[dict]:
    s = get_settings()
    names = request("GET", _ads("customers:listAccessibleCustomers"),
                    headers=_ads_headers(token, None)).get("resourceNames") or []
    out: dict[str, dict] = {}
    for rn in names[:50]:
        cid = rn.split("/")[-1]
        rows = ads_search(token, cid, cid, "SELECT customer.id, customer.descriptive_name, customer.currency_code, "
                                           "customer.time_zone, customer.manager FROM customer LIMIT 1")
        if not rows:
            continue
        c = rows[0]["customer"]
        if c.get("manager"):
            if s.google_ads_login_customer_id and cid != s.google_ads_login_customer_id.replace("-", ""):
                continue  # só a MCC configurada é usada para listar contas geridas
            kids = ads_search(token, cid, cid,
                              "SELECT customer_client.id, customer_client.descriptive_name, "
                              "customer_client.currency_code, customer_client.time_zone, customer_client.manager, "
                              "customer_client.status FROM customer_client WHERE customer_client.level <= 1")
            for k in kids:
                cc = k["customerClient"]
                if cc.get("manager") or cc.get("status") not in (None, "ENABLED"):
                    continue
                out[str(cc["id"])] = {"kind": "ads_customer", "external_id": str(cc["id"]),
                                      "name": cc.get("descriptiveName") or str(cc["id"]), "parent_id": cid,
                                      "settings": {"login_customer_id": cid, "currency": cc.get("currencyCode"),
                                                   "time_zone": cc.get("timeZone")}}
        else:
            out.setdefault(cid, {"kind": "ads_customer", "external_id": cid,
                                 "name": c.get("descriptiveName") or cid, "parent_id": None,
                                 "settings": {"login_customer_id": cid, "currency": c.get("currencyCode"),
                                              "time_zone": c.get("timeZone")}})
    return list(out.values())


def _discover_meta(token: str) -> tuple[list[dict], list[str]]:
    found: list[dict] = []
    errors: list[str] = []
    try:
        for a in _paged(_meta("me/adaccounts"), {"fields": "id,name,account_id,currency,timezone_name,account_status",
                                                 "limit": 100, "access_token": token}):
            found.append({"kind": "meta_ad_account", "external_id": a["id"], "name": a.get("name") or a["id"],
                          "parent_id": None, "settings": {"currency": a.get("currency"),
                                                          "time_zone": a.get("timezone_name"),
                                                          "account_status": a.get("account_status")}})
    except PlatformError as e:
        errors.append(f"Meta Ads: {e}")
    try:
        fields = "id,name,followers_count,fan_count,instagram_business_account{id,username,followers_count}"
        for p in _paged(_meta("me/accounts"), {"fields": fields, "limit": 100, "access_token": token}):
            found.append({"kind": "fb_page", "external_id": p["id"], "name": p.get("name") or p["id"],
                          "parent_id": None, "settings": {}})
            ig = p.get("instagram_business_account")
            if ig:
                found.append({"kind": "ig_account", "external_id": ig["id"],
                              "name": f"@{ig.get('username') or ig['id']}", "parent_id": p["id"], "settings": {}})
    except PlatformError as e:
        errors.append(f"Páginas e Instagram: {e}")
    return found, errors


def discover(db: Session, conn: IntegrationConnection) -> tuple[int, list[str]]:
    """Lista os recursos da conta e guarda-os (novos ficam desativados até o administrador os escolher)."""
    token = access_token(db, conn)
    if conn.provider == "google":
        found, errors = _discover_google(token)
    elif conn.provider == "meta":
        found, errors = _discover_meta(token)
    else:
        return 0, []
    n = 0
    for f in found:
        a = db.scalar(select(IntegrationAsset).where(IntegrationAsset.tenant_id == conn.tenant_id,
                                                     IntegrationAsset.kind == f["kind"],
                                                     IntegrationAsset.external_id == f["external_id"]))
        if a is None:
            a = IntegrationAsset(tenant_id=conn.tenant_id, connection_id=conn.id, kind=f["kind"],
                                 external_id=f["external_id"], enabled=False)
            db.add(a)
            n += 1
        a.connection_id = conn.id
        a.name = f["name"][:300]
        a.parent_id = f.get("parent_id")
        a.settings = {**(a.settings or {}), **(f.get("settings") or {})}
    db.flush()
    return n, errors


# ---------------------------------------------------------------- Sincronização


def _upsert(db: Session, model, rows: list[dict], keys: list[str], update: list[str]) -> int:
    if not rows:
        return 0
    for i in range(0, len(rows), 500):
        chunk = rows[i:i + 500]
        stmt = insert(model).values(chunk)
        stmt = stmt.on_conflict_do_update(index_elements=keys, set_={k: getattr(stmt.excluded, k) for k in update})
        db.execute(stmt)
    return len(rows)


def _ymd(s: str) -> date:
    return date(int(s[:4]), int(s[4:6]), int(s[6:8])) if "-" not in s else date.fromisoformat(s[:10])


def sync_ga4(db: Session, a: IntegrationAsset, token: str, start: date, end: date) -> int:
    body = {"dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
            "dimensions": [{"name": "date"}, {"name": "sessionDefaultChannelGroup"}],
            "metrics": [{"name": m} for m in ("sessions", "totalUsers", "newUsers", "engagedSessions", "keyEvents",
                                              "totalRevenue")],
            "limit": 100000}
    d = request("POST", f"https://analyticsdata.googleapis.com/v1beta/{a.external_id}:runReport",
                headers=_auth(token), json=body)
    rows = []
    for r in d.get("rows") or []:
        dims = [x.get("value") for x in r.get("dimensionValues") or []]
        mv = [x.get("value") or "0" for x in r.get("metricValues") or []]
        rows.append({"id": uuid.uuid4(), "tenant_id": a.tenant_id, "asset_id": a.id, "day": _ymd(dims[0]),
                     "channel": (dims[1] or "(sem canal)")[:80], "sessions": int(float(mv[0])),
                     "users": int(float(mv[1])), "new_users": int(float(mv[2])),
                     "engaged_sessions": int(float(mv[3])), "key_events": float(mv[4]),
                     "revenue": Decimal(mv[5]).quantize(Decimal("0.01"))})
    return _upsert(db, AnalyticsDaily, rows, ["asset_id", "day", "channel"],
                   ["sessions", "users", "new_users", "engaged_sessions", "key_events", "revenue"])


def sync_ads(db: Session, a: IntegrationAsset, token: str, start: date, end: date) -> int:
    q = ("SELECT segments.date, campaign.id, campaign.name, metrics.cost_micros, metrics.impressions, "
         "metrics.clicks, metrics.conversions, metrics.conversions_value FROM campaign "
         f"WHERE segments.date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'")
    out = []
    for r in ads_search(token, a.external_id, (a.settings or {}).get("login_customer_id"), q):
        m, c = r.get("metrics") or {}, r.get("campaign") or {}
        out.append({"id": uuid.uuid4(), "tenant_id": a.tenant_id, "day": _ymd(r["segments"]["date"]),
                    "platform": "google_ads", "account_id": a.external_id, "campaign_id": str(c.get("id") or ""),
                    "campaign": (c.get("name") or str(c.get("id")))[:200], "asset_id": a.id,
                    "spend": (Decimal(int(m.get("costMicros") or 0)) / Decimal(1_000_000)).quantize(Decimal("0.01")),
                    "impressions": int(m.get("impressions") or 0), "clicks": int(m.get("clicks") or 0),
                    "conversions": float(m.get("conversions") or 0),
                    "conversion_value": Decimal(str(m.get("conversionsValue") or 0)).quantize(Decimal("0.01")),
                    "is_demo": False})
    return _upsert(db, MarketingMetric, out, ["tenant_id", "day", "platform", "account_id", "campaign"],
                   ["spend", "impressions", "clicks", "conversions", "conversion_value", "campaign_id", "asset_id"])


def sync_meta_ads(db: Session, a: IntegrationAsset, token: str, start: date, end: date) -> int:
    params = {"level": "campaign", "time_increment": 1, "limit": 500, "access_token": token,
              "fields": "campaign_id,campaign_name,spend,impressions,clicks,actions,action_values",
              "time_range": json.dumps({"since": start.isoformat(), "until": end.isoformat()})}
    out = []
    for r in _paged(_meta(f"{a.external_id}/insights"), params, max_pages=50):
        conv = sum(float(x.get("value") or 0) for x in r.get("actions") or []
                   if x.get("action_type") in META_CONVERSION_ACTIONS)
        val = sum(float(x.get("value") or 0) for x in r.get("action_values") or []
                  if x.get("action_type") == "purchase")
        out.append({"id": uuid.uuid4(), "tenant_id": a.tenant_id, "day": date.fromisoformat(r["date_start"]),
                    "platform": "meta_ads", "account_id": a.external_id.replace("act_", ""),
                    "campaign_id": r.get("campaign_id"), "campaign": (r.get("campaign_name") or "—")[:200],
                    "asset_id": a.id, "spend": Decimal(str(r.get("spend") or 0)).quantize(Decimal("0.01")),
                    "impressions": int(r.get("impressions") or 0), "clicks": int(r.get("clicks") or 0),
                    "conversions": conv, "conversion_value": Decimal(str(val)).quantize(Decimal("0.01")),
                    "is_demo": False})
    return _upsert(db, MarketingMetric, out, ["tenant_id", "day", "platform", "account_id", "campaign"],
                   ["spend", "impressions", "clicks", "conversions", "conversion_value", "campaign_id", "asset_id"])


def sync_gsc(db: Session, a: IntegrationAsset, token: str, start: date, end: date) -> int:
    url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(a.external_id, safe='')}/searchAnalytics/query"
    base = {"startDate": start.isoformat(), "endDate": end.isoformat()}
    rows = []
    for r in request("POST", url, headers=_auth(token), json={**base, "dimensions": ["date"],
                                                               "rowLimit": 1000}).get("rows") or []:
        rows.append(("", r))
    for r in request("POST", url, headers=_auth(token), json={**base, "dimensions": ["date", "query"],
                                                               "rowLimit": 5000}).get("rows") or []:
        rows.append((r["keys"][1], r))
    out = [{"id": uuid.uuid4(), "tenant_id": a.tenant_id, "asset_id": a.id, "day": date.fromisoformat(r["keys"][0]),
            "query": q[:500], "clicks": int(r.get("clicks") or 0), "impressions": int(r.get("impressions") or 0),
            "position": float(r.get("position") or 0)} for q, r in rows]
    return _upsert(db, SearchConsoleDaily, out, ["asset_id", "day", "query"], ["clicks", "impressions", "position"])


def sync_gbp(db: Session, a: IntegrationAsset, token: str, start: date, end: date) -> int:
    params: list[tuple[str, str | int]] = [("dailyMetrics", m) for m in GBP_METRICS]
    for prefix, d in (("dailyRange.startDate", start), ("dailyRange.endDate", end)):
        params += [(f"{prefix}.year", d.year), (f"{prefix}.month", d.month), (f"{prefix}.day", d.day)]
    data = request("GET", f"https://businessprofileperformance.googleapis.com/v1/{a.external_id}"
                          ":fetchMultiDailyMetricsTimeSeries", headers=_auth(token), params=params)
    out = []
    for multi in data.get("multiDailyMetricTimeSeries") or []:
        for series in multi.get("dailyMetricTimeSeries") or []:
            metric = series.get("dailyMetric")
            for dv in (series.get("timeSeries") or {}).get("datedValues") or []:
                dd = dv.get("date") or {}
                out.append({"id": uuid.uuid4(), "tenant_id": a.tenant_id, "asset_id": a.id,
                            "day": date(dd["year"], dd["month"], dd["day"]), "metric": metric,
                            "value": int(dv.get("value") or 0)})
    n = _upsert(db, BusinessMetricDaily, out, ["asset_id", "day", "metric"], ["value"])
    # Avaliações (só leitura). Localizações não verificadas devolvem lista vazia.
    reviews = _paged(f"https://businessprofilereviews.googleapis.com/v1alpha/{a.external_id}/reviews",
                     {"pageSize": 50}, _auth(token), key="reviews", max_pages=10)
    rv = []
    for r in reviews:
        reply = r.get("reviewReply") or {}
        rv.append({"id": uuid.uuid4(), "tenant_id": a.tenant_id, "asset_id": a.id,
                   "review_id": (r.get("reviewId") or r.get("name"))[:300],
                   "rating": STARS.get(str(r.get("starRating")), 0), "comment": r.get("comment"),
                   "reviewer": ((r.get("reviewer") or {}).get("displayName") or "")[:200] or None,
                   "reply": reply.get("comment"), "created_at_ext": _ts(r.get("createTime")),
                   "updated_at_ext": _ts(r.get("updateTime"))})
    known = set(db.scalars(select(BusinessReview.review_id).where(BusinessReview.asset_id == a.id)))
    n += _upsert(db, BusinessReview, rv, ["asset_id", "review_id"],
                 ["rating", "comment", "reviewer", "reply", "updated_at_ext"])
    # Gatilho «Nova avaliação Google» só para avaliações novas e recentes (não para o histórico da 1.ª sincronização).
    recent = datetime.now(UTC) - timedelta(days=7)
    for r in rv:
        if r["review_id"] not in known and r["created_at_ext"] and r["created_at_ext"] >= recent:
            emit_event(db, a.tenant_id, "review.created", data={
                "rating": r["rating"], "comment": (r["comment"] or "")[:1000], "reviewer": r["reviewer"],
                "location": a.name, "review_id": r["review_id"]})
    return n


def _ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None


def sync_social(db: Session, a: IntegrationAsset, token: str, start: date, end: date) -> int:  # noqa: ARG001
    fields = "followers_count,fan_count" if a.kind == "fb_page" else "followers_count"
    d = request("GET", _meta(a.external_id), params={"fields": fields, "access_token": token})
    followers = int(d.get("followers_count") or d.get("fan_count") or 0)
    return _upsert(db, SocialDaily, [{"id": uuid.uuid4(), "tenant_id": a.tenant_id, "asset_id": a.id,
                                      "day": datetime.now(UTC).date(), "followers": followers}],
                   ["asset_id", "day"], ["followers"])


SYNC: dict[str, Callable[[Session, IntegrationAsset, str, date, date], int]] = {
    "ga4_property": sync_ga4,
    "ads_customer": sync_ads,
    "meta_ad_account": sync_meta_ads,
    "gsc_site": sync_gsc,
    "gbp_location": sync_gbp,
    "fb_page": sync_social,
    "ig_account": sync_social,
}


def sync_asset(db: Session, a: IntegrationAsset, trigger: str = "manual", days: int | None = None) -> SyncRun:
    """Sincroniza um recurso; regista o resultado em sync_runs e no próprio recurso. Nunca lança PlatformError."""
    days = days or get_settings().sync_days
    end = datetime.now(UTC).date()
    # O Search Console só tem dados finais com cerca de 2-3 dias de atraso; os restantes incluem o dia de hoje.
    start = end - timedelta(days=days)
    run = SyncRun(tenant_id=a.tenant_id, asset_id=a.id, kind=a.kind, trigger=trigger, status="running")
    db.add(run)
    db.flush()
    conn = db.get(IntegrationConnection, a.connection_id)
    try:
        token = access_token(db, conn)  # fora do savepoint: uma renovação ou erro de autorização fica registado
        with db.begin_nested():
            run.rows = SYNC[a.kind](db, a, token, start, end)
        run.status, a.last_status, a.last_error = "ok", "ok", None
    except PlatformError as e:
        run.status, run.error = "error", str(e)[:500]
        a.last_status, a.last_error = "error", str(e)[:500]
        if e.auth and conn:
            conn.status, conn.last_error = "error", str(e)[:500]
    except (KeyError, ValueError, TypeError, IndexError) as e:  # resposta num formato inesperado
        log.exception("Resposta inesperada ao sincronizar %s", a.kind)
        msg = f"Resposta inesperada da plataforma ({e.__class__.__name__}). Ver os registos do servidor."
        run.status, run.error, a.last_status, a.last_error = "error", msg, "error", msg
    run.finished_at = datetime.now(UTC)
    a.last_sync_at = run.finished_at
    db.flush()
    return run
