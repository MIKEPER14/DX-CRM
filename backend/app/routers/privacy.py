"""RGPD: exportação e eliminação de dados pessoais, políticas de retenção e registo de eliminações."""
import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..audit import audit
from ..deps import Ctx, admin
from ..models import Contact, DataErasure, User
from ..services import privacy

router = APIRouter(prefix="/privacy", tags=["RGPD"])

CONFIRM_WORD = "ELIMINAR"


def _contact(ctx: Ctx, cid: uuid.UUID) -> Contact:
    c = ctx.db.get(Contact, cid)
    if not c:
        raise HTTPException(404, "Contacto não encontrado.")
    return c


@router.get("/contacts/{cid}/export")
def export_contact(cid: uuid.UUID, request: Request, ctx: Ctx = Depends(admin)):
    c = _contact(ctx, cid)
    data = privacy.export_contact(ctx.db, c)
    audit(ctx.db, "gdpr_export", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="contact", entity_id=c.id,
          ip=request.client.host if request.client else None)
    name = f"dados-pessoais-{str(c.id)[:8]}-{datetime.now(UTC):%Y%m%d}.json"
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class EraseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    confirm: str


@router.post("/contacts/{cid}/erase")
def erase_contact(cid: uuid.UUID, body: EraseIn, request: Request, ctx: Ctx = Depends(admin)):
    if body.confirm.strip().upper() != CONFIRM_WORD:
        raise HTTPException(400, f"Escreva {CONFIRM_WORD} para confirmar. Esta operação não pode ser desfeita.")
    c = _contact(ctx, cid)
    if c.anonymized_at:
        raise HTTPException(409, "Os dados pessoais deste contacto já foram eliminados.")
    counts = privacy.erase_contact(ctx.db, c, reason=body.reason, user_id=ctx.user.id)
    # O registo de auditoria não guarda dados pessoais: só o identificador e as contagens.
    audit(ctx.db, "gdpr_erasure", user_id=ctx.user.id, tenant_id=c.tenant_id, entity="contact", entity_id=c.id,
          data={"counts": counts}, ip=request.client.host if request.client else None)
    return {"ok": True, "counts": counts}


class RetentionIn(BaseModel):
    retention: dict[str, int]


def _settings_out(ctx: Ctx, tid: uuid.UUID) -> dict:
    row = privacy.get_settings_row(ctx.db, tid)
    return {"retention": {k: int((row.retention or {}).get(k, 0)) for k in privacy.RETENTION_KEYS},
            "labels": privacy.RETENTION_KEYS, "min_days": privacy.MIN_DAYS,
            "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
            "last_result": row.last_result or {},
            "preview": privacy.preview(ctx.db, tid, row.retention or {})}


@router.get("/settings")
def get_settings_(ctx: Ctx = Depends(admin)):
    return _settings_out(ctx, ctx.require_tenant())


@router.post("/settings/preview")
def preview(body: RetentionIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    try:
        r = privacy.clean_retention(body.retention)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return privacy.preview(ctx.db, tid, r)


@router.put("/settings")
def save_settings(body: RetentionIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    try:
        r = privacy.clean_retention(body.retention)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    row = privacy.get_settings_row(ctx.db, tid)
    row.retention, row.updated_by, row.updated_at = r, ctx.user.id, datetime.now(UTC)
    audit(ctx.db, "privacy_retention_updated", user_id=ctx.user.id, tenant_id=tid, data=r)
    return _settings_out(ctx, tid)


class RunIn(BaseModel):
    confirm: bool = False


@router.post("/settings/run")
def run_now(body: RunIn, ctx: Ctx = Depends(admin)):
    if not body.confirm:
        raise HTTPException(400, "Confirme a aplicação das políticas de retenção.")
    tid = ctx.require_tenant()
    result = privacy.apply(ctx.db, tid, user_id=ctx.user.id)
    audit(ctx.db, "privacy_retention_applied", user_id=ctx.user.id, tenant_id=tid, data=result)
    return result


@router.get("/erasures")
def erasures(ctx: Ctx = Depends(admin)):
    q = select(DataErasure).order_by(DataErasure.created_at.desc()).limit(200)
    if ctx.active_tenant_id:
        q = q.where(DataErasure.tenant_id == ctx.active_tenant_id)
    rows = ctx.db.scalars(q).all()
    names = {u.id: u.name for u in ctx.db.scalars(select(User).where(
        User.id.in_({r.requested_by for r in rows if r.requested_by})))} if rows else {}
    return [{"id": str(r.id), "contact_id": str(r.contact_id) if r.contact_id else None, "reason": r.reason,
             "source": r.source, "counts": r.counts, "requested_by": names.get(r.requested_by),
             "created_at": r.created_at.isoformat()} for r in rows]
