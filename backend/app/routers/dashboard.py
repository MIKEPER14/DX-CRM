"""Dashboard: indicadores comerciais e de marketing, gráficos e layouts personalizados."""
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, or_, select

from ..config import get_settings
from ..deps import Ctx, get_ctx
from ..models import (
    Activity,
    Dashboard,
    Lead,
    LeadStatus,
    MarketingMetric,
    Meeting,
    Opportunity,
    OppStatus,
    Pipeline,
    Role,
    Stage,
    Task,
    User,
)
from ..services import metrics as m
from ..services.access import can_use_pipeline, filter_opportunities, filter_pipelines

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

PAID_SOURCES = ("google_ads", "meta_ads", "linkedin_ads")


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _bounds(d_from: date, d_to: date) -> tuple[datetime, datetime]:
    tz = _tz()
    return datetime.combine(d_from, time.min, tz), datetime.combine(d_to + timedelta(days=1), time.min, tz)


def _local_day(col):
    return cast(func.timezone(get_settings().timezone, col), Date)


class Filters:
    def __init__(self, ctx: Ctx, source, campaign, owner_id, pipeline_id, platform, status=None):
        self.ctx = ctx
        self.status = status
        self.source = source
        self.campaign = campaign
        self.owner_id = uuid.UUID(owner_id) if owner_id else None
        self.pipeline_id = pipeline_id
        self.platform = platform

    def leads(self, q):
        if self.ctx.active_tenant_id:
            q = q.where(Lead.tenant_id == self.ctx.active_tenant_id)
        if self.ctx.user.role == Role.sales:
            q = q.where(or_(Lead.owner_id == self.ctx.user.id, Lead.owner_id.is_(None)))
        if self.source:
            q = q.where(Lead.source == self.source)
        if self.campaign:
            q = q.where(Lead.campaign == self.campaign)
        if self.owner_id:
            q = q.where(Lead.owner_id == self.owner_id)
        if self.status:
            q = q.where(Lead.status == self.status)
        return q

    def opps(self, q):
        if self.ctx.active_tenant_id:
            q = q.where(Opportunity.tenant_id == self.ctx.active_tenant_id)
        if self.ctx.user.role == Role.sales:
            q = q.where(or_(Opportunity.owner_id == self.ctx.user.id, Opportunity.owner_id.is_(None)))
        if self.source:
            q = q.where(Opportunity.source == self.source)
        if self.campaign:
            q = q.where(Opportunity.campaign == self.campaign)
        if self.owner_id:
            q = q.where(Opportunity.owner_id == self.owner_id)
        if self.pipeline_id:
            q = q.where(Opportunity.pipeline_id == self.pipeline_id)
        return filter_opportunities(self.ctx, q)

    def meetings(self, q):
        if self.ctx.active_tenant_id:
            q = q.where(Meeting.tenant_id == self.ctx.active_tenant_id)
        if self.ctx.user.role == Role.sales:
            q = q.where(or_(Meeting.owner_id == self.ctx.user.id, Meeting.owner_id.is_(None),
                            Meeting.created_by == self.ctx.user.id))
        if self.owner_id:
            q = q.where(Meeting.owner_id == self.owner_id)
        return q

    def tasks(self, q):
        if self.ctx.active_tenant_id:
            q = q.where(Task.tenant_id == self.ctx.active_tenant_id)
        if self.ctx.user.role == Role.sales:
            q = q.where(or_(Task.owner_id == self.ctx.user.id, Task.owner_id.is_(None),
                            Task.created_by == self.ctx.user.id))
        if self.owner_id:
            q = q.where(Task.owner_id == self.owner_id)
        return q

    def mkt(self, q):
        if self.ctx.active_tenant_id:
            q = q.where(MarketingMetric.tenant_id == self.ctx.active_tenant_id)
        if self.platform:
            q = q.where(MarketingMetric.platform == self.platform)
        if self.campaign:
            q = q.where(MarketingMetric.campaign == self.campaign)
        return q


