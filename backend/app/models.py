"""Modelo de dados do DX-CRM.

Separação de conceitos (ver docs/arquitetura.md):
- Contact: a pessoa (única por empresa, deduplicada por email/telefone).
- Lead: cada entrada/conversão recebida (formulário, WhatsApp, Rafael...), com a sua atribuição.
- Opportunity: o negócio comercial no funil Kanban. Uma pessoa pode ter várias.
- Activity: histórico (mudanças de fase, notas, interações).
"""
import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _uuid_pk():
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))


def _tenant_fk():
    return mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True)


def _created():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Role(str, enum.Enum):
    super_admin = "super_admin"
    account_manager = "account_manager"
    client_admin = "client_admin"
    sales = "sales"
    viewer = "viewer"


STAFF_ROLES = {Role.super_admin, Role.account_manager}


class StageKind(str, enum.Enum):
    open = "open"
    won = "won"
    lost = "lost"


class Milestone(str, enum.Enum):
    contacted = "contacted"
    qualified = "qualified"
    meeting = "meeting"
    proposal = "proposal"
    negotiation = "negotiation"


class LeadStatus(str, enum.Enum):
    nova = "nova"
    contactada = "contactada"
    qualificada = "qualificada"
    perdida = "perdida"
    convertida = "convertida"


class OppStatus(str, enum.Enum):
    open = "open"
    won = "won"
    lost = "lost"


def _enum(e, name):
    return Enum(e, name=name, values_callable=lambda x: [i.value for i in x])


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    plan: Mapped[str] = mapped_column(String(40), default="standard")
    # Módulos contratados (ver services/modules.py). None = sem restrições (todos os módulos).
    modules: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    sector: Mapped[str | None] = mapped_column(String(120))
    logo_url: Mapped[str | None] = mapped_column(String(500))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Fase 10: 2FA (TOTP, segredo cifrado), códigos de recuperação (hashes), bloqueio após tentativas falhadas.
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_codes: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    mfa_last_counter: Mapped[int | None] = mapped_column(Integer)  # impede reutilizar o mesmo código TOTP
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class UserSession(Base):
    """Sessão iniciada (uma por login): permite listar e terminar sessões individualmente."""

    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    mfa: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(40))


class PasswordReset(Base):
    """Pedido de redefinição de palavra-passe (só o hash do token é guardado; uso único, expira)."""

    __tablename__ = "password_resets"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_ip: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()


class UserTenantAccess(Base):
    """Clientes atribuídos a um Gestor de Conta DX."""

    __tablename__ = "user_tenant_access"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )


class Company(Base):
    """Empresa (conta B2B) de um cliente: agrupa contactos e oportunidades."""

    __tablename__ = "companies"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(200))
    nif: Mapped[str | None] = mapped_column(String(20))
    website: Mapped[str | None] = mapped_column(String(300))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    sector: Mapped[str | None] = mapped_column(String(120))
    size: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[str | None] = mapped_column(String(200))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list, server_default="{}")
    notes: Mapped[str | None] = mapped_column(Text)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (Index("ix_companies_tenant_name", "tenant_id", "name"),)


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    first_name: Mapped[str] = mapped_column(String(120), default="")
    last_name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp: Mapped[str | None] = mapped_column(String(40))
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    company_name: Mapped[str | None] = mapped_column(String(200))
    nif: Mapped[str | None] = mapped_column(String(20))
    website: Mapped[str | None] = mapped_column(String(300))
    location: Mapped[str | None] = mapped_column(String(200))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    sector: Mapped[str | None] = mapped_column(String(120))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list, server_default="{}")
    notes: Mapped[str | None] = mapped_column(Text)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    consent_marketing: Mapped[bool | None] = mapped_column(Boolean)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_source: Mapped[str | None] = mapped_column(String(80))
    last_source: Mapped[str | None] = mapped_column(String(80))
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # RGPD (Fase 10)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_contacts_tenant_email", "tenant_id", "email"),
        Index("ix_contacts_tenant_phone", "tenant_id", "phone"),
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or (self.email or self.phone or "Sem nome")


class Pipeline(Base):
    __tablename__ = "pipelines"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(120))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    card_fields: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    # Permissões do funil: lista vazia = todos os utilizadores da empresa; caso contrário só estes
    # (os administradores veem sempre todos os funis).
    allowed_user_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

    stages: Mapped[list["Stage"]] = relationship(
        back_populates="pipeline", order_by="Stage.position", cascade="all, delete-orphan"
    )


