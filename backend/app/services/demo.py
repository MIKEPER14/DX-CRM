"""Ambiente de DEMONSTRAÇÃO com dados fictícios.

Todos os registos criados aqui têm `is_demo = true` e pertencem a empresas de demonstração,
podendo ser removidos sem afetar dados reais. Nenhum nome, email ou telefone corresponde a
pessoas reais (domínios .example e números fictícios).
"""
import random
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import activity
from ..models import (
    NewsletterCampaign,
    NewsletterConnection,
    NewsletterExclusion,
    NewsletterList,
    Channel,
    Conversation,
    Message,
    MessageTemplate,
    QuickReply,
    Document,
    LeadForm,
    Proposal,
    TrackingSite,
    TrackingTouch,
    Contact,
    CustomField,
    Goal,
    Lead,
    LeadStatus,
    MarketingMetric,
    Meeting,
    Milestone,
    Opportunity,
    OppStatus,
    ReportTemplate,
    Role,
    StageKind,
    Task,
    Tenant,
    User,
    UserTenantAccess,
    Webhook,
)
from ..security import encrypt, hash_password, random_token
from . import storage
from .companies import find_or_create_company, link_contact
from .proposals import compute
from .pipelines import DEFAULT_LOSS_REASONS, create_pipeline

FIRST = ["Ana", "João", "Maria", "Pedro", "Inês", "Rui", "Sofia", "Tiago", "Beatriz", "Miguel", "Catarina", "Nuno",
         "Mariana", "Ricardo", "Joana", "Bruno", "Rita", "André", "Carla", "Filipe", "Helena", "Diogo", "Marta", "Luís"]
LAST = ["Silva", "Santos", "Ferreira", "Pereira", "Oliveira", "Costa", "Rodrigues", "Martins", "Sousa", "Fernandes",
        "Gonçalves", "Gomes", "Lopes", "Marques", "Alves", "Almeida", "Ribeiro", "Pinto", "Carvalho", "Teixeira"]
# Empresas fictícias (B2B) por empresa de demonstração: (nome, setor, dimensão)
COMPANY_NAMES = ["Silva & Filhos Lda.", "Costa Martins Unipessoal", "Ferreira Construções Lda.",
                 "Pinto & Associados", "Grupo Almeida Demo", "Ribeiro Serviços Lda.", "Lopes Comércio Lda.",
                 "Teixeira Indústria Demo", "Marques & Gomes Lda.", "Sousa Tecnologia Demo"]
COMPANY_SECTORS = ["Construção", "Comércio", "Serviços", "Indústria", "Tecnologia", "Restauração"]
COMPANY_SIZES = ["1-9", "10-49", "50-249", "250+"]
COMPANY_POOL = [[COMPANY_NAMES[(i * 3 + k) % len(COMPANY_NAMES)] for k in range(4)] for i in range(5)]

CITIES = ["Lisboa", "Porto", "Braga", "Coimbra", "Aveiro", "Faro", "Setúbal", "Leiria", "Viseu", "Évora"]

TENANTS = [
    ("Clínica Sorriso (Demo)", "Saúde", ["Implantologia", "Ortodontia", "Branqueamento"]),
    ("Imobiliária Horizonte (Demo)", "Imobiliário", ["Venda de imóvel", "Arrendamento", "Avaliação"]),
    ("Crédito Seguro (Demo)", "Intermediação de crédito", ["Crédito habitação", "Transferência de crédito"]),
    ("Ginásio Vitalidade (Demo)", "Desporto", ["Plano anual", "Personal trainer"]),
    ("Loja Verde Online (Demo)", "E-commerce", ["Encomenda empresarial", "Revenda"]),
]

CAMPAIGNS = {
    "google_ads": ["Pesquisa | Marca", "Pesquisa | Serviços", "Performance Max"],
    "meta_ads": ["Lead Ads | Formulário", "Remarketing | Website"],
}
SOURCES = [("google_ads", 30), ("meta_ads", 25), ("organico", 15), ("direto", 8), ("referencia", 7), ("email", 5),
           ("linkedin_organico", 3), ("rafael", 7)]
CHANNELS = {"website": 55, "whatsapp": 20, "chat": 15, "telefone": 5, "email": 5}


def _weighted(rng: random.Random, pairs):
    items, weights = zip(*pairs, strict=True)
    return rng.choices(items, weights=weights, k=1)[0]


def has_demo(db: Session) -> bool:
    return db.scalar(select(Tenant.id).where(Tenant.is_demo.is_(True)).limit(1)) is not None


def remove_demo(db: Session) -> dict:
    tenants = db.scalars(select(Tenant).where(Tenant.is_demo.is_(True))).all()
    ids = [t.id for t in tenants]
    # Ficheiros carregados nas empresas demo (os registos são apagados em cascata com a empresa).
    keys = list(db.scalars(select(Document.storage_key).where(Document.tenant_id.in_(ids)))) if ids else []
    if ids:
        from ..models import ReportDelivery

        keys += [k for k in db.scalars(select(ReportDelivery.storage_key).where(ReportDelivery.tenant_id.in_(ids)))
                 if k]
        from ..models import KnowledgeSource
        from . import vectorstore

        for sid, k in db.execute(select(KnowledgeSource.id, KnowledgeSource.storage_key)
                                 .where(KnowledgeSource.tenant_id.in_(ids))).all():
            if k:
                keys.append(k)
            try:
                vectorstore.delete_source(sid)
            except vectorstore.VectorError:
                pass  # Qdrant parado: os vetores ficam órfãos mas inacessíveis (o texto é apagado do PostgreSQL)
    for k in keys:
        storage.delete(k)
    users = db.execute(delete(User).where(User.is_demo.is_(True))).rowcount
    if ids:
        db.execute(delete(Tenant).where(Tenant.id.in_(ids), Tenant.is_demo.is_(True)))
    return {"tenants_removed": len(ids), "users_removed": users}


def seed_demo(db: Session, password: str, seed: int = 42) -> dict:
    from .automation_events import suppressed

    # Os dados históricos de demonstração não disparam automações.
    with suppressed():
        return _seed_demo(db, password, seed)


