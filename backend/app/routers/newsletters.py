"""Newsletters: ligações Brevo/Mailchimp/Klaviyo, estatísticas de campanhas, listas, envio de contactos e exclusões."""
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import (
    NewsletterCampaign,
    NewsletterConnection,
    NewsletterExclusion,
    NewsletterList,
    NewsletterPush,
    Tenant,
)
from ..serializers import _iso
from ..services import newsletter_providers as prov
from ..services import newsletters as svc
from ..services.platform_http import PlatformError
from ..services.tabular import TabularError, read_table, write_csv

router = APIRouter(prefix="/newsletters", tags=["Newsletters"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")



def _get(ctx: Ctx, cid: uuid.UUID) -> NewsletterConnection:
    c = ctx.db.get(NewsletterConnection, cid)
    if not c:
        raise HTTPException(404, "Ligação não encontrada.")
    return c


def conn_out(c: NewsletterConnection) -> dict:
    sec = prov.get_secrets(c)
    return {"id": str(c.id), "tenant_id": str(c.tenant_id), "provider": c.provider,
            "provider_name": prov.PROVIDERS[c.provider]["name"], "name": c.name, "config": c.config or {},
            "secrets_set": sorted(k for k in sec if sec.get(k)), "mode": c.mode, "status": c.status,
            "last_error": c.last_error, "last_sync_at": _iso(c.last_sync_at), "missing": prov.missing(c),
            "is_demo": c.is_demo}


def campaign_out(r: NewsletterCampaign, conn: NewsletterConnection | None) -> dict:
    return {"id": str(r.id), "connection_id": str(r.connection_id), "provider": conn.provider if conn else None,
            "external_id": r.external_id, "name": r.name, "subject": r.subject, "status": r.status,
            "sent_at": _iso(r.sent_at), "recipients": r.recipients, "delivered": r.delivered,
            "opens_unique": r.opens_unique, "clicks_unique": r.clicks_unique, "unsubscribes": r.unsubscribes,
            "bounces": r.bounces, "complaints": r.complaints, "open_rate": r.open_rate, "click_rate": r.click_rate,
            "conversions": r.conversions, "revenue": float(r.revenue) if r.revenue is not None else None,
            "is_demo": r.is_demo, "synced_at": _iso(r.synced_at)}


def push_out(p: NewsletterPush) -> dict:
    return {"id": str(p.id), "connection_id": str(p.connection_id), "list_external_id": p.list_external_id,
            "list_name": p.list_name, "mode": p.mode, "status": p.status, "eligible": p.eligible, "sent": p.sent,
            "skipped_no_consent": p.skipped_no_consent, "skipped_excluded": p.skipped_excluded, "errors": p.errors,
            "details": p.details or {}, "created_at": _iso(p.created_at)}


# ---------------------------------------------------------------- ligações


@router.get("/providers")
def providers(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return [{"key": k, **v} for k, v in prov.PROVIDERS.items()]


@router.get("/connections")
def list_connections(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(NewsletterConnection).order_by(NewsletterConnection.created_at)).all()
    return [conn_out(c) for c in rows]


class ConnIn(BaseModel):
    provider: Literal["brevo", "mailchimp", "klaviyo"]
    name: str | None = Field(default=None, max_length=120)
    config: dict = {}
    secrets: dict = {}


class ConnPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    config: dict | None = None
    secrets: dict | None = None


def _clean_config(provider: str, cfg: dict) -> dict:
    allowed = {f["key"] for f in prov.PROVIDERS[provider]["fields"] if not f["secret"]}
    return {k: str(v).strip()[:200] for k, v in (cfg or {}).items() if k in allowed and v not in (None, "")}


@router.post("/connections", status_code=201)
def create_connection(body: ConnIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    c = NewsletterConnection(tenant_id=tid, provider=body.provider,
                             name=(body.name or prov.PROVIDERS[body.provider]["name"]).strip(),
                             config=_clean_config(body.provider, body.config), mode="test", status="pending")
    prov.set_secrets(c, body.secrets)
    ctx.db.add(c)
    ctx.db.flush()
    audit(ctx.db, "newsletter_connection_created", user_id=ctx.user.id, tenant_id=tid,
          entity="newsletter_connection", entity_id=c.id, data={"provider": c.provider})
    return conn_out(c)


@router.patch("/connections/{cid}")
def update_connection(cid: uuid.UUID, body: ConnPatch, ctx: Ctx = Depends(admin)):
    c = _get(ctx, cid)
    if body.name:
        c.name = body.name.strip()
    if body.config is not None:
        c.config = _clean_config(c.provider, {**(c.config or {}), **body.config})
    if body.secrets:
        prov.set_secrets(c, body.secrets)
        c.status, c.mode = "pending", "test"  # novas credenciais: volta a modo de teste até novo teste
    audit(ctx.db, "newsletter_connection_updated", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="newsletter_connection", entity_id=c.id,
          data={"fields": sorted(k for k, v in body.model_dump(exclude_unset=True).items() if k != "secrets")
                + (["secrets"] if body.secrets else [])})
    return conn_out(c)


@router.delete("/connections/{cid}", status_code=204)
def delete_connection(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    c = _get(ctx, cid)
    audit(ctx.db, "newsletter_connection_deleted", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="newsletter_connection", entity_id=c.id, data={"provider": c.provider})
    ctx.db.delete(c)


@router.post("/connections/{cid}/test")
def test_connection(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    c = _get(ctx, cid)
    try:
        info = svc.test(ctx.db, c)
    except svc.NewsletterError as e:
        raise HTTPException(422, str(e)) from None
    except PlatformError as e:
        return {"ok": False, "message": str(e), "connection": conn_out(c)}
    return {"ok": True, "message": f"Ligação válida ({info}).", "connection": conn_out(c)}


@router.post("/connections/{cid}/sync")
def sync_connection(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    c = _get(ctx, cid)
    try:
        res = svc.sync(ctx.db, c)
    except svc.NewsletterError as e:
        raise HTTPException(422, str(e)) from None
    except PlatformError as e:
        return {"ok": False, "message": str(e), "connection": conn_out(c)}
    audit(ctx.db, "newsletter_sync", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="newsletter_connection",
          entity_id=c.id, data=res)
    return {"ok": True, "message": f"{res['campaigns']} campanhas e {res['lists']} listas atualizadas.",
            "connection": conn_out(c)}


class ModeIn(BaseModel):
    mode: Literal["test", "live"]
    confirm: bool = False


@router.post("/connections/{cid}/mode")
def set_mode(cid: uuid.UUID, body: ModeIn, ctx: Ctx = Depends(admin)):
    c = _get(ctx, cid)
    if body.mode == "live":
        if c.is_demo:
            raise HTTPException(422, "Ligações de DEMONSTRAÇÃO nunca enviam contactos.")
        if miss := prov.missing(c):
            raise HTTPException(422, "Faltam dados para o modo de produção: " + ", ".join(miss))
        if not body.confirm:
            raise HTTPException(400, "Confirme que os contactos com consentimento passam a ser enviados para as listas.")
        try:
            svc.test(ctx.db, c)
        except PlatformError as e:
            raise HTTPException(422, f"O teste de ligação falhou: {e}") from None
    c.mode = body.mode
    audit(ctx.db, "newsletter_mode", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="newsletter_connection",
          entity_id=c.id, data={"mode": c.mode})
    return conn_out(c)


# ---------------------------------------------------------------- campanhas e listas


@router.get("/campaigns")
def campaigns(connection_id: uuid.UUID | None = None, include_demo: bool = True,
              limit: int = Query(200, ge=1, le=500), ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    q = select(NewsletterCampaign).where(NewsletterCampaign.tenant_id == tid)
    if connection_id:
        q = q.where(NewsletterCampaign.connection_id == connection_id)
    if not include_demo:
        q = q.where(NewsletterCampaign.is_demo.is_(False))
    rows = ctx.db.scalars(q.order_by(NewsletterCampaign.sent_at.desc().nulls_last()).limit(limit)).all()
    conns = {c.id: c for c in ctx.db.scalars(select(NewsletterConnection).where(NewsletterConnection.tenant_id == tid))}
    return {"items": [campaign_out(r, conns.get(r.connection_id)) for r in rows],
            "totals": svc.totals(ctx.db, tid, connection_id),
            "has_demo": any(r.is_demo for r in rows)}


@router.get("/lists")
def lists(connection_id: uuid.UUID | None = None, ctx: Ctx = Depends(get_ctx)):
    q = select(NewsletterList).order_by(NewsletterList.name)
    if connection_id:
        q = q.where(NewsletterList.connection_id == connection_id)
    return [{"id": str(x.id), "connection_id": str(x.connection_id), "external_id": x.external_id, "name": x.name,
             "member_count": x.member_count, "is_demo": x.is_demo, "synced_at": _iso(x.synced_at)}
            for x in ctx.db.scalars(q).all()]


@router.get("/audience")
def audience(tag: str | None = None, ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    tenant = ctx.db.get(Tenant, tid)
    # Em empresas de demonstração os contactos são todos demo; nas restantes, os contactos demo nunca contam.
    a = svc.audience(ctx.db, tid, tag=tag or None, include_demo=bool(tenant and tenant.is_demo))
    return {"eligible": len(a["eligible"]), "skipped_no_consent": a["skipped_no_consent"],
            "skipped_excluded": a["skipped_excluded"],
            "sample": [{"id": str(c.id), "name": c.full_name, "email": c.email} for c in a["eligible"][:10]]}


class PushIn(BaseModel):
    connection_id: uuid.UUID
    list_id: str = Field(min_length=1, max_length=120)
    tag: str | None = Field(default=None, max_length=60)
    confirm: bool = False


@router.post("/push")
def push(body: PushIn, ctx: Ctx = Depends(admin)):
    c = _get(ctx, body.connection_id)
    if c.mode == "live" and not body.confirm:
        raise HTTPException(400, "Confirme o envio dos contactos com consentimento para a lista da plataforma.")
    try:
        rec = svc.push(ctx.db, c, body.list_id, ctx.user.id, tag=body.tag or None)
    except svc.NewsletterError as e:
        raise HTTPException(422, str(e)) from None
    return push_out(rec)


@router.get("/pushes")
def pushes(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(NewsletterPush).order_by(NewsletterPush.created_at.desc()).limit(50)).all()
    return [push_out(p) for p in rows]


# ---------------------------------------------------------------- exclusões


def excl_out(e: NewsletterExclusion) -> dict:
    return {"id": str(e.id), "email": e.email, "reason": e.reason, "source": e.source, "is_demo": e.is_demo,
            "created_at": _iso(e.created_at)}


@router.get("/exclusions")
def exclusions(search: str | None = None, ctx: Ctx = Depends(get_ctx)):
    q = select(NewsletterExclusion).order_by(NewsletterExclusion.created_at.desc())
    if search:
        q = q.where(NewsletterExclusion.email.ilike(f"%{search.strip()}%"))
    return [excl_out(e) for e in ctx.db.scalars(q.limit(500)).all()]


class ExclIn(BaseModel):
    email: str = Field(max_length=320)
    reason: str | None = Field(default=None, max_length=300)


def _add_exclusion(ctx: Ctx, tid: uuid.UUID, email: str, reason: str | None, source: str) -> bool:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        return False
    if ctx.db.scalar(select(NewsletterExclusion.id).where(NewsletterExclusion.tenant_id == tid,
                                                          NewsletterExclusion.email == email)):
        return False
    ctx.db.add(NewsletterExclusion(tenant_id=tid, email=email, reason=reason, source=source, user_id=ctx.user.id))
    return True


@router.post("/exclusions", status_code=201)
def add_exclusion(body: ExclIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    if not EMAIL_RE.match(body.email.strip()):
        raise HTTPException(422, "Email inválido.")
    if not _add_exclusion(ctx, tid, body.email, body.reason, "manual"):
        raise HTTPException(409, "Este email já está na lista de exclusões.")
    try:
        ctx.db.flush()
    except IntegrityError:
        raise HTTPException(409, "Este email já está na lista de exclusões.") from None
    audit(ctx.db, "newsletter_exclusion_added", user_id=ctx.user.id, tenant_id=tid, entity="newsletter_exclusion")
    e = ctx.db.scalar(select(NewsletterExclusion).where(NewsletterExclusion.tenant_id == tid,
                                                        NewsletterExclusion.email == body.email.strip().lower()))
    return excl_out(e)


@router.delete("/exclusions/{eid}", status_code=204)
def remove_exclusion(eid: uuid.UUID, ctx: Ctx = Depends(admin)):
    e = ctx.db.get(NewsletterExclusion, eid)
    if not e:
        raise HTTPException(404, "Exclusão não encontrada.")
    audit(ctx.db, "newsletter_exclusion_removed", user_id=ctx.user.id, tenant_id=e.tenant_id,
          entity="newsletter_exclusion", entity_id=e.id)
    ctx.db.delete(e)


@router.post("/exclusions/import")
async def import_exclusions(file: UploadFile = File(...), ctx: Ctx = Depends(admin)):
    """Importa emails (CSV/Excel) para a lista de exclusões. Usa a coluna "email" ou a primeira coluna."""
    tid = ctx.require_tenant()
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "Ficheiro demasiado grande (máx. 5 MB).")
    try:
        headers, rows = read_table(file.filename or "dados.csv", raw)
    except TabularError as e:
        raise HTTPException(422, str(e)) from None
    norm = [h.strip().lower() for h in headers]
    col = next((i for i, h in enumerate(norm) if h in ("email", "e-mail", "email address", "endereço de email")), 0)
    candidates = [r[col] for r in rows if len(r) > col]
    if headers and EMAIL_RE.match(headers[col].strip()):
        candidates.insert(0, headers[col])  # ficheiro sem cabeçalho
    added = invalid = 0
    for v in candidates:
        if not EMAIL_RE.match((v or "").strip()):
            invalid += 1
        elif _add_exclusion(ctx, tid, v, "Importado de ficheiro", "csv"):
            added += 1
            ctx.db.flush()
    audit(ctx.db, "newsletter_exclusions_imported", user_id=ctx.user.id, tenant_id=tid,
          entity="newsletter_exclusion", data={"added": added, "invalid": invalid})
    return {"added": added, "invalid": invalid, "total": len(candidates)}


@router.get("/exclusions/export")
def export_exclusions(ctx: Ctx = Depends(get_ctx)):
    ctx.require_tenant()
    rows = ctx.db.scalars(select(NewsletterExclusion).order_by(NewsletterExclusion.email)).all()
    data = write_csv(["email", "motivo", "origem", "data"],
                     [[e.email, e.reason or "", e.source, e.created_at.strftime("%d/%m/%Y")] for e in rows])
    return Response(data, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="exclusoes-newsletter.csv"'})