class Stage(Base):
    __tablename__ = "stages"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    color: Mapped[str] = mapped_column(String(9), default="#FF6600")
    position: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[StageKind] = mapped_column(_enum(StageKind, "stage_kind"), default=StageKind.open)
    milestone: Mapped[Milestone | None] = mapped_column(_enum(Milestone, "stage_milestone"), nullable=True)
    probability: Mapped[int] = mapped_column(Integer, default=10)
    max_days: Mapped[int | None] = mapped_column(Integer)
    required_fields: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    loss_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    # Responsável atribuído automaticamente a oportunidades sem comercial que entrem nesta fase.
    default_owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

    pipeline: Mapped[Pipeline] = relationship(back_populates="stages")


class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE"), index=True
    )
    stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stages.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[OppStatus] = mapped_column(_enum(OppStatus, "opp_status"), default=OppStatus.open)
    source: Mapped[str | None] = mapped_column(String(80))
    campaign: Mapped[str | None] = mapped_column(String(200))
    priority: Mapped[str] = mapped_column(String(10), default="media")  # baixa | media | alta
    lead_score: Mapped[int | None] = mapped_column(Integer)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list, server_default="{}")
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    next_action: Mapped[str | None] = mapped_column(String(300))
    next_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_close_date: Mapped[date | None] = mapped_column(Date)
    unread_messages: Mapped[int] = mapped_column(Integer, default=0)
    position: Mapped[float] = mapped_column(Float, default=0)
    stage_entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_interaction_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attribution: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    ai_qualification: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Lead Scoring (Fase 9): pontos por critério, pontuação do agente e data do último cálculo.
    score_details: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    score_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    contact: Mapped[Contact] = relationship()
    stage: Mapped[Stage] = relationship()

    __table_args__ = (Index("ix_opp_stage_position", "stage_id", "position"),)


class Lead(Base):
    """Uma entrada/conversão. Guarda a atribuição de marketing desse momento."""

    __tablename__ = "leads"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )
    webhook_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("webhooks.id", ondelete="SET NULL")
    )
    status: Mapped[LeadStatus] = mapped_column(_enum(LeadStatus, "lead_status"), default=LeadStatus.nova)
    source: Mapped[str] = mapped_column(String(80), default="desconhecida")  # origem de aquisição
    channel: Mapped[str] = mapped_column(String(80), default="website")  # canal de comunicação
    agent: Mapped[str | None] = mapped_column(String(80))  # agente responsável (ex.: rafael)
    campaign: Mapped[str | None] = mapped_column(String(200))
    form_name: Mapped[str | None] = mapped_column(String(200))
    message: Mapped[str | None] = mapped_column(Text)
    service: Mapped[str | None] = mapped_column(String(200))
    budget: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    attribution: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    qualification: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    lead_score: Mapped[int | None] = mapped_column(Integer)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    first_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)

    contact: Mapped[Contact] = relationship()


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(String(40))  # stage_changed | note | lead_received | created | updated
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Webhook(Base):
    __tablename__ = "webhooks"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    public_id: Mapped[str] = mapped_column(String(40), unique=True)
    secret_encrypted: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30), default="generic")  # generic | rafael | wordpress | meta
    form_name: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[str | None] = mapped_column(String(80))
    channel: Mapped[str] = mapped_column(String(80), default="website")
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE")
    )
    stage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stages.id", ondelete="CASCADE"))
    default_tags: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    field_mapping: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    assign_owner_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    round_robin_index: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    webhook_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("webhooks.id", ondelete="CASCADE"), index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))  # processed | duplicate | error | test
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (
        Index(
            "uq_webhook_event_idem",
            "webhook_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("status = 'processed'"),
        ),
    )


class MarketingMetric(Base):
    """Métricas diárias por plataforma/campanha (preenchidas pelos conectores ou demo)."""

    __tablename__ = "marketing_metrics"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    day: Mapped[date] = mapped_column(Date, index=True)
    platform: Mapped[str] = mapped_column(String(40))  # google_ads | meta_ads | linkedin_ads
    campaign: Mapped[str] = mapped_column(String(200))
    spend: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0)  # declaradas pela plataforma
    conversion_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    # Conta de anúncios de origem ("" nos dados demo/manuais) e identificador da campanha na plataforma.
    account_id: Mapped[str] = mapped_column(String(40), default="", server_default="")
    campaign_id: Mapped[str | None] = mapped_column(String(40))
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="SET NULL"), index=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "day", "platform", "account_id", "campaign", name="uq_mm_day_account"),
    )


class CustomField(Base):
    """Definição de um campo personalizado (contactos, empresas ou oportunidades)."""

    __tablename__ = "custom_fields"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    entity: Mapped[str] = mapped_column(String(20))  # contact | company | opportunity
    key: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))
    options: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    formula: Mapped[str | None] = mapped_column(String(500))
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    # Só para oportunidades: limitar o campo a um funil (vazio = todos os funis).
    pipeline_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("tenant_id", "entity", "key", name="uq_custom_field_key"),)


