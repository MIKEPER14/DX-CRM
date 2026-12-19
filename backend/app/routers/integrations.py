"""Ligações diretas às plataformas (OAuth por cliente), recursos sincronizados e calendários pessoais."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import set_rls
from ..deps import Ctx, admin, get_ctx, get_db
from ..models import IntegrationAsset, IntegrationConnection, OAuthState, SyncRun, User
from ..services import oauth
from ..services.connectors import KIND_LABELS, PROVIDER_KINDS, ads_search, discover, sync_asset
from ..services.platform_http import PlatformError

router = APIRouter(prefix="/integrations", tags=["Integrações: ligações diretas"])

STATE_TTL = timedelta(minutes=10)
PURPOSES = {("google", "marketing"), ("meta", "marketing"), ("google", "calendar"), ("microsoft", "calendar")}


def conn_out(c: IntegrationConnection) -> dict:
    return {"id": str(c.id), "provider": c.provider, "purpose": c.purpose, "account_email": c.account_email,
            "account_name": c.account_name, "scopes": c.scopes or [], "status": c.status, "last_error": c.last_error,
            "user_id": str(c.user_id) if c.user_id else None,
            "created_at": c.created_at.isoformat() if c.created_at else None}


def asset_out(a: IntegrationAsset) -> dict:
    return {"id": str(a.id), "connection_id": str(a.connection_id), "kind": a.kind,
            "kind_label": KIND_LABELS.get(a.kind, a.kind), "external_id": a.external_id, "name": a.name,
            "parent_id": a.parent_id, "settings": a.settings or {}, "enabled": a.enabled,
            "last_sync_at": a.last_sync_at.isoformat() if a.last_sync_at else None,
            "last_status": a.last_status, "last_error": a.last_error}


def _provider_status() -> dict:
    out = {}
    for p in ("google", "meta", "microsoft"):
        miss = oauth.missing_settings(p)
        out[p] = {"configured": not miss, "missing": miss, "redirect_uri": oauth.redirect_uri(p)}
    out["google"]["ads_missing"] = oauth.google_ads_missing()
    out["google"]["ads_login_customer_id"] = get_settings().google_ads_login_customer_id or None
    return out


@router.get("")
def overview(ctx: Ctx = Depends(admin)):
    q_conn = select(IntegrationConnection).where(IntegrationConnection.purpose == "marketing")
    q_asset = select(IntegrationAsset).order_by(IntegrationAsset.kind, IntegrationAsset.name)
    if ctx.active_tenant_id:
        q_conn = q_conn.where(IntegrationConnection.tenant_id == ctx.active_tenant_id)
        q_asset = q_asset.where(IntegrationAsset.tenant_id == ctx.active_tenant_id)
    return {"providers": _provider_status(), "kinds": KIND_LABELS, "provider_kinds": PROVIDER_KINDS,
            "sync_interval_minutes": get_settings().sync_interval_minutes,
            "connections": [conn_out(c) for c in ctx.db.scalars(q_conn.order_by(IntegrationConnection.created_at))],
            "assets": [asset_out(a) for a in ctx.db.scalars(q_asset)]}


# ---------------------------------------------------------------- OAuth


class StartIn(BaseModel):
    purpose: str = "marketing"


@router.post("/oauth/{provider}/start")
def oauth_start(provider: str, body: StartIn, ctx: Ctx = Depends(get_ctx)):
    if (provider, body.purpose) not in PURPOSES:
        raise HTTPException(404, "Ligação não suportada.")
    if body.purpose == "marketing" and ctx.role.value not in ("super_admin", "account_manager", "client_admin"):
        raise HTTPException(403, "Só os administradores podem ligar contas de marketing.")
    if body.purpose == "calendar" and not ctx.can_write:
        raise HTTPException(403, "O seu perfil é apenas de consulta.")
    tid = ctx.require_tenant()
    miss = oauth.missing_settings(provider)
    if miss:
        raise HTTPException(409, "Credenciais da aplicação em falta no .env: " + ", ".join(miss)
                            + ". Ver docs/ligacoes-plataformas.md.")
    state, verifier, challenge = oauth.new_state()
    ctx.db.execute(delete(OAuthState).where(OAuthState.created_at < datetime.now(UTC) - STATE_TTL))
    ctx.db.add(OAuthState(id=state, tenant_id=tid, user_id=ctx.user.id, provider=provider, purpose=body.purpose,
                          code_verifier=verifier))
    audit(ctx.db, "oauth_started", user_id=ctx.user.id, tenant_id=tid, entity="integration",
          data={"provider": provider, "purpose": body.purpose})
    return {"url": oauth.authorize_url(provider, body.purpose, state, challenge)}


def _back(purpose: str, **q) -> RedirectResponse:
    page = "/integracoes" if purpose == "marketing" else "/configuracoes"
    return RedirectResponse(f"{get_settings().public_base_url.rstrip('/')}{page}?{urlencode(q)}", status_code=303)


@router.get("/oauth/{provider}/callback", include_in_schema=False)
def oauth_callback(provider: str, state: str = "", code: str = "", error: str = "",
                   db: Session = Depends(get_db)):
    """Regresso da plataforma. Não depende do cookie de sessão (SameSite=Strict): valida o `state` de uso único."""
    set_rls(db, bypass=True)
    st = db.get(OAuthState, state) if state else None
    if not st or st.provider != provider:
        return _back("marketing", ligacao="erro", motivo="Pedido de autorização inválido ou já utilizado.")
    db.delete(st)
    db.flush()
    purpose = st.purpose
    if st.created_at < datetime.now(UTC) - STATE_TTL:
        return _back(purpose, ligacao="erro", motivo="O pedido de autorização expirou. Tente novamente.")
    if error or not code:
        return _back(purpose, ligacao="erro", motivo="Autorização cancelada na plataforma.")
    set_rls(db, tenant_ids=[st.tenant_id])
    user = db.get(User, st.user_id)
    try:
        tok = oauth.exchange_code(provider, purpose, code, st.code_verifier)
        email, name = oauth.account_info(provider, tok["access_token"])
    except PlatformError as e:
        return _back(purpose, ligacao="erro", motivo=f"A plataforma recusou a ligação: {e}"[:300])
    q = select(IntegrationConnection).where(IntegrationConnection.tenant_id == st.tenant_id,
                                            IntegrationConnection.provider == provider,
                                            IntegrationConnection.purpose == purpose)
    q = q.where(IntegrationConnection.user_id == st.user_id) if purpose == "calendar" else q.where(
        IntegrationConnection.account_email.is_(email) if email is None else IntegrationConnection.account_email == email)
    conn = db.scalar(q)
    if conn is None or (provider == "meta" and conn.account_name != name):
        conn = IntegrationConnection(tenant_id=st.tenant_id, provider=provider, purpose=purpose, user_id=st.user_id)
        db.add(conn)
    conn.account_email, conn.account_name = email, name
    conn.user_id = st.user_id
    conn.scopes = oauth.SCOPES[(provider, purpose)]
    oauth.store_tokens(conn, tok)
    conn.status, conn.last_error = "active", None
    db.flush()
    audit(db, "integration_connected", user_id=user.id if user else None, tenant_id=st.tenant_id,
          entity="integration_connection", entity_id=conn.id, data={"provider": provider, "purpose": purpose})
    warnings: list[str] = []
    if purpose == "marketing":
        try:
            _, warnings = discover(db, conn)
        except PlatformError as e:
            warnings = [str(e)]
    return _back(purpose, ligacao="ok", fornecedor=provider, **({"avisos": " | ".join(warnings)[:600]} if warnings else {}))


# ---------------------------------------------------------------- Ligações e recursos (administradores)


def _get_conn(ctx: Ctx, cid: uuid.UUID) -> IntegrationConnection:
    c = ctx.db.get(IntegrationConnection, cid)
    if not c or (ctx.active_tenant_id and c.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Ligação não encontrada.")
    return c


def _get_asset(ctx: Ctx, aid: uuid.UUID) -> IntegrationAsset:
    a = ctx.db.get(IntegrationAsset, aid)
    if not a or (ctx.active_tenant_id and a.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Recurso não encontrado.")
    return a


@router.post("/connections/{cid}/discover")
def rediscover(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    c = _get_conn(ctx, cid)
    try:
        new, warnings = discover(ctx.db, c)
    except PlatformError as e:
        raise HTTPException(502, f"A plataforma respondeu com erro: {e}") from None
    return {"new": new, "warnings": warnings}


@router.delete("/connections/{cid}")
def disconnect(cid: uuid.UUID, ctx: Ctx = Depends(admin)):
    c = _get_conn(ctx, cid)
    if c.purpose != "marketing":
        raise HTTPException(404, "Ligação não encontrada.")
    oauth.revoke(c)
    audit(ctx.db, "integration_disconnected", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="integration_connection", entity_id=c.id, data={"provider": c.provider})
    ctx.db.delete(c)
    return {"ok": True}


class AssetPatch(BaseModel):
    enabled: bool


@router.patch("/assets/{aid}")
def update_asset(aid: uuid.UUID, body: AssetPatch, ctx: Ctx = Depends(admin)):
    a = _get_asset(ctx, aid)
    a.enabled = body.enabled
    audit(ctx.db, "integration_asset_updated", user_id=ctx.user.id, tenant_id=a.tenant_id,
          entity="integration_asset", entity_id=a.id, data={"enabled": a.enabled, "kind": a.kind})
    return asset_out(a)


class SyncIn(BaseModel):
    days: int = Field(default=30, ge=1, le=400)


@router.post("/assets/{aid}/sync")
def sync_now(aid: uuid.UUID, body: SyncIn, ctx: Ctx = Depends(admin)):
    a = _get_asset(ctx, aid)
    if not a.enabled:
        raise HTTPException(409, "Ative o recurso antes de sincronizar.")
    run = sync_asset(ctx.db, a, trigger="manual", days=body.days)
    return {"status": run.status, "rows": run.rows, "error": run.error, "asset": asset_out(a)}


@router.get("/sync-runs")
def sync_runs(limit: int = Query(50, ge=1, le=200), ctx: Ctx = Depends(admin)):
    q = select(SyncRun).order_by(SyncRun.started_at.desc()).limit(limit)
    if ctx.active_tenant_id:
        q = q.where(SyncRun.tenant_id == ctx.active_tenant_id)
    names = {a.id: a.name for a in ctx.db.scalars(select(IntegrationAsset))}
    return [{"id": str(r.id), "asset_id": str(r.asset_id) if r.asset_id else None, "asset_name": names.get(r.asset_id),
             "kind": r.kind, "kind_label": KIND_LABELS.get(r.kind, r.kind), "trigger": r.trigger, "status": r.status,
             "rows": r.rows, "error": r.error, "started_at": r.started_at.isoformat(),
             "finished_at": r.finished_at.isoformat() if r.finished_at else None}
            for r in ctx.db.scalars(q)]


@router.get("/google-ads/conversion-actions")
def google_conversion_actions(customer_id: str, ctx: Ctx = Depends(admin)):
    """Ações de conversão do tipo «importação de cliques» da conta Google Ads (para as conversões offline)."""
    tid = ctx.require_tenant()
    a = ctx.db.scalar(select(IntegrationAsset).where(IntegrationAsset.tenant_id == tid,
                                                     IntegrationAsset.kind == "ads_customer",
                                                     IntegrationAsset.external_id == customer_id.replace("-", "")))
    if not a:
        raise HTTPException(404, "Conta Google Ads não ligada a esta empresa.")
    conn = ctx.db.get(IntegrationConnection, a.connection_id)
    try:
        token = oauth.access_token(ctx.db, conn)
        rows = ads_search(token, a.external_id, (a.settings or {}).get("login_customer_id"),
                          "SELECT conversion_action.resource_name, conversion_action.name, conversion_action.status "
                          "FROM conversion_action WHERE conversion_action.type = 'UPLOAD_CLICKS'")
    except PlatformError as e:
        raise HTTPException(502, f"Google Ads: {e}") from None
    return [{"resource_name": r["conversionAction"]["resourceName"], "name": r["conversionAction"].get("name"),
             "status": r["conversionAction"].get("status")} for r in rows]


# ---------------------------------------------------------------- Calendário pessoal (qualquer utilizador)


@router.get("/calendar")
def my_calendars(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(IntegrationConnection).where(IntegrationConnection.purpose == "calendar",
                                                              IntegrationConnection.user_id == ctx.user.id)).all()
    st = _provider_status()
    return {"providers": {p: {"configured": st[p]["configured"], "missing": st[p]["missing"]}
                          for p in ("google", "microsoft")},
            "connections": [conn_out(c) for c in rows]}


@router.delete("/calendar/{cid}")
def disconnect_calendar(cid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    c = ctx.db.get(IntegrationConnection, cid)
    if not c or c.purpose != "calendar" or c.user_id != ctx.user.id:
        raise HTTPException(404, "Ligação não encontrada.")
    oauth.revoke(c)
    audit(ctx.db, "calendar_disconnected", user_id=ctx.user.id, tenant_id=c.tenant_id,
          entity="integration_connection", entity_id=c.id, data={"provider": c.provider})
    ctx.db.delete(c)
    return {"ok": True}


@router.post("/calendar/sync")
def sync_my_calendar(ctx: Ctx = Depends(get_ctx)):
    from ..services.calendar_sync import sync_calendars

    return sync_calendars(ctx.db, user_id=ctx.user.id)
