"""Configuração da aplicação, lida exclusivamente a partir de variáveis de ambiente.

Nunca colocar credenciais reais neste ficheiro. Ver .env.example na raiz do projeto.
"""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "DX-CRM"
    environment: str = "development"  # development | production | test

    # Ligação da aplicação (role sem privilégios de bypass de RLS)
    database_url: str = "postgresql+psycopg://dx_app:dx_app@localhost:5432/dxcrm"
    # Ligação administrativa usada apenas para migrações e bootstrap
    database_admin_url: str = "postgresql+psycopg://dxadmin@localhost:5432/dxcrm"
    app_db_role: str = "dx_app"
    app_db_password: str = ""

    redis_url: str = "redis://localhost:6379/0"

    secret_key: str = Field(default="", description="Chave para assinar sessões (JWT)")
    encryption_key: str = Field(default="", description="Chave Fernet para encriptar credenciais")
    session_minutes: int = 12 * 60
    cookie_secure: bool = False

    superadmin_email: str = ""
    superadmin_password: str = ""
    demo_password: str = ""

    public_base_url: str = "http://localhost:3000"
    timezone: str = "Europe/Lisbon"

    login_rate_limit_per_minute: int = 10
    webhook_rate_limit_per_minute: int = 120

    # Documentos e anexos (guardados fora da base de dados, num volume próprio).
    uploads_dir: str = "./data/uploads"
    max_upload_mb: int = 15


@lru_cache
def get_settings() -> Settings:
    return Settings()
