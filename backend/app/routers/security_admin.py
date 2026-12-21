"""Administração de segurança (utilizadores, sessões, 2FA, bloqueios), monitorização do sistema e matriz de
permissões. As regras de quem pode gerir quem são as mesmas de `routers/admin.py`."""
import json
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, text

from ..audit import audit
from ..config import get_settings
from ..db import set_rls
from ..deps import Ctx, admin, require_roles
from ..models import AuditLog, Role, User, UserSession, WorkflowEvent
from ..services import mfa as mfa_service
from ..services import permissions
from ..services import sessions as session_service
from .auth import create_reset_link

router = APIRouter(tags=["Segurança"])
super_admin = require_roles(Role.super_admin)

SECURITY_ACTIONS = ("login_failed", "login_blocked", "account_locked", "mfa_failed", "mfa_enabled", "mfa_disabled",
                    "mfa_reset", "mfa_recovery_code_used", "password_reset_requested", "password_reset",
                    "password_reset_link_created", "password_changed", "sessions_revoked", "session_revoked",
                    "account_unlocked", "logout_all", "gdpr_export", "gdpr_erasure")


def _target(ctx: Ctx, uid: uuid.UUID) -> User:
    u = ctx.db.get(User, uid)  # RLS: só utilizadores das empresas a que o administrador tem acesso
    if not u:
        raise HTTPException(404, "Utilizador não encontrado.")
    if ctx.role != Role.super_admin and u.role in (Role.super_admin, Role.account_manager):
        raise HTTPException(403, "Não pode gerir utilizadores da Digital Xperience.")
    return u


@router.get("/admin/security/overview")
def overview(ctx: Ctx = Depends(admin)):
    s = get_settings()
    checks = [
        {"key": "https", "label": "Endereço público em HTTPS (PUBLIC_BASE_URL)",
         "ok": s.public_base_url.startswith("https://")},
        {"key": "cookie_secure", "label": "Cookie de sessão só por HTTPS (COOKIE_SECURE=true)", "ok": s.cookie_secure},
        {"key": "mfa_required", "label": "2FA obrigatória para administradores (MFA_REQUIRED_ROLES)",
         "ok": all(mfa_service.required_for(r) for r in ("super_admin", "account_manager", "client_admin"))},
        {"key": "smtp", "label": "Email do sistema configurado (recuperação de palavra-passe)",
         "ok": bool(s.smtp_host and s.smtp_from)},
        {"key": "lockout", "label": "Bloqueio após tentativas falhadas", "ok": s.login_lockout_attempts > 0},
        {"key": "environment", "label": "Ambiente de produção (ENVIRONMENT=production)",
         "ok": s.environment == "production"},
    ]
    return {"checks": checks,
            "settings": {"session_minutes": s.session_minutes, "session_idle_minutes": s.session_idle_minutes,
                         "login_lockout_attempts": s.login_lockout_attempts,
                         "login_lockout_minutes": s.login_lockout_minutes,
                         "password_reset_minutes": s.password_reset_minutes,
                         "mfa_required_roles": [r for r in s.mfa_required_roles.split(",") if r.strip()],
                         "audit_retention_days": s.audit_retention_days}}


@router.get("/admin/security/users")
def security_users(ctx: Ctx = Depends(admin)):
    q = select(User).order_by(User.name)
    if ctx.active_tenant_id:
        q = q.where(User.tenant_id == ctx.active_tenant_id)
    users = ctx.db.scalars(q).all()
    ids = [u.id for u in users]
    now = datetime.now(UTC)
    # user_sessions não tem RLS: contam-se só as sessões dos utilizadores já filtrados acima.
    counts = dict(ctx.db.execute(
        select(UserSession.user_id, func.count()).where(UserSession.user_id.in_(ids), UserSession.revoked_at.is_(None),
                                                        UserSession.expires_at > now)
        .group_by(UserSession.user_id)).all()) if ids else {}
    return [{"id": str(u.id), "name": u.name, "email": u.email, "role": u.role.value, "is_active": u.is_active,
             "is_demo": u.is_demo, "tenant_id": str(u.tenant_id) if u.tenant_id else None,
             "mfa_enabled": bool(u.mfa_enabled_at), "mfa_required": mfa_service.required_for(u.role.value),
             "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
             "password_changed_at": u.password_changed_at.isoformat() if u.password_changed_at else None,
             "locked": bool(u.locked_until and u.locked_until > now),
             "locked_until": u.locked_until.isoformat() if u.locked_until and u.locked_until > now else None,
             "active_sessions": counts.get(u.id, 0),
             "manageable": ctx.role == Role.super_admin or u.role not in (Role.super_admin, Role.account_manager)}
            for u in users]