def _seed_demo(db: Session, password: str, seed: int = 42) -> dict:
    if has_demo(db):
        raise ValueError("Os dados de demonstração já existem. Remova-os antes de os voltar a criar.")
    rng = random.Random(seed)
    now = datetime.now(UTC)
    pw_hash = hash_password(password)
    tenants: list[Tenant] = []
    users_by_tenant: dict[uuid.UUID, list[User]] = {}
    created_users = 0

    for i, (name, sector, _) in enumerate(TENANTS):
        t = Tenant(name=name, slug=f"demo-{i + 1}", sector=sector, plan="demo", is_demo=True)
        db.add(t)
        db.flush()
        tenants.append(t)
        admin = User(tenant_id=t.id, email=f"admin{i + 1}@demo.dx-crm.example", name=f"Administrador {name.replace(' (Demo)', '')[:24]}",
                     role=Role.client_admin, password_hash=pw_hash, is_demo=True)
        db.add(admin)
        users_by_tenant[t.id] = [admin]
        created_users += 1
    # 4 comerciais (2 na primeira empresa, 1 na segunda e 1 na terceira)
    for idx, ti in enumerate([0, 0, 1, 2]):
        t = tenants[ti]
        u = User(tenant_id=t.id, email=f"comercial{idx + 1}@demo.dx-crm.example",
                 name=f"{FIRST[idx * 3]} {LAST[idx * 2]} (Comercial)", role=Role.sales, password_hash=pw_hash,
                 is_demo=True)
        db.add(u)
        users_by_tenant[t.id].append(u)
        created_users += 1
    gestor = User(email="gestor@demo.dx-crm.example", name="Gestor de Conta DX (Demo)", role=Role.account_manager,
                  password_hash=pw_hash, is_demo=True)
    db.add(gestor)
    created_users += 1
    db.flush()
    for t in tenants[:3]:
        db.add(UserTenantAccess(user_id=gestor.id, tenant_id=t.id))

    # Funis: a primeira empresa tem 3 funis; as restantes têm o funil geral.
    pipelines = {}
    for i, t in enumerate(tenants):
        p = create_pipeline(db, t.id, "Funil Comercial Geral", is_default=True, is_demo=True)
        pipelines[t.id] = p
        if i == 0:
            create_pipeline(db, t.id, "Marcações", is_demo=True, stages=[
                ("Pedido de marcação", "#FF6600", StageKind.open, None, 20, 1, []),
                ("Confirmada", "#22C55E", StageKind.open, Milestone.meeting, 60, 3, []),
                ("Realizada", "#16A34A", StageKind.won, None, 100, None, []),
                ("Faltou / Cancelada", "#DC2626", StageKind.lost, None, 0, None, ["lost_reason"]),
            ])
            create_pipeline(db, t.id, "Pós-venda e Fidelização", is_demo=True, stages=[
                ("Cliente recente", "#FF6600", StageKind.open, None, 30, 14, []),
                ("Follow-up", "#F59E0B", StageKind.open, Milestone.contacted, 50, 30, []),
                ("Renovação", "#16A34A", StageKind.won, None, 100, None, []),
                ("Não renovou", "#DC2626", StageKind.lost, None, 0, None, ["lost_reason"]),
            ])

    # Métricas de marketing simuladas (últimos 120 dias).
    start_day = (now - timedelta(days=120)).date()
    for t in tenants:
        scale = rng.uniform(0.6, 1.6)
        for platform, camps in CAMPAIGNS.items():
            for camp in camps:
                base = rng.uniform(3, 11) * scale
                for d in range(121):
                    day = start_day + timedelta(days=d)
                    spend = round(base * rng.uniform(0.6, 1.4), 2)
                    impressions = int(spend * rng.uniform(40, 120))
                    clicks = int(impressions * rng.uniform(0.01, 0.05))
                    conv = round(clicks * rng.uniform(0.01, 0.04), 1)
                    db.add(MarketingMetric(tenant_id=t.id, day=day, platform=platform, campaign=camp,
                                           spend=Decimal(str(spend)), impressions=impressions, clicks=clicks,
                                           conversions=conv, conversion_value=Decimal(str(round(conv * rng.uniform(15, 60), 2))),
                                           is_demo=True))

    # 200 leads, ~170 contactos (alguns contactos entram por vários canais).
    lead_plan = []
    contacts: list[tuple[Contact, Tenant]] = []
    for n in range(200):
        reuse = contacts and rng.random() < 0.15
        if reuse:
            contact, t = rng.choice(contacts)
        else:
            t = tenants[min(int(rng.random() ** 1.4 * 5), 4)]
            fn, ln = rng.choice(FIRST), rng.choice(LAST)
            slug = unicodedata.normalize("NFKD", f"{fn}.{ln}.{n}".lower()).encode("ascii", "ignore").decode()
            contact = Contact(
                tenant_id=t.id, first_name=fn, last_name=ln, email=f"{slug}@cliente.example",
                phone=f"+3519{rng.randint(10, 39)}{rng.randint(100000, 999999)}",
                company_name=rng.choice([None, None, *COMPANY_POOL[tenants.index(t)]]),
                location=rng.choice(CITIES), consent_marketing=rng.random() < 0.7, is_demo=True,
            )
            db.add(contact)
            contacts.append((contact, t))
        received = now - timedelta(days=rng.uniform(0, 118), hours=rng.uniform(0, 12))
        lead_plan.append((contact, t, received))
    db.flush()

    lead_plan.sort(key=lambda x: x[2])
    first_lead_for: dict[uuid.UUID, Lead] = {}
    leads: list[Lead] = []
    for contact, t, received in lead_plan:
        source = _weighted(rng, SOURCES)
        agent = "rafael" if source == "rafael" else None
        if source == "rafael":
            source = rng.choice(["google_ads", "meta_ads", "organico"])
        channel = "chat" if agent else _weighted(rng, CHANNELS.items())
        platform_camps = CAMPAIGNS.get(source)
        campaign = rng.choice(platform_camps) if platform_camps else None
        attribution = {}
        if source == "google_ads":
            attribution = {"utm_source": "google", "utm_medium": "cpc", "utm_campaign": campaign,
                           "gclid": f"DEMO-{random_token(8)}"}
        elif source == "meta_ads":
            attribution = {"utm_source": "facebook", "utm_medium": "paid_social", "utm_campaign": campaign,
                           "fbclid": f"DEMO-{random_token(8)}"}
        service = rng.choice(TENANTS[tenants.index(t)][2])
        qualification = {}
        score = None
        if agent:
            score = rng.randint(20, 95)
            qualification = {"business_area": t.sector, "need": service, "urgency": rng.choice(["alta", "média", "baixa"]),
                             "lead_score": score, "decision_maker": rng.random() < 0.6,
                             "commercial_summary": f"Pedido de informação sobre {service.lower()} (simulado).",
                             "next_action": "Contactar por telefone", "conversation_id": f"demo-{random_token(6)}"}
        lead = Lead(tenant_id=t.id, contact_id=contact.id, status=LeadStatus.nova, source=source, channel=channel,
                    agent=agent, campaign=campaign, service=service, attribution=attribution,
                    qualification=qualification, lead_score=score, is_demo=True,
                    form_name="Formulário Website" if channel == "website" else None)
        lead.received_at = received
        contact.first_source = contact.first_source or source
        contact.last_source = source
        db.add(lead)
        leads.append(lead)
        first_lead_for.setdefault(contact.id, lead)
    db.flush()

    # 85 oportunidades: 50 em aberto, 20 ganhas, 15 perdidas.
    first_leads = sorted(first_lead_for.values(), key=lambda x: x.received_at)
    recent = [x for x in first_leads if x.received_at > now - timedelta(days=40)]
    older = [x for x in first_leads if x.received_at <= now - timedelta(days=5)]
    open_leads = rng.sample(recent, k=min(50, len(recent)))
    closed_pool = [x for x in older if x not in open_leads]
    closed_leads = rng.sample(closed_pool, k=min(35, len(closed_pool)))
    plan = [(x, "open") for x in open_leads] + [(x, "won") for x in closed_leads[:20]] + \
        [(x, "lost") for x in closed_leads[20:35]]
    candidates = [x for x, _ in plan]
    seeded: list[tuple] = []
    for lead, outcome in plan:
        t_id = lead.tenant_id
        p = pipelines[t_id]
        stages = [s for s in p.stages if not s.archived]
        open_stages = [s for s in stages if s.kind == StageKind.open]
        won_stage = next(s for s in stages if s.kind == StageKind.won)
        lost_stage = next(s for s in stages if s.kind == StageKind.lost)
        if outcome == "open":
            target = rng.choice(open_stages)
        else:
            target = won_stage if outcome == "won" else lost_stage
        path = [s for s in open_stages if s.position <= (target.position if outcome == "open" else rng.choice(open_stages).position)]
        if target not in path:
            path.append(target)
        sales_users = [u for u in users_by_tenant[t_id] if u.role == Role.sales] or users_by_tenant[t_id]
        owner = rng.choice(sales_users + [None]) if outcome == "open" else rng.choice(sales_users)
        value = Decimal(rng.choice([450, 900, 1500, 2500, 3800, 6000, 12000, 25000]))
        contact = lead.contact
        o = Opportunity(
            tenant_id=t_id, contact_id=contact.id, pipeline_id=p.id, stage_id=target.id,
            title=f"{contact.company_name or contact.full_name} · {lead.service}", value=value,
            owner_id=owner.id if owner else None, status=OppStatus(outcome), source=lead.source,
            campaign=lead.campaign, priority=rng.choice(["baixa", "media", "media", "alta"]),
            lead_score=lead.lead_score or rng.randint(10, 90), tags=rng.sample(["vip", "urgente", "orçamento", "retorno"], k=rng.randint(0, 2)),
            attribution={**lead.attribution, "source": lead.source, "channel": lead.channel, "agent": lead.agent},
            ai_qualification=lead.qualification, is_demo=True, position=rng.uniform(0, 100000),
            unread_messages=0,  # calculado a partir das conversas demo (Fase 6)
        )
        o.created_at = lead.received_at
        if value and rng.random() < 0.5:
            months = rng.choice([6, 12, 24])
            o.custom = {"mensalidade": round(float(value) / months, 2), "duracao_meses": months}
        # Histórico de fases com datas plausíveis.
        t_cursor = lead.received_at
        prev = None
        steps = []
        for s in path:
            t_cursor = min(t_cursor + timedelta(days=rng.uniform(0.2, 3)), now - timedelta(hours=1))
            if prev is not None:
                steps.append((prev, s, t_cursor))
            prev = s
        o.stage_entered_at = t_cursor
        o.last_interaction_at = t_cursor
        if outcome != "open":
            o.closed_at = t_cursor
        if outcome == "lost":
            o.lost_reason = rng.choice(DEFAULT_LOSS_REASONS)
        else:
            o.next_action = rng.choice(["Ligar ao cliente", "Enviar proposta", "Confirmar reunião", None])
            if o.next_action:
                o.next_action_at = now + timedelta(days=rng.uniform(-4, 10))
            if outcome == "open" and rng.random() < 0.7:
                o.expected_close_date = (now + timedelta(days=rng.uniform(2, 50))).date()
        db.add(o)
        db.flush()
        lead.opportunity_id = o.id
        seeded.append((o, contact, owner, steps, outcome))
        lead.owner_id = o.owner_id
        lead.status = {"won": LeadStatus.convertida, "lost": LeadStatus.perdida}.get(
            outcome, LeadStatus.qualificada if (target.milestone and target.position >= 4) else
            (LeadStatus.contactada if target.position >= 2 else LeadStatus.nova))
        if lead.status != LeadStatus.nova:
            lead.first_contacted_at = lead.received_at + timedelta(hours=rng.uniform(0.2, 30))
        if outcome == "lost":
            lead.lost_reason = o.lost_reason
        for frm, to, when in steps:
            activity(db, "stage_changed", tenant_id=t_id, contact_id=contact.id, opportunity_id=o.id, is_demo=True,
                     user_id=owner.id if owner else None, created_at=when,
                     data={"from_stage": frm.name, "to_stage": to.name, "to_kind": to.kind.value,
                           "to_milestone": to.milestone.value if to.milestone else None})
        activity(db, "created", tenant_id=t_id, contact_id=contact.id, opportunity_id=o.id, is_demo=True,
                 created_at=lead.received_at, data={"stage": path[0].name, "source": lead.source})

    # Restantes leads (sem oportunidade): parte contactada, parte perdida.
    for lead in leads:
        if lead.opportunity_id is None:
            r = rng.random()
            if lead.received_at > now - timedelta(days=5) or r < 0.35:
                lead.status = LeadStatus.nova
            elif r < 0.75:
                lead.status = LeadStatus.contactada
                lead.first_contacted_at = lead.received_at + timedelta(hours=rng.uniform(0.5, 48))
            else:
                lead.status = LeadStatus.perdida
                lead.first_contacted_at = lead.received_at + timedelta(hours=rng.uniform(0.5, 48))
                lead.lost_reason = rng.choice(["Não qualificada", "Sem resposta", "Sem orçamento"])

    # Empresas (B2B) a partir dos nomes dos contactos e campos personalizados de exemplo.
    for contact, t in contacts:
        if contact.company_name and not contact.company_id:
            co = find_or_create_company(db, t.id, contact.company_name, is_demo=True, defaults={
                "sector": rng.choice(COMPANY_SECTORS), "location": contact.location,
                "website": "https://" + unicodedata.normalize("NFKD", contact.company_name.split()[0].lower())
                .encode("ascii", "ignore").decode() + ".example"})
            if not co.size:
                co.size = rng.choice(COMPANY_SIZES)
            link_contact(contact, co)
    for t in tenants:
        db.add_all([
            CustomField(tenant_id=t.id, entity="contact", key="como_conheceu", label="Como nos conheceu",
                        type="select", options=["Google", "Redes sociais", "Recomendação", "Evento", "Outro"],
                        position=0, is_demo=True),
            CustomField(tenant_id=t.id, entity="contact", key="data_nascimento", label="Data de nascimento",
                        type="date", position=1, hidden=True, is_demo=True),
            CustomField(tenant_id=t.id, entity="company", key="faturacao_anual", label="Faturação anual",
                        type="currency", position=0, is_demo=True),
            CustomField(tenant_id=t.id, entity="opportunity", key="mensalidade", label="Mensalidade",
                        type="currency", position=0, is_demo=True),
            CustomField(tenant_id=t.id, entity="opportunity", key="duracao_meses", label="Duração (meses)",
                        type="number", position=1, is_demo=True),
            CustomField(tenant_id=t.id, entity="opportunity", key="valor_contrato", label="Valor do contrato",
                        type="formula", formula="mensalidade * duracao_meses", position=2, is_demo=True),
        ])
    for contact, _t in contacts:
        if rng.random() < 0.6:
            contact.custom = {"como_conheceu": rng.choice(["Google", "Redes sociais", "Recomendação", "Evento"])}

    _seed_agenda_and_bi(db, tenants, users_by_tenant, seeded, now, random.Random(seed + 3))
    _seed_fase4(db, tenants, pipelines, seeded, now, random.Random(seed + 4))
    _seed_fase6(db, tenants, users_by_tenant, seeded, now, random.Random(seed + 6))
    _seed_fase7(db, tenants, now, random.Random(seed + 7))
    _seed_fase8(db, tenants, users_by_tenant)
    _seed_fase9(db, tenants, users_by_tenant)

    # Um webhook de exemplo por empresa.
    for t in tenants:
        p = pipelines[t.id]
        db.add(Webhook(tenant_id=t.id, public_id=random_token(18), secret_encrypted=encrypt(random_token(32)),
                       name="Formulário do website (demo)", kind="wordpress", form_name="Formulário Website",
                       channel="website", pipeline_id=p.id, stage_id=p.stages[0].id,
                       default_tags=["website"], is_demo=True))
    db.flush()
    return {"tenants": len(tenants), "users": created_users, "leads": len(leads), "opportunities": len(candidates)}


