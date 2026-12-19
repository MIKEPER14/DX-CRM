"""Saúde do sistema, catálogo de integrações e gestão do ambiente de demonstração."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from ..audit import audit
from ..config import get_settings
from ..db import new_session, set_rls
from ..deps import Ctx, get_ctx, require_roles
from ..models import Role
from ..services import demo

router = APIRouter(tags=["Sistema"])

# Estado honesto de cada conector. Nenhum está ligado nesta versão: dependem de credenciais externas.
INTEGRATIONS = [
    {"key": "webhooks", "name": "Webhooks personalizados", "category": "Captação de leads", "phase": 1,
     "status": "available", "description": "Receção de leads de websites, WordPress, Elementor, CF7, n8n, Zapier."},
    {"key": "rafael", "name": "Rafael IA", "category": "Agentes virtuais", "phase": 4, "status": "available",
     "description": "API própria com chaves e permissões: criar leads, qualificar, mover cartões, criar tarefas, "
     "pedir reuniões e encaminhar para comerciais. Pausa automática quando um comercial assume a conversa."},
    {"key": "tracking", "name": "Script de tracking DX", "category": "Captação de leads", "phase": 4,
     "status": "available", "description": "UTMs, gclid/gbraid/wbraid/fbclid, landing page e referrer, com primeira e "
     "última origem. Compatível com GTM e Google Consent Mode."},
    {"key": "forms", "name": "Formulários DX", "category": "Captação de leads", "phase": 4, "status": "available",
     "description": "Formulários alojados no CRM, incorporáveis por iframe, com consentimento e anti-spam."},
    {"key": "google_ads_conversions", "name": "Google Ads — conversões offline", "category": "Conversões", "phase": 4,
     "status": "pending", "description": "Eventos de lead qualificada e venda preparados e validados em modo de teste. "
     "Envio real pendente: requer credenciais do Google Ads (Fase 5)."},
    {"key": "meta_capi", "name": "Meta Conversions API", "category": "Conversões", "phase": 4, "status": "pending",
     "description": "Eventos com dados encriptados (SHA-256) e deduplicação, em modo de teste. Envio real pendente: "
     "requer token da Meta (Fase 5)."},
    {"key": "csv", "name": "Importação CSV / Excel", "category": "Captação de leads", "phase": 2,
     "status": "available", "description": "Importação de contactos (com simulação) e exportação em CSV/Excel."},
    {"key": "ics", "name": "Ficheiros de calendário (.ics)", "category": "Calendário", "phase": 3,
     "status": "available", "description": "Cada reunião pode ser descarregada em .ics para Google Calendar, Outlook "
     "ou Apple Calendar."},
    {"key": "google_calendar", "name": "Google Calendar", "category": "Calendário", "phase": 5, "status": "pending",
     "description": "Sincronização bidirecional de reuniões. Pendente: requer credenciais OAuth da Google."},
    {"key": "outlook", "name": "Microsoft Outlook", "category": "Calendário", "phase": 5, "status": "pending",
     "description": "Sincronização de reuniões via Microsoft Graph. Pendente: requer registo da aplicação no Azure."},
    {"key": "ga4", "name": "Google Analytics 4", "category": "Marketing", "phase": 5, "status": "planned",
     "description": "Sessões, utilizadores, canais e conversões via API oficial (OAuth)."},
    {"key": "google_ads", "name": "Google Ads", "category": "Marketing", "phase": 5, "status": "planned",
     "description": "Leitura de campanhas através da conta MCC. Conversões offline (com consentimento)."},
    {"key": "meta_ads", "name": "Meta Ads, Facebook e Instagram", "category": "Marketing", "phase": 5,
     "status": "planned", "description": "Campanhas, páginas, Lead Ads e Conversions API."},
    {"key": "search_console", "name": "Google Search Console", "category": "SEO", "phase": 5, "status": "planned",
     "description": "Cliques, impressões, posições e consultas orgânicas."},
    {"key": "gbp", "name": "Google Business Profile", "category": "Reputação", "phase": 5, "status": "planned",
     "description": "Avaliações e interações por localização."},
    {"key": "whatsapp", "name": "WhatsApp Business Cloud API", "category": "Comunicações", "phase": 6,
     "status": "planned", "description": "Caixa de entrada omnicanal com templates e janelas de 24h."},
    {"key": "email_mkt", "name": "Brevo, Mailchimp, Klaviyo", "category": "Email marketing", "phase": 7,
     "status": "planned", "description": "Campanhas, listas e exclusões com consentimento."},
    {"key": "infinity", "name": "Infinity Response", "category": "CRM externo", "phase": 7, "status": "planned",
     "description": "Depende da documentação oficial do fornecedor; alternativa por CSV/Webhooks."},
    {"key": "windsor", "name": "Windsor.ai", "category": "Agregador de marketing", "phase": 7, "status": "planned",
     "description": "Agregação opcional de dados de várias plataformas."},
    {"key": "ollama", "name": "Ollama (IA local)", "category": "Inteligência Artificial", "phase": 9,
     "status": "planned", "description": "Assistente de análise com ferramentas validadas no backend."},
]


@router.get("/health")
def health():
    s = new_session()
    try:
        s.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    finally:
        s.close()
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "environment": get_settings().environment}


@router.get("/integrations")
def integrations(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return INTEGRATIONS


class DemoIn(BaseModel):
    confirm: bool = False


@router.get("/demo/status")
def demo_status(ctx: Ctx = Depends(require_roles(Role.super_admin))):
    set_rls(ctx.db, bypass=True)
    return {"present": demo.has_demo(ctx.db)}


@router.post("/demo/seed")
def demo_seed(ctx: Ctx = Depends(require_roles(Role.super_admin))):
    password = get_settings().demo_password
    if not password:
        raise HTTPException(400, "Defina DEMO_PASSWORD no ficheiro .env para criar os utilizadores de demonstração.")
    set_rls(ctx.db, bypass=True)
    try:
        result = demo.seed_demo(ctx.db, password)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    audit(ctx.db, "demo_seeded", user_id=ctx.user.id, data=result)
    return result


@router.post("/demo/remove")
def demo_remove(body: DemoIn, ctx: Ctx = Depends(require_roles(Role.super_admin))):
    if not body.confirm:
        raise HTTPException(400, "Confirme a remoção dos dados de demonstração.")
    set_rls(ctx.db, bypass=True)
    result = demo.remove_demo(ctx.db)
    audit(ctx.db, "demo_removed", user_id=ctx.user.id, data=result)
    return result
