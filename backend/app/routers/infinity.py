"""Infinity Response: configuração, envio/importação por API oficial HighLevel, ficheiros CSV/Excel e webhook."""
import hmac
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..audit import audit
from ..config import get_settings
from ..db import set_rls
from ..deps import Ctx, admin, get_ctx, get_db
from ..models import ExternalContactLink, ExternalCrmConnection, LeadStatus
from ..serializers import _iso
from ..services import infinity as svc
from ..services.modules import not_contracted, tenant_has
from ..services.platform_http import PlatformError
from ..services.tabular import TabularError
from .webhooks import _read_payload

router = APIRouter(prefix="/infinity", tags=["Infinity Response"])
public = APIRouter(prefix="/public/infinity", tags=["Público: Infinity Response"])


def webhook_url(c: ExternalCrmConnection) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}/api/v1/public/infinity/{c.webhook_key}"


def conn_out(ctx: Ctx, c: ExternalCrmConnection, reveal: bool = False) -> dict:
    links = ctx.db.scalar(select(func.count()).select_from(ExternalContactLink).where(
        ExternalContactLink.tenant_id == c.tenant_id, ExternalContactLink.provider == svc.PROVIDER))
    cfg = c.config or {}
    return {"id": str(c.id), "mode": c.mode, "status": c.status, "last_error": c.last_error,
            "location_id": cfg.get("location_id"), "api_version": cfg.get("api_version") or svc.DEFAULT_VERSION,
            "token_set": bool(svc.token(c)), "missing": svc.missing(c), "status_map": svc.status_map(c),
            "csv_map": svc.csv_map(c), "csv_fields": svc.CSV_FIELDS,
            "statuses": [s.value for s in LeadStatus], "linked_contacts": links,
            "webhook_url": webhook_url(c), "webhook_secret": svc.webhook_secret(c) if reveal else None,
            "last_pull_at": _iso(c.last_pull_at), "last_push_at": _iso(c.last_push_at), "stats": c.stats or {},
            "is_demo": c.is_demo}


def _conn(ctx: Ctx) -> ExternalCrmConnection:
    return svc.get_or_create(ctx.db, ctx.require_tenant())


@router.get("")
def get_connection(ctx: Ctx = Depends(admin)):
    return conn_out(ctx, _conn(ctx))


class ConfigIn(BaseModel):
    location_id: str | None = Field(default=None, max_length=80)
    api_version: str | None = Field(default=None, max_length=20)
    token: str | None = Field(default=None, max_length=500)
    status_map: dict[str, str] | None = None
    csv_map: dict[str, str] | None = None


