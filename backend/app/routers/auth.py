import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..services.modules import effective
from .. import ratelimit
from ..audit import audit
from ..config import get_settings
from ..db import set_rls
from ..deps import Ctx, get_ctx, get_db
from ..models import PasswordReset, Role, Tenant, User, UserTenantAccess
from ..security import (
    SESSION_COOKIE,
    create_purpose_token,
    create_session_token,
    decode_purpose_token,
    hash_password,
    random_token,
    token_hash,
    validate_password_strength,
    verify_password,
)
from ..services import mailer
from ..services import mfa as mfa_service
from ..services import sessions as session_service

router = APIRouter(prefix="/auth", tags=["Autenticação"])

# Hash fixo usado quando o email não existe, para igualar o tempo de resposta.
_DUMMY_HASH = hash_password("dummy-password-Para-Tempo-1")


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str


class MfaLoginIn(BaseModel):
    mfa_token: str
    code: str


class CodeIn(BaseModel):
    code: str


class PasswordCodeIn(BaseModel):
    password: str
    code: str = ""


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    new_password: str


def _tenant_summary(t: Tenant) -> dict:
    return {"id": str(t.id), "name": t.name, "slug": t.slug, "is_demo": t.is_demo, "logo_url": t.logo_url,
            "plan": t.plan, "modules": effective(t)}


def user_payload(db: Session, user: User) -> dict:
    set_rls(db, bypass=True)
    if user.role == Role.super_admin:
        tenants = db.scalars(select(Tenant).where(Tenant.archived.is_(False)).order_by(Tenant.name)).all()
    elif user.role == Role.account_manager:
        tenants = db.scalars(
            select(Tenant)
            .join(UserTenantAccess, UserTenantAccess.tenant_id == Tenant.id)
            .where(UserTenantAccess.user_id == user.id, Tenant.archived.is_(False))
            .order_by(Tenant.name)
        ).all()
    else:
        tenants = db.scalars(select(Tenant).where(Tenant.id == user.tenant_id)).all()
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": user.role.value,
        "tenant_id": str(user.tenant_id) if user.tenant_id else None,
        "tenants": [_tenant_summary(t) for t in tenants],
        "mfa_enabled": bool(user.mfa_enabled_at),
        "mfa_setup_required": mfa_service.required_for(user.role.value) and not user.mfa_enabled_at,
    }


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        max_age=s.session_minutes * 60,
        path="/",
    )


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _start_session(db: Session, user: User, request: Request, response: Response, mfa: bool) -> dict:
    user.last_login_at = datetime.now(UTC)
    user.failed_logins = 0
    user.locked_until = None
    row = session_service.create(db, user, request, mfa)
    audit(db, "login", user_id=user.id, tenant_id=user.tenant_id, ip=_ip(request), data={"mfa": mfa})
    _set_cookie(response, create_session_token(str(user.id), user.session_version, str(row.id)))
    return user_payload(db, user)


def _register_failure(db: Session, user: User, ip: str) -> None:
    s = get_settings()
    user.failed_logins = (user.failed_logins or 0) + 1
    if s.login_lockout_attempts > 0 and user.failed_logins >= s.login_lockout_attempts:
        user.locked_until = datetime.now(UTC) + timedelta(minutes=s.login_lockout_minutes)
        user.failed_logins = 0
        audit(db, "account_locked", user_id=user.id, tenant_id=user.tenant_id, ip=ip,
              data={"minutes": s.login_lockout_minutes})


def _locked(user: User | None) -> bool:
    return bool(user and user.locked_until and user.locked_until > datetime.now(UTC))


_LOCKED_MSG = "Conta temporariamente bloqueada por tentativas falhadas. Tente mais tarde ou recupere a palavra-passe."


