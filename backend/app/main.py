from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import get_settings
from .routers import (
    admin,
    ai,
    agent_api,
    agenda,
    agents,
    auth,
    bi,
    capture,
    channels,
    companies,
    conversions,
    custom_fields,
    dashboard,
    data_io,
    documents,
    inbox,
    infinity,
    integrations,
    knowledge,
    kpi_monitors,
    lead_scoring,
    leads,
    marketing,
    newsletters,
    notifications,
    opportunities,
    pipelines,
    privacy,
    proposals,
    public,
    public_messaging,
    report_schedules,
    security_admin,
    system,
    webhooks,
    workflows,
)

API = "/api/v1"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

app = FastAPI(
    title="DX-CRM API",
    description="API do DX-CRM by Digital Xperience. Autenticação por cookie de sessão; "
    "pedidos de escrita exigem o cabeçalho `X-DX-CSRF: 1`. A receção de leads em `/api/v1/hooks/{id}` "
    "usa o token do webhook. A API de agentes (`/api/v1/agent/...`) usa `Authorization: Bearer dxa_...`. "
    "Os endpoints `/api/v1/public/...` servem o script de tracking, os formulários alojados, o chat do website "
    "e o webhook da Meta (assinatura X-Hub-Signature-256).",
    version="1.0.0",
    docs_url="/docs",
    openapi_url="/openapi.json",
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    path = request.url.path
    # Proteção CSRF: pedidos de escrita autenticados por cookie exigem um cabeçalho personalizado,
    # que um site de terceiros não consegue enviar sem autorização CORS (que não é concedida).
    # Exceções: receção de webhooks (token próprio), API de agentes (Bearer, sem cookies) e endpoints públicos.
    exempt = path.startswith((f"{API}/hooks/", f"{API}/agent/", f"{API}/public/"))
    if request.method in UNSAFE and path.startswith(API) and not exempt:
        if request.headers.get("x-dx-csrf") != "1":
            return JSONResponse({"detail": "Pedido rejeitado (CSRF)."}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    # Respostas da API com dados de clientes nunca ficam em cache (proxies ou navegador).
    if path.startswith(API) and not path.startswith(f"{API}/public/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if get_settings().public_base_url.startswith("https://"):
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    # Os formulários alojados podem ser incorporados (iframe) nos domínios autorizados via CSP frame-ancestors.
    if not path.startswith(f"{API}/public/forms/"):
        response.headers.setdefault("X-Frame-Options", "DENY")
    return response


for r in (
    auth.router,
    pipelines.router,
    opportunities.router,
    leads.router,
    companies.router,
    custom_fields.router,
    data_io.router,
    webhooks.router,
    webhooks.public,
    dashboard.router,
    agenda.router,
    report_schedules.router,
    bi.router,
    capture.router,
    public.router,
    public_messaging.router,
    agents.router,
    agent_api.router,
    conversions.router,
    proposals.router,
    documents.router,
    integrations.router,
    marketing.router,
    inbox.router,
    newsletters.router,
    infinity.router,
    infinity.public,
    channels.router,
    workflows.router,
    notifications.router,
    ai.router,
    knowledge.router,
    lead_scoring.router,
    kpi_monitors.router,
    privacy.router,
    security_admin.router,
    admin.router,
    system.router,
):
    app.include_router(r, prefix=API)


@app.on_event("startup")
def _start_scheduler() -> None:
    from .services import scheduler

    scheduler.start()


@app.get("/")
def root():
    return {"app": get_settings().app_name, "docs": "/docs", "api": API}
