"""Comandos de manutenção: python -m app.cli <comando>

  bootstrap   Cria a role da aplicação, aplica migrações e cria o Super Administrador.
  seed-demo   Cria os dados de demonstração.
  remove-demo Remove os dados de demonstração (não afeta dados reais).
"""
import secrets
import sys

from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

from alembic import command

from .config import get_settings
from .db import system_session
from .models import Role, User
from .security import hash_password
from .services import demo


def _ident(name: str) -> str:
    if not name.replace("_", "").isalnum():
        raise SystemExit("APP_DB_ROLE inválido.")
    return name


def ensure_app_role() -> None:
    s = get_settings()
    role = _ident(s.app_db_role)
    password = s.app_db_password or make_url(s.database_url).password
    if not password:
        raise SystemExit("Defina APP_DB_PASSWORD no .env.")
    engine = create_engine(s.database_admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).scalar()
        verb = "ALTER" if exists else "CREATE"
        literal = "'" + password.replace("'", "''") + "'"
        c.exec_driver_sql(f"{verb} ROLE {role} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {literal}")
    engine.dispose()


def grant() -> None:
    s = get_settings()
    role = _ident(s.app_db_role)
    engine = create_engine(s.database_admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {role}"))
        c.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}"))
        c.execute(text(f"REVOKE ALL ON alembic_version FROM {role}"))
        c.execute(text(f"GRANT SELECT ON alembic_version TO {role}"))  # só leitura (monitorização)
    engine.dispose()


def migrate() -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")


def ensure_superadmin() -> None:
    s = get_settings()
    with system_session() as db:
        if db.scalar(select(func.count()).select_from(User).where(User.role == Role.super_admin)):
            return
        if not s.superadmin_email:
            print("AVISO: SUPERADMIN_EMAIL não definido; nenhum Super Administrador foi criado.")
            return
        password = s.superadmin_password or secrets.token_urlsafe(14)
        db.add(User(email=s.superadmin_email.lower(), name="Super Administrador DX", role=Role.super_admin,
                    password_hash=hash_password(password)))
        print(f"Super Administrador criado: {s.superadmin_email}")
        if not s.superadmin_password:
            print(f"Palavra-passe gerada (mostrada apenas agora): {password}")


def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "help"
    if cmd == "bootstrap":
        ensure_app_role()
        migrate()
        grant()
        ensure_superadmin()
        print("Base de dados pronta.")
    elif cmd == "seed-demo":
        pw = get_settings().demo_password
        if not pw:
            raise SystemExit("Defina DEMO_PASSWORD no .env.")
        with system_session() as db:
            if demo.has_demo(db):
                print("Os dados de demonstração já existem.")
                return
            print(demo.seed_demo(db, pw))
    elif cmd == "remove-demo":
        with system_session() as db:
            print(demo.remove_demo(db))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
