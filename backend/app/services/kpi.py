"""Monitorização de KPI: cada monitor compara um indicador do dashboard com um limite e avisa os
administradores quando passa a «em alerta». Os valores vêm dos mesmos cálculos do dashboard (sem IA)."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import KpiMonitor, Tenant
from . import ai_tools

log = logging.getLogger("dxcrm.kpi")

# chave -> (nome, formato, caminho no resultado do dashboard)
METRICS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "new_leads": ("Novas leads", "int", ("new_leads",)),
    "qualified_leads": ("Leads qualificadas", "int", ("qualified_leads",)),
    "to_contact_leads": ("Leads por contactar (do período)", "int", ("to_contact_leads",)),
    "meetings": ("Reuniões agendadas", "int", ("meetings",)),
    "won_deals": ("Negócios ganhos", "int", ("won_deals",)),
    "conversion_rate": ("Taxa de conversão", "pct", ("conversion_rate",)),
    "revenue": ("Receita comercial", "eur", ("revenue",)),
    "avg_response_hours": ("Tempo médio de resposta (h)", "number", ("avg_response_hours",)),
    "pipeline_value": ("Valor do pipeline", "eur", ("pipeline_value",)),
    "forecast": ("Previsão ponderada", "eur", ("forecast",)),
    "tasks_overdue": ("Tarefas em atraso", "int", ("tasks_overdue",)),
    "spend": ("Investimento em anúncios", "eur", ("marketing", "spend")),
    "cpl": ("Custo por lead (CPL)", "eur", ("marketing", "cpl")),
    "cpa": ("Custo por aquisição (CPA)", "eur", ("marketing", "cpa")),
    "roas": ("ROAS (receita no CRM)", "number", ("marketing", "roas")),
    "cac": ("CAC", "eur", ("marketing", "cac")),
}
PERIODS = {"7d": "Últimos 7 dias", "30d": "Últimos 30 dias", "mes_atual": "Mês atual"}


def _get(d: dict | None, path: tuple[str, ...]):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def evaluate(db: Session, mon: KpiMonitor, cache: dict | None = None) -> dict:
    """Valor atual, valor do período anterior e estado (ok | alert | no_data)."""
    from ..routers.dashboard import Filters, build_summary
    from .insights import system_ctx

    cache = cache if cache is not None else {}
    key = (mon.tenant_id, mon.period)
    if key not in cache:
        ctx = system_ctx(db, mon.tenant_id)
        a, b = ai_tools.period_bounds(mon.period)
        cache[key] = build_summary(ctx, a, b, "previous", Filters(ctx, None, None, None, None, None))
    s = cache[key]
    path = METRICS[mon.metric][2]
    v = _get(s["kpis"], path)
    prev = _get(s.get("compare", {}).get("kpis"), path)
    if v is None:
        status = "no_data"
    else:
        status = "alert" if (v < mon.threshold if mon.comparator == "lt" else v > mon.threshold) else "ok"
    return {"value": float(v) if v is not None else None, "previous": float(prev) if prev is not None else None,
            "status": status, "period": {"from": s["period"]["from"], "to": s["period"]["to"]}}


def check(db: Session, mon: KpiMonitor, cache: dict | None = None, notify_change: bool = True) -> dict:
    from . import notifications as notif

    r = evaluate(db, mon, cache)
    old = mon.last_status
    mon.last_value, mon.last_status, mon.last_checked_at = r["value"], r["status"], datetime.now(UTC)
    if r["status"] == "alert" and old != "alert" and mon.notify and notify_change:
        mon.last_alert_at = datetime.now(UTC)
        label, fmt, _ = METRICS[mon.metric]
        sign = "abaixo de" if mon.comparator == "lt" else "acima de"
        notif.notify(db, mon.tenant_id, notif.admins(db, mon.tenant_id), f"KPI em alerta: {mon.name}",
                     body=f"{label} ({PERIODS.get(mon.period, mon.period).lower()}) = {r['value']:.2f}, {sign} "
                          f"{mon.threshold:g}.".replace(".", ","), link="/kpi", kind="kpi", severity="warning",
                     is_demo=mon.is_demo)
    return r


def run_all() -> int:
    from ..db import new_session, set_rls
    from .modules import tenant_has

    db = new_session()
    n = 0
    try:
        with db.begin():
            set_rls(db, bypass=True)
            pairs = db.execute(select(KpiMonitor.id, KpiMonitor.tenant_id).join(Tenant, Tenant.id == KpiMonitor.tenant_id)
                               .where(KpiMonitor.enabled.is_(True), Tenant.archived.is_(False))).all()
        by_tenant: dict[uuid.UUID, list[uuid.UUID]] = {}
        for mid, tid in pairs:
            by_tenant.setdefault(tid, []).append(mid)
        for tid, mids in by_tenant.items():
            try:
                with db.begin():
                    set_rls(db, bypass=True)
                    if not tenant_has(db, tid, "relatorios"):
                        continue
                    set_rls(db, tenant_ids=[tid])
                    cache: dict = {}
                    for mid in mids:
                        mon = db.get(KpiMonitor, mid)
                        if mon:
                            check(db, mon, cache)
                            n += 1
            except Exception:  # noqa: BLE001
                log.exception("Falha na monitorização de KPI de %s", tid)
    finally:
        db.close()
    return n