def _seed_fase7(db: Session, tenants, now: datetime, rng: random.Random) -> None:
    """Planos, newsletters e Infinity Response de DEMONSTRAÇÃO (nunca comunicam com plataformas)."""
    from .infinity import get_or_create
    from .modules import apply_plan

    # Exemplo de planos: a última empresa demo tem o plano Pro, a penúltima o Base; as restantes não têm restrições.
    apply_plan(tenants[-1], "pro", None)
    if len(tenants) > 2:
        apply_plan(tenants[-2], "base", None)
    subjects = ["Novidades de {m}", "Campanha especial de {m}", "Dicas do mês: {m}", "Última oportunidade em {m}"]
    months = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
              "novembro", "dezembro"]
    for t in tenants:
        conn = NewsletterConnection(tenant_id=t.id, provider="brevo", name="Brevo (DEMONSTRAÇÃO)", mode="test",
                                    status="ok", last_sync_at=now, is_demo=True)
        db.add(conn)
        db.flush()
        db.add_all([
            NewsletterList(tenant_id=t.id, connection_id=conn.id, external_id="demo-1", name="Clientes (demo)",
                           member_count=rng.randint(300, 900), is_demo=True, synced_at=now),
            NewsletterList(tenant_id=t.id, connection_id=conn.id, external_id="demo-2", name="Leads com consentimento (demo)",
                           member_count=rng.randint(800, 2500), is_demo=True, synced_at=now),
        ])
        for k in range(6):
            sent_at = now - timedelta(days=30 * k + rng.randint(1, 10))
            recipients = rng.randint(800, 3000)
            delivered = int(recipients * rng.uniform(0.96, 0.995))
            opens = int(delivered * rng.uniform(0.22, 0.45))
            clicks = int(delivered * rng.uniform(0.02, 0.07))
            conv = int(clicks * rng.uniform(0.02, 0.1))
            m = months[(sent_at.astimezone(ZoneInfo("Europe/Lisbon")).month - 1)]
            db.add(NewsletterCampaign(
                tenant_id=t.id, connection_id=conn.id, external_id=f"demo-{k + 1}",
                name=f"Newsletter {m} (demo)", subject=rng.choice(subjects).format(m=m), status="sent",
                sent_at=sent_at, recipients=recipients, delivered=delivered, opens_unique=opens, clicks_unique=clicks,
                unsubscribes=rng.randint(1, 12), bounces=recipients - delivered, complaints=rng.randint(0, 2),
                open_rate=round(opens / delivered, 4), click_rate=round(clicks / delivered, 4), conversions=conv,
                revenue=Decimal(conv * rng.randint(40, 250)), is_demo=True, synced_at=now))
        db.add_all([
            NewsletterExclusion(tenant_id=t.id, email="nao-enviar@cliente-demo.example",
                                reason="Pedido do titular (demo)", source="manual", is_demo=True),
            NewsletterExclusion(tenant_id=t.id, email="devolvido@cliente-demo.example",
                                reason="Endereço inexistente (demo)", source="plataforma", is_demo=True),
        ])
        x = get_or_create(db, t.id)
        x.is_demo = True
    db.flush()


