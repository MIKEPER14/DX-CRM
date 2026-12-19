"""Business Intelligence: construtor de relatórios, templates, exportações, objetivos e rentabilidade.

Todos os valores são calculados a partir dos registos do CRM e das métricas importadas das plataformas; nada é
estimado. Os relatórios de vários clientes só são possíveis para perfis da Digital Xperience e apenas para os
clientes a que o utilizador tem acesso (validado aqui e garantido pelo RLS).
"""
import base64
import binascii
import dataclasses
import io
import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from ..audit import audit
from ..db import set_rls
from ..deps import ADMIN_ROLES, Ctx, admin, get_ctx, writer
from ..models import (
    Goal,
    Lead,
    LeadStatus,
    MarketingMetric,
    Opportunity,
    OppStatus,
    ReportTemplate,
    Role,
    Tenant,
    User,
    UserTenantAccess,
)
from ..services import metrics as m
from ..services import report_catalog as cat
from .dashboard import Filters, _bounds, _kpis, _tz, build_charts, build_summary
from .opportunities import owners_map

router = APIRouter(tags=["Business Intelligence"])

MAX_TENANTS = 20
MAX_LOGO_BYTES = 300 * 1024


# ---------------------------------------------------------------- Configuração dos relatórios


class PeriodIn(BaseModel):
    preset: str = "30d"
    # "from"/"to" só para preset "custom"
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None

    model_config = {"populate_by_name": True}

    @field_validator("preset")
    @classmethod
    def _p(cls, v):
        if v not in cat.PERIODS:
            raise ValueError("Período inválido.")
        return v

    def as_dict(self) -> dict:
        d = {"preset": self.preset}
        if self.preset == "custom":
            d.update({"from": self.from_.isoformat() if self.from_ else None, "to": self.to.isoformat() if self.to else None})
        return d


class BlockIn(BaseModel):
    type: str
    title: str | None = Field(default=None, max_length=160)
    keys: list[str] = Field(default_factory=list, max_length=40)  # kpis
    chart: str | None = None
    table: str | None = None
    text: str | None = Field(default=None, max_length=5000)

    @field_validator("type")
    @classmethod
    def _t(cls, v):
        if v not in ("kpis", "chart", "table", "text"):
            raise ValueError("Tipo de bloco inválido.")
        return v

    def check(self) -> None:
        if self.type == "kpis":
            bad = [k for k in self.keys if k not in cat.KPIS]
            if bad or not self.keys:
                raise HTTPException(422, "Escolha indicadores válidos para o bloco de indicadores.")
        elif self.type == "chart" and self.chart not in cat.CHARTS:
            raise HTTPException(422, "Gráfico inválido.")
        elif self.type == "table" and self.table not in cat.TABLES:
            raise HTTPException(422, "Tabela inválida.")
        elif self.type == "text" and not (self.text or "").strip():
            raise HTTPException(422, "O bloco de comentário não pode estar vazio.")


class FiltersIn(BaseModel):
    source: str | None = Field(default=None, max_length=60)
    campaign: str | None = Field(default=None, max_length=200)
    owner_id: uuid.UUID | None = None
    pipeline_id: uuid.UUID | None = None
    platform: str | None = Field(default=None, max_length=60)
    status: LeadStatus | None = None


class ReportConfig(BaseModel):
    period: PeriodIn = Field(default_factory=PeriodIn)
    compare: str = "previous"
    filters: FiltersIn = Field(default_factory=FiltersIn)
    blocks: list[BlockIn] = Field(min_length=1, max_length=40)

    @field_validator("compare")
    @classmethod
    def _c(cls, v):
        if v not in ("previous", "yoy", "none"):
            raise ValueError("Comparação inválida.")
        return v

    def check(self) -> None:
        for b in self.blocks:
            b.check()

    def stored(self) -> dict:
        return {
            "period": self.period.as_dict(),
            "compare": self.compare,
            "filters": self.filters.model_dump(mode="json", exclude_none=True),
            "blocks": [b.model_dump(exclude_none=True, exclude_defaults=True) | {"type": b.type} for b in self.blocks],
        }


