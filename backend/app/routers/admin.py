"""Administração: clientes (empresas), utilizadores, auditoria e pesquisa global."""
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, or_, select

from ..audit import audit
from ..db import set_rls
from ..deps import ADMIN_ROLES, Ctx, admin, get_ctx, require_roles
from ..models import (
    AuditLog,
    Contact,
    Opportunity,
    Role,
    Tenant,
    User,
    UserTenantAccess,
)
from ..security import hash_password, validate_password_strength
from ..services.sessions import revoke_all as revoke_all_sessions
from ..services.modules import PLAN_LABELS, apply_plan, catalog, effective
from ..services.pipelines import create_pipeline
from .opportunities import scope_opportunities

router = APIRouter(tags=["Administração"])
super_admin = require_roles(Role.super_admin)


class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    sector: str | None = None
    plan: str = "standard"
    modules: list[str] | None = None
    logo_url: str | None = Field(default=None, max_length=500)


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    sector: str | None = None
    plan: str | None = None
    modules: list[str] | None = None
    logo_url: str | None = Field(default=None, max_length=500)
    archived: bool | None = None


class UserIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=200)
    role: Role
    password: str
    tenant_id: uuid.UUID | None = None
    assigned_tenant_ids: list[uuid.UUID] = []


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = None
    assigned_tenant_ids: list[uuid.UUID] | None = None


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "empresa")[:60]


def tenant_out(t: Tenant, counts: dict | None = None) -> dict:
    return {"id": str(t.id), "name": t.name, "slug": t.slug, "sector": t.sector, "plan": t.plan,
            "plan_label": PLAN_LABELS.get(t.plan, t.plan), "modules": effective(t),
            "restricted": t.modules is not None, "logo_url": t.logo_url, "is_demo": t.is_demo, "archived": t.archived,
            "created_at": t.created_at.isoformat() if t.created_at else None, **(counts or {})}


@router.get("/tenants/plans")
def plans_catalog(ctx: Ctx = Depends(admin)):
    """Catálogo de módulos e planos comerciais (Base, Pro, Premium, Personalizado)."""
    return catalog()


@router.get("/tenants")
def list_tenants(ctx: Ctx = Depends(get_ctx)):
    q = select(Tenant).order_by(Tenant.name)
    if ctx.role == Role.account_manager:
        q = q.join(UserTenantAccess, UserTenantAccess.tenant_id == Tenant.id).where(UserTenantAccess.user_id == ctx.user.id)
    elif ctx.role != Role.super_admin:
        q = q.where(Tenant.id.in_(ctx.tenant_ids))
    rows = ctx.db.scalars(q).all()
    out = []
    for t in rows:
        counts = {
            "contacts": ctx.db.scalar(select(func.count()).select_from(Contact).where(Contact.tenant_id == t.id)),
            "users": ctx.db.scalar(select(func.count()).select_from(User).where(User.tenant_id == t.id)),
        }
        out.append(tenant_out(t, counts))
    return out


@router.post("/tenants", status_code=201)
def create_tenant(body: TenantIn, ctx: Ctx = Depends(super_admin)):
    set_rls(ctx.db, bypass=True)
    slug = _slug(body.name)
    base, i = slug, 2
    while ctx.db.scalar(select(Tenant.id).where(Tenant.slug == slug)):
        slug, i = f"{base}-{i}", i + 1
    t = Tenant(name=body.name, slug=slug, sector=body.sector, plan="standard", logo_url=body.logo_url)
    apply_plan(t, body.plan, body.modules)
    ctx.db.add(t)
    ctx.db.flush()
    create_pipeline(ctx.db, t.id, "Funil Comercial Geral", is_default=True)
    audit(ctx.db, "tenant_created", user_id=ctx.user.id, tenant_id=t.id, entity="tenant", entity_id=t.id)
    return tenant_out(t)