def _seed_fase8(db: Session, tenants, users_by_tenant) -> None:
    """Workflows de exemplo (a partir dos modelos), uma simulação de cada e um relatório agendado em modo de teste.

    Nada é inventado: as execuções no histórico são simulações reais do motor sobre os dados demo, e as
    notificações aparecem quando o worker processa eventos reais (ex.: cartões parados, alertas de marketing).
    """
    from ..models import Notification, Pipeline, ReportSchedule, ReportTemplate, Workflow
    from . import workflow_templates as tpl
    from . import workflows as wfs
    from .modules import tenant_has
    from .report_schedules import next_run

    for t in tenants:
        if not tenant_has(db, t.id, "automacoes"):
            continue
        p = db.scalar(select(Pipeline).where(Pipeline.tenant_id == t.id, Pipeline.is_default.is_(True)))
        stage = next((st for st in p.stages if st.name == "Por Contactar"), p.stages[0]) if p else None
        plan = [("nova_lead_contacto", True, "test"), ("follow_up_48h", True, "test"),
                ("negocio_ganho", True, "live"), ("avaliacao_negativa", False, "test"),
                ("alerta_marketing", True, "live")]
        if stage:
            plan.append(("coluna_tempo_excedido", True, "live"))
        created = []
        admin = users_by_tenant[t.id][0]
        for key, enabled, mode in plan:
            spec = tpl.TEMPLATES[key]
            cfg = dict(spec.get("trigger_config") or {})
            name = spec["name"]
            if spec.get("needs_stage"):
                cfg |= {"pipeline_id": str(p.id), "stage_id": str(stage.id)}
                name = f"Coluna «{stage.name}»: alerta de tempo máximo excedido"
            w = Workflow(tenant_id=t.id, name=f"{name} (demo)"[:160], description=spec["description"],
                         category=spec["category"], trigger_type=spec["trigger_type"], trigger_config=cfg,
                         graph=wfs.validate_graph(db, t.id, spec["graph"]({})), enabled=enabled, mode=mode,
                         secret_encrypted=wfs.new_secret(), created_by=admin.id,
                         activated_by=admin.id if enabled else None, activated_at=datetime.now(UTC) if enabled else None,
                         is_demo=True)
            db.add(w)
            created.append(w)
        db.flush()
        opp = db.scalar(select(Opportunity).where(Opportunity.tenant_id == t.id, Opportunity.status == OppStatus.open)
                        .order_by(Opportunity.created_at.desc()).limit(1))
        if opp:
            for w in created[:2]:
                wfs.test_run(db, w, opportunity_id=opp.id, user_id=admin.id)
        db.add(Notification(tenant_id=t.id, user_id=admin.id, kind="sistema", severity="info",
                            title="Bem-vindo ao centro de notificações (DEMONSTRAÇÃO)",
                            body="Aqui aparecem os avisos dos workflows, alertas de colunas e de marketing e os "
                                 "relatórios agendados.", link="/workflows", is_demo=True))
        rt = db.scalar(select(ReportTemplate).where(ReportTemplate.tenant_id == t.id).limit(1))
        if rt:
            sch = ReportSchedule(tenant_id=t.id, template_id=rt.id, name="Relatório semanal (demo)", frequency="weekly",
                                 weekday=0, hour=8, format="pdf", recipient_ids=[str(admin.id)], mode="test",
                                 enabled=True, created_by=admin.id, is_demo=True)
            sch.next_run_at = next_run(sch)
            db.add(sch)
    db.flush()