def _check_second_factor(user: User, code: str) -> str | None:
    """Valida código TOTP (sem reutilização) ou código de recuperação. Devolve o tipo usado ou None."""
    code = (code or "").strip()
    if user.totp_secret_enc and code.replace(" ", "").isdigit():
        counter = mfa_service.verify(mfa_service.decrypt_secret(user.totp_secret_enc), code)
        if counter is not None and (user.mfa_last_counter is None or counter > user.mfa_last_counter):
            user.mfa_last_counter = counter
            return "totp"
        return None
    remaining = mfa_service.use_recovery_code(list(user.recovery_codes or []), code)
    if remaining is not None:
        user.recovery_codes = remaining
        return "recovery"
    return None


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = _ip(request)
    email = body.email.lower()
    limit = get_settings().login_rate_limit_per_minute
    if not ratelimit.hit(f"login:{ip}", limit) or not ratelimit.hit(f"login:{email}", limit):
        raise HTTPException(429, "Demasiadas tentativas. Aguarde um minuto e tente novamente.")

    set_rls(db, bypass=True)
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    valid = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if _locked(user):
        audit(db, "login_blocked", user_id=user.id, tenant_id=user.tenant_id, ip=ip)
        db.commit()
        raise HTTPException(429, _LOCKED_MSG)
    if not user or not valid or not user.is_active:
        if user and not valid:
            _register_failure(db, user, ip)
        audit(db, "login_failed", data={"email": email}, ip=ip, tenant_id=user.tenant_id if user else None)
        db.commit()
        raise HTTPException(401, "Email ou palavra-passe incorretos.")

    if user.mfa_enabled_at:
        # Palavra-passe correta: falta o segundo fator. Nenhuma sessão é criada ainda.
        return {"mfa_required": True,
                "mfa_token": create_purpose_token(str(user.id), user.session_version, "mfa", minutes=5)}
    return _start_session(db, user, request, response, mfa=False)


