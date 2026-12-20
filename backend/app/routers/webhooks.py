"""Gerador de webhooks (administração) e endpoint público de receção de leads."""
import hmac
import json
import uuid
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import ratelimit
from ..audit import audit
from ..config import get_settings
from ..db import set_rls
from ..services.modules import not_contracted, tenant_has
from ..deps import Ctx, admin, get_db
from ..models import Pipeline, Stage, User, Webhook, WebhookEvent
from ..security import decrypt, encrypt, random_token
from ..services.ingest import IngestError, idempotency_key, ingest_lead, normalize

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])
public = APIRouter(prefix="/hooks", tags=["Receção pública de leads"])

KINDS = {"generic", "wordpress", "elementor", "cf7", "gravity", "meta", "rafael", "n8n", "zapier", "infinity"}


class WebhookIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = "generic"
    form_name: str | None = None
    source: str | None = None
    channel: str = "website"
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    default_tags: list[str] = []
    field_mapping: dict[str, str] = {}
    assign_owner_ids: list[uuid.UUID] = []
    is_active: bool = True


class TestIn(BaseModel):
    payload: dict


def _url(w: Webhook) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}/api/v1/hooks/{w.public_id}"


def webhook_out(db: Session, w: Webhook, with_secret: bool = False) -> dict:
    stats = db.execute(
        select(WebhookEvent.status, func.count()).where(WebhookEvent.webhook_id == w.id).group_by(WebhookEvent.status)
    ).all()
    last = db.scalar(select(func.max(WebhookEvent.received_at)).where(WebhookEvent.webhook_id == w.id))
    d = {
        "id": str(w.id),
        "tenant_id": str(w.tenant_id),
        "name": w.name,
        "kind": w.kind,
        "form_name": w.form_name,
        "source": w.source,
        "channel": w.channel,
        "pipeline_id": str(w.pipeline_id),
        "stage_id": str(w.stage_id),
        "default_tags": w.default_tags or [],
        "field_mapping": w.field_mapping or {},
        "assign_owner_ids": w.assign_owner_ids or [],
        "is_active": w.is_active,
        "is_demo": w.is_demo,
        "url": _url(w),
        "stats": {s: c for s, c in stats},
        "last_received_at": last.isoformat() if last else None,
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }
    if with_secret:
        d["secret"] = decrypt(w.secret_encrypted)
    return d


def _validate_targets(ctx: Ctx, body: WebhookIn, tenant_id: uuid.UUID) -> None:
    p = ctx.db.get(Pipeline, body.pipeline_id)
    s = ctx.db.get(Stage, body.stage_id)
    if not p or p.tenant_id != tenant_id or not s or s.pipeline_id != p.id or s.archived:
        raise HTTPException(422, "Funil ou coluna de destino inválidos.")
    if body.kind not in KINDS:
        raise HTTPException(422, "Tipo de webhook inválido.")
    for uid in body.assign_owner_ids:
        u = ctx.db.get(User, uid)
        if not u or u.tenant_id != tenant_id or not u.is_active:
            raise HTTPException(422, "Comercial inválido na lista de atribuição.")


@router.get("")
def list_webhooks(ctx: Ctx = Depends(admin)):
    q = select(Webhook).order_by(Webhook.created_at.desc())
    if ctx.active_tenant_id:
        q = q.where(Webhook.tenant_id == ctx.active_tenant_id)
    return [webhook_out(ctx.db, w) for w in ctx.db.scalars(q).all()]


@router.post("", status_code=201)
def create_webhook(body: WebhookIn, ctx: Ctx = Depends(admin)):
    tenant_id = ctx.require_tenant()
    _validate_targets(ctx, body, tenant_id)
    w = Webhook(
        tenant_id=tenant_id,
        public_id=random_token(18),
        secret_encrypted=encrypt(random_token(32)),
        **body.model_dump(exclude={"assign_owner_ids"}),
        assign_owner_ids=[str(u) for u in body.assign_owner_ids],
    )
    ctx.db.add(w)
    ctx.db.flush()
    audit(ctx.db, "webhook_created", user_id=ctx.user.id, tenant_id=tenant_id, entity="webhook", entity_id=w.id)
    return webhook_out(ctx.db, w, with_secret=True)


def _get(ctx: Ctx, wid: uuid.UUID) -> Webhook:
    w = ctx.db.get(Webhook, wid)
    if not w:
        raise HTTPException(404, "Webhook não encontrado.")
    return w


@router.get("/{wid}")
def get_webhook(wid: uuid.UUID, ctx: Ctx = Depends(admin)):
    return webhook_out(ctx.db, _get(ctx, wid), with_secret=True)