DEMO_KNOWLEDGE = [
    ("Serviços e preços de referência (demo)",
     "DEMONSTRAÇÃO — conteúdo fictício.\n\nServiços: consulta inicial de avaliação (30 minutos, gratuita), "
     "plano de tratamento personalizado e acompanhamento mensal.\n\nPreços de referência: consulta de avaliação "
     "gratuita; plano base a partir de 450 €; plano completo a partir de 1 200 €. Pagamento em 3 prestações sem juros "
     "a partir de 600 €.\n\nHorário: segunda a sexta, 9h00–19h00; sábado, 9h00–13h00."),
    ("Perguntas frequentes (demo)",
     "DEMONSTRAÇÃO — conteúdo fictício.\n\nComo marcar? Pelo formulário do site, WhatsApp ou telefone. Respondemos "
     "no próprio dia útil.\n\nPosso cancelar? Sim, até 24 horas antes sem custos.\n\nTêm estacionamento? Sim, "
     "estacionamento gratuito para clientes no piso -1."),
]


def _seed_fase9(db: Session, tenants, users_by_tenant) -> None:
    """IA (Fase 9): base de conhecimento de exemplo (fica «pendente» até o Ollama a indexar), Lead Scoring por regras,
    insights calculados a partir dos dados demo (sem texto de IA) e monitores de KPI."""
    from ..models import KnowledgeSource, KpiMonitor
    from . import insights, kpi, lead_scoring
    from .modules import tenant_has

    for t in tenants:
        admin = users_by_tenant[t.id][0]
        if tenant_has(db, t.id, "ia"):
            for title, text in DEMO_KNOWLEDGE:
                db.add(KnowledgeSource(tenant_id=t.id, title=title, kind="text", text=text, created_by=admin.id,
                                       is_demo=True))
            lead_scoring.recalc(db, t.id, record=False)
            db.flush()
            insights.generate(db, t.id, with_ai=False)
        if tenant_has(db, t.id, "relatorios"):
            for name, metric, comp, thr in [("Novas leads (30 dias) abaixo de 20", "new_leads", "lt", 20),
                                            ("Taxa de conversão abaixo de 30%", "conversion_rate", "lt", 30),
                                            ("Tarefas em atraso acima de 10", "tasks_overdue", "gt", 10)]:
                m = KpiMonitor(tenant_id=t.id, name=f"{name} (demo)", metric=metric, period="30d", comparator=comp,
                               threshold=thr, notify=True, created_by=admin.id, is_demo=True)
                db.add(m)
                db.flush()
                kpi.check(db, m, notify_change=False)
    db.flush()