def _kpis(f: Filters, start: datetime, end: datetime) -> dict:
    db = f.ctx.db
    lead_period = f.leads(select(Lead).where(Lead.received_at >= start, Lead.received_at < end)).subquery()
    row = db.execute(
        select(
            func.count(),
            func.count().filter(lead_period.c.status == LeadStatus.nova),
            func.count().filter(lead_period.c.status != LeadStatus.nova),
            func.count().filter(lead_period.c.status.in_([LeadStatus.qualificada, LeadStatus.convertida])),
            func.count().filter(lead_period.c.status == LeadStatus.perdida),
            func.avg(func.extract("epoch", lead_period.c.first_contacted_at - lead_period.c.received_at)),
            func.count().filter(lead_period.c.source.in_(PAID_SOURCES)),
        ).select_from(lead_period)
    ).one()
    new_leads, to_contact, contacted, qualified, lost_leads, resp_secs, paid_leads = row
    total_leads = db.scalar(select(func.count()).select_from(f.leads(select(Lead)).subquery()))

    closed = f.opps(select(Opportunity).where(Opportunity.closed_at >= start, Opportunity.closed_at < end)).subquery()
    won, lost, revenue, won_paid, revenue_paid = db.execute(
        select(
            func.count().filter(closed.c.status == OppStatus.won),
            func.count().filter(closed.c.status == OppStatus.lost),
            func.coalesce(func.sum(closed.c.value).filter(closed.c.status == OppStatus.won), 0),
            func.count().filter(closed.c.status == OppStatus.won, closed.c.source.in_(PAID_SOURCES)),
            func.coalesce(
                func.sum(closed.c.value).filter(closed.c.status == OppStatus.won, closed.c.source.in_(PAID_SOURCES)), 0
            ),
        ).select_from(closed)
    ).one()

    open_q = f.opps(
        select(Opportunity.value, Stage.probability)
        .join(Stage, Stage.id == Opportunity.stage_id)
        .where(Opportunity.status == OppStatus.open)
    ).subquery()
    pipeline_value, forecast = db.execute(
        select(
            func.coalesce(func.sum(open_q.c.value), 0),
            func.coalesce(func.sum(open_q.c.value * open_q.c.probability / 100.0), 0),
        )
    ).one()

    def milestone_count(ms: str) -> int:
        q = (
            select(func.count(func.distinct(Activity.opportunity_id)))
            .join(Opportunity, Opportunity.id == Activity.opportunity_id)
            .where(
                Activity.type == "stage_changed",
                Activity.data["to_milestone"].astext == ms,
                Activity.created_at >= start,
                Activity.created_at < end,
            )
        )
        return db.scalar(f.opps(q)) or 0

    mk = db.execute(
        f.mkt(
            select(
                func.count(),
                func.coalesce(func.sum(MarketingMetric.spend), 0),
                func.coalesce(func.sum(MarketingMetric.impressions), 0),
                func.coalesce(func.sum(MarketingMetric.clicks), 0),
                func.coalesce(func.sum(MarketingMetric.conversions), 0),
                func.coalesce(func.sum(MarketingMetric.conversion_value), 0),
            ).where(MarketingMetric.day >= start.date(), MarketingMetric.day < end.date())
        )
    ).one()
    rows, spend, impressions, clicks, conv, conv_value = mk

    out = {
        "total_leads": total_leads,
        "new_leads": new_leads,
        "contacted_leads": contacted,
        "to_contact_leads": to_contact,
        "qualified_leads": qualified,
        "lost_leads": lost_leads,
        "meetings": db.scalar(f.meetings(select(func.count(Meeting.id)).where(
            Meeting.created_at >= start, Meeting.created_at < end, Meeting.status != "cancelada"))) or 0,
        "meetings_held": db.scalar(f.meetings(select(func.count(Meeting.id)).where(
            Meeting.starts_at >= start, Meeting.starts_at < end, Meeting.status == "realizada"))) or 0,
        "proposals": milestone_count("proposal"),
        "won_deals": won,
        "lost_deals": lost,
        "conversion_rate": m.conversion_rate(won, won + lost),
        "avg_response_hours": round(resp_secs / 3600, 1) if resp_secs is not None else None,
        "avg_deal_value": m.safe_div(revenue, won),
        "revenue": float(revenue),
        "pipeline_value": float(pipeline_value),
        "forecast": round(float(forecast), 2),
        "tasks_overdue": db.scalar(f.tasks(select(func.count(Task.id)).where(
            Task.status == "pendente", Task.due_at < datetime.now(_tz())))) or 0,
    }
    if rows:
        out["marketing"] = {
            "spend": float(spend),
            "impressions": int(impressions),
            "clicks": int(clicks),
            "ctr": m.ctr(clicks, impressions),
            "cpc": m.cpc(spend, clicks),
            "cpm": m.cpm(spend, impressions),
            "platform_conversions": float(conv),
            "platform_conversion_value": float(conv_value),
            "platform_roas": m.roas(conv_value, spend),
            "crm_paid_leads": paid_leads,
            "cpl": m.cpl(spend, paid_leads),
            "crm_paid_won": won_paid,
            "cpa": m.cpa(spend, won_paid),
            "attributed_revenue": float(revenue_paid),
            "roas": m.roas(revenue_paid, spend),
            "cac": m.cac(spend, won),
        }
    else:
        out["marketing"] = None
    return out