@router.get("/admin/security/users/{uid}/sessions")
def user_sessions(uid: uuid.UUID, ctx: Ctx = Depends(admin)):
    u = _target(ctx, uid)
    set_rls(ctx.db, bypass=True)
    return [session_service.out(r, ctx.session_id) for r in session_service.active(ctx.db, u.id)]


@router.post("/admin/security/users/{uid}/revoke-sessions")
def revoke_sessions(uid: uuid.UUID, request: Request, ctx: Ctx = Depends(admin)):
    u = _target(ctx, uid)
    if u.id == ctx.user.id:
        raise HTTPException(400, "Para as suas sessões utilize Configurações > Sessões.")
    set_rls(ctx.db, bypass=True)
    u.session_version += 1
    n = session_service.revoke_all(ctx.db, u.id, "administrador")
    audit(ctx.db, "sessions_revoked", user_id=ctx.user.id, tenant_id=u.tenant_id, entity="user", entity_id=u.id,
          data={"count": n}, ip=request.client.host if request.client else None)
    return {"ok": True, "revoked": n}


@router.post("/admin/security/users/{uid}/unlock")
def unlock(uid: uuid.UUID, ctx: Ctx = Depends(admin)):
    u = _target(ctx, uid)
    set_rls(ctx.db, bypass=True)
    u.locked_until, u.failed_logins = None, 0
    audit(ctx.db, "account_unlocked", user_id=ctx.user.id, tenant_id=u.tenant_id, entity="user", entity_id=u.id)
    return {"ok": True}


@router.post("/admin/security/users/{uid}/reset-2fa")
def reset_2fa(uid: uuid.UUID, ctx: Ctx = Depends(admin)):
    """Para quem perdeu o telemóvel e os códigos de recuperação. A pessoa terá de configurar a 2FA de novo."""
    u = _target(ctx, uid)
    if u.id == ctx.user.id:
        raise HTTPException(400, "Não pode repor a sua própria 2FA. Peça a outro administrador.")
    set_rls(ctx.db, bypass=True)
    u.mfa_enabled_at, u.totp_secret_enc, u.recovery_codes, u.mfa_last_counter = None, None, [], None
    u.session_version += 1
    session_service.revoke_all(ctx.db, u.id, "2fa_reposta")
    audit(ctx.db, "mfa_reset", user_id=ctx.user.id, tenant_id=u.tenant_id, entity="user", entity_id=u.id)
    return {"ok": True}


@router.post("/admin/security/users/{uid}/reset-link")
def reset_link(uid: uuid.UUID, request: Request, ctx: Ctx = Depends(admin)):
    """Gera uma ligação de redefinição para entregar à pessoa (útil sem email do sistema configurado)."""
    u = _target(ctx, uid)
    if u.id == ctx.user.id:
        raise HTTPException(400, "Para alterar a sua palavra-passe utilize Configurações.")
    if not u.is_active:
        raise HTTPException(400, "O utilizador está desativado.")
    set_rls(ctx.db, bypass=True)
    link = create_reset_link(ctx.db, u, ip=request.client.host if request.client else None, created_by=ctx.user.id)
    audit(ctx.db, "password_reset_link_created", user_id=ctx.user.id, tenant_id=u.tenant_id, entity="user",
          entity_id=u.id)
    return {"link": link, "expires_minutes": get_settings().password_reset_minutes}


@router.get("/admin/security/events")
def security_events(limit: int = Query(100, le=500), ctx: Ctx = Depends(admin)):
    q = (select(AuditLog).where(AuditLog.action.in_(SECURITY_ACTIONS)).order_by(AuditLog.created_at.desc())
         .limit(limit))
    if ctx.active_tenant_id:
        q = q.where(AuditLog.tenant_id == ctx.active_tenant_id)
    rows = ctx.db.scalars(q).all()
    names = {u.id: u.name for u in ctx.db.scalars(select(User))}
    return [{"id": str(a.id), "action": a.action, "user_name": names.get(a.user_id), "ip": a.ip,
             "entity_id": a.entity_id, "data": a.data, "created_at": a.created_at.isoformat()} for a in rows]