class Task(Base):
    """Tarefa ou lembrete, opcionalmente associado a um contacto e/ou oportunidade."""

    __tablename__ = "tasks"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(20), default="tarefa")  # tarefa | chamada | email | lembrete
    priority: Mapped[str] = mapped_column(String(10), default="media")  # baixa | media | alta
    status: Mapped[str] = mapped_column(String(20), default="pendente")  # pendente | concluida | cancelada
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    # Recorrência simples: ao concluir, é criada a ocorrência seguinte (até recurrence_until).
    recurrence: Mapped[str | None] = mapped_column(String(10))  # daily | weekly | monthly
    recurrence_until: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (Index("ix_tasks_tenant_status_due", "tenant_id", "status", "due_at"),)


class Meeting(Base):
    __tablename__ = "meetings"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(300))
    meeting_url: Mapped[str | None] = mapped_column(String(500))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="agendada")  # agendada | realizada | cancelada | falta
    outcome: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # Eventos criados nos calendários ligados ({"google": id, "microsoft": id}) e última sincronização.
    external_refs: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    calendar_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (Index("ix_meetings_tenant_starts", "tenant_id", "starts_at"),)


class ReportTemplate(Base):
    """Template de relatório: blocos (indicadores, gráficos, tabelas, comentários), período e logótipo."""

    __tablename__ = "report_templates"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(String(500))
    config: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    logo: Mapped[str | None] = mapped_column(Text)  # data URL PNG/JPEG validado (máx. 300 KB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Goal(Base):
    """Objetivo comercial (por empresa ou por comercial) num mês, trimestre ou ano."""

    __tablename__ = "goals"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    metric: Mapped[str] = mapped_column(String(40))
    period_type: Mapped[str] = mapped_column(String(10))  # month | quarter | year
    period_start: Mapped[date] = mapped_column(Date)
    target: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("ix_goals_tenant_period", "tenant_id", "period_start"),)


class Dashboard(Base):
    __tablename__ = "dashboards"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    layout: Mapped[list] = mapped_column(JSONB, default=list)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---------------------------------------------------------------- Fase 4


class TrackingSite(Base):
    """Website de um cliente com o script de tracking DX instalado."""

    __tablename__ = "tracking_sites"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(120))
    public_key: Mapped[str] = mapped_column(String(40), unique=True)
    allowed_domains: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    # Só regista visitas depois de o visitante dar consentimento (recomendado e ativo por omissão).
    require_consent: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class TrackingTouch(Base):
    """Uma entrada (landing) de um visitante com a respetiva atribuição."""

    __tablename__ = "tracking_touches"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tracking_sites.id", ondelete="CASCADE"), index=True
    )
    visitor_id: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(80))
    attribution: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    consent: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (Index("ix_touch_tenant_visitor", "tenant_id", "visitor_id"),)


class LeadForm(Base):
    """Formulário alojado no DX-CRM (incorporável num website por iframe)."""

    __tablename__ = "lead_forms"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    public_key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    fields: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    submit_label: Mapped[str] = mapped_column(String(60), default="Enviar")
    success_message: Mapped[str] = mapped_column(String(500), default="Obrigado! Entraremos em contacto brevemente.")
    redirect_url: Mapped[str | None] = mapped_column(String(500))
    consent_text: Mapped[str | None] = mapped_column(Text)
    consent_required: Mapped[bool] = mapped_column(Boolean, default=True)
    allowed_domains: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE")
    )
    stage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stages.id", ondelete="CASCADE"))
    default_tags: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    assign_owner_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    round_robin_index: Mapped[int] = mapped_column(Integer, default=0)
    submissions: Mapped[int] = mapped_column(Integer, default=0)
    last_submission_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class AgentKey(Base):
    """Chave de API de um agente virtual (ex.: Rafael), com permissões explícitas."""

    __tablename__ = "agent_keys"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(120))
    agent: Mapped[str] = mapped_column(String(40), default="rafael")
    key_prefix: Mapped[str] = mapped_column(String(16), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64))
    scopes: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    pipeline_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="SET NULL")
    )
    stage_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("stages.id", ondelete="SET NULL"))
    assign_owner_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    round_robin_index: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class AgentAction(Base):
    """Registo de cada pedido de um agente (aceite, recusado ou com erro)."""

    __tablename__ = "agent_actions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    agent_key_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_keys.id", ondelete="SET NULL"), index=True
    )
    agent: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))  # ok | denied | error
    request: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    result: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class AgentConversation(Base):
    """Conversa de um agente com um contacto. `paused` = um comercial assumiu a conversa."""

    __tablename__ = "agent_conversations"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    agent: Mapped[str] = mapped_column(String(40), default="rafael")
    conversation_id: Mapped[str] = mapped_column(String(200))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL")
    )
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    paused_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("tenant_id", "agent", "conversation_id", name="uq_agent_conversation"),)