def _deltas(cur: dict, prev: dict) -> dict:
    d = {}
    for k, v in cur.items():
        if isinstance(v, (int, float)) and isinstance(prev.get(k), (int, float)):
            d[k] = m.delta_pct(v, prev[k])
    if cur.get("marketing") and prev.get("marketing"):
        d["marketing"] = _deltas(cur["marketing"], prev["marketing"])
    return d


@router.get("/summary")
def summary(
    date_from: date,
    date_to: date,
    compare: str = Query("previous", pattern="^(previous|yoy|custom|none)$"),
    source: str | None = None,
    campaign: str | None = None,
    owner_id: str | None = None,
    pipeline_id: uuid.UUID | None = None,
    platform: str | None = None,
    status: LeadStatus | None = None,
    compare_from: date | None = None,
    compare_to: date | None = None,
    ctx: Ctx = Depends(get_ctx),
):
    return build_summary(ctx, date_from, date_to, compare, Filters(ctx, source, campaign, owner_id, pipeline_id,
                                                                   platform, status), compare_from, compare_to)


def build_summary(ctx: Ctx, date_from: date, date_to: date, compare: str, f: Filters,
                  compare_from: date | None = None, compare_to: date | None = None) -> dict:
    if date_to < date_from:
        raise HTTPException(422, "A data final tem de ser igual ou posterior à data inicial.")
    if (date_to - date_from).days > 1100:
        raise HTTPException(422, "Período demasiado longo (máximo 3 anos).")
    start, end = _bounds(date_from, date_to)
    current = _kpis(f, start, end)
    result = {"period": {"from": date_from.isoformat(), "to": date_to.isoformat()}, "kpis": current}
    if compare != "none":
        days = (date_to - date_from).days + 1
        if compare == "previous":
            p_from, p_to = date_from - timedelta(days=days), date_from - timedelta(days=1)
        elif compare == "custom":
            if not compare_from or not compare_to or compare_to < compare_from:
                raise HTTPException(422, "Indique um período de comparação válido.")
            if (compare_to - compare_from).days > 1100:
                raise HTTPException(422, "Período de comparação demasiado longo (máximo 3 anos).")
            p_from, p_to = compare_from, compare_to
        else:
            p_from, p_to = date_from.replace(year=date_from.year - 1), date_to.replace(year=date_to.year - 1) \
                if not (date_to.month == 2 and date_to.day == 29) else date_to.replace(year=date_to.year - 1, day=28)
        ps, pe = _bounds(p_from, p_to)
        prev = _kpis(f, ps, pe)
        result["compare"] = {"from": p_from.isoformat(), "to": p_to.isoformat(), "kpis": prev,
                             "delta_pct": _deltas(current, prev)}
    return result


@router.get("/charts")
def charts(
    date_from: date,
    date_to: date,
    source: str | None = None,
    campaign: str | None = None,
    owner_id: str | None = None,
    pipeline_id: uuid.UUID | None = None,
    platform: str | None = None,
    status: LeadStatus | None = None,
    ctx: Ctx = Depends(get_ctx),
):
    if date_to < date_from or (date_to - date_from).days > 1100:
        raise HTTPException(422, "Período inválido.")
    return build_charts(ctx, date_from, date_to, Filters(ctx, source, campaign, owner_id, pipeline_id, platform, status),
                        pipeline_id)