DEMO_REPORT = {
    "period": {"preset": "prev_month"},
    "compare": "previous",
    "filters": {},
    "blocks": [
        {"type": "kpis", "title": "Resultados comerciais",
         "keys": ["new_leads", "qualified_leads", "meetings", "won_deals", "conversion_rate", "revenue", "forecast"]},
        {"type": "kpis", "title": "Marketing",
         "keys": ["marketing.spend", "marketing.cpl", "marketing.cpa", "marketing.roas", "marketing.platform_roas"]},
        {"type": "chart", "chart": "leads_daily"},
        {"type": "chart", "chart": "leads_by_source"},
        {"type": "table", "table": "profitability"},
        {"type": "table", "table": "goals"},
        {"type": "text", "title": "Comentários da Digital Xperience",
         "text": "Exemplo de comentário (dados de demonstração). Escreva aqui a análise do mês e as próximas ações."},
    ],
}


def _seed_agenda_and_bi(db: Session, tenants, users_by_tenant, seeded, now: datetime, rng: random.Random) -> None:
    """Reuniões, tarefas, objetivos e um template de relatório de demonstração (gerador separado)."""
    lisbon = ZoneInfo("Europe/Lisbon")

    def at_local(d: datetime, hour: int, minute: int = 0) -> datetime:
        loc = d.astimezone(lisbon)
        return loc.replace(hour=hour, minute=minute, second=0, microsecond=0)

    for o, contact, owner, steps, outcome in seeded:
        owner_id = owner.id if owner else None
        meeting_step = next((st for st in steps if st[1].milestone == Milestone.meeting), None)
        if meeting_step:
            when = meeting_step[2]
            start = at_local(when + timedelta(days=rng.randint(1, 4)), rng.choice([10, 11, 14, 15, 16]),
                             rng.choice([0, 30]))
            if outcome != "open":
                start = min(start, at_local(now - timedelta(days=2), 10))
            past = start < now
            status = (rng.choices(["realizada", "falta", "cancelada"], [80, 10, 10])[0] if past else "agendada")
            db.add(Meeting(
                tenant_id=o.tenant_id, title=f"Reunião com {contact.full_name}", starts_at=start,
                ends_at=start + timedelta(minutes=rng.choice([30, 45, 60])),
                location=rng.choice(["Videochamada", "Escritório do cliente", "Instalações"]),
                meeting_url="https://meet.example/demo" if rng.random() < 0.5 else None,
                status=status, outcome="Reunião de demonstração." if status == "realizada" else None,
                owner_id=owner_id, contact_id=contact.id, opportunity_id=o.id, created_by=owner_id,
                created_at=when, is_demo=True))
        elif outcome == "open" and rng.random() < 0.25:
            start = at_local(now + timedelta(days=rng.randint(0, 12)), rng.choice([9, 10, 11, 14, 15, 16, 17]),
                             rng.choice([0, 30]))
            db.add(Meeting(
                tenant_id=o.tenant_id, title=f"Apresentação de proposta · {contact.full_name}", starts_at=start,
                ends_at=start + timedelta(minutes=45), location="Videochamada", status="agendada",
                owner_id=owner_id, contact_id=contact.id, opportunity_id=o.id, created_by=owner_id,
                created_at=now - timedelta(days=rng.randint(0, 6)), is_demo=True))
        if outcome == "open":
            if o.next_action:
                kind = {"Ligar ao cliente": "chamada", "Enviar proposta": "email"}.get(o.next_action, "tarefa")
                db.add(Task(
                    tenant_id=o.tenant_id, title=o.next_action, type=kind, priority=o.priority or "media",
                    due_at=o.next_action_at, owner_id=owner_id, contact_id=contact.id, opportunity_id=o.id,
                    created_by=owner_id, status="pendente", created_at=now - timedelta(days=rng.randint(1, 8)),
                    is_demo=True))
            if rng.random() < 0.4:
                done = now - timedelta(days=rng.uniform(1, 15))
                db.add(Task(
                    tenant_id=o.tenant_id, title=rng.choice(["Primeiro contacto telefónico", "Enviar apresentação"]),
                    type="chamada", priority="media", due_at=done, owner_id=owner_id, contact_id=contact.id,
                    opportunity_id=o.id, created_by=owner_id, status="concluida", completed_at=done,
                    completed_by=owner_id, created_at=done - timedelta(days=1), is_demo=True))

    month_start = now.astimezone(lisbon).date().replace(day=1)
    for t in tenants:
        users = users_by_tenant[t.id]
        admin = users[0]
        nxt = at_local(now + timedelta(days=(7 - now.astimezone(lisbon).weekday()) % 7 or 7), 9)
        db.add(Task(tenant_id=t.id, title="Rever o funil comercial da semana", type="lembrete", priority="media",
                    due_at=nxt, recurrence="weekly", owner_id=admin.id, created_by=admin.id, status="pendente",
                    is_demo=True))
        db.add_all([
            Goal(tenant_id=t.id, metric="new_leads", period_type="month", period_start=month_start,
                 target=Decimal(rng.choice([30, 40, 50])), is_demo=True),
            Goal(tenant_id=t.id, metric="won_deals", period_type="month", period_start=month_start,
                 target=Decimal(rng.choice([4, 5, 6])), is_demo=True),
            Goal(tenant_id=t.id, metric="revenue", period_type="month", period_start=month_start,
                 target=Decimal(rng.choice([15000, 20000, 30000])), is_demo=True),
        ])
        for u in users:
            if u.role == Role.sales:
                db.add(Goal(tenant_id=t.id, metric="won_deals", period_type="month", period_start=month_start,
                            target=Decimal(3), owner_id=u.id, is_demo=True))
        db.add(ReportTemplate(tenant_id=t.id, name="Relatório mensal de desempenho (demo)",
                              description="Indicadores comerciais e de marketing do mês anterior.",
                              config=DEMO_REPORT, created_by=admin.id, is_demo=True))