class ConversionSettings(Base):
    """Configuração das conversões offline (Google Ads) e Conversions API (Meta) de uma empresa."""

    __tablename__ = "conversion_settings"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), unique=True
    )
    google_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    google_customer_id: Mapped[str | None] = mapped_column(String(20))
    google_action_qualified: Mapped[str | None] = mapped_column(String(120))
    google_action_won: Mapped[str | None] = mapped_column(String(120))
    meta_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    meta_pixel_id: Mapped[str | None] = mapped_column(String(40))
    meta_event_qualified: Mapped[str] = mapped_column(String(60), default="Lead")
    meta_event_won: Mapped[str] = mapped_column(String(60), default="Purchase")
    # Token da Conversions API (gerado no Gestor de Eventos da Meta), cifrado; código de teste opcional.
    meta_capi_token_enc: Mapped[str | None] = mapped_column(Text)
    meta_test_event_code: Mapped[str | None] = mapped_column(String(40))
    # test = prepara e valida os eventos sem os enviar; live = envia às plataformas (exige ligações válidas).
    mode: Mapped[str] = mapped_column(String(10), default="test")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ConversionEvent(Base):
    __tablename__ = "conversion_events"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    platform: Mapped[str] = mapped_column(String(20))  # google_ads | meta
    event: Mapped[str] = mapped_column(String(20))  # qualified | won
    event_key: Mapped[str] = mapped_column(String(120))
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # test | skipped | pending_credentials | queued | sent | error
    status: Mapped[str] = mapped_column(String(30))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    reason: Mapped[str | None] = mapped_column(String(300))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (UniqueConstraint("tenant_id", "platform", "event_key", name="uq_conversion_event"),)


class Proposal(Base):
    __tablename__ = "proposals"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    seq: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(30))
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="rascunho")  # rascunho | enviada | aceite | recusada
    issue_date: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    items: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    discount_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    vat_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_proposal_seq"),)


class Document(Base):
    """Ficheiro anexado a um contacto, empresa, oportunidade ou proposta (guardado fora da BD)."""

    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(60))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- Fase 5: ligações diretas às plataformas


class IntegrationConnection(Base):
    """Autorização OAuth de uma conta Google, Meta ou Microsoft para uma empresa (tokens cifrados)."""

    __tablename__ = "integration_connections"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    provider: Mapped[str] = mapped_column(String(20))  # google | meta | microsoft
    purpose: Mapped[str] = mapped_column(String(20), default="marketing")  # marketing | calendar
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    account_email: Mapped[str | None] = mapped_column(String(320))
    account_name: Mapped[str | None] = mapped_column(String(200))
    scopes: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    access_token_enc: Mapped[str | None] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | error | revoked
    last_error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class IntegrationAsset(Base):
    """Recurso de uma ligação: propriedade GA4, conta Google Ads, conta de anúncios Meta, site, localização…"""

    __tablename__ = "integration_assets"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(300))
    name: Mapped[str] = mapped_column(String(300))
    parent_id: Mapped[str | None] = mapped_column(String(300))
    settings: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))  # ok | error
    last_error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("tenant_id", "kind", "external_id", name="uq_integration_asset"),)


class SyncRun(Base):
    """Registo de cada sincronização (manual ou automática)."""

    __tablename__ = "sync_runs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual | auto
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | ok | error
    rows: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(500))
    started_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthState(Base):
    """Pedido de autorização em curso (uso único, expira em 10 minutos; PKCE quando suportado)."""

    __tablename__ = "oauth_states"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(20))
    code_verifier: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = _created()


class AnalyticsDaily(Base):
    """GA4: sessões e utilizadores por dia e canal (Default Channel Group)."""

    __tablename__ = "analytics_daily"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date, index=True)
    channel: Mapped[str] = mapped_column(String(80))
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    users: Mapped[int] = mapped_column(Integer, default=0)
    new_users: Mapped[int] = mapped_column(Integer, default=0)
    engaged_sessions: Mapped[int] = mapped_column(Integer, default=0)
    key_events: Mapped[float] = mapped_column(Float, default=0)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)

    __table_args__ = (UniqueConstraint("asset_id", "day", "channel", name="uq_analytics_daily"),)