def build_charts(ctx: Ctx, date_from: date, date_to: date, f: Filters, pipeline_id: uuid.UUID | None = None) -> dict:
    db = ctx.db
    start, end = _bounds(date_from, date_to)
    day = _local_day(Lead.received_at)
    leads_daily = db.execute(
        f.leads(select(day.label("d"), func.count()).where(Lead.received_at >= start, Lead.received_at < end))
        .group_by(day).order_by(day)
    ).all()
    daily = {d: c for d, c in leads_daily}
    span = (date_to - date_from).days + 1
    leads_daily_out = [
        {"date": (date_from + timedelta(days=i)).isoformat(), "leads": daily.get(date_from + timedelta(days=i), 0)}
        for i in range(span)
    ]

    def group(col, limit=10):
        q = f.leads(select(col, func.count()).where(Lead.received_at >= start, Lead.received_at < end))
        rows = db.execute(q.group_by(col).order_by(func.count().desc()).limit(limit)).all()
        return [{"name": n or "Sem informação", "value": c} for n, c in rows]

    # Vendas mensais dos últimos 12 meses até à data final.
    m_start = (date_to.replace(day=1) - timedelta(days=330)).replace(day=1)
    ms, me = _bounds(m_start, date_to)
    month = func.to_char(func.timezone(get_settings().timezone, Opportunity.closed_at), "YYYY-MM")
    sales = db.execute(
        f.opps(
            select(month, func.count(), func.coalesce(func.sum(Opportunity.value), 0))
            .where(Opportunity.status == OppStatus.won, Opportunity.closed_at >= ms, Opportunity.closed_at < me)
        ).group_by(month).order_by(month)
    ).all()

    # Investimento (plataformas) versus receita (CRM) por dia.
    spend_rows = dict(
        db.execute(
            f.mkt(select(MarketingMetric.day, func.sum(MarketingMetric.spend))
                  .where(MarketingMetric.day >= date_from, MarketingMetric.day <= date_to))
            .group_by(MarketingMetric.day)
        ).all()
    )
    cday = _local_day(Opportunity.closed_at)
    rev_rows = dict(
        db.execute(
            f.opps(select(cday, func.sum(Opportunity.value))
                   .where(Opportunity.status == OppStatus.won, Opportunity.closed_at >= start,
                          Opportunity.closed_at < end))
            .group_by(cday)
        ).all()
    )
    spend_vs_revenue = [
        {
            "date": (date_from + timedelta(days=i)).isoformat(),
            "spend": float(spend_rows.get(date_from + timedelta(days=i), 0) or 0),
            "revenue": float(rev_rows.get(date_from + timedelta(days=i), 0) or 0),
        }
        for i in range(span)
    ] if spend_rows else []

    # Funil: oportunidades atuais por fase do funil selecionado (ou principal).
    pid = pipeline_id
    if not pid:
        q = filter_pipelines(ctx, select(Pipeline.id).where(Pipeline.archived.is_(False))
                             .order_by(Pipeline.is_default.desc()))
        if ctx.active_tenant_id:
            q = q.where(Pipeline.tenant_id == ctx.active_tenant_id)
        pid = db.scalar(q.limit(1)) if ctx.active_tenant_id else None
    funnel = []
    if pid and pipeline_id:
        p = db.get(Pipeline, pid)
        if not p or not can_use_pipeline(ctx, p):
            pid = None
    if pid:
        stages = db.execute(
            select(Stage.id, Stage.name, Stage.color)
            .where(Stage.pipeline_id == pid, Stage.archived.is_(False)).order_by(Stage.position)
        ).all()
        counts = {
            sid: (cnt, v)
            for sid, cnt, v in db.execute(
                f.opps(select(Opportunity.stage_id, func.count(), func.coalesce(func.sum(Opportunity.value), 0))
                       .where(Opportunity.pipeline_id == pid)).group_by(Opportunity.stage_id)
            ).all()
        }
        funnel = [
            {"stage": n, "color": c, "count": counts.get(sid, (0, 0))[0], "value": float(counts.get(sid, (0, 0))[1])}
            for sid, n, c in stages
        ]

    # Performance por comercial.
    owners = {u.id: u.name for u in db.scalars(select(User)).all()}
    perf_rows = db.execute(
        f.opps(
            select(
                Opportunity.owner_id,
                func.count().filter(Opportunity.status == OppStatus.won, Opportunity.closed_at >= start,
                                    Opportunity.closed_at < end),
                func.count().filter(Opportunity.status == OppStatus.lost, Opportunity.closed_at >= start,
                                    Opportunity.closed_at < end),
                func.coalesce(func.sum(Opportunity.value).filter(
                    Opportunity.status == OppStatus.won, Opportunity.closed_at >= start, Opportunity.closed_at < end
                ), 0),
                func.count().filter(Opportunity.status == OppStatus.open),
            )
        ).group_by(Opportunity.owner_id)
    ).all()
    by_owner = [
        {
            "owner": owners.get(oid, "Sem responsável") if oid else "Sem responsável",
            "owner_id": str(oid) if oid else None,
            "won": w,
            "lost": lo,
            "revenue": float(r),
            "open": op,
            "conversion_rate": m.conversion_rate(w, w + lo),
        }
        for oid, w, lo, r, op in perf_rows
    ]
    by_owner.sort(key=lambda x: -x["revenue"])

    platforms = db.execute(
        f.mkt(
            select(MarketingMetric.platform, func.sum(MarketingMetric.spend), func.sum(MarketingMetric.impressions),
                   func.sum(MarketingMetric.clicks), func.sum(MarketingMetric.conversions))
            .where(MarketingMetric.day >= date_from, MarketingMetric.day <= date_to)
        ).group_by(MarketingMetric.platform)
    ).all()
    platform_comparison = [
        {"platform": p, "spend": float(s or 0), "impressions": int(i or 0), "clicks": int(c or 0),
         "conversions": float(cv or 0), "ctr": m.ctr(c, i), "cpc": m.cpc(s, c)}
        for p, s, i, c, cv in platforms
    ]

    dist = db.execute(
        f.opps(select(Opportunity.source, func.count(), func.coalesce(func.sum(Opportunity.value), 0))
               .where(Opportunity.status == OppStatus.open)).group_by(Opportunity.source)
        .order_by(func.coalesce(func.sum(Opportunity.value), 0).desc())
    ).all()
    opps_distribution = [{"name": s or "Sem informação", "count": c, "value": float(v)} for s, c, v in dist]

    return {
        "opps_distribution": opps_distribution,
        "leads_daily": leads_daily_out,
        "leads_by_source": group(Lead.source),
        "leads_by_campaign": group(Lead.campaign),
        "leads_by_channel": group(Lead.channel),
        "sales_monthly": [{"month": mo, "deals": c, "revenue": float(v)} for mo, c, v in sales],
        "spend_vs_revenue": spend_vs_revenue,
        "funnel": funnel,
        "by_owner": by_owner,
        "platform_comparison": platform_comparison,
    }