PROPOSAL_ITEMS = {
    "default": [("Diagnóstico e plano estratégico", 1, 0.3), ("Implementação e configuração", 1, 0.3),
                ("Acompanhamento mensal", 3, 0.4 / 3)],
}


def _seed_fase4(db: Session, tenants, pipelines, seeded, now: datetime, rng: random.Random) -> None:
    """Propostas, um site com tracking (visitas fictícias) e um formulário por empresa demo."""
    seqs: dict[uuid.UUID, int] = {}
    for o, contact, owner, steps, outcome in seeded:
        prop_step = next((st for st in steps if st[1].milestone == Milestone.proposal), None)
        if not prop_step:
            continue
        issued = prop_step[2]
        seq = seqs.get(o.tenant_id, 0) + 1
        seqs[o.tenant_id] = seq
        base = float(o.value or 1000)
        items = [{"description": d, "quantity": q, "unit_price": round(base * share, 2), "discount_pct": 0,
                  "vat_rate": 23} for d, q, share in PROPOSAL_ITEMS["default"]]
        lines, totals = compute(items)
        status = {"won": "aceite", "lost": "recusada"}.get(outcome, rng.choice(["enviada", "enviada", "rascunho"]))
        issue_date = issued.astimezone(ZoneInfo("Europe/Lisbon")).date()
        p = Proposal(tenant_id=o.tenant_id, seq=seq, number=f"PROP-{issue_date.year}-{seq:04d}", opportunity_id=o.id,
                     contact_id=contact.id, title=f"Proposta · {o.title}"[:200], status=status, issue_date=issue_date,
                     valid_until=issue_date + timedelta(days=30), items=lines,
                     terms="Pagamento a 30 dias. Valores com IVA à taxa legal em vigor. (Demonstração)",
                     sent_at=issued if status != "rascunho" else None,
                     decided_at=o.closed_at if status in ("aceite", "recusada") else None,
                     created_by=owner.id if owner else None, is_demo=True, **totals)
        db.add(p)
        if status != "rascunho":
            activity(db, "proposal_sent", tenant_id=o.tenant_id, contact_id=contact.id, opportunity_id=o.id,
                     is_demo=True, created_at=issued,
                     data={"number": p.number, "total": float(totals["total"])})
    sources = [({"utm_source": "google", "utm_medium": "cpc", "utm_campaign": "Pesquisa | Serviços",
                 "gclid": "demo-gclid"}, "google_ads"),
               ({"utm_source": "facebook", "utm_medium": "paid", "utm_campaign": "Lead Ads | Formulário"}, "meta_ads"),
               ({"referrer": "https://www.google.com/"}, "organico"), ({}, "direto"),
               ({"utm_source": "newsletter", "utm_medium": "email", "utm_campaign": "Newsletter mensal"}, "email")]
    for t in tenants:
        site = TrackingSite(tenant_id=t.id, name="Website (demo)", public_key="dxs_" + random_token(15),
                            allowed_domains=[], require_consent=True, is_demo=True)
        db.add(site)
        db.flush()
        for _ in range(rng.randint(25, 45)):
            attr, src = rng.choice(sources)
            when = now - timedelta(days=rng.uniform(0, 30))
            db.add(TrackingTouch(tenant_id=t.id, site_id=site.id, visitor_id=f"demo{uuid.UUID(int=rng.getrandbits(128)).hex[:20]}",
                                 source=src, consent={"analytics": True, "ads": src != "direto"},
                                 attribution={**attr, "landing_page": rng.choice(
                                     ["https://cliente.example/", "https://cliente.example/servicos",
                                      "https://cliente.example/promo"])},
                                 occurred_at=when, is_demo=True))
        p = pipelines[t.id]
        db.add(LeadForm(
            tenant_id=t.id, public_key="dxf_" + random_token(15), name="Pedido de contacto (demo)",
            title="Peça uma proposta", description="Responderemos em 24 horas úteis.",
            fields=[{"key": "name", "label": "Nome", "type": "text", "required": True, "options": []},
                    {"key": "email", "label": "Email", "type": "email", "required": True, "options": []},
                    {"key": "phone", "label": "Telefone", "type": "tel", "required": False, "options": []},
                    {"key": "service", "label": "Serviço pretendido", "type": "select", "required": False,
                     "options": ["Google Ads", "Meta Ads", "SEO", "Website"]},
                    {"key": "message", "label": "Mensagem", "type": "textarea", "required": False, "options": []}],
            consent_text="Aceito que os meus dados sejam usados para me contactarem sobre este pedido.",
            consent_required=True, pipeline_id=p.id, stage_id=p.stages[0].id, default_tags=["formulário"],
            is_demo=True))
    db.flush()