class SearchConsoleDaily(Base):
    """Search Console: totais diários (query vazia) e consultas por dia."""

    __tablename__ = "search_console_daily"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date, index=True)
    query: Mapped[str] = mapped_column(String(500), default="")
    clicks: Mapped[int] = mapped_column(Integer, default=0)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    position: Mapped[float] = mapped_column(Float, default=0)

    __table_args__ = (UniqueConstraint("asset_id", "day", "query", name="uq_search_console_daily"),)


class BusinessMetricDaily(Base):
    """Google Business Profile: métricas diárias por localização (pesquisas, chamadas, direções…)."""

    __tablename__ = "business_metrics_daily"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date, index=True)
    metric: Mapped[str] = mapped_column(String(60))
    value: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (UniqueConstraint("asset_id", "day", "metric", name="uq_business_metric_daily"),)


class BusinessReview(Base):
    """Avaliações de uma localização do Google Business Profile (só leitura)."""

    __tablename__ = "business_reviews"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="CASCADE"), index=True
    )
    review_id: Mapped[str] = mapped_column(String(300))
    rating: Mapped[int] = mapped_column(Integer, default=0)
    comment: Mapped[str | None] = mapped_column(Text)
    reviewer: Mapped[str | None] = mapped_column(String(200))
    reply: Mapped[str | None] = mapped_column(Text)
    created_at_ext: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at_ext: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("asset_id", "review_id", name="uq_business_review"),)


class SocialDaily(Base):
    """Páginas do Facebook e contas de Instagram: seguidores por dia (fotografia diária)."""

    __tablename__ = "social_daily"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integration_assets.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date, index=True)
    followers: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (UniqueConstraint("asset_id", "day", name="uq_social_daily"),)


# Tabelas isoladas por empresa através de RLS (coluna tenant_id).

# ---------------------------------------------------------------- Fase 6: caixa de entrada omnicanal


class Channel(Base):
    """Canal de comunicação de uma empresa: WhatsApp Cloud API, Messenger, Instagram Direct, email ou chat do site.

    `mode = test`: as respostas ficam registadas mas não são enviadas à plataforma. `live` exige credenciais e é
    ativado explicitamente por um administrador. Os segredos (tokens, palavras-passe) ficam cifrados.
    """

    __tablename__ = "channels"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    kind: Mapped[str] = mapped_column(String(20))  # whatsapp | messenger | instagram | email | webchat
    name: Mapped[str] = mapped_column(String(120))
    # Identificador na plataforma (phone_number_id, ID da página, ID da conta Instagram, endereço de email,
    # chave pública do chat). Único por tipo para encaminhar os webhooks para a empresa certa.
    external_id: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10), default="test")  # test | live
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | error
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("kind", "external_id", name="uq_channel_kind_external"),)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    channel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channels.id", ondelete="CASCADE"), index=True
    )
    # wa_id, PSID, IGSID, email do remetente ou ID do visitante do chat
    external_thread_id: Mapped[str] = mapped_column(String(320))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )
    subject: Mapped[str | None] = mapped_column(String(300))
    display_name: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | pending | closed
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    handled_by: Mapped[str] = mapped_column(String(10), default="human")  # human | agent
    agent: Mapped[str | None] = mapped_column(String(40))
    unread_count: Mapped[int] = mapped_column(Integer, default=0)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_preview: Mapped[str | None] = mapped_column(String(300))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("channel_id", "external_thread_id", name="uq_conversation_thread"),)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    direction: Mapped[str] = mapped_column(String(10))  # in | out | note
    sender: Mapped[str] = mapped_column(String(10), default="contact")  # contact | user | agent | system
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str | None] = mapped_column(Text)
    template: Mapped[dict | None] = mapped_column(JSONB)
    attachments: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    external_id: Mapped[str | None] = mapped_column(String(300))
    # received | test | sent | delivered | read | failed | blocked
    status: Mapped[str] = mapped_column(String(20), default="received")
    error: Mapped[str | None] = mapped_column(String(500))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (UniqueConstraint("conversation_id", "external_id", name="uq_message_external"),)


class QuickReply(Base):
    __tablename__ = "quick_replies"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    shortcut: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("tenant_id", "shortcut", name="uq_quick_reply_shortcut"),)


class MessageTemplate(Base):
    """Modelos de mensagem do WhatsApp (aprovados pela Meta), obtidos da conta WhatsApp Business."""

    __tablename__ = "message_templates"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    channel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channels.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(20))
    category: Mapped[str | None] = mapped_column(String(40))  # MARKETING | UTILITY | AUTHENTICATION
    status: Mapped[str | None] = mapped_column(String(40))
    components: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    synced_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("channel_id", "name", "language", name="uq_template_name_lang"),)


# ---------------------------------------------------------------- Fase 7: newsletters e Infinity Response


