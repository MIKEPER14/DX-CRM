"""Envio agendado de relatórios (PDF/Excel/CSV) gerados a partir de um template.

Regras de segurança:
- destinatários: apenas utilizadores do CRM com acesso à empresa (nunca endereços livres);
- o relatório é gerado com as permissões de quem criou o agendamento (se perder o acesso, o envio falha);
- só há envio real em modo de produção, autorizado por um administrador, através de um canal de email da empresa
  também em modo de produção; em modo de teste o ficheiro é gerado e guardado no histórico, sem envio.
"""
from __future__ import annotations

import calendar
import logging
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, ReportDelivery, ReportSchedule, ReportTemplate, Tenant, User
from . import notifications as notif
from . import storage
from .modules import tenant_has

TZ = ZoneInfo("Europe/Lisbon")
log = logging.getLogger("dx.reports")
FORMATS = {"pdf": ("application/pdf", "pdf"),
           "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
           "csv": ("text/csv", "csv")}
WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


def next_run(s: ReportSchedule, after: datetime | None = None) -> datetime:
    """Próxima data de envio (hora de Lisboa), estritamente depois de `after`."""
    after = (after or datetime.now(UTC)).astimezone(TZ)
    base = after.replace(hour=s.hour, minute=0, second=0, microsecond=0)
    for i in range(0, 400):
        cand = base + timedelta(days=i)
        if cand <= after:
            continue
        if s.frequency == "daily":
            return cand.astimezone(UTC)
        if s.frequency == "weekly" and cand.weekday() == s.weekday:
            return cand.astimezone(UTC)
        if s.frequency == "monthly":
            last = calendar.monthrange(cand.year, cand.month)[1]
            if cand.day == min(s.day_of_month, last):
                return cand.astimezone(UTC)
    return (after + timedelta(days=1)).astimezone(UTC)


def describe(s: ReportSchedule) -> str:
    h = f"{s.hour:02d}:00"
    if s.frequency == "daily":
        return f"Todos os dias às {h}"
    if s.frequency == "weekly":
        return f"Todas as semanas, {WEEKDAYS[s.weekday]} às {h}"
    return f"Todos os meses, dia {s.day_of_month} às {h}"


def recipients(db: Session, s: ReportSchedule) -> list[User]:
    allowed = {u.id: u for u in notif.tenant_users(db, s.tenant_id)}
    out = []
    for rid in s.recipient_ids or []:
        try:
            u = allowed.get(uuid.UUID(str(rid)))
        except ValueError:
            u = None
        if u and u.email:
            out.append(u)
    return out


def email_channel(db: Session, s: ReportSchedule) -> Channel | None:
    q = select(Channel).where(Channel.tenant_id == s.tenant_id, Channel.kind == "email", Channel.enabled.is_(True))
    if s.channel_id:
        q = q.where(Channel.id == s.channel_id)
    return db.scalar(q.order_by(Channel.created_at))


def generate(db: Session, s: ReportSchedule) -> tuple[bytes, str, str]:
    """Gera o ficheiro com as permissões de quem criou o agendamento."""
    from ..deps import Ctx
    from ..routers.bi import ReportConfig, RunIn, run_report
    from . import report_export as rx

    tpl = db.get(ReportTemplate, s.template_id)
    if not tpl:
        raise ValueError("O template do relatório já não existe.")
    user = db.get(User, s.created_by) if s.created_by else None
    if not user or not user.is_active:
        raise ValueError("Quem criou o agendamento já não tem uma conta ativa.")
    ctx = Ctx(user=user, db=db, tenant_ids=[s.tenant_id], active_tenant_id=s.tenant_id)
    try:
        data = run_report(ctx, RunIn(name=s.name, config=ReportConfig(**tpl.config), template_id=tpl.id))
    except HTTPException as e:
        raise ValueError(str(e.detail)) from None
    media, ext = FORMATS[s.format]
    if s.format == "pdf":
        content = rx.to_pdf(data, tpl.logo)
    elif s.format == "xlsx":
        content = rx.to_xlsx(data)
    else:
        content = rx.to_csv(data)
    stamp = datetime.now(TZ).strftime("%Y%m%d-%H%M")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in s.name.lower()).strip("-")[:60] or "relatorio"
    return content, f"{safe}-{stamp}.{ext}", media


def deliver(db: Session, s: ReportSchedule, *, manual: bool = False, user_id=None) -> ReportDelivery:
    from . import channel_providers as prov
    from .platform_http import PlatformError

    tenant = db.get(Tenant, s.tenant_id)
    demo = bool(s.is_demo or (tenant and tenant.is_demo))
    to = recipients(db, s)
    d = ReportDelivery(tenant_id=s.tenant_id, schedule_id=s.id, recipients=[u.email for u in to], manual=manual,
                       is_demo=demo, status="failed")
    try:
        if not tenant_has(db, s.tenant_id, "relatorios"):
            raise ValueError("Módulo de relatórios não contratado.")
        if not to:
            raise ValueError("Sem destinatários válidos (utilizadores do CRM com acesso a esta empresa).")
        content, filename, media = generate(db, s)
        key, _ = storage.save(s.tenant_id, content)
        d.filename, d.storage_key, d.size = filename, key, len(content)
        ch = email_channel(db, s)
        if s.mode != "live" or demo:
            d.status = "test"
            d.error = "Modo de teste: relatório gerado e guardado, sem envio de email."
        elif not ch or ch.mode != "live" or ch.is_demo or prov.missing(ch):
            d.status = "test"
            d.error = "Sem canal de email em modo de produção: relatório gerado e guardado, sem envio."
        else:
            body = (f"Segue em anexo o relatório «{s.name}» ({describe(s).lower()}).\n\n"
                    "Este email foi enviado automaticamente pelo DX-CRM.")
            for u in to:
                prov.email_send(ch, prov.Outgoing(to=u.email, body=body, subject=f"Relatório: {s.name}",
                                                  attachments=[(filename, media, content)]))
            d.status, d.error = "sent", None
    except (ValueError, PlatformError, storage.StorageError) as e:
        d.status, d.error = "failed", str(e)[:500]
    db.add(d)
    s.last_run_at, s.last_status = datetime.now(UTC), d.status
    if not manual:
        s.next_run_at = next_run(s)
    who = [u for u in [s.created_by, user_id] if u]
    title = {"sent": f"Relatório «{s.name}» enviado", "test": f"Relatório «{s.name}» gerado (modo de teste)",
             "failed": f"Falha no relatório agendado «{s.name}»"}[d.status]
    notif.notify(db, s.tenant_id, [uuid.UUID(str(u)) for u in dict.fromkeys(who)], title, body=d.error,
                 link="/relatorios-agendados", kind="relatorio",
                 severity={"sent": "success", "test": "info", "failed": "error"}[d.status], is_demo=demo)
    db.flush()
    return d


def run_due(limit: int = 50) -> int:
    from ..db import new_session, set_rls

    db = new_session()
    n = 0
    try:
        while n < limit:
            with db.begin():
                set_rls(db, bypass=True)
                s = db.scalar(select(ReportSchedule).where(ReportSchedule.enabled.is_(True),
                                                           ReportSchedule.next_run_at <= datetime.now(UTC))
                              .order_by(ReportSchedule.next_run_at).limit(1).with_for_update(skip_locked=True))
                if s is None:
                    break
                n += 1
                try:
                    with db.begin_nested():
                        deliver(db, s)
                except Exception:  # noqa: BLE001
                    log.exception("Falha no relatório agendado %s", s.id)
                    s.last_status, s.next_run_at = "failed", next_run(s)
    finally:
        db.close()
    return n
