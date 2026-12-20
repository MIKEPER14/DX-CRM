from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..services.modules import effective
from .. import ratelimit
from ..audit import audit
from ..config import get_settings
from ..db import set_rls
from ..deps import Ctx, get_ctx, get_db
from ..models import Role, Tenant, User, UserTenantAccess
from ..security import (
    SESSION_COOKIE,
    create_session_token,
    hash_password,
    validate_password_strength,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])

# Hash fixo usado quando o email não existe, para igualar o tempo de resposta.
_DUMMY_HASH = hash_password("dummy-password-Para-Tempo-1")


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class PasswordChangeIn(BaseModel):
    current_password: str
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


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    email = body.email.lower()
    limit = get_settings().login_rate_limit_per_minute
    if not ratelimit.hit(f"login:{ip}", limit) or not ratelimit.hit(f"login:{email}", limit):
        raise HTTPException(429, "Demasiadas tentativas. Aguarde um minuto e tente novamente.")

    set_rls(db, bypass=True)
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    valid = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid or not user.is_active:
        audit(db, "login_failed", data={"email": email}, ip=ip, tenant_id=user.tenant_id if user else None)
        raise HTTPException(401, "Email ou palavra-passe incorretos.")

    user.last_login_at = datetime.now(UTC)
    audit(db, "login", user_id=user.id, tenant_id=user.tenant_id, ip=ip)
    _set_cookie(response, create_session_token(str(user.id), user.session_version))
    return user_payload(db, user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/logout-all")
def logout_all(response: Response, ctx: Ctx = Depends(get_ctx)):
    """Termina todas as sessões ativas do utilizador (gestão de sessões)."""
    set_rls(ctx.db, bypass=True)
    ctx.user.session_version += 1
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
    ctx.user.session_version += 1
    audit(ctx.db, "password_changed", user_id=ctx.user.id, tenant_id=ctx.user.tenant_id)
    _set_cookie(response, create_session_token(str(ctx.user.id), ctx.user.session_version))
    return {"ok": True}