def _check_logo(v: str | None) -> str | None:
    if not v:
        return None
    head, _, b64 = v.partition(",")
    if head not in ("data:image/png;base64", "data:image/jpeg;base64"):
        raise HTTPException(422, "O logótipo tem de ser uma imagem PNG ou JPEG.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Logótipo inválido.") from None
    if len(raw) > MAX_LOGO_BYTES:
        raise HTTPException(422, "O logótipo não pode exceder 300 KB.")
    png = raw.startswith(b"\x89PNG\r\n\x1a\n")
    jpg = raw.startswith(b"\xff\xd8\xff")
    if not (png or jpg) or (png != (head == "data:image/png;base64")):
        raise HTTPException(422, "O conteúdo do logótipo não corresponde a uma imagem PNG ou JPEG.")
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "Não foi possível ler a imagem do logótipo.") from None
    return v


# ---------------------------------------------------------------- Clientes do relatório


def _authorized_tenants(ctx: Ctx, requested: list[uuid.UUID] | None) -> list[Tenant]:
    if not requested:
        tid = ctx.require_tenant()
        requested = [tid]
    requested = list(dict.fromkeys(requested))
    if len(requested) > MAX_TENANTS:
        raise HTTPException(422, f"Máximo de {MAX_TENANTS} clientes por relatório.")
    if ctx.role == Role.super_admin:
        allowed = None
    elif ctx.role == Role.account_manager:
        set_rls(ctx.db, bypass=True)
        allowed = set(ctx.db.scalars(select(UserTenantAccess.tenant_id).where(UserTenantAccess.user_id == ctx.user.id)))
    else:
        allowed = {ctx.user.tenant_id}
    if allowed is not None and any(t not in allowed for t in requested):
        _restore(ctx)
        raise HTTPException(403, "Sem acesso a um dos clientes selecionados.")
    set_rls(ctx.db, bypass=True)
    tenants = {t.id: t for t in ctx.db.scalars(select(Tenant).where(Tenant.id.in_(requested)))}
    _restore(ctx)
    if len(tenants) != len(requested):
        raise HTTPException(404, "Cliente não encontrado.")
    return [tenants[t] for t in requested]


def _restore(ctx: Ctx) -> None:
    set_rls(ctx.db, tenant_ids=ctx.tenant_ids, bypass=ctx.global_view)


def _tenant_ctx(ctx: Ctx, tid: uuid.UUID) -> Ctx:
    set_rls(ctx.db, tenant_ids=[tid])
    return dataclasses.replace(ctx, tenant_ids=[tid], active_tenant_id=tid, global_view=False)


# ---------------------------------------------------------------- Tabelas


def _won_deals(sctx: Ctx, f: Filters, start: datetime, end: datetime) -> list[dict]:
    owners = owners_map(sctx)
    q = f.opps(select(Opportunity).where(Opportunity.status == OppStatus.won, Opportunity.closed_at >= start,
                                         Opportunity.closed_at < end))
    rows = sctx.db.scalars(q.order_by(Opportunity.closed_at.desc()).limit(200)).all()
    return [
        {
            "title": o.title,
            "value": float(o.value or 0),
            "closed_at": o.closed_at.astimezone(_tz()).date().isoformat() if o.closed_at else None,
            "source": o.source,
            "campaign": o.campaign,
            "owner": owners.get(o.owner_id) if o.owner_id else None,
        }
        for o in rows
    ]


