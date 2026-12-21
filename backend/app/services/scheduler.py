"""Agendador (threads em segundo plano): sincroniza dados das plataformas, calendários, newsletters, envia
conversões, lê as caixas de email, processa a fila persistente de automações e os relatórios agendados.

Em produção corre no serviço `worker` do Docker (`python -m app.worker`) e a API arranca com
SCHEDULER_ENABLED=false. Sem worker, corre dentro do processo da API. Cada tarefa periódica usa um bloqueio no
Redis e a fila de automações usa `SELECT … FOR UPDATE SKIP LOCKED`, por isso várias instâncias não se atropelam.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select

from ..config import get_settings
from ..db import new_session, set_rls
from ..models import IntegrationAsset, IntegrationConnection
from ..ratelimit import _redis
from .modules import tenant_has

log = logging.getLogger("dx.scheduler")
_started = False


def _lock(name: str, seconds: int) -> bool:
    r = _redis()
    if r is None:
        return True
    try:
        return bool(r.set(f"dx:lock:{name}", "1", nx=True, ex=seconds))
    except Exception:  # noqa: BLE001
        return True


def run_data_sync(trigger: str = "auto") -> int:
    """Sincroniza os recursos ativos cuja última sincronização é mais antiga do que o intervalo configurado."""
    from .connectors import sync_asset

    s = get_settings()
    cutoff = datetime.now(UTC) - timedelta(minutes=max(s.sync_interval_minutes, 30))
    db = new_session()
    n = 0
    try:
        set_rls(db, bypass=True)
        with db.begin():
            ids = db.scalars(select(IntegrationAsset.id).join(
                IntegrationConnection, IntegrationConnection.id == IntegrationAsset.connection_id).where(
                IntegrationAsset.enabled.is_(True), IntegrationConnection.status == "active",
                or_(IntegrationAsset.last_sync_at.is_(None), IntegrationAsset.last_sync_at < cutoff))).all()
        for aid in ids:
            try:
                with db.begin():
                    a = db.get(IntegrationAsset, aid)
                    if a and tenant_has(db, a.tenant_id, "marketing"):
                        sync_asset(db, a, trigger=trigger)
                        n += 1
            except Exception:  # noqa: BLE001 — um recurso com problemas não impede os restantes
                log.exception("Falha ao sincronizar o recurso %s", aid)
    finally:
        db.close()
    return n


def run_calendar_sync() -> dict:
    from .calendar_sync import sync_calendars

    db = new_session()
    try:
        set_rls(db, bypass=True)
        with db.begin():
            return sync_calendars(db)
    finally:
        db.close()


def run_conversion_send() -> dict:
    from .conversions import send_pending

    db = new_session()
    try:
        set_rls(db, bypass=True)
        with db.begin():
            return send_pending(db)
    finally:
        db.close()


def run_email_poll() -> int:
    """Lê as caixas IMAP dos canais de email ativos (só leitura; não marca as mensagens como lidas)."""
    from ..models import Channel
    from . import channel_providers as prov
    from .inbox import poll_email
    from .platform_http import PlatformError

    db = new_session()
    n = 0
    try:
        set_rls(db, bypass=True)
        with db.begin():
            ids = db.scalars(select(Channel.id).where(Channel.kind == "email", Channel.enabled.is_(True),
                                                      Channel.is_demo.is_(False))).all()
        for cid in ids:
            try:
                with db.begin():
                    set_rls(db, bypass=True)
                    ch = db.get(Channel, cid)
                    if not ch or prov.missing(ch) or not tenant_has(db, ch.tenant_id, "comunicacoes"):
                        continue
                    set_rls(db, tenant_ids=[ch.tenant_id])
                    try:
                        n += poll_email(db, ch)
                    except PlatformError as e:
                        ch.status, ch.last_error = "error", str(e)[:500]
            except Exception:  # noqa: BLE001
                log.exception("Falha ao ler a caixa de email do canal %s", cid)
    finally:
        db.close()
    return n


def run_newsletter_sync() -> int:
    """Atualiza listas e estatísticas das ligações de newsletter configuradas (só leitura)."""
    from ..models import NewsletterConnection
    from . import newsletters as nl
    from .platform_http import PlatformError

    db = new_session()
    n = 0
    try:
        set_rls(db, bypass=True)
        with db.begin():
            ids = db.scalars(select(NewsletterConnection.id).where(NewsletterConnection.is_demo.is_(False))).all()
        for cid in ids:
            try:
                with db.begin():
                    set_rls(db, bypass=True)
                    c = db.get(NewsletterConnection, cid)
                    if not c or not tenant_has(db, c.tenant_id, "newsletters"):
                        continue
                    set_rls(db, tenant_ids=[c.tenant_id])
                    try:
                        nl.sync(db, c)
                        n += 1
                    except (nl.NewsletterError, PlatformError):
                        pass  # estado/erro já registados na ligação; configuração incompleta é ignorada
            except Exception:  # noqa: BLE001
                log.exception("Falha ao sincronizar a newsletter %s", cid)
    finally:
        db.close()
    return n


def run_automation_scans() -> dict:
    from .automation_scans import run_scans

    return run_scans()


def run_report_schedules() -> int:
    from .report_schedules import run_due

    return run_due()


def run_automation_queue() -> int:
    from .workflows import process_pending, resume_due

    return process_pending() + resume_due()


def run_lead_scoring() -> int:
    from .lead_scoring import run_all

    return run_all()


def run_ai_insights() -> int:
    from .insights import run_all

    return run_all()


def run_kpi_monitors() -> int:
    from .kpi import run_all

    return run_all()


def run_knowledge_index() -> int:
    from .knowledge import index_pending

    return index_pending()


def _queue_loop() -> None:
    """Fila de automações: eventos pendentes e execuções em espera (a cada poucos segundos)."""
    s = get_settings()
    time.sleep(5)
    while True:
        try:
            run_automation_queue()
        except Exception:  # noqa: BLE001
            log.exception("Falha ao processar a fila de automações")
        try:
            run_knowledge_index()
        except Exception:  # noqa: BLE001
            log.exception("Falha ao indexar a base de conhecimento")
        time.sleep(max(1, s.automation_poll_seconds))


HEARTBEAT_KEY = "dx:worker:heartbeat"


def _heartbeat() -> None:
    """Sinal de vida lido pela Monitorização do sistema."""
    r = _redis()
    if r is None:
        return
    try:
        r.set(HEARTBEAT_KEY, datetime.now(UTC).isoformat(), ex=900)
    except Exception:  # noqa: BLE001
        pass


def run_privacy_retention() -> dict:
    from .privacy import run_all

    db = new_session()
    try:
        set_rls(db, bypass=True)
        with db.begin():
            return run_all(db)
    finally:
        db.close()


def _loop() -> None:
    s = get_settings()
    last: dict[str, float] = {}
    jobs = [
        ("data", s.sync_interval_minutes, run_data_sync),
        ("calendar", s.calendar_sync_interval_minutes, run_calendar_sync),
        ("conversions", s.conversions_send_interval_minutes, run_conversion_send),
        ("email", s.email_poll_interval_minutes, run_email_poll),
        ("automation_scans", s.automation_scan_interval_minutes, run_automation_scans),
        ("reports", s.report_schedule_interval_minutes, run_report_schedules),
        ("newsletters", s.newsletter_sync_interval_minutes, run_newsletter_sync),
        ("lead_scoring", s.lead_scoring_interval_minutes, run_lead_scoring),
        ("kpi_monitors", s.kpi_monitor_interval_minutes, run_kpi_monitors),
        ("ai_insights", s.ai_insights_interval_minutes, run_ai_insights),
        ("privacy_retention", s.privacy_retention_interval_minutes, run_privacy_retention),
    ]
    _heartbeat()
    time.sleep(30)
    while True:
        _heartbeat()
        for name, minutes, fn in jobs:
            if minutes <= 0 or time.time() - last.get(name, 0) < minutes * 60:
                continue
            last[name] = time.time()
            if not _lock(name, max(60, minutes * 60 - 30)):
                continue
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("Falha na tarefa agendada %s", name)
        time.sleep(60)


def start(force: bool = False) -> None:
    global _started
    s = get_settings()
    if _started or s.environment == "test" or not (force or s.scheduler_enabled):
        return
    _started = True
    threading.Thread(target=_loop, name="dx-scheduler", daemon=True).start()
    if s.automation_poll_seconds > 0:
        threading.Thread(target=_queue_loop, name="dx-automations", daemon=True).start()
