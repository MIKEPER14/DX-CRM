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

# Catálogo de conectores. O estado das ligações diretas (Fase 5) é calculado: "pending" enquanto faltarem as
# credenciais da aplicação no .env, "available" quando a empresa as pode ligar e "connected" quando já ligou.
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
    {"key": "google_ads_conversions", "name": "Google Ads — conversões offline", "category": "Conversões", "phase": 5,
     "provider": "google", "description": "Eventos de lead qualificada e venda enviados por OAuth (conta Google Ads "
     "ligada), com consentimento e deduplicação. Modo de teste por omissão."},
    {"key": "meta_capi", "name": "Meta Conversions API", "category": "Conversões", "phase": 5, "provider": "meta",
     "description": "Eventos com dados encriptados (SHA-256) e deduplicação, enviados com o token da Conversions "
     "API. Modo de teste por omissão."},
    {"key": "csv", "name": "Importação CSV / Excel", "category": "Captação de leads", "phase": 2,
     "status": "available", "description": "Importação de contactos (com simulação) e exportação em CSV/Excel."},
    {"key": "ics", "name": "Ficheiros de calendário (.ics)", "category": "Calendário", "phase": 3,
     "status": "available", "description": "Cada reunião pode ser descarregada em .ics para Google Calendar, Outlook "
     "ou Apple Calendar."},
    {"key": "google_calendar", "name": "Google Calendar", "category": "Calendário", "phase": 5,
     "provider": "google", "description": "Cada comercial liga o seu calendário em Configurações; as reuniões do "
     "CRM são criadas lá automaticamente (sem convidados, para não enviar convites)."},
    {"key": "outlook", "name": "Microsoft Outlook", "category": "Calendário", "phase": 5, "provider": "microsoft",
     "description": "Sincronização das reuniões do CRM com o calendário do Outlook (Microsoft Graph)."},
    {"key": "ga4", "name": "Google Analytics 4", "category": "Marketing", "phase": 5, "provider": "google",
     "description": "Sessões, utilizadores, canais, eventos-chave e receita via Google Analytics Data API (OAuth)."},
    {"key": "google_ads", "name": "Google Ads", "category": "Marketing", "phase": 5, "provider": "google",
     "description": "Leitura de campanhas (custo, cliques, conversões) através da conta MCC, por OAuth. Só leitura."},
    {"key": "meta_ads", "name": "Meta Ads, Facebook e Instagram", "category": "Marketing", "phase": 5,
     "provider": "meta", "description": "Investimento e resultados das campanhas e seguidores das páginas e contas "
     "de Instagram. Só leitura."},
    {"key": "search_console", "name": "Google Search Console", "category": "SEO", "phase": 5, "provider": "google",
     "description": "Cliques, impressões, posição média e consultas orgânicas."},
    {"key": "gbp", "name": "Google Business Profile", "category": "Reputação", "phase": 5, "provider": "google",
     "description": "Visualizações, chamadas, pedidos de direções e avaliações por localização (só leitura)."},
    {"key": "whatsapp", "name": "WhatsApp Business Cloud API", "category": "Comunicações", "phase": 6,
     "channel": "whatsapp", "description": "Caixa de entrada com modelos aprovados e janela de 24 h. Modo de teste "
     "por omissão: nada é enviado até o administrador ativar a produção."},
    {"key": "messenger", "name": "Facebook Messenger", "category": "Comunicações", "phase": 6, "channel": "messenger",
     "description": "Mensagens da Página na caixa de entrada; respostas até 24 h (7 dias para respostas humanas)."},
    {"key": "instagram", "name": "Instagram Direct", "category": "Comunicações", "phase": 6, "channel": "instagram",
     "description": "Mensagens diretas da conta profissional ligada à Página do Facebook."},
    {"key": "email", "name": "Email (SMTP/IMAP)", "category": "Comunicações", "phase": 6, "channel": "email",
     "description": "Leitura da caixa por IMAP (sem marcar como lida) e respostas por SMTP."},
    {"key": "webchat", "name": "Chat do website", "category": "Comunicações", "phase": 6, "channel": "webchat",
     "description": "Widget de chat do CRM para o website (funciona localmente até o CRM ser publicado com HTTPS; ver docs/publicacao.md)."},
    {"key": "brevo", "name": "Brevo", "category": "Email marketing", "phase": 7, "newsletter": "brevo",
     "description": "Estatísticas de campanhas, listas e envio de contactos com consentimento (chave de API)."},
    {"key": "mailchimp", "name": "Mailchimp", "category": "Email marketing", "phase": 7, "newsletter": "mailchimp",
     "description": "Relatórios de campanhas, audiências e envio de contactos com consentimento (chave de API)."},
    {"key": "klaviyo", "name": "Klaviyo", "category": "Email marketing", "phase": 7, "newsletter": "klaviyo",
     "description": "Relatório de valores das campanhas, listas e subscrição com consentimento (chave privada)."},
    {"key": "infinity", "name": "Infinity Response", "category": "CRM externo", "phase": 7, "external_crm": True,
     "description": "API oficial HighLevel (token de integração privada), importação/exportação CSV/Excel e webhook."},
    {"key": "ollama", "name": "Ollama (IA local)", "category": "Inteligência Artificial", "phase": 9, "ai": True,
     "description": "Assistente de dados, base de conhecimento (Qdrant), resumos e sugestões com modelos locais."},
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


