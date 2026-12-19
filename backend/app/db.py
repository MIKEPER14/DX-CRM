"""Sessões de base de dados com Row Level Security (RLS).

Cada sessão transporta em `session.info["rls"]` o contexto do utilizador:
- tenant_ids: empresas que o utilizador pode ver;
- bypass: apenas para operações internas (login, receção de webhooks,
  super administrador em vista global).

No início de cada transação esse contexto é aplicado com `set_config(..., true)`,
pelo que nunca transita entre pedidos através do pool de ligações.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

_engine = None
_SessionLocal: sessionmaker | None = None


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True, future=True)
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def reset_engine() -> None:
    """Usado nos testes para recriar o engine com outras definições."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def new_session() -> Session:
    get_engine()
    assert _SessionLocal is not None
    s = _SessionLocal()
    s.info["rls"] = {"tenant_ids": [], "bypass": False}
    return s


def set_rls(session: Session, tenant_ids: list[UUID] | None = None, bypass: bool = False) -> None:
    session.info["rls"] = {"tenant_ids": [str(t) for t in (tenant_ids or [])], "bypass": bypass}
    # Se já existir uma transação aberta, aplicar imediatamente.
    if session.in_transaction():
        _apply(session.connection(), session.info["rls"])


def _apply(connection, ctx) -> None:
    connection.execute(
        text("SELECT set_config('app.tenant_ids', :t, true), set_config('app.bypass_rls', :b, true)"),
        {"t": "{" + ",".join(ctx["tenant_ids"]) + "}", "b": "on" if ctx["bypass"] else "off"},
    )


@event.listens_for(Session, "after_begin")
def _after_begin(session, transaction, connection):  # noqa: ARG001
    ctx = session.info.get("rls")
    if ctx is not None:
        _apply(connection, ctx)


@contextmanager
def system_session() -> Iterator[Session]:
    """Sessão com bypass de RLS, apenas para tarefas internas controladas."""
    s = new_session()
    set_rls(s, bypass=True)
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
