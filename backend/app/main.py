from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import get_settings
from .routers import (
    admin,
    agenda,
    auth,
    bi,
    companies,
    custom_fields,
    dashboard,
    data_io,
    leads,
    opportunities,
    pipelines,
    system,
    webhooks,
)

API = "/api/v1"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

app = FastAPI(
    title="DX-CRM API",
    description="API do DX-CRM by Digital Xperience. Autenticação por cookie de sessão; "
    "pedidos de escrita exigem o cabeçalho `X-DX-CSRF: 1`. A receção de leads em `/api/v1/hooks/{id}` "
    "usa o token do webhook.",
    version="0.3.0",
    docs_url="/docs",
    openapi_url="/openapi.json",
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    path = request.url.path
    # Proteção CSRF: pedidos de escrita autenticados por cookie exigem um cabeçalho personalizado,
    # que um site de terceiros não consegue enviar sem autorização CORS (que não é concedida).
    if request.method in UNSAFE and path.startswith(API) and not path.startswith(f"{API}/hooks/"):
        if request.headers.get("x-dx-csrf") != "1":
            return JSONResponse({"detail": "Pedido rejeitado (CSRF)."}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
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
    bi.router,
    admin.router,
    system.router,
):
    app.include_router(r, prefix=API)


@app.get("/")
def root():
    return {"app": get_settings().app_name, "docs": "/docs", "api": API}