DEMO_THREADS = [
    ["Olá, boa tarde. Vi o vosso anúncio e gostava de saber preços.", "Olá! Obrigado pelo contacto. Para que serviço "
     "seria?", "Gestão de campanhas no Google Ads, para uma clínica.", "Perfeito. Podemos marcar uma chamada amanhã?",
     "Sim, depois das 15h."],
    ["Bom dia, ainda estão a aceitar novos clientes?", "Bom dia! Sim, estamos. Em que podemos ajudar?",
     "Precisamos de um website novo com loja online."],
    ["Recebi a proposta, obrigado. Tenho uma dúvida sobre a mensalidade.", "Claro, diga-nos qual é a dúvida.",
     "O valor inclui o investimento em anúncios?"],
    ["Olá, podem ligar-me? Prefiro falar por telefone."],
    ["Boa tarde, queria reagendar a reunião de quinta-feira.", "Sem problema. Que dia lhe dá jeito?",
     "Pode ser na segunda de manhã?", "Segunda às 10h fica marcado."],
]


def _seed_fase6(db: Session, tenants, users_by_tenant, seeded, now: datetime, rng: random.Random) -> None:
    """Canais, respostas rápidas, modelos e conversas de DEMONSTRAÇÃO (nunca enviam mensagens)."""
    for t in tenants:
        chans = {}
        for kind, name in [("whatsapp", "WhatsApp (demo)"), ("messenger", "Facebook Messenger (demo)"),
                           ("instagram", "Instagram (demo)"), ("email", "Email geral (demo)"),
                           ("webchat", "Chat do website (demo)")]:
            ext = ("dxc_" if kind == "webchat" else "demo_") + random_token(18)
            cfg = {"title": "Fale connosco", "greeting": "Olá! Em que podemos ajudar? (demonstração)"} \
                if kind == "webchat" else ({"address": "geral@cliente.example"} if kind == "email" else {})
            ch = Channel(tenant_id=t.id, kind=kind, name=name, external_id=ext, config=cfg, mode="test",
                         enabled=True, status="ok", is_demo=True)
            db.add(ch)
            chans[kind] = ch
        db.flush()
        db.add_all([
            QuickReply(tenant_id=t.id, shortcut="ola", title="Saudação",
                       body="Olá! Obrigado pelo contacto. Em que podemos ajudar?"),
            QuickReply(tenant_id=t.id, shortcut="horario", title="Horário",
                       body="O nosso horário é de segunda a sexta, das 9h às 18h."),
            QuickReply(tenant_id=t.id, shortcut="reuniao", title="Propor reunião",
                       body="Podemos marcar uma chamada de 20 minutos? Diga-nos o dia e a hora que lhe dão mais jeito."),
            MessageTemplate(tenant_id=t.id, channel_id=chans["whatsapp"].id, name="confirmacao_reuniao",
                            language="pt_PT", category="UTILITY", status="APPROVED", synced_at=now,
                            components=[{"type": "BODY", "text": "Olá {{1}}, confirmamos a nossa reunião para {{2}}. "
                                                                 "Até breve!"}]),
            MessageTemplate(tenant_id=t.id, channel_id=chans["whatsapp"].id, name="retomar_contacto",
                            language="pt_PT", category="UTILITY", status="APPROVED", synced_at=now,
                            components=[{"type": "BODY", "text": "Olá {{1}}, ficou alguma dúvida sobre o nosso "
                                                                 "último contacto? Estamos ao dispor."}]),
            MessageTemplate(tenant_id=t.id, channel_id=chans["whatsapp"].id, name="campanha_mensal",
                            language="pt_PT", category="MARKETING", status="APPROVED", synced_at=now,
                            components=[{"type": "BODY", "text": "Novidades deste mês: auditoria gratuita às suas "
                                                                 "campanhas. Responda SIM para saber mais."}]),
        ])
        opps = [(o, c, owner) for o, c, owner, _s, outcome in seeded if outcome == "open" and o.tenant_id == t.id]
        for i, (o, contact, owner) in enumerate(opps[:9]):
            kind = ["whatsapp", "whatsapp", "messenger", "instagram", "email", "webchat"][i % 6]
            ch = chans[kind]
            thread = {"whatsapp": (contact.phone or f"+3519{rng.randint(10000000, 99999999)}").lstrip("+"),
                      "email": contact.email or f"contacto{i}@cliente.example",
                      "webchat": "web:demo" + random_token(20)}.get(kind, "demo-" + random_token(12))
            lines = DEMO_THREADS[i % len(DEMO_THREADS)]
            # Algumas conversas fora da janela de 24 h, para mostrar as regras dos modelos.
            start = now - timedelta(hours=rng.choice([2, 5, 20, 30, 70]))
            conv = Conversation(tenant_id=t.id, channel_id=ch.id, external_thread_id=thread, contact_id=contact.id,
                                opportunity_id=o.id, display_name=contact.full_name, assigned_user_id=o.owner_id,
                                subject="Pedido de informação" if kind == "email" else None,
                                handled_by="agent" if i == 3 else "human", agent="rafael" if i == 3 else None,
                                is_demo=True)
            db.add(conv)
            db.flush()
            at = start
            unread = 0
            for j, text in enumerate(lines):
                inbound = j % 2 == 0
                at = at + timedelta(minutes=rng.randint(2, 40))
                m = Message(tenant_id=t.id, conversation_id=conv.id, direction="in" if inbound else "out",
                            sender="contact" if inbound else "user", user_id=None if inbound else o.owner_id,
                            body=text, status="received" if inbound else "test", is_demo=True)
                m.created_at = at
                db.add(m)
                unread = unread + 1 if inbound else 0
                if inbound:
                    conv.last_inbound_at = at
            if i % 3 == 2:
                unread = 0  # algumas já lidas
            conv.unread_count = unread
            conv.last_message_at = at
            conv.last_preview = lines[-1][:300]
            if i == 1:
                db.add(Message(tenant_id=t.id, conversation_id=conv.id, direction="note", sender="user",
                               user_id=o.owner_id, body="Cliente já pediu orçamento no ano passado. (nota interna)",
                               status="note", is_demo=True))
            o.unread_messages = unread
            o.last_interaction_at = at
    db.flush()