@router.get("/admin/permissions")
def permission_matrix(ctx: Ctx = Depends(admin)):
    return permissions.matrix()


# ---------------------------------------------------------------- monitorização

HEARTBEAT_KEY = "dx:worker:heartbeat"


def _timed(fn):
    t = time.perf_counter()
    try:
        detail = fn()
        return {"ok": True, "ms": round((time.perf_counter() - t) * 1000), "detail": detail}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "ms": round((time.perf_counter() - t) * 1000), "detail": str(e)[:200]}


def _backups() -> dict:
    d = Path(get_settings().backups_dir)
    if not d.is_dir():
        return {"configured": False, "files": [], "last": None}
    files = sorted((p for p in d.iterdir() if p.is_file() and p.name.startswith(("dxcrm-", "uploads-"))),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    status = None
    sf = d / "last_backup.json"
    if sf.is_file():
        try:
            status = json.loads(sf.read_text())
        except ValueError:
            status = None
    db_files = [p for p in files if p.name.startswith("dxcrm-")]
    last = db_files[0] if db_files else None
    return {"configured": True, "status": status,
            "last": {"name": last.name, "size": last.stat().st_size,
                     "at": datetime.fromtimestamp(last.stat().st_mtime, UTC).isoformat()} if last else None,
            "count": len(db_files),
            "files": [{"name": p.name, "size": p.stat().st_size,
                       "at": datetime.fromtimestamp(p.stat().st_mtime, UTC).isoformat()} for p in files[:10]]}


@router.get("/admin/system/status")
def system_status(ctx: Ctx = Depends(super_admin)):
    from ..ratelimit import _redis
    from ..services import llm, vectorstore

    set_rls(ctx.db, bypass=True)

    def db_check():
        with ctx.db.begin_nested():  # uma falha aqui não invalida o resto do pedido
            version = ctx.db.scalar(text("SELECT version_num FROM alembic_version"))
            size = ctx.db.scalar(text("SELECT pg_database_size(current_database())"))
        return {"migration": version, "size_bytes": int(size or 0)}

    def redis_check():
        r = _redis()
        if r is None:
            raise RuntimeError("Redis indisponível")
        r.ping()
        return {"used_memory": r.info("memory").get("used_memory_human")}

    def worker_check():
        r = _redis()
        raw = r.get(HEARTBEAT_KEY) if r is not None else None
        if not raw:
            raise RuntimeError("Sem sinal do worker (serviço «worker» parado?)")
        at = datetime.fromisoformat(raw.decode())
        if datetime.now(UTC) - at > timedelta(minutes=5):
            raise RuntimeError(f"Último sinal do worker há mais de 5 minutos ({at.isoformat()})")
        return {"last_seen": at.isoformat()}

    def qdrant_check():
        if not vectorstore.healthy():
            raise RuntimeError("Qdrant indisponível")
        return None

    def ollama_check():
        st = llm.status()
        if not st["reachable"]:
            raise RuntimeError(st.get("error") or "Ollama indisponível")
        return {"chat_ready": st.get("chat_ready"), "embed_ready": st.get("embed_ready")}

    components = {"database": _timed(db_check), "redis": _timed(redis_check), "worker": _timed(worker_check),
                  "qdrant": _timed(qdrant_check), "ollama": _timed(ollama_check)}
    since = datetime.now(UTC) - timedelta(hours=24)
    queues = {
        "automation_pending": ctx.db.scalar(select(func.count()).select_from(WorkflowEvent)
                                            .where(WorkflowEvent.status == "pending")) or 0,
        "automation_errors_24h": ctx.db.scalar(select(func.count()).select_from(WorkflowEvent)
                                               .where(WorkflowEvent.status == "error",
                                                      WorkflowEvent.created_at >= since)) or 0,
        "failed_logins_24h": ctx.db.scalar(select(func.count()).select_from(AuditLog)
                                           .where(AuditLog.action == "login_failed", AuditLog.created_at >= since)) or 0,
        "active_sessions": ctx.db.scalar(select(func.count()).select_from(UserSession)
                                         .where(UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > datetime.now(UTC))) or 0,
    }
    from ..main import app as fastapi_app

    return {"version": fastapi_app.version, "environment": get_settings().environment,
            "hostname": os.environ.get("HOSTNAME"), "checked_at": datetime.now(UTC).isoformat(),
            "components": components, "queues": queues, "backups": _backups()}
