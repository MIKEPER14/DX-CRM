"""Ambiente de DEMONSTRAÇÃO com dados fictícios.

Todos os registos criados aqui têm `is_demo = true` e pertencem a empresas de demonstração,
podendo ser removidos sem afetar dados reais. Nenhum nome, email ou telefone corresponde a
pessoas reais (domínios .example e números fictícios).
"""
import random
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import activity
from ..models import (
    Contact,
    CustomField,
    Lead,
    LeadStatus,
    MarketingMetric,
    Milestone,
    Opportunity,
    OppStatus,
    Role,
    StageKind,
    Tenant,
    User,
    UserTenantAccess,
    Webhook,
)
from ..security import encrypt, hash_password, random_token
from .companies import find_or_create_company, link_contact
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
    users = db.execute(delete(User).where(User.is_demo.is_(True))).rowcount
    if ids:
        db.execute(delete(Tenant).where(Tenant.id.in_(ids), Tenant.is_demo.is_(True)))
    return {"tenants_removed": len(ids), "users_removed": users}


def seed_demo(db: Session, password: str, seed: int = 42) -> dict:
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
        admin = User(tenant_id=t.id, email=f"admin{i + 1}@demo.dx-crm.example", name=f"Administrador {name[:18]}",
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
            unread_messages=rng.choice([0, 0, 0, 1, 2]) if outcome == "open" else 0,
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

    # Um webhook de exemplo por empresa.
    for t in tenants:
        p = pipelines[t.id]
        db.add(Webhook(tenant_id=t.id, public_id=random_token(18), secret_encrypted=encrypt(random_token(32)),
                       name="Formulário do website (demo)", kind="wordpress", form_name="Formulário Website",
                       channel="website", pipeline_id=p.id, stage_id=p.stages[0].id,
                       default_tags=["website"], is_demo=True))
    db.flush()
    return {"tenants": len(tenants), "users": created_users, "leads": len(leads), "opportunities": len(candidates)}