@router.patch("/tenants/{tid}")
def update_tenant(tid: uuid.UUID, body: TenantUpdate, ctx: Ctx = Depends(admin)):
    if ctx.role != Role.super_admin and tid not in ctx.tenant_ids:
        raise HTTPException(403, "Sem acesso a esta empresa.")
    t = ctx.db.get(Tenant, tid)
    if not t:
        raise HTTPException(404, "Empresa não encontrada.")
    data = body.model_dump(exclude_unset=True)
    if ctx.role != Role.super_admin and ({"plan", "modules", "archived"} & set(data)):
        raise HTTPException(403, "Apenas o Super Administrador pode alterar o plano, os módulos ou arquivar empresas.")
    if "plan" in data or "modules" in data:
        before = {"plan": t.plan, "modules": effective(t)}
        apply_plan(t, data.pop("plan", None), data.pop("modules", None))
        audit(ctx.db, "tenant_plan_changed", user_id=ctx.user.id, tenant_id=t.id, entity="tenant", entity_id=t.id,
              data={"before": before, "after": {"plan": t.plan, "modules": effective(t)}})
    for k, v in data.items():
        setattr(t, k, v)
    audit(ctx.db, "tenant_updated", user_id=ctx.user.id, tenant_id=t.id, entity="tenant", entity_id=t.id, data=data)
    return tenant_out(t)


# ---------- Utilizadores ----------


def _user_out(u: User, assigned: list | None = None) -> dict:
    return {"id": str(u.id), "email": u.email, "name": u.name, "role": u.role.value,
            "tenant_id": str(u.tenant_id) if u.tenant_id else None, "is_active": u.is_active, "is_demo": u.is_demo,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "assigned_tenant_ids": [str(x) for x in (assigned or [])]}


def _check_role_assignment(ctx: Ctx, role: Role, tenant_id: uuid.UUID | None) -> None:
    if ctx.role == Role.super_admin:
        if role in (Role.super_admin, Role.account_manager) and tenant_id:
            raise HTTPException(422, "Utilizadores da Digital Xperience não pertencem a uma empresa cliente.")
        if role not in (Role.super_admin, Role.account_manager) and not tenant_id:
            raise HTTPException(422, "Indique a empresa do utilizador.")
        return
    if role in (Role.super_admin, Role.account_manager):
        raise HTTPException(403, "Não pode atribuir perfis da Digital Xperience.")
    if not tenant_id or tenant_id not in ctx.tenant_ids:
        raise HTTPException(403, "Só pode gerir utilizadores das suas empresas.")


@router.get("/users")
def list_users(ctx: Ctx = Depends(admin)):
    q = select(User).order_by(User.name)
    if ctx.active_tenant_id:
        q = q.where(User.tenant_id == ctx.active_tenant_id)
    users = ctx.db.scalars(q).all()
    access = {}
    if ctx.role == Role.super_admin:
        for uid, tid in ctx.db.execute(select(UserTenantAccess.user_id, UserTenantAccess.tenant_id)).all():
            access.setdefault(uid, []).append(tid)
    return [_user_out(u, access.get(u.id)) for u in users]


@router.post("/users", status_code=201)
def create_user(body: UserIn, ctx: Ctx = Depends(admin)):
    tenant_id = body.tenant_id
    if tenant_id is None and body.role not in (Role.super_admin, Role.account_manager):
        tenant_id = ctx.active_tenant_id
    _check_role_assignment(ctx, body.role, tenant_id)
    if err := validate_password_strength(body.password):
        raise HTTPException(422, err)
    set_rls(ctx.db, bypass=True)  # verificação de email único em todas as empresas
    if ctx.db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Já existe um utilizador com este email.")
    u = User(email=body.email.lower(), name=body.name, role=body.role, tenant_id=tenant_id,
             password_hash=hash_password(body.password))
    ctx.db.add(u)
    ctx.db.flush()
    if body.role == Role.account_manager:
        for tid in body.assigned_tenant_ids:
            ctx.db.add(UserTenantAccess(user_id=u.id, tenant_id=tid))
    audit(ctx.db, "user_created", user_id=ctx.user.id, tenant_id=tenant_id, entity="user", entity_id=u.id,
          data={"role": body.role.value})
    return _user_out(u, body.assigned_tenant_ids)