def profitability_rows(sctx: Ctx, f: Filters, d_from: date, d_to: date, group: str = "campaign") -> list[dict]:
    """Investimento das plataformas cruzado com leads e vendas registadas no CRM (sem duplicar conversões)."""
    db = sctx.db
    start, end = _bounds(d_from, d_to)
    keyed: dict[tuple, dict] = {}

    def row(key: tuple) -> dict:
        if key not in keyed:
            keyed[key] = {"source": key[0], "campaign": key[1] if group == "campaign" else None, "spend": 0.0,
                          "impressions": 0, "clicks": 0, "platform_conversions": 0.0, "leads": 0, "won": 0,
                          "revenue": 0.0}
        return keyed[key]

    mk_cols = (MarketingMetric.platform, MarketingMetric.campaign) if group == "campaign" else (MarketingMetric.platform,)
    for r in db.execute(
        f.mkt(select(*mk_cols, func.sum(MarketingMetric.spend), func.sum(MarketingMetric.impressions),
                     func.sum(MarketingMetric.clicks), func.sum(MarketingMetric.conversions))
              .where(MarketingMetric.day >= d_from, MarketingMetric.day <= d_to)).group_by(*mk_cols)
    ).all():
        k = tuple(r[: len(mk_cols)])
        x = row(k if group == "campaign" else (k[0], None))
        x["spend"] += float(r[-4] or 0)
        x["impressions"] += int(r[-3] or 0)
        x["clicks"] += int(r[-2] or 0)
        x["platform_conversions"] += float(r[-1] or 0)

    lead_cols = (Lead.source, Lead.campaign) if group == "campaign" else (Lead.source,)
    for r in db.execute(
        f.leads(select(*lead_cols, func.count()).where(Lead.received_at >= start, Lead.received_at < end))
        .group_by(*lead_cols)
    ).all():
        if group == "campaign" and not r[1]:
            continue
        row(tuple(r[:2]) if group == "campaign" else (r[0], None))["leads"] += r[-1]

    opp_cols = (Opportunity.source, Opportunity.campaign) if group == "campaign" else (Opportunity.source,)
    for r in db.execute(
        f.opps(select(*opp_cols, func.count(), func.coalesce(func.sum(Opportunity.value), 0))
               .where(Opportunity.status == OppStatus.won, Opportunity.closed_at >= start, Opportunity.closed_at < end))
        .group_by(*opp_cols)
    ).all():
        if group == "campaign" and not r[1]:
            continue
        x = row(tuple(r[:2]) if group == "campaign" else (r[0], None))
        x["won"] += r[-2]
        x["revenue"] += float(r[-1] or 0)

    out = []
    for x in keyed.values():
        x["source"] = x["source"] or "Sem informação"
        x["cpl"] = m.cpl(x["spend"], x["leads"]) if x["spend"] else None
        x["cpa"] = m.cpa(x["spend"], x["won"]) if x["spend"] else None
        x["roas"] = m.roas(x["revenue"], x["spend"])
        x["conversion_rate"] = m.conversion_rate(x["won"], x["leads"])
        out.append(x)
    out.sort(key=lambda x: (-x["revenue"], -x["spend"]))
    return out


def goals_progress(sctx: Ctx, goals: list[Goal], base_filters: dict | None = None) -> list[dict]:
    owners = owners_map(sctx)
    cache: dict[tuple, dict] = {}
    out = []
    for g in goals:
        end = cat.period_end(g.period_type, g.period_start)
        key = (g.period_start, end, g.owner_id)
        if key not in cache:
            f = Filters(sctx, None, None, str(g.owner_id) if g.owner_id else None, None, None)
            s, e = _bounds(g.period_start, end)
            cache[key] = _kpis(f, s, e)
        actual = cache[key].get(g.metric) or 0
        target = float(g.target)
        out.append({
            "id": str(g.id),
            "metric": g.metric,
            "metric_label": cat.GOAL_METRICS.get(g.metric, g.metric),
            "period_type": g.period_type,
            "period_start": g.period_start.isoformat(),
            "period_end": end.isoformat(),
            "target": target,
            "actual": float(actual),
            "progress_pct": round(float(actual) / target * 100, 1) if target else None,
            "owner_id": str(g.owner_id) if g.owner_id else None,
            "owner_name": owners.get(g.owner_id) if g.owner_id else None,
            "is_demo": g.is_demo,
        })
    return out


def _goals_query(sctx: Ctx, d_from: date | None = None, d_to: date | None = None):
    q = select(Goal)
    if sctx.active_tenant_id:
        q = q.where(Goal.tenant_id == sctx.active_tenant_id)
    if sctx.role == Role.sales:
        q = q.where((Goal.owner_id == sctx.user.id) | Goal.owner_id.is_(None))
    if d_from and d_to:
        q = q.where(Goal.period_start <= d_to)
    return q.order_by(Goal.period_start.desc(), Goal.metric)


# ---------------------------------------------------------------- Execução do relatório


class RunIn(BaseModel):
    name: str = Field(default="Relatório", min_length=1, max_length=160)
    config: ReportConfig
    tenant_ids: list[uuid.UUID] | None = Field(default=None, max_length=MAX_TENANTS)
    template_id: uuid.UUID | None = None