@router.post("/login/mfa")
def login_mfa(body: MfaLoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = _ip(request)
    payload = decode_purpose_token(body.mfa_token, "mfa")
    if not payload:
        raise HTTPException(401, "O pedido de início de sessão expirou. Introduza novamente as credenciais.")
    limit = get_settings().login_rate_limit_per_minute
    if not ratelimit.hit(f"mfa:{payload['sub']}", limit) or not ratelimit.hit(f"mfa-ip:{ip}", limit):
        raise HTTPException(429, "Demasiadas tentativas. Aguarde um minuto e tente novamente.")
    set_rls(db, bypass=True)
    user = db.get(User, uuid.UUID(payload["sub"]))
    if not user or not user.is_active or user.session_version != payload.get("sv") or not user.mfa_enabled_at:
        raise HTTPException(401, "O pedido de início de sessão expirou. Introduza novamente as credenciais.")
    if _locked(user):
        raise HTTPException(429, _LOCKED_MSG)
    kind = _check_second_factor(user, body.code)
    if not kind:
        _register_failure(db, user, ip)
        audit(db, "mfa_failed", user_id=user.id, tenant_id=user.tenant_id, ip=ip)
        db.commit()
        raise HTTPException(401, "Código inválido.")
    if kind == "recovery":
        audit(db, "mfa_recovery_code_used", user_id=user.id, tenant_id=user.tenant_id, ip=ip,
              data={"remaining": len(user.recovery_codes or [])})
    return _start_session(db, user, request, response, mfa=True)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    from ..security import decode_session_token

    token = request.cookies.get(SESSION_COOKIE)
    payload = decode_session_token(token) if token else None
    if payload and payload.get("sid"):
        set_rls(db, bypass=True)
        try:
            session_service.revoke(db, uuid.UUID(payload["sid"]), "logout")
        except ValueError:
            pass
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/logout-all")
def logout_all(response: Response, ctx: Ctx = Depends(get_ctx)):
    """Termina todas as sessões ativas do utilizador (gestão de sessões)."""
    set_rls(ctx.db, bypass=True)
    ctx.user.session_version += 1
    session_service.revoke_all(ctx.db, ctx.user.id, "logout_todas")
    audit(ctx.db, "logout_all", user_id=ctx.user.id, tenant_id=ctx.user.tenant_id)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    return user_payload(ctx.db, ctx.user)


@router.post("/password")
def change_password(body: PasswordChangeIn, response: Response, ctx: Ctx = Depends(get_ctx)):
    if not verify_password(body.current_password, ctx.user.password_hash):
        raise HTTPException(400, "A palavra-passe atual está incorreta.")
    if err := validate_password_strength(body.new_password):
        raise HTTPException(400, err)
    set_rls(ctx.db, bypass=True)
    ctx.user.password_hash = hash_password(body.new_password)
    ctx.user.password_changed_at = datetime.now(UTC)
    ctx.user.session_version += 1
    # As outras sessões terminam; a atual continua com um token novo.
    session_service.revoke_all(ctx.db, ctx.user.id, "palavra_passe", except_sid=ctx.session_id)
    audit(ctx.db, "password_changed", user_id=ctx.user.id, tenant_id=ctx.user.tenant_id)
    _set_cookie(response, create_session_token(str(ctx.user.id), ctx.user.session_version, str(ctx.session_id)))
    return {"ok": True}


# ---------------------------------------------------------------- sessões

@router.get("/sessions")
def my_sessions(ctx: Ctx = Depends(get_ctx)):
    set_rls(ctx.db, bypass=True)
    return [session_service.out(r, ctx.session_id) for r in session_service.active(ctx.db, ctx.user.id)]


@router.delete("/sessions/{sid}")
def end_session(sid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    set_rls(ctx.db, bypass=True)
    if sid == ctx.session_id:
        raise HTTPException(400, "Para terminar a sessão atual utilize «Terminar sessão».")
    owned = {r.id for r in session_service.active(ctx.db, ctx.user.id)}
    if sid not in owned:
        raise HTTPException(404, "Sessão não encontrada.")
    session_service.revoke(ctx.db, sid, "utilizador")
    audit(ctx.db, "session_revoked", user_id=ctx.user.id, tenant_id=ctx.user.tenant_id, entity="user_session",
          entity_id=sid)
    return {"ok": True}


# ---------------------------------------------------------------- 2FA

@router.get("/2fa")
def mfa_status(ctx: Ctx = Depends(get_ctx)):
    u = ctx.user
    return {"enabled": bool(u.mfa_enabled_at), "enabled_at": u.mfa_enabled_at.isoformat() if u.mfa_enabled_at else None,
            "recovery_codes_left": len(u.recovery_codes or []) if u.mfa_enabled_at else 0,
            "required": mfa_service.required_for(u.role.value)}


@router.post("/2fa/setup")
def mfa_setup(ctx: Ctx = Depends(get_ctx)):
    """Gera um novo segredo (ainda inativo). Só fica ativo depois de confirmado com um código."""
    if ctx.user.mfa_enabled_at:
        raise HTTPException(409, "A autenticação de dois fatores já está ativa.")
    set_rls(ctx.db, bypass=True)
    secret = mfa_service.new_secret()
    ctx.user.totp_secret_enc = mfa_service.encrypt_secret(secret)
    ctx.user.mfa_last_counter = None
    uri = mfa_service.otpauth_uri(secret, ctx.user.email)
    return {"secret": secret, "otpauth_uri": uri, "qr": mfa_service.qr_svg(uri)}


@router.post("/2fa/enable")
def mfa_enable(body: CodeIn, request: Request, ctx: Ctx = Depends(get_ctx)):
    u = ctx.user
    if u.mfa_enabled_at:
        raise HTTPException(409, "A autenticação de dois fatores já está ativa.")
    if not u.totp_secret_enc:
        raise HTTPException(400, "Comece por gerar o código QR.")
    if not ratelimit.hit(f"mfa-enable:{u.id}", 10):
        raise HTTPException(429, "Demasiadas tentativas. Aguarde um minuto.")
    counter = mfa_service.verify(mfa_service.decrypt_secret(u.totp_secret_enc), body.code)
    if counter is None:
        raise HTTPException(400, "Código inválido. Confirme a hora do telemóvel e tente novamente.")
    set_rls(ctx.db, bypass=True)
    codes, hashes = mfa_service.new_recovery_codes()
    u.mfa_enabled_at = datetime.now(UTC)
    u.mfa_last_counter = counter
    u.recovery_codes = hashes
    # Outras sessões abertas sem 2FA terminam.
    session_service.revoke_all(ctx.db, u.id, "2fa_ativada", except_sid=ctx.session_id)
    audit(ctx.db, "mfa_enabled", user_id=u.id, tenant_id=u.tenant_id, ip=_ip(request))
    return {"enabled": True, "recovery_codes": codes}


def _require_password_and_code(u: User, body: PasswordCodeIn, need_code: bool = True) -> None:
    if not ratelimit.hit(f"mfa-manage:{u.id}", 10):
        raise HTTPException(429, "Demasiadas tentativas. Aguarde um minuto.")
    if not verify_password(body.password, u.password_hash):
        raise HTTPException(400, "A palavra-passe está incorreta.")
    if need_code and not _check_second_factor(u, body.code):
        raise HTTPException(400, "Código inválido.")


@router.post("/2fa/disable")
def mfa_disable(body: PasswordCodeIn, request: Request, ctx: Ctx = Depends(get_ctx)):
    u = ctx.user
    if not u.mfa_enabled_at:
        raise HTTPException(409, "A autenticação de dois fatores não está ativa.")
    if mfa_service.required_for(u.role.value):
        raise HTTPException(403, "A autenticação de dois fatores é obrigatória para o seu perfil.")
    set_rls(ctx.db, bypass=True)
    _require_password_and_code(u, body)
    u.mfa_enabled_at = None
    u.totp_secret_enc = None
    u.recovery_codes = []
    u.mfa_last_counter = None
    audit(ctx.db, "mfa_disabled", user_id=u.id, tenant_id=u.tenant_id, ip=_ip(request))
    return {"enabled": False}


@router.post("/2fa/recovery-codes")
def mfa_new_recovery_codes(body: PasswordCodeIn, ctx: Ctx = Depends(get_ctx)):
    u = ctx.user
    if not u.mfa_enabled_at:
        raise HTTPException(409, "A autenticação de dois fatores não está ativa.")
    set_rls(ctx.db, bypass=True)
    _require_password_and_code(u, body)
    codes, hashes = mfa_service.new_recovery_codes()
    u.recovery_codes = hashes
    audit(ctx.db, "mfa_recovery_codes_regenerated", user_id=u.id, tenant_id=u.tenant_id)
    return {"recovery_codes": codes}


# ---------------------------------------------------------------- recuperação de palavra-passe

FORGOT_MSG = ("Se existir uma conta ativa com este email, foi enviada uma ligação para redefinir a palavra-passe. "
              "Se não receber nada, peça ao administrador uma ligação de redefinição.")


def create_reset_link(db: Session, user: User, *, ip: str | None = None, created_by: uuid.UUID | None = None) -> str:
    """Cria um token de uso único (só o hash fica guardado) e devolve a ligação completa."""
    s = get_settings()
    db.execute(update(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
               .values(used_at=datetime.now(UTC)))  # invalida pedidos anteriores
    token = random_token(32)
    db.add(PasswordReset(user_id=user.id, token_hash=token_hash(token), requested_ip=ip, created_by=created_by,
                         expires_at=datetime.now(UTC) + timedelta(minutes=s.password_reset_minutes)))
    return f"{s.public_base_url.rstrip('/')}/redefinir-palavra-passe?token={token}"


@router.post("/password/forgot")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    ip = _ip(request)
    email = body.email.lower()
    if not ratelimit.hit(f"forgot:{ip}", 5, 300) or not ratelimit.hit(f"forgot:{email}", 3, 900):
        raise HTTPException(429, "Demasiados pedidos. Aguarde alguns minutos.")
    set_rls(db, bypass=True)
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user and user.is_active and not user.is_demo:
        link = create_reset_link(db, user, ip=ip)
        sent = False
        try:
            sent = mailer.send(user.email, "DX-CRM: redefinir palavra-passe",
                               f"Olá {user.name},\n\nRecebemos um pedido para redefinir a sua palavra-passe do DX-CRM.\n"
                               f"Utilize esta ligação nos próximos {get_settings().password_reset_minutes} minutos:\n\n"
                               f"{link}\n\nSe não fez este pedido, ignore este email.\n")
        except Exception:  # noqa: BLE001 - nunca revelar ao público se o envio falhou
            sent = False
        audit(db, "password_reset_requested", user_id=user.id, tenant_id=user.tenant_id, ip=ip,
              data={"email_sent": sent})
    else:
        audit(db, "password_reset_requested", data={"email": email, "unknown": True}, ip=ip)
    return {"ok": True, "message": FORGOT_MSG}


@router.post("/password/reset")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    ip = _ip(request)
    if not ratelimit.hit(f"reset:{ip}", 10):
        raise HTTPException(429, "Demasiadas tentativas. Aguarde um minuto.")
    set_rls(db, bypass=True)
    row = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == token_hash(body.token)))
    now = datetime.now(UTC)
    if not row or row.used_at or row.expires_at <= now:
        raise HTTPException(400, "A ligação é inválida ou expirou. Peça uma nova.")
    if err := validate_password_strength(body.new_password):
        raise HTTPException(400, err)
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(400, "A ligação é inválida ou expirou. Peça uma nova.")
    row.used_at = now
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = now
    user.session_version += 1
    user.failed_logins = 0
    user.locked_until = None
    session_service.revoke_all(db, user.id, "redefinicao")
    audit(db, "password_reset", user_id=user.id, tenant_id=user.tenant_id, ip=ip)
    return {"ok": True}
