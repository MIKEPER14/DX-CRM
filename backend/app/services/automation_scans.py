"""Verificações periódicas do worker que geram gatilhos com data: ausência de resposta, tempo máximo na coluna e
alertas de marketing. Cada ocorrência gera no máximo um evento por workflow (chave anti-repetição)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import (
    AnalyticsDaily,
    IntegrationAsset,
    MarketingMetric,
    Opportunity,
    OppStatus,
    Stage,
    SyncRun,
    Workflow,
    WorkflowEvent,
)
from .modules import tenant_has

log = logging.getLogger("dx.automations")
MAX_PER_SCAN = 500


def _queue(db: Session, wf: Workflow, event_type: str, dedupe: str, *, opportunity_id=None, contact_id=None,
           data: dict | None = None, is_demo: bool = False) -> int:
    stmt = insert(WorkflowEvent).values(
        tenant_id=wf.tenant_id, type=event_type, workflow_id=wf.id, dedupe_key=dedupe[:200],
        opportunity_id=opportunity_id, contact_id=contact_id, data=data or {}, status="pending", depth=0,
        chain_workflows=[], is_demo=is_demo,
    ).on_conflict_do_nothing(index_elements=["workflow_id", "dedupe_key"],
                             index_where=WorkflowEvent.dedupe_key.isnot(None)).returning(WorkflowEvent.id)
    return len(db.execute(stmt).all())


def _workflows(db: Session, trigger: str) -> list[Workflow]:
    return [w for w in db.scalars(select(Workflow).where(Workflow.enabled.is_(True), Workflow.trigger_type == trigger))
            if tenant_has(db, w.tenant_id, "automacoes")]


def scan_no_response(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    n = 0
    for wf in _workflows(db, "opportunity.no_response"):
        cfg = wf.trigger_config or {}
        cutoff = now - timedelta(hours=int(cfg.get("hours") or 48))
        last = func.coalesce(Opportunity.last_interaction_at, Opportunity.created_at)
        q = select(Opportunity.id, Opportunity.contact_id, last, Opportunity.is_demo).where(
            Opportunity.tenant_id == wf.tenant_id, Opportunity.status == OppStatus.open, last < cutoff)
        if cfg.get("pipeline_id"):
            q = q.where(Opportunity.pipeline_id == cfg["pipeline_id"])
        if cfg.get("stage_id"):
            q = q.where(Opportunity.stage_id == cfg["stage_id"])
        for oid, cid, ts, demo in db.execute(q.limit(MAX_PER_SCAN)).all():
            hours = int((now - ts).total_seconds() // 3600)
            n += _queue(db, wf, wf.trigger_type, f"{oid}:{ts.isoformat()}", opportunity_id=oid, contact_id=cid,
                        data={"hours_without_interaction": hours, "last_interaction_at": ts.isoformat()},
                        is_demo=demo)
    return n


def scan_stage_overdue(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    n = 0
    for wf in _workflows(db, "opportunity.stage_overdue"):
        cfg = wf.trigger_config or {}
        q = select(Opportunity.id, Opportunity.contact_id, Opportunity.stage_entered_at, Stage.max_days, Stage.name,
                   Opportunity.is_demo).join(Stage, Stage.id == Opportunity.stage_id).where(
            Opportunity.tenant_id == wf.tenant_id, Opportunity.status == OppStatus.open)
        if cfg.get("pipeline_id"):
            q = q.where(Opportunity.pipeline_id == cfg["pipeline_id"])
        if cfg.get("stage_id"):
            q = q.where(Opportunity.stage_id == cfg["stage_id"])
        days_cfg = cfg.get("days")
        if days_cfg:
            q = q.where(Opportunity.stage_entered_at < now - timedelta(days=int(days_cfg)))
        else:
            q = q.where(Stage.max_days.isnot(None),
                        Opportunity.stage_entered_at < now - func.make_interval(0, 0, 0, Stage.max_days))
        for oid, cid, entered, max_days, sname, demo in db.execute(q.limit(MAX_PER_SCAN)).all():
            n += _queue(db, wf, wf.trigger_type, f"{oid}:{entered.isoformat()}", opportunity_id=oid, contact_id=cid,
                        data={"stage": sname, "days_in_stage": (now - entered).days,
                              "max_days": int(days_cfg or max_days or 0)}, is_demo=demo)
    return n


def _pct(new: float, old: float) -> float | None:
    if not old:
        return None
    return (new - old) / old * 100


def marketing_findings(db: Session, tenant_id, today: date, threshold: float) -> list[dict]:
    """Alertas calculados com os dados já sincronizados (ou demo, assinalados como tal)."""
    out = []
    w1, w0 = today - timedelta(days=7), today - timedelta(days=14)
    rows = db.execute(select(MarketingMetric.platform, MarketingMetric.campaign,
                             func.sum(MarketingMetric.spend), func.sum(MarketingMetric.conversions),
                             func.bool_or(MarketingMetric.is_demo))
                      .where(MarketingMetric.tenant_id == tenant_id, MarketingMetric.day >= w1,
                             MarketingMetric.day < today)
                      .group_by(MarketingMetric.platform, MarketingMetric.campaign)).all()
    for platform, campaign, spend, conv, demo in rows:
        if float(spend or 0) >= 50 and float(conv or 0) == 0:
            out.append({"kind": "no_conversions", "key": f"{platform}:{campaign}", "is_demo": bool(demo),
                        "message": f"{campaign} ({platform}): {float(spend):.2f} € investidos nos últimos 7 dias "
                                   "sem conversões."})

    def cpa(start, end):
        r = db.execute(select(MarketingMetric.platform, func.sum(MarketingMetric.spend),
                              func.sum(MarketingMetric.conversions), func.bool_or(MarketingMetric.is_demo))
                       .where(MarketingMetric.tenant_id == tenant_id, MarketingMetric.day >= start,
                              MarketingMetric.day < end).group_by(MarketingMetric.platform)).all()
        return {p: (float(s or 0) / float(c) if c else None, bool(d)) for p, s, c, d in r}

    now_cpa, old_cpa = cpa(w1, today), cpa(w0, w1)
    for platform, (value, demo) in now_cpa.items():
        prev = (old_cpa.get(platform) or (None, False))[0]
        change = _pct(value, prev) if value is not None and prev else None
        if change is not None and change >= threshold:
            out.append({"kind": "cpa_increase", "key": platform, "is_demo": demo,
                        "message": f"Custo por conversão em {platform} subiu {change:.0f}% "
                                   f"({prev:.2f} € → {value:.2f} €) face aos 7 dias anteriores."})

    def sessions(start, end):
        return db.execute(select(func.coalesce(func.sum(AnalyticsDaily.sessions), 0)).where(
            AnalyticsDaily.tenant_id == tenant_id, AnalyticsDaily.day >= start, AnalyticsDaily.day < end)).scalar()

    s_now, s_old = sessions(w1, today), sessions(w0, w1)
    change = _pct(float(s_now), float(s_old))
    if change is not None and change <= -threshold:
        out.append({"kind": "traffic_drop", "key": "ga4", "is_demo": False,
                    "message": f"Sessões no Google Analytics caíram {abs(change):.0f}% ({s_old} → {s_now}) face aos "
                               "7 dias anteriores."})
    fails = db.execute(select(SyncRun.kind, IntegrationAsset.name).join(
        IntegrationAsset, IntegrationAsset.id == SyncRun.asset_id, isouter=True).where(
        SyncRun.tenant_id == tenant_id, SyncRun.status == "error",
        SyncRun.started_at >= datetime.now(UTC) - timedelta(hours=24))).all()
    for kind, name in {(k, nm) for k, nm in fails}:
        out.append({"kind": "sync_failure", "key": f"{kind}:{name}", "is_demo": False,
                    "message": f"Falha na sincronização de {name or kind} nas últimas 24 horas."})
    return out


def scan_marketing(db: Session, today: date | None = None) -> int:
    from .workflows import today as lisbon_today

    today = today or lisbon_today()
    n = 0
    for wf in _workflows(db, "marketing.alert"):
        cfg = wf.trigger_config or {}
        threshold = float(cfg.get("threshold_pct") or 30)
        kinds = cfg.get("kinds") or []
        for f in marketing_findings(db, wf.tenant_id, today, threshold):
            if kinds and f["kind"] not in kinds:
                continue
            n += _queue(db, wf, wf.trigger_type, f"{f['kind']}:{f['key']}:{today.isoformat()}",
                        data={"kind": f["kind"], "message": f["message"], "date": today.isoformat()},
                        is_demo=f["is_demo"])
    return n


def run_scans() -> dict:
    from ..db import new_session, set_rls

    db = new_session()
    out = {}
    try:
        for name, fn in (("no_response", scan_no_response), ("stage_overdue", scan_stage_overdue),
                         ("marketing", scan_marketing)):
            try:
                with db.begin():
                    set_rls(db, bypass=True)
                    out[name] = fn(db)
            except Exception:  # noqa: BLE001
                log.exception("Falha na verificação %s", name)
    finally:
        db.close()
    return out