@router.get("/facets")
def facets(ctx: Ctx = Depends(get_ctx)):
    q = select(MarketingMetric.platform).distinct()
    c = select(MarketingMetric.campaign).distinct()
    if ctx.active_tenant_id:
        q = q.where(MarketingMetric.tenant_id == ctx.active_tenant_id)
        c = c.where(MarketingMetric.tenant_id == ctx.active_tenant_id)
    users = select(User).where(User.is_active.is_(True), User.role.in_([Role.sales, Role.client_admin]))
    if ctx.active_tenant_id:
        users = users.where(User.tenant_id == ctx.active_tenant_id)
    return {
        "platforms": sorted(ctx.db.scalars(q)),
        "campaigns": sorted(ctx.db.scalars(c)),
        "owners": [{"id": str(u.id), "name": u.name} for u in ctx.db.scalars(users.order_by(User.name))],
    }


# ---------- Dashboards personalizados ----------


class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    layout: list[dict] = Field(default_factory=list, max_length=60)
    is_default: bool = False


def _dash_out(d: Dashboard) -> dict:
    return {"id": str(d.id), "name": d.name, "layout": d.layout, "is_default": d.is_default}


@router.get("/layouts")
def list_layouts(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(Dashboard).where(Dashboard.user_id == ctx.user.id).order_by(Dashboard.created_at))
    return [_dash_out(d) for d in rows]


@router.post("/layouts", status_code=201)
def create_layout(body: DashboardIn, ctx: Ctx = Depends(get_ctx)):
    d = Dashboard(user_id=ctx.user.id, **body.model_dump())
    ctx.db.add(d)
    ctx.db.flush()
    return _dash_out(d)


@router.put("/layouts/{did}")
def save_layout(did: uuid.UUID, body: DashboardIn, ctx: Ctx = Depends(get_ctx)):
    d = ctx.db.get(Dashboard, did)
    if not d or d.user_id != ctx.user.id:
        raise HTTPException(404, "Dashboard não encontrado.")
    d.name, d.layout, d.is_default = body.name, body.layout, body.is_default
    return _dash_out(d)


@router.delete("/layouts/{did}")
def delete_layout(did: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    d = ctx.db.get(Dashboard, did)
    if not d or d.user_id != ctx.user.id:
        raise HTTPException(404, "Dashboard não encontrado.")
    ctx.db.delete(d)
    return {"ok": True}
