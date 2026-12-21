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

    # ---- Fase 5: ligações diretas às plataformas (credenciais da APLICAÇÃO; cada cliente autoriza por OAuth).
    # Google Cloud (OAuth "Aplicação Web"): GA4, Google Ads, Search Console, Business Profile e Calendar.
    google_client_id: str = ""
    google_client_secret: str = ""
    # Google Ads: developer token da conta de administrador (MCC) e ID da MCC (10 dígitos, sem traços).
    google_ads_developer_token: str = ""
    google_ads_login_customer_id: str = ""
    google_ads_api_version: str = "v26"
    # Meta (app em developers.facebook.com): anúncios, páginas e Instagram.
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_graph_version: str = "v27.0"
    # Microsoft Entra ID (Azure) para o Outlook: "common" aceita contas pessoais e empresariais.
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_tenant: str = "common"
    # Sincronização automática (0 = desligada; a sincronização manual continua disponível).
    sync_interval_minutes: int = 360
    sync_days: int = 30
    calendar_sync_interval_minutes: int = 5
    conversions_send_interval_minutes: int = 10
    scheduler_enabled: bool = True
    # Fase 6: caixa de entrada. Token de verificação do webhook da Meta (WhatsApp, Messenger, Instagram).
    meta_webhook_verify_token: str = ""
    email_poll_interval_minutes: int = 2
    # Fase 8: workers de automação. A fila de eventos é lida a cada N segundos; as verificações periódicas
    # (ausência de resposta, tempo na coluna, alertas de marketing) e os relatórios agendados em minutos.
    automation_poll_seconds: int = 5
    automation_scan_interval_minutes: int = 10
    report_schedule_interval_minutes: int = 5
    newsletter_sync_interval_minutes: int = 720
    # Fase 9: IA local. Por omissão tudo corre no computador (Ollama + Qdrant), sem serviços pagos.
    # AI_PROVIDER=openai usa uma API compatível (opcional) e só para empresas que o autorizem explicitamente.
    ai_provider: str = "ollama"  # ollama | openai
    ollama_url: str = "http://ollama:11434"
    ai_chat_model: str = "qwen3:14b"
    ai_embed_model: str = "bge-m3"
    ai_external_base_url: str = ""
    ai_external_api_key: str = ""
    ai_timeout_seconds: int = 180
    ai_think: str = ""  # "" = predefinição do modelo | true | false (modelos com raciocínio, ex.: qwen3)
    ai_max_tool_rounds: int = 4
    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = "dx_knowledge"
    ai_insights_interval_minutes: int = 1440
    lead_scoring_interval_minutes: int = 60
    kpi_monitor_interval_minutes: int = 60
    # Fase 10: segurança e RGPD.
    session_idle_minutes: int = 120  # termina a sessão após N minutos sem atividade (0 = só o limite total)
    mfa_required_roles: str = ""  # ex.: "super_admin,account_manager,client_admin" obriga a 2FA nesses perfis
    mfa_issuer: str = "DX-CRM"
    login_lockout_attempts: int = 8  # tentativas falhadas seguidas até bloquear a conta temporariamente
    login_lockout_minutes: int = 15
    password_reset_minutes: int = 60
    # Email do sistema (recuperação de palavra-passe). Sem SMTP_HOST, nenhum email é enviado.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    audit_retention_days: int = 0  # 0 = guardar a auditoria indefinidamente
    privacy_retention_interval_minutes: int = 1440
    backups_dir: str = "/backups"


@lru_cache
def get_settings() -> Settings:
    return Settings()