@router.put("/{wid}")
def update_webhook(wid: uuid.UUID, body: WebhookIn, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    _validate_targets(ctx, body, w.tenant_id)
    for k, v in body.model_dump(exclude={"assign_owner_ids"}).items():
        setattr(w, k, v)
    w.assign_owner_ids = [str(u) for u in body.assign_owner_ids]
    audit(ctx.db, "webhook_updated", user_id=ctx.user.id, tenant_id=w.tenant_id, entity="webhook", entity_id=w.id)
    return webhook_out(ctx.db, w, with_secret=True)


@router.post("/{wid}/rotate-secret")
def rotate(wid: uuid.UUID, ctx: Ctx = Depends(admin)):
    w = _get(ctx, wid)
    w.secret_encrypted = encrypt(random_token(32))
    audit(ctx.db, "webhook_secret_rotated", user_id=ctx.user.id, tenant_id=w.tenant_id, entity="webhook",
          entity_id=w.id)
    return webhook_out(ctx.db, w, with_secret=True)


@router.delete("/{wid}")
def delete_webhook(wid: uuid.UUID, ctx: Ctx = Depends(admin)):
    """Desativa o webhook (as leads já recebidas mantêm-se)."""
    w = _get(ctx, wid)
    w.is_active = False
    audit(ctx.db, "webhook_disabled", user_id=ctx.user.id, tenant_id=w.tenant_id, entity="webhook", entity_id=w.id)
    return {"ok": True}


@router.post("/{wid}/test")
def test_webhook(wid: uuid.UUID, body: TestIn, ctx: Ctx = Depends(admin)):
    """Valida e mapeia um payload de exemplo SEM criar contactos, leads ou oportunidades."""
    w = _get(ctx, wid)
    try:
        data = normalize(body.payload, w.field_mapping)
        ok, error = True, None
    except IngestError as e:
        data, ok, error = {}, False, str(e)
    ctx.db.add(
        WebhookEvent(
            tenant_id=w.tenant_id,
            webhook_id=w.id,
            idempotency_key=f"test:{uuid.uuid4()}",
            status="test",
            payload=body.payload,
            result={k: (str(v) if v is not None and not isinstance(v, (dict, list, bool)) else v)
                    for k, v in data.items()},
            error=error,
        )
    )
    return {
        "ok": ok,
        "error": error,
        "normalized": json.loads(json.dumps(data, default=str)),
        "note": "Modo de teste: nenhum registo foi criado.",
    }


@router.get("/{wid}/events")
def events(wid: uuid.UUID, limit: int = Query(50, le=200), ctx: Ctx = Depends(admin)):
    _get(ctx, wid)
    rows = ctx.db.scalars(
        select(WebhookEvent).where(WebhookEvent.webhook_id == wid).order_by(WebhookEvent.received_at.desc()).limit(limit)
    ).all()
    return [
        {"id": str(e.id), "status": e.status, "payload": e.payload, "result": e.result, "error": e.error,
         "idempotency_key": e.idempotency_key, "received_at": e.received_at.isoformat()}
        for e in rows
    ]


# ---------- Endpoint público ----------


async def _read_payload(request: Request) -> dict:
    ctype = request.headers.get("content-type", "")
    raw = await request.body()
    if len(raw) > 256_000:
        raise HTTPException(413, "Payload demasiado grande.")
    if "application/json" in ctype or raw.strip().startswith(b"{"):
        try:
            data = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise HTTPException(400, "JSON inválido.") from None
        if not isinstance(data, dict):
            raise HTTPException(400, "O payload tem de ser um objeto JSON.")
        return data
    parsed = parse_qs(raw.decode(errors="replace"), keep_blank_values=True)
    return {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}


@public.post("/{public_id}")
async def receive(
    public_id: str,
    request: Request,
    token: str | None = Query(default=None, description="Alternativa ao cabeçalho X-DX-Webhook-Token"),
    x_dx_webhook_token: str | None = Header(default=None),
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    if not ratelimit.hit(f"hook:{public_id}", get_settings().webhook_rate_limit_per_minute):
        raise HTTPException(429, "Limite de pedidos excedido.")
    set_rls(db, bypass=True)
    w = db.scalar(select(Webhook).where(Webhook.public_id == public_id))
    supplied = x_dx_webhook_token or token or ""
    if not w or not w.is_active or not hmac.compare_digest(supplied.encode(), decrypt(w.secret_encrypted).encode()):
        raise HTTPException(401, "Webhook inválido ou token incorreto.")
    if not tenant_has(db, w.tenant_id, "captacao"):
        raise not_contracted("captacao")
    # A partir daqui, apenas a empresa dona do webhook.
    set_rls(db, tenant_ids=[w.tenant_id])

    payload = await _read_payload(request)
    payload.pop("token", None)
    key = idempotency_key(payload, idempotency_key_header)
    dup = db.scalar(
        select(WebhookEvent).where(
            WebhookEvent.webhook_id == w.id, WebhookEvent.idempotency_key == key, WebhookEvent.status == "processed"
        )
    )
    if dup:
        db.add(WebhookEvent(tenant_id=w.tenant_id, webhook_id=w.id, idempotency_key=key, status="duplicate",
                            payload=payload, result=dup.result))
        return {"status": "duplicate", **(dup.result or {})}

    try:
        data = normalize(payload, w.field_mapping)
    except IngestError as e:
        db.add(WebhookEvent(tenant_id=w.tenant_id, webhook_id=w.id, idempotency_key=key, status="error",
                            payload=payload, error=str(e)))
        db.commit()
        raise HTTPException(422, str(e)) from None

    pipeline = db.get(Pipeline, w.pipeline_id)
    stage = db.get(Stage, w.stage_id)
    owner_id = None
    if w.assign_owner_ids:
        owner_id = uuid.UUID(w.assign_owner_ids[w.round_robin_index % len(w.assign_owner_ids)])
        w.round_robin_index += 1
    agent = "rafael" if w.kind == "rafael" else None
    channel = w.channel or ("chat" if agent else "website")
    try:
        with db.begin_nested():
            result = ingest_lead(
                db,
                tenant_id=w.tenant_id,
                data=data,
                pipeline=pipeline,
                stage=stage,
                source=w.source,
                channel=channel,
                agent=agent,
                form_name=w.form_name,
                webhook=w,
                owner_id=owner_id,
                extra_tags=w.default_tags,
                is_demo=w.is_demo,
            )
            db.add(WebhookEvent(tenant_id=w.tenant_id, webhook_id=w.id, idempotency_key=key, status="processed",
                                payload=payload, result=result.as_dict()))
            db.flush()
    except IntegrityError:
        # Pedido concorrente com a mesma chave de idempotência.
        return {"status": "duplicate"}
    return {"status": "processed", **result.as_dict()}