@router.put("")
def update_config(body: ConfigIn, ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    cfg = dict(c.config or {})
    if body.location_id is not None:
        cfg["location_id"] = body.location_id.strip()
    if body.api_version:
        cfg["api_version"] = body.api_version.strip()
    if body.status_map is not None:
        valid = {s.value for s in LeadStatus}
        cfg["status_map"] = {k: v.strip()[:120] for k, v in body.status_map.items() if k in valid and v.strip()}
    if body.csv_map is not None:
        cfg["csv_map"] = {k: v.strip()[:120] for k, v in body.csv_map.items() if k in svc.CSV_FIELDS and v.strip()}
    c.config = cfg
    if body.token is not None:
        svc.set_token(c, body.token)
        c.mode, c.status = "test", "pending"
    audit(ctx.db, "infinity_config", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="external_crm_connection",
          entity_id=c.id, data={"fields": sorted(k for k, v in body.model_dump(exclude_unset=True).items() if k != "token")
                                + (["token"] if body.token is not None else [])})
    return conn_out(ctx, c)


@router.post("/test")
def test(ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    try:
        total = svc.test(c)
    except svc.InfinityError as e:
        raise HTTPException(422, str(e)) from None
    except PlatformError as e:
        return {"ok": False, "message": str(e), "connection": conn_out(ctx, c)}
    msg = "Ligação válida." + (f" A subconta tem {total} contactos." if total is not None else "")
    return {"ok": True, "message": msg, "connection": conn_out(ctx, c)}


class ModeIn(BaseModel):
    mode: Literal["test", "live"]
    confirm: bool = False


@router.post("/mode")
def set_mode(body: ModeIn, ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    if body.mode == "live":
        if c.is_demo:
            raise HTTPException(422, "Ligações de DEMONSTRAÇÃO nunca enviam dados.")
        if miss := svc.missing(c):
            raise HTTPException(422, "Faltam dados: " + ", ".join(miss))
        if not body.confirm:
            raise HTTPException(400, "Confirme que os contactos passam a ser enviados para a Infinity Response.")
        try:
            svc.test(c)
        except PlatformError as e:
            raise HTTPException(422, f"O teste de ligação falhou: {e}") from None
    c.mode = body.mode
    audit(ctx.db, "infinity_mode", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="external_crm_connection",
          entity_id=c.id, data={"mode": c.mode})
    return conn_out(ctx, c)


@router.post("/webhook/reveal")
def reveal_secret(ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    audit(ctx.db, "infinity_webhook_secret_viewed", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="external_crm_connection", entity_id=c.id)
    return conn_out(ctx, c, reveal=True)


@router.post("/webhook/rotate")
def rotate_secret(ctx: Ctx = Depends(admin)):
    from ..security import encrypt, random_token
    c = _conn(ctx)
    c.webhook_secret_enc = encrypt(random_token(24))
    audit(ctx.db, "infinity_webhook_secret_rotated", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="external_crm_connection", entity_id=c.id)
    return conn_out(ctx, c, reveal=True)


class PushIn(BaseModel):
    contact_ids: list[uuid.UUID] | None = None
    confirm: bool = False


@router.post("/push")
def push(body: PushIn, ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    if c.mode == "live" and not body.confirm:
        raise HTTPException(400, "Confirme o envio dos contactos para a Infinity Response.")
    try:
        return svc.push(ctx.db, c, ctx.user.id, body.contact_ids)
    except svc.InfinityError as e:
        raise HTTPException(422, str(e)) from None
    except PlatformError as e:
        raise HTTPException(502, f"A Infinity Response recusou o pedido: {e}") from None


@router.post("/pull")
def pull(ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    try:
        return svc.pull(ctx.db, c, ctx.user.id)
    except svc.InfinityError as e:
        raise HTTPException(422, str(e)) from None
    except PlatformError as e:
        raise HTTPException(502, f"A Infinity Response recusou o pedido: {e}") from None


@router.post("/import")
async def import_file(file: UploadFile = File(...), ctx: Ctx = Depends(admin)):
    c = _conn(ctx)
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(413, "Ficheiro demasiado grande (máx. 10 MB).")
    try:
        return svc.import_file(ctx.db, c, file.filename or "contactos.csv", raw, ctx.user.id)
    except (TabularError, svc.InfinityError) as e:
        raise HTTPException(422, str(e)) from None


@router.get("/export")
def export_file(fmt: Literal["csv", "xlsx"] = "csv", consent_only: bool = Query(False), ctx: Ctx = Depends(get_ctx)):
    if ctx.role.value not in ("super_admin", "account_manager", "client_admin"):
        raise HTTPException(403, "Não tem permissão para esta operação.")
    c = _conn(ctx)
    data = svc.export_file(ctx.db, c, fmt, consent_only)
    audit(ctx.db, "infinity_export_file", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="external_crm_connection", entity_id=c.id, data={"fmt": fmt, "consent_only": consent_only})
    media = "text/csv; charset=utf-8" if fmt == "csv" else \
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="infinity-response-contactos.{fmt}"'})


# ---------------------------------------------------------------- webhook público


@public.post("/{key}")
async def receive(key: str, request: Request, token: str | None = None,
                  x_dx_webhook_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    """Recebe contactos de um workflow da Infinity Response (ação "Webhook"). Exige o segredo da ligação."""
    ip = request.client.host if request.client else "?"
    if not ratelimit.hit(f"infinity:{key}:{ip}", 120):
        raise HTTPException(429, "Limite de pedidos excedido.")
    set_rls(db, bypass=True)
    c = db.scalar(select(ExternalCrmConnection).where(ExternalCrmConnection.webhook_key == key)) \
        if key.startswith("dxi_") else None
    supplied = x_dx_webhook_token or token or ""
    if not c or not hmac.compare_digest(supplied.encode(), svc.webhook_secret(c).encode()):
        raise HTTPException(401, "Webhook inválido ou token incorreto.")
    if not tenant_has(db, c.tenant_id, "infinity"):
        raise not_contracted("infinity")
    set_rls(db, tenant_ids=[c.tenant_id])
    payload = await _read_payload(request)
    payload.pop("token", None)
    result = svc.apply_inbound(db, c, svc.remote_from_payload(payload), origin="webhook")
    if result == "skipped":
        raise HTTPException(422, "O payload não tem email, telefone nem ID de contacto.")
    c.stats = {**(c.stats or {}), "webhook_received": int((c.stats or {}).get("webhook_received", 0)) + 1}
    return {"ok": True, "result": result}
