"""Dados de marketing sincronizados das plataformas (GA4, Google Ads, Meta, Search Console, Business Profile).

Os valores vêm das APIs oficiais; os dados de demonstração (is_demo) só existem para as campanhas demo e são
sempre assinalados. Sem ligação, as respostas indicam `connected: false` em vez de inventar números.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from ..deps import Ctx, get_ctx
from ..models import (
    AnalyticsDaily,
    BusinessMetricDaily,
    BusinessReview,
    IntegrationAsset,
    Lead,
    MarketingMetric,
    SearchConsoleDaily,
    SocialDaily,
)
from ..services.metrics import cpc, cpl, ctr, roas, safe_div

router = APIRouter(prefix="/marketing", tags=["Marketing digital"])

PLATFORMS = {"google_ads": "Google Ads", "meta_ads": "Meta Ads"}
GBP_LABELS = {
    "BUSINESS_IMPRESSIONS_DESKTOP_MAPS": "Visualizações no Maps (computador)",
    "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH": "Visualizações na Pesquisa (computador)",
    "BUSINESS_IMPRESSIONS_MOBILE_MAPS": "Visualizações no Maps (telemóvel)",
    "BUSINESS_IMPRESSIONS_MOBILE_SEARCH": "Visualizações na Pesquisa (telemóvel)",
    "CALL_CLICKS": "Chamadas",
    "WEBSITE_CLICKS": "Cliques no website",
    "BUSINESS_DIRECTION_REQUESTS": "Pedidos de direções",
    "BUSINESS_CONVERSATIONS": "Conversas",
}


def _range(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    end = date_to or date.today()
    start = date_from or end - timedelta(days=29)
    if start > end:
        raise HTTPException(422, "A data inicial é posterior à data final.")
    if (end - start).days > 731:
        raise HTTPException(422, "Período máximo: 2 anos.")
    return start, end


def _tenant(ctx: Ctx, q, col):
    return q.where(col == ctx.active_tenant_id) if ctx.active_tenant_id else q


def _assets(ctx: Ctx, kinds: list[str]) -> list[IntegrationAsset]:
    """Recursos escolhidos pelo administrador (ativos) para esta empresa."""
    q = _tenant(ctx, select(IntegrationAsset).where(IntegrationAsset.kind.in_(kinds), IntegrationAsset.enabled.is_(True)),
                IntegrationAsset.tenant_id)
    return list(ctx.db.scalars(q.order_by(IntegrationAsset.name)))


def _asset_list(assets: list[IntegrationAsset]) -> list[dict]:
    return [{"id": str(a.id), "name": a.name, "enabled": a.enabled,
             "last_sync_at": a.last_sync_at.isoformat() if a.last_sync_at else None,
             "last_status": a.last_status, "last_error": a.last_error} for a in assets]


@router.get("/ads")
def ads(platform: str | None = Query(None, pattern="^(google_ads|meta_ads)$"), date_from: date | None = None,
        date_to: date | None = None, ctx: Ctx = Depends(get_ctx)):
    start, end = _range(date_from, date_to)
    kinds = {"google_ads": ["ads_customer"], "meta_ads": ["meta_ad_account"]}.get(platform or "",
                                                                                 ["ads_customer", "meta_ad_account"])
    base = select(MarketingMetric).where(MarketingMetric.day.between(start, end))
    base = _tenant(ctx, base, MarketingMetric.tenant_id)
    if platform:
        base = base.where(MarketingMetric.platform == platform)
    sub = base.subquery()
    sums = (func.sum(sub.c.spend), func.sum(sub.c.impressions), func.sum(sub.c.clicks), func.sum(sub.c.conversions),
            func.sum(sub.c.conversion_value))

    def pack(spend, imp, clk, conv, val, **extra):
        spend, imp, clk, conv, val = float(spend or 0), int(imp or 0), int(clk or 0), float(conv or 0), float(val or 0)
        return {**extra, "spend": round(spend, 2), "impressions": imp, "clicks": clk, "conversions": round(conv, 2),
                "conversion_value": round(val, 2), "ctr": ctr(clk, imp), "cpc": cpc(spend, clk),
                "cost_per_conversion": safe_div(spend, conv), "roas": roas(val, spend)}

    total = ctx.db.execute(select(*sums, func.bool_or(sub.c.is_demo))).one()
    daily = ctx.db.execute(select(sub.c.day, *sums).group_by(sub.c.day).order_by(sub.c.day)).all()
    camps = ctx.db.execute(select(sub.c.platform, sub.c.campaign, *sums, func.bool_or(sub.c.is_demo))
                           .group_by(sub.c.platform, sub.c.campaign).order_by(func.sum(sub.c.spend).desc())
                           .limit(200)).all()
    # Leads do CRM no mesmo período e origem (para CPL real, não o declarado pela plataforma).
    src = {"google_ads": ["google_ads"], "meta_ads": ["meta_ads"]}.get(platform or "", ["google_ads", "meta_ads"])
    lq = _tenant(ctx, select(func.count()).select_from(Lead).where(
        Lead.source.in_(src), func.date(Lead.received_at).between(start, end)), Lead.tenant_id)
    crm_leads = ctx.db.scalar(lq) or 0
    t = pack(*total[:5], has_demo=bool(total[5]), crm_leads=crm_leads)
    t["cpl_crm"] = cpl(t["spend"], crm_leads)
    return {"connected": bool(_assets(ctx, kinds)), "assets": _asset_list(_assets(ctx, kinds)),
            "start": start.isoformat(), "end": end.isoformat(), "total": t,
            "daily": [pack(*r[1:], day=r[0].isoformat()) for r in daily],
            "campaigns": [pack(*r[2:7], platform=r[0], platform_label=PLATFORMS.get(r[0], r[0]), campaign=r[1],
                               is_demo=bool(r[7])) for r in camps]}


@router.get("/ga4")
def ga4(asset_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
        ctx: Ctx = Depends(get_ctx)):
    start, end = _range(date_from, date_to)
    assets = _assets(ctx, ["ga4_property"])
    q = _tenant(ctx, select(AnalyticsDaily).where(AnalyticsDaily.day.between(start, end)), AnalyticsDaily.tenant_id)
    if asset_id:
        q = q.where(AnalyticsDaily.asset_id == asset_id)
    sub = q.subquery()
    sums = (func.sum(sub.c.sessions), func.sum(sub.c.users), func.sum(sub.c.new_users),
            func.sum(sub.c.engaged_sessions), func.sum(sub.c.key_events), func.sum(sub.c.revenue))

    def pack(s, u, n, e, k, r, **extra):
        s, e = int(s or 0), int(e or 0)
        return {**extra, "sessions": s, "users": int(u or 0), "new_users": int(n or 0), "engaged_sessions": e,
                "engagement_rate": safe_div(e, s), "key_events": round(float(k or 0), 2),
                "revenue": round(float(r or 0), 2)}

    total = ctx.db.execute(select(*sums)).one()
    daily = ctx.db.execute(select(sub.c.day, *sums).group_by(sub.c.day).order_by(sub.c.day)).all()
    channels = ctx.db.execute(select(sub.c.channel, *sums).group_by(sub.c.channel)
                              .order_by(func.sum(sub.c.sessions).desc())).all()
    return {"connected": bool(assets), "assets": _asset_list(assets), "start": start.isoformat(),
            "end": end.isoformat(), "total": pack(*total),
            "daily": [pack(*r[1:], day=r[0].isoformat()) for r in daily],
            "channels": [pack(*r[1:], channel=r[0]) for r in channels]}


@router.get("/search-console")
def search_console(asset_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                   ctx: Ctx = Depends(get_ctx)):
    start, end = _range(date_from, date_to)
    assets = _assets(ctx, ["gsc_site"])
    q = _tenant(ctx, select(SearchConsoleDaily).where(SearchConsoleDaily.day.between(start, end)),
                SearchConsoleDaily.tenant_id)
    if asset_id:
        q = q.where(SearchConsoleDaily.asset_id == asset_id)
    sub = q.subquery()
    totals_q = select(sub.c.day, func.sum(sub.c.clicks), func.sum(sub.c.impressions),
                      func.sum(sub.c.position * sub.c.impressions)).where(sub.c.query == "")
    daily = ctx.db.execute(totals_q.group_by(sub.c.day).order_by(sub.c.day)).all()
    clicks = sum(int(r[1] or 0) for r in daily)
    imps = sum(int(r[2] or 0) for r in daily)
    wpos = sum(float(r[3] or 0) for r in daily)
    queries = ctx.db.execute(
        select(sub.c.query, func.sum(sub.c.clicks), func.sum(sub.c.impressions),
               func.sum(sub.c.position * sub.c.impressions)).where(sub.c.query != "")
        .group_by(sub.c.query).order_by(func.sum(sub.c.clicks).desc(), func.sum(sub.c.impressions).desc())
        .limit(100)).all()
    return {"connected": bool(assets), "assets": _asset_list(assets), "start": start.isoformat(),
            "end": end.isoformat(),
            "total": {"clicks": clicks, "impressions": imps, "ctr": ctr(clicks, imps),
                      "position": safe_div(wpos, imps)},
            "daily": [{"day": r[0].isoformat(), "clicks": int(r[1] or 0), "impressions": int(r[2] or 0),
                       "position": safe_div(float(r[3] or 0), int(r[2] or 0))} for r in daily],
            "queries": [{"query": r[0], "clicks": int(r[1] or 0), "impressions": int(r[2] or 0),
                         "ctr": ctr(int(r[1] or 0), int(r[2] or 0)),
                         "position": safe_div(float(r[3] or 0), int(r[2] or 0))} for r in queries]}


@router.get("/business-profile")
def business_profile(asset_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                     ctx: Ctx = Depends(get_ctx)):
    start, end = _range(date_from, date_to)
    assets = _assets(ctx, ["gbp_location"])
    q = _tenant(ctx, select(BusinessMetricDaily).where(BusinessMetricDaily.day.between(start, end)),
                BusinessMetricDaily.tenant_id)
    rq = _tenant(ctx, select(BusinessReview), BusinessReview.tenant_id)
    if asset_id:
        q = q.where(BusinessMetricDaily.asset_id == asset_id)
        rq = rq.where(BusinessReview.asset_id == asset_id)
    sub = q.subquery()
    by_metric = dict(ctx.db.execute(select(sub.c.metric, func.sum(sub.c.value)).group_by(sub.c.metric)).all())
    daily = ctx.db.execute(select(sub.c.day, sub.c.metric, func.sum(sub.c.value))
                           .group_by(sub.c.day, sub.c.metric).order_by(sub.c.day)).all()
    days: dict[str, dict] = {}
    for d, m, v in daily:
        days.setdefault(d.isoformat(), {"day": d.isoformat()})[m] = int(v or 0)
    rsub = rq.subquery()
    avg, count = ctx.db.execute(select(func.avg(rsub.c.rating), func.count())).one()
    reviews = ctx.db.scalars(rq.order_by(BusinessReview.created_at_ext.desc().nullslast()).limit(50)).all()
    names = {str(a.id): a.name for a in assets}
    return {"connected": bool(assets), "assets": _asset_list(assets), "start": start.isoformat(),
            "end": end.isoformat(), "labels": GBP_LABELS,
            "totals": {k: int(by_metric.get(k) or 0) for k in GBP_LABELS},
            "daily": list(days.values()),
            "reviews_summary": {"average": round(float(avg), 2) if avg else None, "count": int(count or 0)},
            "reviews": [{"id": str(r.id), "location": names.get(str(r.asset_id)), "rating": r.rating,
                         "comment": r.comment, "reviewer": r.reviewer, "reply": r.reply,
                         "created_at": r.created_at_ext.isoformat() if r.created_at_ext else None} for r in reviews]}


@router.get("/social")
def social(ctx: Ctx = Depends(get_ctx)):
    assets = _assets(ctx, ["fb_page", "ig_account"])
    out = []
    for a in assets:
        rows = ctx.db.execute(select(SocialDaily.day, SocialDaily.followers).where(SocialDaily.asset_id == a.id)
                              .order_by(SocialDaily.day.desc()).limit(90)).all()
        out.append({**_asset_list([a])[0], "kind": a.kind, "followers": rows[0][1] if rows else None,
                    "history": [{"day": d.isoformat(), "followers": f} for d, f in reversed(rows)]})
    return {"connected": bool(assets), "accounts": out}


@router.get("/overview")
def overview(date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(get_ctx)):
    start, end = _range(date_from, date_to)
    a = ads(None, start, end, ctx)
    g = ga4(None, start, end, ctx)
    s = search_console(None, start, end, ctx)
    b = business_profile(None, start, end, ctx)
    by_platform = ctx.db.execute(_tenant(ctx, select(
        MarketingMetric.platform, func.sum(MarketingMetric.spend), func.sum(MarketingMetric.clicks),
        func.sum(MarketingMetric.conversions), func.bool_or(MarketingMetric.is_demo)).where(
        MarketingMetric.day.between(start, end)), MarketingMetric.tenant_id).group_by(MarketingMetric.platform)).all()
    leads_by_source = ctx.db.execute(_tenant(ctx, select(Lead.source, func.count()).where(
        func.date(Lead.received_at).between(start, end)), Lead.tenant_id).group_by(Lead.source)
        .order_by(func.count().desc())).all()
    return {"start": start.isoformat(), "end": end.isoformat(),
            "ads": {"connected": a["connected"], "total": a["total"],
                    "by_platform": [{"platform": p, "platform_label": PLATFORMS.get(p, p), "spend": float(sp or 0),
                                     "clicks": int(c or 0), "conversions": float(cv or 0), "is_demo": bool(d)}
                                    for p, sp, c, cv, d in by_platform]},
            "ga4": {"connected": g["connected"], "total": g["total"], "channels": g["channels"][:8]},
            "search_console": {"connected": s["connected"], "total": s["total"]},
            "business_profile": {"connected": b["connected"], "totals": b["totals"],
                                 "reviews_summary": b["reviews_summary"]},
            "leads_by_source": [{"source": src, "count": n} for src, n in leads_by_source]}