class NewsletterConnection(Base):
    """Ligação de uma empresa a uma plataforma de email marketing (Brevo, Mailchimp, Klaviyo) por chave de API.

    Só leitura de estatísticas e listas; a única escrita possível é adicionar contactos com consentimento a uma lista,
    e apenas em `mode = live` (ativado por um administrador). Nunca são enviadas campanhas a partir do CRM."""

    __tablename__ = "newsletter_connections"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    provider: Mapped[str] = mapped_column(String(20))  # brevo | mailchimp | klaviyo
    name: Mapped[str] = mapped_column(String(120))
    config: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10), default="test")  # test | live
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | ok | error
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class NewsletterList(Base):
    __tablename__ = "newsletter_lists"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("newsletter_connections.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(300))
    member_count: Mapped[int | None] = mapped_column(Integer)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    synced_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("connection_id", "external_id", name="uq_newsletter_list"),)


class NewsletterCampaign(Base):
    """Estatísticas de uma campanha, tal como devolvidas pela plataforma (sem estimativas do CRM)."""

    __tablename__ = "newsletter_campaigns"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("newsletter_connections.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str | None] = mapped_column(String(40))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    recipients: Mapped[int | None] = mapped_column(Integer)
    delivered: Mapped[int | None] = mapped_column(Integer)
    opens_unique: Mapped[int | None] = mapped_column(Integer)
    clicks_unique: Mapped[int | None] = mapped_column(Integer)
    unsubscribes: Mapped[int | None] = mapped_column(Integer)
    bounces: Mapped[int | None] = mapped_column(Integer)
    complaints: Mapped[int | None] = mapped_column(Integer)
    open_rate: Mapped[float | None] = mapped_column(Float)
    click_rate: Mapped[float | None] = mapped_column(Float)
    conversions: Mapped[int | None] = mapped_column(Integer)
    revenue: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    raw: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    synced_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("connection_id", "external_id", name="uq_newsletter_campaign"),)


class NewsletterExclusion(Base):
    """Emails que nunca são enviados para listas de newsletter (pedido do titular, descadastro, bounce...)."""

    __tablename__ = "newsletter_exclusions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    email: Mapped[str] = mapped_column(String(320))
    reason: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | csv | crm | plataforma
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_newsletter_exclusion"),)


class NewsletterPush(Base):
    """Registo de cada envio de contactos (com consentimento) para uma lista da plataforma."""

    __tablename__ = "newsletter_pushes"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("newsletter_connections.id", ondelete="CASCADE"), index=True
    )
    list_external_id: Mapped[str] = mapped_column(String(120))
    list_name: Mapped[str | None] = mapped_column(String(300))
    mode: Mapped[str] = mapped_column(String(10))  # test | live
    status: Mapped[str] = mapped_column(String(20))  # simulated | done | partial | error
    eligible: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)
    skipped_no_consent: Mapped[int] = mapped_column(Integer, default=0)
    skipped_excluded: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()


class ExternalCrmConnection(Base):
    """Ligação a um CRM externo (Infinity Response). Uma por empresa e fornecedor.

    A Infinity Response é uma plataforma em marca branca da HighLevel: a API usada é a API oficial HighLevel
    (LeadConnector) com um token de integração privada da subconta. Sem token, a integração fica pendente e
    funciona por CSV/Excel e por webhook autorizado."""

    __tablename__ = "external_crm_connections"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    provider: Mapped[str] = mapped_column(String(30), default="infinity_response")
    config: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10), default="test")  # test | live
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | ok | error
    last_error: Mapped[str | None] = mapped_column(String(500))
    webhook_key: Mapped[str] = mapped_column(String(80), unique=True)
    webhook_secret_enc: Mapped[str] = mapped_column(Text)
    last_pull_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_push_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stats: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("tenant_id", "provider", name="uq_external_crm_tenant_provider"),)


class ExternalContactLink(Base):
    """Correspondência contacto do CRM <-> contacto no sistema externo, para evitar duplicados e ciclos.

    `last_hash` guarda a impressão digital dos dados trocados na última sincronização (em qualquer sentido):
    se os dados não mudaram desde então, nada é reenviado."""

    __tablename__ = "external_contact_links"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    provider: Mapped[str] = mapped_column(String(30))
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(120))
    last_hash: Mapped[str | None] = mapped_column(String(64))
    last_direction: Mapped[str | None] = mapped_column(String(10))  # in | out
    remote_tags: Mapped[list[str]] = mapped_column(ARRAY(String(120)), default=list, server_default="{}")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", "external_id", name="uq_ext_link_external"),
        UniqueConstraint("tenant_id", "provider", "contact_id", name="uq_ext_link_contact"),
    )

# ---------------------------------------------------------------- Fase 8


