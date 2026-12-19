"""Testes contra PostgreSQL real (necessário para validar o Row Level Security).

Variáveis: TEST_DATABASE_ADMIN_URL (role com permissões de criação de base de dados).
A base `dxcrm_test` é recriada no início da sessão de testes.
"""
import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ADMIN = os.environ.get("TEST_DATABASE_ADMIN_URL", "postgresql+psycopg://dxadmin@localhost:5432/postgres")
_u = make_url(ADMIN)
TEST_DB = "dxcrm_test"
os.environ.update(
    {
        "DATABASE_ADMIN_URL": _u.set(database=TEST_DB).render_as_string(hide_password=False),
        "DATABASE_URL": _u.set(username="dx_app_test", password="test_pw_only", database=TEST_DB).render_as_string(
            hide_password=False
        ),
        "APP_DB_ROLE": "dx_app_test",
        "APP_DB_PASSWORD": "test_pw_only",
        "SECRET_KEY": "test-secret-key-0123456789abcdef0123456789abcd",
        "ENCRYPTION_KEY": "test-encryption-key",
        "SUPERADMIN_EMAIL": "root@test.example",
        "SUPERADMIN_PASSWORD": "Teste12345abc",
        "DEMO_PASSWORD": "Demo12345test",
        "REDIS_URL": "redis://localhost:6390/0",  # inexistente: força o rate limit em memória
        "ENVIRONMENT": "test",
        "UPLOADS_DIR": "/tmp/dxcrm-test-uploads",
    }
)

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, ratelimit  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import reset_engine, system_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, Tenant, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services.pipelines import create_pipeline  # noqa: E402

PASSWORD = "Teste12345abc"


@pytest.fixture(scope="session", autouse=True)
def database():
    get_settings.cache_clear()
    eng = create_engine(ADMIN, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {TEST_DB}"))
    eng.dispose()
    reset_engine()
    cli.ensure_app_role()
    cli.migrate()
    cli.grant()
    cli.ensure_superadmin()
    yield
    reset_engine()


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    ratelimit.reset()
    yield


def make_tenant(name: str | None = None):
    with system_session() as db:
        t = Tenant(name=name or f"Empresa {uuid.uuid4().hex[:6]}", slug=f"t-{uuid.uuid4().hex[:10]}")
        db.add(t)
        db.flush()
        p = create_pipeline(db, t.id, "Funil Comercial Geral", is_default=True)
        return t.id, p.id, [s.id for s in p.stages]


def make_user(role: Role, tenant_id=None, email=None):
    email = email or f"{role.value}-{uuid.uuid4().hex[:8]}@test.example"
    with system_session() as db:
        u = User(email=email, name=email.split("@")[0], role=role, tenant_id=tenant_id,
                 password_hash=hash_password(PASSWORD))
        db.add(u)
        db.flush()
        return u.id, email


def client_for(email: str, tenant_id=None) -> TestClient:
    c = TestClient(app)
    c.headers["X-DX-CSRF"] = "1"
    if tenant_id:
        c.headers["X-DX-Tenant"] = str(tenant_id)
    r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def tenant_a():
    tid, pid, stages = make_tenant("Empresa A")
    _, email = make_user(Role.client_admin, tid)
    return {"tenant_id": tid, "pipeline_id": pid, "stages": stages, "admin_email": email}


@pytest.fixture
def tenant_b():
    tid, pid, stages = make_tenant("Empresa B")
    _, email = make_user(Role.client_admin, tid)
    return {"tenant_id": tid, "pipeline_id": pid, "stages": stages, "admin_email": email}
