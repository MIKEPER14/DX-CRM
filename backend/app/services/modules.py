"""Planos comerciais e módulos contratados por cliente (empresa).

O Super Administrador escolhe, para cada empresa, um plano predefinido (Base, Pro, Premium) ou um conjunto de
módulos à medida ("Personalizado"). O núcleo do CRM está sempre incluído. `Tenant.modules = None` significa
"sem restrições" (todos os módulos): é o estado das empresas criadas antes desta funcionalidade, para que nenhum
cliente perca acesso sem uma decisão explícita.

O bloqueio é feito no backend:
- endpoints autenticados: `deps.get_ctx` chama `enforce_path` com o caminho do pedido;
- endpoints públicos (tracking, formulários, webhooks, mensagens) e a API dos agentes verificam `tenant_has`.
"""
import re
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Tenant

CORE = "crm"

# Ordem = ordem de apresentação no ecrã do Super Administrador.
MODULES: list[dict] = [
    {"key": "crm", "name": "Núcleo CRM", "always": True,
     "description": "Dashboard, leads, contactos, empresas, funil Kanban, oportunidades, documentos, importação e exportação."},
    {"key": "tarefas", "name": "Tarefas e calendário",
     "description": "Tarefas, reuniões, calendário e sincronização com Google Calendar/Outlook."},
    {"key": "propostas", "name": "Propostas e vendas", "description": "Propostas em PDF e registo de vendas."},
    {"key": "captacao", "name": "Captação de leads",
     "description": "Formulários alojados, tracking de UTMs e webhooks de receção de leads."},
    {"key": "comunicacoes", "name": "Caixa de entrada omnicanal",
     "description": "WhatsApp, Messenger, Instagram, email e chat do website."},
    {"key": "marketing", "name": "Marketing digital",
     "description": "Ligações a GA4, Google Ads, Meta Ads, Search Console, Business Profile e redes sociais."},
    {"key": "conversoes", "name": "Conversões offline", "description": "Envio de conversões para Google Ads e Meta."},
    {"key": "newsletters", "name": "Newsletters",
     "description": "Brevo, Mailchimp e Klaviyo: estatísticas de campanhas, listas e exclusões."},
    {"key": "relatorios", "name": "Relatórios e BI",
     "description": "Relatórios PDF/Excel, comparação de períodos, objetivos e rentabilidade."},
    {"key": "automacoes", "name": "Automações e workflows",
     "description": "Construtor visual de workflows, follow-ups, automações por coluna do Kanban e alertas."},
    {"key": "ia", "name": "Inteligência Artificial local",
     "description": "Assistente de dados, base de conhecimento, insights, Lead Scoring, resumos e sugestões (Ollama)."},
    {"key": "agentes", "name": "Agentes de IA (Rafael)", "description": "API dos agentes virtuais e respetiva gestão."},
    {"key": "infinity", "name": "Integração Infinity Response",
     "description": "Sincronização de contactos com a Infinity Response (API, CSV ou webhook)."},
]
MODULE_KEYS = [m["key"] for m in MODULES]

PLANS: dict[str, dict] = {
    "base": {"name": "Base", "modules": ["crm", "tarefas", "captacao"]},
    "pro": {"name": "Pro", "modules": ["crm", "tarefas", "captacao", "propostas", "comunicacoes", "marketing",
                                         "newsletters", "relatorios", "automacoes"]},
    "premium": {"name": "Premium", "modules": list(MODULE_KEYS)},
}
CUSTOM = "personalizado"
PLAN_LABELS = {**{k: v["name"] for k, v in PLANS.items()}, CUSTOM: "Personalizado",
               "standard": "Sem restrições", "demo": "Demonstração"}

# Caminho do pedido (sem o prefixo /api/v1) -> módulo necessário. A primeira correspondência ganha.
PATH_RULES: list[tuple[re.Pattern, str]] = [(re.compile(p), m) for p, m in [
    (r"^/integrations/calendar", "tarefas"),
    (r"^/integrations/catalog", ""),
    (r"^/integrations", "marketing"),
    (r"^/marketing", "marketing"),
    (r"^/(tasks|meetings)(/|$)", "tarefas"),
    (r"^/proposals", "propostas"),
    (r"^/(tracking|forms|webhooks)(/|$)", "captacao"),
    (r"^/(inbox|channels)(/|$)", "comunicacoes"),
    (r"^/conversions", "conversoes"),
    (r"^/newsletters", "newsletters"),
    (r"^/agents(/|$)", "agentes"),
    (r"^/contacts/[^/]+/agent$", "agentes"),
    (r"^/(reports|bi|goals)(/|$)", "relatorios"),
    (r"^/infinity", "infinity"),
    (r"^/(workflows|automations)(/|$)", "automacoes"),
    (r"^/(ai|knowledge|lead-scoring)(/|$)", "ia"),
    (r"^/kpi-monitors", "relatorios"),
]]


def normalize(modules: list[str] | None) -> list[str]:
    """Módulos válidos, sem repetições, na ordem do catálogo e sempre com o núcleo."""
    wanted = set(modules or []) | {CORE}
    unknown = wanted - set(MODULE_KEYS)
    if unknown:
        raise HTTPException(422, f"Módulo desconhecido: {', '.join(sorted(unknown))}.")
    return [k for k in MODULE_KEYS if k in wanted]


def effective(tenant: Tenant | None) -> list[str]:
    if tenant is None or tenant.modules is None:
        return list(MODULE_KEYS)
    return normalize(tenant.modules)


def tenant_has(db: Session, tenant_id: uuid.UUID | None, module: str) -> bool:
    if not module or module == CORE:
        return True
    if tenant_id is None:
        return False
    return module in effective(db.get(Tenant, tenant_id))


def module_for_path(path: str) -> str:
    for rx, module in PATH_RULES:
        if rx.search(path):
            return module
    return ""


def module_name(key: str) -> str:
    return next((m["name"] for m in MODULES if m["key"] == key), key)


def not_contracted(module: str) -> HTTPException:
    return HTTPException(403, {"code": "module_not_contracted", "module": module,
                               "message": f"O módulo «{module_name(module)}» não está incluído no plano desta empresa."})


def enforce_path(db: Session, tenant_ids: list[uuid.UUID], active: uuid.UUID | None, global_view: bool,
                 api_path: str) -> None:
    """Bloqueia pedidos a módulos não contratados.

    Com uma empresa ativa, verifica essa empresa. Sem empresa ativa (Super Administrador em vista global ou Gestor
    de Conta a ver várias empresas), a equipa DX não é limitada: as listagens agregadas mostram apenas dados que
    existam."""
    module = module_for_path(api_path)
    if not module or global_view:
        return
    target = active or (tenant_ids[0] if len(tenant_ids) == 1 else None)
    if target is None:
        return
    if not tenant_has(db, target, module):
        raise not_contracted(module)


def apply_plan(tenant: Tenant, plan: str | None, modules: list[str] | None) -> None:
    """Aplica um plano predefinido ou um conjunto de módulos (plano Personalizado)."""
    if plan in PLANS:
        tenant.plan = plan
        tenant.modules = list(PLANS[plan]["modules"])
    elif plan == CUSTOM or (plan is None and modules is not None):
        tenant.plan = CUSTOM
        tenant.modules = normalize(modules)
    elif plan == "standard":
        tenant.plan = "standard"
        tenant.modules = None
    elif plan is not None:
        raise HTTPException(422, "Plano desconhecido.")


def catalog() -> dict:
    return {"modules": MODULES, "custom": CUSTOM,
            "plans": [{"key": k, "name": v["name"], "modules": v["modules"]} for k, v in PLANS.items()]}