class Workflow(Base):
    """Automação comercial: um gatilho e um grafo de blocos (formato React Flow: nodes + edges).

    mode = "test": corre nos eventos reais mas só simula as ações (nada é alterado nem enviado).
    mode = "live": aplica as ações. Envios (email/WhatsApp) seguem ainda as regras do canal (modo de teste do canal,
    consentimento, janela de 24 h) e os webhooks só são chamados em modo live.
    """

    __tablename__ = "workflows"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(String(500))
    trigger_type: Mapped[str] = mapped_column(String(40), index=True)
    trigger_config: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    graph: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(10), default="test")  # test | live
    category: Mapped[str] = mapped_column(String(20), default="workflow")  # workflow | follow_up | coluna | alerta
    secret_encrypted: Mapped[str | None] = mapped_column(Text)  # assinatura HMAC dos webhooks de saída
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    activated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (Index("ix_workflows_tenant_trigger", "tenant_id", "trigger_type", "enabled"),)


class WorkflowEvent(Base):
    """Fila persistente de eventos (gatilhos) à espera de serem processados pelo worker."""

    __tablename__ = "workflow_events"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    type: Mapped[str] = mapped_column(String(40))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Só para eventos gerados por verificações periódicas (ex.: ausência de resposta): destino e chave anti-repetição.
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE")
    )
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    # Prevenção de ciclos: cadeia de execuções que originou o evento, profundidade e workflows já executados.
    chain_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    depth: Mapped[int] = mapped_column(Integer, default=0)
    chain_workflows: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | done | error
    error: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_workflow_events_pending", "status", "created_at"),
        Index("uq_workflow_event_dedupe", "workflow_id", "dedupe_key", unique=True,
              postgresql_where=text("dedupe_key IS NOT NULL")),
    )


class WorkflowRun(Base):
    """Execução de um workflow: histórico passo a passo, erros e estado de espera."""

    __tablename__ = "workflow_runs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    trigger_type: Mapped[str] = mapped_column(String(40))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    # running | waiting | completed | failed | blocked (ciclo/limite) | cancelled
    status: Mapped[str] = mapped_column(String(12), default="running")
    mode: Mapped[str] = mapped_column(String(10), default="test")  # test | live (modo efetivo desta execução)
    manual: Mapped[bool] = mapped_column(Boolean, default=False)  # "Testar agora" no editor
    context: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    steps: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    next_node_id: Mapped[str | None] = mapped_column(String(80))
    resume_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    chain_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    depth: Mapped[int] = mapped_column(Integer, default=0)
    chain_workflows: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    error: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_workflow_runs_wait", "status", "resume_at"),
        Index("ix_workflow_runs_wf_started", "workflow_id", "started_at"),
    )


class Notification(Base):
    """Centro de notificações: alertas internos por utilizador (nunca enviados para fora do CRM)."""

    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30), default="workflow")  # workflow | alerta | marketing | relatorio | sistema
    severity: Mapped[str] = mapped_column(String(10), default="info")  # info | warning | error | success
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="SET NULL")
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read_at", "created_at"),)