@router.patch("/users/{uid}")
def update_user(uid: uuid.UUID, body: UserUpdate, ctx: Ctx = Depends(admin)):
    u = ctx.db.get(User, uid)
    if not u:
        raise HTTPException(404, "Utilizador não encontrado.")
    if ctx.role != Role.super_admin and (u.role in (Role.super_admin, Role.account_manager)):
        raise HTTPException(403, "Não pode alterar utilizadores da Digital Xperience.")
    if body.role is not None:
        _check_role_assignment(ctx, body.role, u.tenant_id)
        u.role = body.role
    if body.name is not None:
        u.name = body.name
    if body.is_active is not None:
        if u.id == ctx.user.id and not body.is_active:
            raise HTTPException(400, "Não pode desativar a sua própria conta.")
        u.is_active = body.is_active
        u.session_version += 1
        if not body.is_active:
            revoke_all_sessions(ctx.db, u.id, "desativado")  # user_sessions não tem RLS
    if body.password:
        if err := validate_password_strength(body.password):
            raise HTTPException(422, err)
        u.password_hash = hash_password(body.password)
        u.password_changed_at = datetime.now(UTC)
        u.session_version += 1
        revoke_all_sessions(ctx.db, u.id, "palavra_passe_admin")
    if body.assigned_tenant_ids is not None:
        if ctx.role != Role.super_admin:
            raise HTTPException(403, "Apenas o Super Administrador atribui clientes a gestores de conta.")
        ctx.db.execute(delete(UserTenantAccess).where(UserTenantAccess.user_id == u.id))
        for tid in body.assigned_tenant_ids:
            ctx.db.add(UserTenantAccess(user_id=u.id, tenant_id=tid))
    audit(ctx.db, "user_updated", user_id=ctx.user.id, tenant_id=u.tenant_id, entity="user", entity_id=u.id,
          data=body.model_dump(exclude={"password"}, exclude_unset=True, mode="json"))
    return _user_out(u, body.assigned_tenant_ids)


@router.get("/audit")
def audit_log(limit: int = Query(100, le=500), ctx: Ctx = Depends(require_roles(*ADMIN_ROLES))):
    q = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if ctx.active_tenant_id:
        q = q.where(AuditLog.tenant_id == ctx.active_tenant_id)
    names = {u.id: u.name for u in ctx.db.scalars(select(User)).all()}
    return [{"id": str(a.id), "action": a.action, "entity": a.entity, "entity_id": a.entity_id, "data": a.data,
             "user_name": names.get(a.user_id), "ip": a.ip, "created_at": a.created_at.isoformat()}
            for a in ctx.db.scalars(q)]


@router.get("/search")
def global_search(q: str = Query(min_length=2, max_length=100), ctx: Ctx = Depends(get_ctx)):
    like = f"%{q.strip()}%"
    cq = select(Contact).where(or_(Contact.first_name.ilike(like), Contact.last_name.ilike(like),
                                   Contact.email.ilike(like), Contact.phone.ilike(like),
                                   Contact.company_name.ilike(like)))
    if ctx.active_tenant_id:
        cq = cq.where(Contact.tenant_id == ctx.active_tenant_id)
    if ctx.user.role == Role.sales:
        cq = cq.where(Contact.id.in_(
            select(Opportunity.contact_id).where(or_(Opportunity.owner_id == ctx.user.id,
                                                     Opportunity.owner_id.is_(None)))))
    oq = scope_opportunities(ctx, select(Opportunity).where(Opportunity.title.ilike(like)))
    return {
        "contacts": [{"id": str(c.id), "name": c.full_name, "email": c.email, "company": c.company_name}
                     for c in ctx.db.scalars(cq.limit(8))],
        "opportunities": [{"id": str(o.id), "title": o.title, "contact_id": str(o.contact_id),
                           "pipeline_id": str(o.pipeline_id), "value": float(o.value or 0)}
                          for o in ctx.db.scalars(oq.limit(8))],
    }
