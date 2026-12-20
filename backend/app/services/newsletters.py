"""Regras das newsletters: sincronização de estatísticas/listas e envio de contactos com consentimento para listas."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..models import (
    Contact,
    NewsletterCampaign,
    NewsletterConnection,
    NewsletterExclusion,
    NewsletterList,
    NewsletterPush,
)
from . import newsletter_providers as prov
from .platform_http import PlatformError

CAMPAIGN_FIELDS = ["name", "subject", "status", "sent_at", "recipients", "delivered", "opens_unique", "clicks_unique",
                   "unsubscribes", "bounces", "complaints", "open_rate", "click_rate", "conversions", "revenue", "raw"]


class NewsletterError(ValueError):
    pass


def _guard(c: NewsletterConnection) -> None:
    if c.is_demo:
        raise NewsletterError("Ligação de demonstração: não comunica com nenhuma plataforma.")
    miss = prov.missing(c)
    if miss:
        raise NewsletterError("Configuração incompleta: " + ", ".join(miss) + ".")


def _fail(c: NewsletterConnection, e: PlatformError) -> None:
    c.status, c.last_error = "error", str(e)[:500]


def test(db: Session, c: NewsletterConnection) -> str:  # noqa: ARG001
    _guard(c)
    try:
        info = prov.test_connection(c)
    except PlatformError as e:
        _fail(c, e)
        raise
    c.status, c.last_error = "ok", None
    return info


def sync(db: Session, c: NewsletterConnection) -> dict:
    """Atualiza as listas e as estatísticas das campanhas enviadas (só leitura)."""
    _guard(c)
    now = datetime.now(UTC)
    try:
        lists = prov.fetch_lists(c)
        campaigns = prov.fetch_campaigns(c)
    except PlatformError as e:
        _fail(c, e)
        raise
    seen_lists = set()
    for li in lists:
        seen_lists.add(li.external_id)
        row = db.scalar(select(NewsletterList).where(NewsletterList.connection_id == c.id,
                                                     NewsletterList.external_id == li.external_id))
        if not row:
            row = NewsletterList(tenant_id=c.tenant_id, connection_id=c.id, external_id=li.external_id)
            db.add(row)
        row.name, row.member_count, row.synced_at = li.name[:300], li.member_count, now
    for old in db.scalars(select(NewsletterList).where(NewsletterList.connection_id == c.id)).all():
        if old.external_id not in seen_lists:
            db.delete(old)
    for cs in campaigns:
        row = db.scalar(select(NewsletterCampaign).where(NewsletterCampaign.connection_id == c.id,
                                                         NewsletterCampaign.external_id == cs.external_id))
        if not row:
            row = NewsletterCampaign(tenant_id=c.tenant_id, connection_id=c.id, external_id=cs.external_id)
            db.add(row)
        for f in CAMPAIGN_FIELDS:
            v = getattr(cs, f)
            if f == "name":
                v = (v or cs.external_id)[:300]
            elif f == "subject" and v:
                v = v[:500]
            elif f == "raw":
                v = v or {}
            setattr(row, f, v)
        row.synced_at = now
    c.status, c.last_error, c.last_sync_at = "ok", None, now
    db.flush()
    return {"lists": len(lists), "campaigns": len(campaigns)}


def excluded_emails(db: Session, tenant_id: uuid.UUID) -> set[str]:
    return {e.lower() for e in db.scalars(select(NewsletterExclusion.email).where(
        NewsletterExclusion.tenant_id == tenant_id))}


def audience(db: Session, tenant_id: uuid.UUID, tag: str | None = None, include_demo: bool = False) -> dict:
    """Contactos elegíveis: com email, consentimento de marketing explícito e fora da lista de exclusões."""
    q = select(Contact).where(Contact.tenant_id == tenant_id, Contact.email.is_not(None), Contact.email != "")
    if not include_demo:
        q = q.where(Contact.is_demo.is_(False))
    if tag:
        q = q.where(Contact.tags.any(tag))
    contacts = db.scalars(q).all()
    excl = excluded_emails(db, tenant_id)
    eligible, no_consent, excluded = [], 0, 0
    seen = set()
    for ct in contacts:
        email = ct.email.strip().lower()
        if email in seen:
            continue
        seen.add(email)
        if ct.consent_marketing is not True:
            no_consent += 1
        elif email in excl:
            excluded += 1
        else:
            eligible.append(ct)
    return {"eligible": eligible, "skipped_no_consent": no_consent, "skipped_excluded": excluded}


def push(db: Session, c: NewsletterConnection, list_id: str, user_id, tag: str | None = None) -> NewsletterPush:
    """Adiciona os contactos elegíveis a uma lista. Em modo de teste não comunica com a plataforma."""
    li = db.scalar(select(NewsletterList).where(NewsletterList.connection_id == c.id,
                                                NewsletterList.external_id == list_id))
    if not li:
        raise NewsletterError("Lista desconhecida. Sincronize a ligação primeiro.")
    aud = audience(db, c.tenant_id, tag=tag, include_demo=c.is_demo)
    eligible = aud["eligible"]
    rec = NewsletterPush(tenant_id=c.tenant_id, connection_id=c.id, list_external_id=list_id, list_name=li.name,
                         mode=c.mode, eligible=len(eligible), skipped_no_consent=aud["skipped_no_consent"],
                         skipped_excluded=aud["skipped_excluded"], user_id=user_id,
                         details={"tag": tag} if tag else {})
    if c.mode != "live" or c.is_demo:
        rec.status = "simulated"
        rec.details = {**rec.details, "note": "Modo de teste: nenhum contacto foi enviado para a plataforma."}
    else:
        _guard(c)
        subs = [prov.Subscriber(email=ct.email.strip(), first_name=ct.first_name or "", last_name=ct.last_name or "",
                                phone=ct.phone) for ct in eligible]
        try:
            ok, errors = prov.subscribe(c, list_id, subs)
        except PlatformError as e:
            _fail(c, e)
            rec.status, rec.errors = "error", len(subs)
            rec.details = {**rec.details, "error": str(e)[:300]}
        else:
            rec.sent, rec.errors = ok, len(errors)
            rec.status = "done" if not errors else ("partial" if ok else "error")
            rec.details = {**rec.details, "errors": errors[:50]}
            if c.provider == "klaviyo":
                rec.details["note"] = "A Klaviyo processa a subscrição de forma assíncrona."
    db.add(rec)
    db.flush()
    audit(db, "newsletter_push", user_id=user_id, tenant_id=c.tenant_id, entity="newsletter_connection",
          entity_id=c.id, data={"list": list_id, "mode": rec.mode, "status": rec.status, "sent": rec.sent,
                                "eligible": rec.eligible})
    return rec


def totals(db: Session, tenant_id: uuid.UUID, connection_id: uuid.UUID | None = None) -> dict:
    q = select(
        func.count(NewsletterCampaign.id), func.sum(NewsletterCampaign.recipients),
        func.sum(NewsletterCampaign.delivered), func.sum(NewsletterCampaign.opens_unique),
        func.sum(NewsletterCampaign.clicks_unique), func.sum(NewsletterCampaign.unsubscribes),
        func.sum(NewsletterCampaign.bounces), func.sum(NewsletterCampaign.conversions),
        func.sum(NewsletterCampaign.revenue)).where(NewsletterCampaign.tenant_id == tenant_id)
    if connection_id:
        q = q.where(NewsletterCampaign.connection_id == connection_id)
    n, rec, dlv, op, cl, un, bo, conv, rev = db.execute(q).one()
    return {"campaigns": n or 0, "recipients": rec, "delivered": dlv, "opens_unique": op, "clicks_unique": cl,
            "unsubscribes": un, "bounces": bo, "conversions": conv, "revenue": float(rev) if rev is not None else None,
            "open_rate": round(op / dlv, 4) if op is not None and dlv else None,
            "click_rate": round(cl / dlv, 4) if cl is not None and dlv else None}