class ReportSchedule(Base):
    """Envio agendado de um template de relatório (PDF/Excel/CSV) a utilizadores do CRM."""

    __tablename__ = "report_schedules"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("report_templates.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(160))
    frequency: Mapped[str] = mapped_column(String(10), default="weekly")  # daily | weekly | monthly
    weekday: Mapped[int] = mapped_column(Integer, default=0)  # 0 = segunda-feira
    day_of_month: Mapped[int] = mapped_column(Integer, default=1)
    hour: Mapped[int] = mapped_column(Integer, default=8)  # hora de Lisboa
    format: Mapped[str] = mapped_column(String(5), default="pdf")  # pdf | xlsx | csv
    recipient_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")  # utilizadores do CRM
    channel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channels.id", ondelete="SET NULL")
    )
    mode: Mapped[str] = mapped_column(String(10), default="test")  # test | live
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    authorized_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class ReportDelivery(Base):
    """Histórico de cada envio agendado; o ficheiro gerado fica disponível para descarga."""

    __tablename__ = "report_deliveries"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("report_schedules.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(12))  # sent | test | failed
    recipients: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    filename: Mapped[str | None] = mapped_column(String(200))
    storage_key: Mapped[str | None] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    manual: Mapped[bool] = mapped_column(Boolean, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()



# ---------------------------------------------------------------- Fase 9: Inteligência Artificial local


class AiSettings(Base):
    """Configuração de IA de uma empresa: ativação, fornecedor externo autorizado e regras do Lead Scoring."""

    __tablename__ = "ai_settings"
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_external: Mapped[bool] = mapped_column(Boolean, default=False)
    scoring: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AiConversation(Base):
    """Conversa de um utilizador com o assistente de dados (privada desse utilizador)."""

    __tablename__ = "ai_conversations"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="Nova conversa")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AiMessage(Base):
    """Mensagem de uma conversa: pergunta, resposta ou chamada de ferramenta (com os dados devolvidos)."""

    __tablename__ = "ai_messages"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(12))  # user | assistant | tool
    content: Mapped[str] = mapped_column(Text, default="")
    tool_name: Mapped[str | None] = mapped_column(String(60))
    tool_args: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    model: Mapped[str | None] = mapped_column(String(120))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class AiSuggestion(Base):
    """Texto gerado pela IA que só produz efeito depois de aprovado por uma pessoa."""

    __tablename__ = "ai_suggestions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    kind: Mapped[str] = mapped_column(String(30), index=True)  # contact_summary | meeting_summary | followup | review_reply | seo
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE")
    )
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    review_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_reviews.id", ondelete="CASCADE"), index=True
    )
    content: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft | approved | published | rejected | applied
    model: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class AiInsight(Base):
    """Insight calculado a partir dos dados (regras) e, quando a IA está disponível, um resumo redigido por ela."""

    __tablename__ = "ai_insights"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    kind: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10), default="info")  # info | positive | warning | critical
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    source: Mapped[str] = mapped_column(String(10), default="regras")  # regras | ia
    link: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="new")  # new | read | dismissed
    dedupe_key: Mapped[str] = mapped_column(String(200))
    model: Mapped[str | None] = mapped_column(String(120))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (UniqueConstraint("tenant_id", "dedupe_key", name="uq_ai_insight_dedupe"),)


class KnowledgeSource(Base):
    """Documento ou texto da base de conhecimento de uma empresa (RAG)."""

    __tablename__ = "knowledge_sources"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10), default="text")  # text | file
    filename: Mapped[str | None] = mapped_column(String(200))
    storage_key: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | indexing | indexed | error
    error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    embed_model: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeChunk(Base):
    """Excerto indexado. O vetor fica no Qdrant com o mesmo id e o `tenant_id` no payload."""

    __tablename__ = "knowledge_chunks"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="CASCADE"), index=True
    )
    idx: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class KpiMonitor(Base):
    """Monitorização de um indicador com limite: avisa quando o valor passa o limite definido."""

    __tablename__ = "kpi_monitors"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(160))
    metric: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(20), default="30d")  # 7d | 30d | mes_atual
    comparator: Mapped[str] = mapped_column(String(4), default="lt")  # lt | gt
    threshold: Mapped[float] = mapped_column(Float, default=0)
    notify: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_value: Mapped[float | None] = mapped_column(Float)
    last_status: Mapped[str | None] = mapped_column(String(10))  # ok | alert | no_data
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_alert_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()

class PrivacySettings(Base):
    """Políticas de retenção por empresa (RGPD). Tudo desligado até um administrador decidir."""

    __tablename__ = "privacy_settings"
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    retention: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DataErasure(Base):
    """Registo de eliminação/anonimização de dados pessoais (sem guardar os dados apagados)."""

    __tablename__ = "data_erasures"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    reason: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(20), default="pedido")  # pedido | retencao
    counts: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()


RLS_TABLES = [
    "privacy_settings",
    "data_erasures",
    "ai_settings",
    "ai_conversations",
    "ai_messages",
    "ai_suggestions",
    "ai_insights",
    "knowledge_sources",
    "knowledge_chunks",
    "kpi_monitors",
    "workflows",
    "workflow_events",
    "workflow_runs",
    "notifications",
    "report_schedules",
    "report_deliveries",
    "newsletter_connections",
    "newsletter_lists",
    "newsletter_campaigns",
    "newsletter_exclusions",
    "newsletter_pushes",
    "external_crm_connections",
    "external_contact_links",
    "channels",
    "conversations",
    "messages",
    "quick_replies",
    "message_templates",
    "integration_connections",
    "integration_assets",
    "sync_runs",
    "oauth_states",
    "analytics_daily",
    "search_console_daily",
    "business_metrics_daily",
    "business_reviews",
    "social_daily",
    "tracking_sites",
    "tracking_touches",
    "lead_forms",
    "agent_keys",
    "agent_actions",
    "agent_conversations",
    "conversion_settings",
    "conversion_events",
    "proposals",
    "documents",
    "tasks",
    "meetings",
    "report_templates",
    "goals",
    "companies",
    "custom_fields",
    "contacts",
    "pipelines",
    "stages",
    "opportunities",
    "leads",
    "activities",
    "webhooks",
    "webhook_events",
    "marketing_metrics",
    "user_tenant_access",
]