GOOGLE_KINDS = {"ga4": "ga4_property", "google_ads": "ads_customer", "search_console": "gsc_site",
                "gbp": "gbp_location", "meta_ads": "meta_ad_account"}


@router.get("/integrations/catalog")
def integrations(ctx: Ctx = Depends(get_ctx)):
    from sqlalchemy import select

    from ..models import (
        Channel,
        ConversionSettings,
        ExternalCrmConnection,
        IntegrationAsset,
        IntegrationConnection,
        NewsletterConnection,
    )
    from ..services.channel_providers import META_KINDS
    from ..services.oauth import google_ads_missing, missing_settings

    q = select(IntegrationAsset.kind).where(IntegrationAsset.enabled.is_(True))
    cq = select(IntegrationConnection.provider).where(IntegrationConnection.status == "active",
                                                      IntegrationConnection.purpose == "calendar",
                                                      IntegrationConnection.user_id == ctx.user.id)
    sq = select(ConversionSettings)
    if ctx.active_tenant_id:
        q = q.where(IntegrationAsset.tenant_id == ctx.active_tenant_id)
        sq = sq.where(ConversionSettings.tenant_id == ctx.active_tenant_id)
    chq = select(Channel.kind).where(Channel.enabled.is_(True))
    if ctx.active_tenant_id:
        chq = chq.where(Channel.tenant_id == ctx.active_tenant_id)
    channels = set(ctx.db.scalars(chq))
    kinds = set(ctx.db.scalars(q))
    calendars = set(ctx.db.scalars(cq))
    live = any(s.mode == "live" for s in ctx.db.scalars(sq))
    nq = select(NewsletterConnection.provider).where(NewsletterConnection.status == "ok")
    xq = select(ExternalCrmConnection.id).where(ExternalCrmConnection.status == "ok")
    if ctx.active_tenant_id:
        nq = nq.where(NewsletterConnection.tenant_id == ctx.active_tenant_id)
        xq = xq.where(ExternalCrmConnection.tenant_id == ctx.active_tenant_id)
    newsletters = set(ctx.db.scalars(nq))
    external_ok = ctx.db.scalar(xq.limit(1)) is not None
    out = []
    for item in INTEGRATIONS:
        item = dict(item)
        prov = item.pop("provider", None)
        if prov:
            missing = missing_settings(prov) + (google_ads_missing() if item["key"] in ("google_ads",
                                                                                     "google_ads_conversions") else [])
            connected = (GOOGLE_KINDS.get(item["key"]) in kinds
                         or (item["key"] == "google_calendar" and "google" in calendars)
                         or (item["key"] == "outlook" and "microsoft" in calendars)
                         or (item["key"] in ("google_ads_conversions", "meta_capi") and live))
            item["status"] = "pending" if missing else ("connected" if connected else "available")
            item["missing"] = missing
        chan = item.pop("channel", None)
        if chan:
            missing = ["META_APP_SECRET", "META_WEBHOOK_VERIFY_TOKEN"] if chan in META_KINDS else []
            missing = [m for m in missing if not getattr(get_settings(), m.lower())]
            item["status"] = "pending" if missing else ("connected" if chan in channels else "available")
            item["missing"] = missing
        nl = item.pop("newsletter", None)
        if nl:
            item["status"], item["missing"] = ("connected" if nl in newsletters else "available"), []
        if item.pop("ai", None):
            from ..services import llm

            st = llm.status()
            item["status"] = "connected" if st["chat_ready"] and st["embed_ready"] else "pending"
            item["missing"] = [] if item["status"] == "connected" else [st["error"] or "Ollama indisponível"]
        if item.pop("external_crm", None):
            item["status"], item["missing"] = ("connected" if external_ok else "available"), []
        out.append(item)
    return out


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