def run_report(ctx: Ctx, body: RunIn) -> dict:
    cfg = body.config
    cfg.check()
    today = datetime.now(_tz()).date()
    try:
        d_from, d_to = cat.resolve_period(cfg.period.as_dict(), today)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if d_to < d_from or (d_to - d_from).days > 1100:
        raise HTTPException(422, "Período inválido (máximo 3 anos).")
    tenants = _authorized_tenants(ctx, body.tenant_ids)
    multi = len(tenants) > 1
    fl = cfg.filters
    need_charts = {b.chart for b in cfg.blocks if b.type == "chart"} | (
        {"by_owner"} if any(b.type == "table" and b.table == "by_owner" for b in cfg.blocks) else set())
    tables = {b.table for b in cfg.blocks if b.type == "table"}
    results = []
    try:
        for t in tenants:
            sctx = _tenant_ctx(ctx, t.id)
            f = Filters(sctx, fl.source, fl.campaign, None if multi else (str(fl.owner_id) if fl.owner_id else None),
                        None if multi else fl.pipeline_id, fl.platform, fl.status)
            summary = build_summary(sctx, d_from, d_to, cfg.compare, f)
            charts = build_charts(sctx, d_from, d_to, f, None if multi else fl.pipeline_id) if need_charts else {}
            start, end = _bounds(d_from, d_to)
            tbl = {}
            if "won_deals" in tables:
                tbl["won_deals"] = _won_deals(sctx, f, start, end)
            if "by_owner" in tables:
                tbl["by_owner"] = charts.get("by_owner", [])
            if "profitability" in tables:
                tbl["profitability"] = profitability_rows(sctx, f, d_from, d_to)
            if "goals" in tables:
                goals = [g for g in sctx.db.scalars(_goals_query(sctx)).all()
                         if g.period_start <= d_to and cat.period_end(g.period_type, g.period_start) >= d_from]
                tbl["goals"] = goals_progress(sctx, goals)
            results.append({
                "tenant_id": str(t.id),
                "tenant_name": t.name,
                "is_demo": bool(getattr(t, "is_demo", False)),
                "kpis": summary["kpis"],
                "compare": summary.get("compare"),
                "charts": {k: charts.get(k) for k in need_charts if k},
                "tables": tbl,
            })
    finally:
        _restore(ctx)
    first = results[0]
    return {
        "name": body.name,
        "period": {"from": d_from.isoformat(), "to": d_to.isoformat()},
        "compare": {"from": first["compare"]["from"], "to": first["compare"]["to"]} if first.get("compare") else None,
        "generated_at": datetime.now(_tz()).isoformat(timespec="minutes"),
        "config": cfg.stored(),
        "tenants": results,
    }


