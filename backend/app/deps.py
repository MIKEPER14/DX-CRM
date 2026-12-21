"""Dependências FastAPI: sessão de BD, utilizador autenticado e contexto multiempresa."""
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import new_session, set_rls
from .models import STAFF_ROLES, Role, Tenant, User, UserTenantAccess
from .services import mfa as mfa_service
from .services import sessions as session_service
from .services.modules import enforce_path
from .security import SESSION_COOKIE, decode_session_token


def get_db() -> Iterator[Session]:
    s = new_session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


@dataclass
class Ctx:
    user: User
    db: Session
    tenant_ids: list[uuid.UUID] = field(default_factory=list)
    active_tenant_id: uuid.UUID | None = None
    global_view: bool = False  # super admin sem empresa selecionada
    session_id: uuid.UUID | None = None

    @property
    def role(self) -> Role:
        return self.user.role

    @property
    def is_staff(self) -> bool:
        return self.user.role in STAFF_ROLES

    @property
    def can_write(self) -> bool:
        return self.user.role != Role.viewer

    def require_tenant(self) -> uuid.UUID:
        """Empresa onde as escritas vão ocorrer."""
        if self.active_tenant_id:
            return self.active_tenant_id
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Selecione uma empresa para executar esta operação.")


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão inválida ou expirada.")


def get_ctx(
    request: Request,
    db: Session = Depends(get_db),
    x_dx_tenant: str | None = Header(default=None),
) -> Ctx:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise _unauthorized()
    payload = decode_session_token(token)
    if not payload:
        raise _unauthorized()

    # Leitura do utilizador e respetivos acessos com bypass controlado.
    set_rls(db, bypass=True)
    user = db.get(User, uuid.UUID(payload["sub"]))
    if not user or not user.is_active or user.session_version != payload.get("sv"):
        raise _unauthorized()
    session = session_service.validate(db, user, payload.get("sid"))
    if not session:
        raise _unauthorized()

    path = request.url.path
    api_path = path[len("/api/v1"):] if path.startswith("/api/v1") else path
    # 2FA obrigatória para o perfil: até ser ativada só as rotas de autenticação ficam disponíveis.
    if (mfa_service.required_for(user.role.value) and not user.mfa_enabled_at
            and not api_path.startswith("/auth/")):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            {"code": "mfa_setup_required",
                             "message": "Ative a autenticação de dois fatores para continuar."})

    requested: uuid.UUID | None = None
    if x_dx_tenant:
        try:
            requested = uuid.UUID(x_dx_tenant)
        except ValueError:
            raise HTTPException(400, "Empresa inválida.") from None

    ctx = Ctx(user=user, db=db, session_id=session.id)
    if user.role == Role.super_admin:
        if requested:
            tenant = db.get(Tenant, requested)
            if not tenant:
                raise HTTPException(404, "Empresa não encontrada.")
            ctx.tenant_ids = [requested]
            ctx.active_tenant_id = requested
        else:
            ctx.global_view = True
    elif user.role == Role.account_manager:
        allowed = list(
            db.scalars(select(UserTenantAccess.tenant_id).where(UserTenantAccess.user_id == user.id))
        )
        if requested:
            if requested not in allowed:
                raise HTTPException(403, "Sem acesso a esta empresa.")
            ctx.tenant_ids = [requested]
            ctx.active_tenant_id = requested
        else:
            ctx.tenant_ids = allowed
            ctx.active_tenant_id = allowed[0] if len(allowed) == 1 else None
    else:
        if not user.tenant_id:
            raise _unauthorized()
        if requested and requested != user.tenant_id:
            raise HTTPException(403, "Sem acesso a esta empresa.")
        ctx.tenant_ids = [user.tenant_id]
        ctx.active_tenant_id = user.tenant_id

    # Módulos contratados: bloqueia rotas de módulos que a empresa ativa não tem no seu plano.
    enforce_path(db, ctx.tenant_ids, ctx.active_tenant_id, ctx.global_view, api_path)

    # A partir daqui todas as consultas ficam limitadas pelo RLS.
    set_rls(db, tenant_ids=ctx.tenant_ids, bypass=ctx.global_view)
    return ctx


def require_roles(*roles: Role):
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if ctx.user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Não tem permissão para esta operação.")
        return ctx

    return dep


def writer(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if not ctx.can_write:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "O seu perfil é apenas de consulta.")
    return ctx


ADMIN_ROLES = (Role.super_admin, Role.account_manager, Role.client_admin)
admin = require_roles(*ADMIN_ROLES)