@router.get("/reports/catalog")
def catalog(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return {
        "kpis": [{"key": k, "label": v[0], "format": v[1], "group": v[2]} for k, v in cat.KPIS.items()],
        "charts": [{"key": k, "label": v} for k, v in cat.CHARTS.items()],
        "tables": [{"key": k, "label": v} for k, v in cat.TABLES.items()],
        "goal_metrics": [{"key": k, "label": v} for k, v in cat.GOAL_METRICS.items()],
    }


@router.get("/reports/clients")
def report_clients(ctx: Ctx = Depends(get_ctx)):
    """Clientes que o utilizador pode incluir num relatório."""
    if ctx.role == Role.super_admin:
        set_rls(ctx.db, bypass=True)
        rows = ctx.db.scalars(select(Tenant).order_by(Tenant.name)).all()
        _restore(ctx)
    elif ctx.role == Role.account_manager:
        set_rls(ctx.db, bypass=True)
        ids = select(UserTenantAccess.tenant_id).where(UserTenantAccess.user_id == ctx.user.id)
        rows = ctx.db.scalars(select(Tenant).where(Tenant.id.in_(ids)).order_by(Tenant.name)).all()
        _restore(ctx)
    else:
        rows = [ctx.db.get(Tenant, ctx.user.tenant_id)]
    return [{"id": str(t.id), "name": t.name} for t in rows if t]


@router.post("/reports/run")
def run(body: RunIn, ctx: Ctx = Depends(get_ctx)):
    return run_report(ctx, body)


@router.post("/reports/export")
def export(body: RunIn, format: str = Query("pdf", pattern="^(pdf|xlsx|csv)$"), ctx: Ctx = Depends(get_ctx)):
    from ..services import report_export as rx

    data = run_report(ctx, body)
    logo = None
    if body.template_id:
        tpl = ctx.db.get(ReportTemplate, body.template_id)  # protegido pelo RLS da empresa ativa
        if tpl:
            logo = tpl.logo
    stamp = datetime.now(_tz()).strftime("%Y%m%d-%H%M")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in body.name.lower()).strip("-")[:60] or "relatorio"
    if format == "pdf":
        content, media = rx.to_pdf(data, logo), "application/pdf"
    elif format == "xlsx":
        content, media = rx.to_xlsx(data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content, media = rx.to_csv(data), "text/csv; charset=utf-8"
    audit(ctx.db, "report_exported", user_id=ctx.user.id, tenant_id=ctx.active_tenant_id, entity="report",
          data={"name": body.name, "format": format, "tenants": [t["tenant_id"] for t in data["tenants"]]})
    return Response(content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{safe}-{stamp}.{format}"'})


# ---------------------------------------------------------------- Templates


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    config: ReportConfig
    logo: str | None = Field(default=None, max_length=MAX_LOGO_BYTES * 2)


class TemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    config: ReportConfig | None = None
    logo: str | None = Field(default=None, max_length=MAX_LOGO_BYTES * 2)
    clear_logo: bool = False


def _tpl_out(t: ReportTemplate, owners: dict | None = None) -> dict:
    return {
        "id": str(t.id),
        "name": t.name,
        "description": t.description,
        "config": t.config,
        "logo": t.logo,
        "created_by": str(t.created_by) if t.created_by else None,
        "created_by_name": (owners or {}).get(t.created_by) if t.created_by else None,
        "is_demo": t.is_demo,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def _get_tpl(ctx: Ctx, tid: uuid.UUID) -> ReportTemplate:
    t = ctx.db.get(ReportTemplate, tid)
    if not t or (ctx.active_tenant_id and t.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Template não encontrado.")
    return t


def _can_edit_tpl(ctx: Ctx, t: ReportTemplate) -> None:
    if ctx.role not in ADMIN_ROLES and t.created_by != ctx.user.id:
        raise HTTPException(403, "Só o autor ou um administrador pode alterar este template.")


@router.get("/reports/templates")
def list_templates(ctx: Ctx = Depends(get_ctx)):
    q = select(ReportTemplate).order_by(ReportTemplate.name)
    if ctx.active_tenant_id:
        q = q.where(ReportTemplate.tenant_id == ctx.active_tenant_id)
    owners = owners_map(ctx)
    return [_tpl_out(t, owners) for t in ctx.db.scalars(q)]


@router.post("/reports/templates", status_code=201)
def create_template(body: TemplateIn, ctx: Ctx = Depends(writer)):
    tenant_id = ctx.require_tenant()
    body.config.check()
    t = ReportTemplate(tenant_id=tenant_id, name=body.name.strip(), description=body.description,
                       config=body.config.stored(), logo=_check_logo(body.logo), created_by=ctx.user.id)
    ctx.db.add(t)
    ctx.db.flush()
    return _tpl_out(t)


@router.patch("/reports/templates/{tid}")
def update_template(tid: uuid.UUID, body: TemplateUpdate, ctx: Ctx = Depends(writer)):
    t = _get_tpl(ctx, tid)
    _can_edit_tpl(ctx, t)
    if body.name is not None:
        t.name = body.name.strip()
    if "description" in body.model_fields_set:
        t.description = body.description
    if body.config is not None:
        body.config.check()
        t.config = body.config.stored()
    if body.logo:
        t.logo = _check_logo(body.logo)
    if body.clear_logo:
        t.logo = None
    ctx.db.flush()
    return _tpl_out(t)


@router.post("/reports/templates/{tid}/duplicate", status_code=201)
def duplicate_template(tid: uuid.UUID, ctx: Ctx = Depends(writer)):
    t = _get_tpl(ctx, tid)
    c = ReportTemplate(tenant_id=t.tenant_id, name=f"{t.name} (cópia)"[:160], description=t.description,
                       config=t.config, logo=t.logo, created_by=ctx.user.id)
    ctx.db.add(c)
    ctx.db.flush()
    return _tpl_out(c)


@router.delete("/reports/templates/{tid}")
def delete_template(tid: uuid.UUID, ctx: Ctx = Depends(writer)):
    t = _get_tpl(ctx, tid)
    _can_edit_tpl(ctx, t)
    audit(ctx.db, "report_template_deleted", user_id=ctx.user.id, tenant_id=t.tenant_id, entity="report_template",
          entity_id=t.id, data={"name": t.name})
    ctx.db.delete(t)
    return {"ok": True}


# ---------------------------------------------------------------- Rentabilidade


@router.get("/bi/profitability")
def profitability(
    date_from: date,
    date_to: date,
    group: str = Query("campaign", pattern="^(campaign|source)$"),
    ctx: Ctx = Depends(get_ctx),
):
    if date_to < date_from or (date_to - date_from).days > 1100:
        raise HTTPException(422, "Período inválido (máximo 3 anos).")
    f = Filters(ctx, None, None, None, None, None)
    rows = profitability_rows(ctx, f, date_from, date_to, group)
    tot = {k: sum(r[k] for r in rows) for k in ("spend", "impressions", "clicks", "platform_conversions", "leads",
                                                 "won", "revenue")}
    tot.update({"cpl": m.cpl(tot["spend"], tot["leads"]) if tot["spend"] else None,
                "cpa": m.cpa(tot["spend"], tot["won"]) if tot["spend"] else None,
                "roas": m.roas(tot["revenue"], tot["spend"]),
                "conversion_rate": m.conversion_rate(tot["won"], tot["leads"])})
    return {"rows": rows, "totals": tot}


# ---------------------------------------------------------------- Objetivos


class GoalIn(BaseModel):
    metric: str
    period_type: str
    period_start: date
    target: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    owner_id: uuid.UUID | None = None

    @field_validator("metric")
    @classmethod
    def _m(cls, v):
        if v not in cat.GOAL_METRICS:
            raise ValueError("Métrica inválida.")
        return v

    @field_validator("period_type")
    @classmethod
    def _pt(cls, v):
        if v not in ("month", "quarter", "year"):
            raise ValueError("Período inválido.")
        return v


def _normalize_start(period_type: str, d: date) -> date:
    if period_type == "month":
        return d.replace(day=1)
    if period_type == "quarter":
        return date(d.year, (d.month - 1) // 3 * 3 + 1, 1)
    return date(d.year, 1, 1)


def _goal_owner(ctx: Ctx, tenant_id: uuid.UUID, owner_id: uuid.UUID | None) -> uuid.UUID | None:
    if owner_id is None:
        return None
    u = ctx.db.get(User, owner_id)
    if not u or not u.is_active or u.tenant_id != tenant_id:
        raise HTTPException(422, "Comercial inválido para esta empresa.")
    return owner_id


@router.get("/goals")
def list_goals(
    date_from: date | None = None,
    date_to: date | None = None,
    ctx: Ctx = Depends(get_ctx),
):
    rows = ctx.db.scalars(_goals_query(ctx)).all()
    if date_from and date_to:
        rows = [g for g in rows if g.period_start <= date_to and cat.period_end(g.period_type, g.period_start) >= date_from]
    return goals_progress(ctx, list(rows)[:200])


@router.post("/goals", status_code=201)
def create_goal(body: GoalIn, ctx: Ctx = Depends(admin)):
    tenant_id = ctx.require_tenant()
    start = _normalize_start(body.period_type, body.period_start)
    owner_id = _goal_owner(ctx, tenant_id, body.owner_id)
    dup = ctx.db.scalar(select(Goal.id).where(Goal.tenant_id == tenant_id, Goal.metric == body.metric,
                                               Goal.period_type == body.period_type, Goal.period_start == start,
                                               Goal.owner_id.is_(None) if owner_id is None else Goal.owner_id == owner_id))
    if dup:
        raise HTTPException(409, "Já existe um objetivo para esta métrica, período e responsável.")
    g = Goal(tenant_id=tenant_id, metric=body.metric, period_type=body.period_type, period_start=start,
             target=body.target, owner_id=owner_id)
    ctx.db.add(g)
    ctx.db.flush()
    return goals_progress(ctx, [g])[0]


class GoalUpdate(BaseModel):
    target: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


@router.patch("/goals/{gid}")
def update_goal(gid: uuid.UUID, body: GoalUpdate, ctx: Ctx = Depends(admin)):
    g = ctx.db.get(Goal, gid)
    if not g or (ctx.active_tenant_id and g.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Objetivo não encontrado.")
    g.target = body.target
    ctx.db.flush()
    return goals_progress(ctx, [g])[0]


@router.delete("/goals/{gid}")
def delete_goal(gid: uuid.UUID, ctx: Ctx = Depends(admin)):
    g = ctx.db.get(Goal, gid)
    if not g or (ctx.active_tenant_id and g.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Objetivo não encontrado.")
    ctx.db.delete(g)
    return {"ok": True}
