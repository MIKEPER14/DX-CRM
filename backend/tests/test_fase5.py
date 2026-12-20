"""Fase 5: ligações diretas (OAuth) à Google, Meta e Microsoft, sincronização, conversões reais e calendários.

Nenhum teste fala com as plataformas: o transporte HTTP é substituído por um simulador que responde como as APIs
oficiais e regista cada pedido.
"""
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.config import get_settings
from app.db import new_session, set_rls, system_session
from app.main import app
from app.models import IntegrationConnection, Role
from app.security import decrypt
from app.services import platform_http

from .conftest import client_for, make_user

LX = ZoneInfo("Europe/Lisbon")
QUALIFIED, WON = 4, 8
TODAY = datetime.now(UTC).date()
D1 = (TODAY - timedelta(days=2)).isoformat()
D2 = (TODAY - timedelta(days=1)).isoformat()

CREDS = {
    "GOOGLE_CLIENT_ID": "cliente-teste.apps.googleusercontent.com",
    "GOOGLE_CLIENT_SECRET": "segredo-google-teste",
    "GOOGLE_ADS_DEVELOPER_TOKEN": "devtoken-teste",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID": "111-222-3333",
    "META_APP_ID": "123456",
    "META_APP_SECRET": "segredo-meta-teste",
    "MICROSOFT_CLIENT_ID": "ms-cliente-teste",
    "MICROSOFT_CLIENT_SECRET": "ms-segredo-teste",
}


class FakePlatforms:
    """Simula as APIs oficiais. Cada rota: (método, prefixo do URL, função(pedido) -> dict | httpx.Response)."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.routes: list = []
        self.token_n = 0

    def add(self, method, prefix, fn):
        self.routes.insert(0, (method, prefix, fn))  # as mais recentes têm prioridade

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        url = str(req.url).split("?")[0]
        for method, prefix, fn in self.routes:
            if req.method == method and url.startswith(prefix):
                out = fn(req)
                return out if isinstance(out, httpx.Response) else httpx.Response(200, json=out)
        return httpx.Response(404, json={"error": {"message": f"rota não simulada: {req.method} {url}"}})

    def find(self, method, part):
        return [c for c in self.calls if c.method == method and part in str(c.url)]


def _q(req):
    return parse_qs(urlparse(str(req.url)).query)


def _form(req):
    return {k: v[0] for k, v in parse_qs(req.content.decode()).items()}


def _google_routes(f: FakePlatforms):
    def token(req):
        body = _form(req)
        f.token_n += 1
        if body["grant_type"] == "authorization_code":
            assert body["code_verifier"] and body["client_secret"] == CREDS["GOOGLE_CLIENT_SECRET"]
            return {"access_token": f"ya29.inicial{f.token_n}", "refresh_token": "1//refresh-teste",
                    "expires_in": 3599, "scope": "openid email https://www.googleapis.com/auth/adwords"}
        assert body["grant_type"] == "refresh_token" and body["refresh_token"] == "1//refresh-teste"
        return {"access_token": f"ya29.renovado{f.token_n}", "expires_in": 3599}

    f.add("POST", "https://oauth2.googleapis.com/token", token)
    f.add("POST", "https://oauth2.googleapis.com/revoke", lambda r: {})
    f.add("GET", "https://openidconnect.googleapis.com/v1/userinfo",
          lambda r: {"email": "marketing@cliente-teste.example", "name": "Marketing Cliente"})
    f.add("GET", "https://analyticsadmin.googleapis.com/v1beta/accountSummaries", lambda r: {
        "accountSummaries": [{"displayName": "Conta GA", "propertySummaries": [
            {"property": "properties/123", "displayName": "Site Teste"}]}]})
    f.add("GET", "https://www.googleapis.com/webmasters/v3/sites", lambda r: {"siteEntry": [
        {"siteUrl": "sc-domain:cliente-teste.example", "permissionLevel": "siteOwner"},
        {"siteUrl": "https://nao-verificado.example/", "permissionLevel": "siteUnverifiedUser"}]})
    f.add("GET", "https://mybusinessaccountmanagement.googleapis.com/v1/accounts",
          lambda r: {"accounts": [{"name": "accounts/9"}]})
    f.add("GET", "https://mybusinessbusinessinformation.googleapis.com/v1/accounts/9/locations", lambda r: {
        "locations": [{"name": "locations/77", "title": "Loja Teste", "storefrontAddress": {"locality": "Lisboa"}}]})
    f.add("GET", "https://googleads.googleapis.com/v26/customers:listAccessibleCustomers",
          lambda r: {"resourceNames": ["customers/1112223333", "customers/4445556666"]})

    def stream(req):
        assert req.headers["developer-token"] == CREDS["GOOGLE_ADS_DEVELOPER_TOKEN"]
        cid = str(req.url).split("/customers/")[1].split("/")[0]
        q = json.loads(req.content)["query"]
        if "FROM customer_client" in q:
            return [{"results": [
                {"customerClient": {"id": "7778889999", "descriptiveName": "Cliente via MCC", "currencyCode": "EUR",
                                    "timeZone": "Europe/Lisbon", "manager": False, "status": "ENABLED"}},
                {"customerClient": {"id": "1112223333", "manager": True, "status": "ENABLED"}},
                {"customerClient": {"id": "1231231234", "manager": False, "status": "CANCELED"}}]}]
        if "FROM customer " in q:
            mgr = cid == "1112223333"
            return [{"results": [{"customer": {"id": cid, "descriptiveName": "MCC DX" if mgr else "Conta direta",
                                               "currencyCode": "EUR", "manager": mgr}}]}]
        if "FROM campaign" in q:
            assert req.headers["login-customer-id"] == "1112223333"
            return [{"results": [
                {"segments": {"date": D1}, "campaign": {"id": "11", "name": "Pesquisa Marca"},
                 "metrics": {"costMicros": "12500000", "impressions": "1000", "clicks": "50",
                             "conversions": 3.0, "conversionsValue": 300.0}},
                {"segments": {"date": D2}, "campaign": {"id": "11", "name": "Pesquisa Marca"},
                 "metrics": {"costMicros": "7500000", "impressions": "500", "clicks": "25", "conversions": 1.0}}]}]
        if "FROM conversion_action" in q:
            return [{"results": [{"conversionAction": {
                "resourceName": f"customers/{cid}/conversionActions/555", "name": "Venda", "status": "ENABLED"}}]}]
        return [{"results": []}]

    f.add("POST", "https://googleads.googleapis.com/v26/customers/", stream)
    f.add("POST", "https://analyticsdata.googleapis.com/v1beta/properties/123:runReport", lambda r: {"rows": [
        {"dimensionValues": [{"value": D1.replace("-", "")}, {"value": "Organic Search"}],
         "metricValues": [{"value": v} for v in ("120", "100", "80", "90", "4", "250.5")]},
        {"dimensionValues": [{"value": D1.replace("-", "")}, {"value": "Paid Search"}],
         "metricValues": [{"value": v} for v in ("30", "28", "20", "10", "1", "0")]}]})

    def gsc(req):
        dims = json.loads(req.content)["dimensions"]
        if dims == ["date"]:
            return {"rows": [{"keys": [D1], "clicks": 10, "impressions": 200, "position": 4.0},
                             {"keys": [D2], "clicks": 20, "impressions": 200, "position": 6.0}]}
        return {"rows": [{"keys": [D1, "crm agência"], "clicks": 7, "impressions": 50, "position": 2.0}]}

    f.add("POST", "https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Acliente-teste.example/searchAnalytics",
          gsc)
    f.add("GET", "https://businessprofileperformance.googleapis.com/v1/locations/77:fetchMultiDailyMetricsTimeSeries",
          lambda r: {"multiDailyMetricTimeSeries": [{"dailyMetricTimeSeries": [
              {"dailyMetric": "CALL_CLICKS", "timeSeries": {"datedValues": [
                  {"date": {"year": TODAY.year, "month": TODAY.month, "day": TODAY.day}, "value": "5"}]}},
              {"dailyMetric": "WEBSITE_CLICKS", "timeSeries": {"datedValues": [
                  {"date": {"year": TODAY.year, "month": TODAY.month, "day": TODAY.day}}]}}]}]})
    f.add("GET", "https://businessprofilereviews.googleapis.com/v1alpha/locations/77/reviews", lambda r: {"reviews": [
        {"name": "locations/77/reviews/r1", "reviewId": "r1", "starRating": "FIVE", "comment": "Excelente",
         "reviewer": {"displayName": "Cliente Feliz"}, "createTime": "2026-12-01T10:00:00Z"},
        {"name": "locations/77/reviews/r2", "reviewId": "r2", "starRating": "THREE",
         "reviewReply": {"comment": "Obrigado"}, "createTime": "2026-12-02T10:00:00Z"}]})


def _meta_routes(f: FakePlatforms):
    base = "https://graph.facebook.com/v27.0"

    def token(req):
        q = _q(req)
        if q.get("grant_type") == ["fb_exchange_token"]:
            assert q["fb_exchange_token"] == ["curto"]
            return {"access_token": "EAAlongo", "token_type": "bearer", "expires_in": 5183944}
        return {"access_token": "curto", "token_type": "bearer"}

    f.add("GET", f"{base}/oauth/access_token", token)
    f.add("GET", f"{base}/me", lambda r: {"id": "10", "name": "Gestor Meta"})

    def adaccounts(req):
        if _q(req).get("after"):
            return {"data": [{"id": "act_666", "name": "Conta 2", "currency": "EUR"}]}
        return {"data": [{"id": "act_555", "name": "Conta Meta", "currency": "EUR"}],
                "paging": {"next": f"{base}/me/adaccounts?after=X&access_token=EAAlongo"}}

    f.add("GET", f"{base}/me/adaccounts", adaccounts)
    f.add("GET", f"{base}/me/accounts", lambda r: {"data": [{"id": "321", "name": "Página Teste",
                                                            "instagram_business_account": {"id": "999",
                                                                                           "username": "teste"}}]})
    f.add("GET", f"{base}/act_555/insights", lambda r: {"data": [
        {"campaign_id": "c1", "campaign_name": "Leads Inverno", "date_start": D1, "spend": "40.10",
         "impressions": "4000", "clicks": "80",
         "actions": [{"action_type": "lead", "value": "4"}, {"action_type": "offsite_conversion.fb_pixel_lead",
                                                             "value": "4"}, {"action_type": "link_click", "value": "80"}]}]})
    f.add("GET", f"{base}/321", lambda r: {"followers_count": 1500, "fan_count": 1400})
    f.add("GET", f"{base}/999", lambda r: {"followers_count": 820})
    f.add("DELETE", f"{base}/me/permissions", lambda r: {"success": True})


@pytest.fixture
def fake():
    f = FakePlatforms()
    _google_routes(f)
    _meta_routes(f)
    platform_http.set_transport(httpx.MockTransport(f.handler))
    yield f
    platform_http.set_transport(None)


@pytest.fixture
def creds(monkeypatch):
    for k, v in CREDS.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _connect(c, provider, purpose="marketing", **cb):
    r = c.post(f"/api/v1/integrations/oauth/{provider}/start", json={"purpose": purpose})
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    pub = TestClient(app)  # o regresso não depende do cookie de sessão
    r = pub.get(f"/api/v1/integrations/oauth/{provider}/callback", params={"state": state, "code": "codigo", **cb},
                follow_redirects=False)
    assert r.status_code == 303
    return url, state, r.headers["location"]


def _asset(c, kind, external_id=None):
    assets = c.get("/api/v1/integrations").json()["assets"]
    return next(a for a in assets if a["kind"] == kind and (external_id is None or a["external_id"] == external_id))


def _enable_and_sync(c, kind, external_id=None, days=30):
    a = _asset(c, kind, external_id)
    if not a["enabled"]:
        assert c.post(f"/api/v1/integrations/assets/{a['id']}/sync", json={"days": days}).status_code == 409
    assert c.patch(f"/api/v1/integrations/assets/{a['id']}", json={"enabled": True}).json()["enabled"] is True
    r = c.post(f"/api/v1/integrations/assets/{a['id']}/sync", json={"days": days})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- Sem credenciais: pendente


def test_sem_credenciais_fica_pendente(tenant_a, fake):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/integrations/oauth/google/start", json={"purpose": "marketing"})
    assert r.status_code == 409 and "GOOGLE_CLIENT_ID" in r.json()["detail"]
    ov = c.get("/api/v1/integrations").json()
    assert ov["providers"]["google"]["configured"] is False
    assert ov["providers"]["google"]["redirect_uri"].endswith("/api/v1/integrations/oauth/google/callback")
    assert ov["connections"] == [] and ov["assets"] == []
    cat = {i["key"]: i for i in c.get("/api/v1/integrations/catalog").json()}
    assert cat["ga4"]["status"] == "pending" and "GOOGLE_CLIENT_ID" in cat["ga4"]["missing"]
    assert cat["meta_ads"]["status"] == "pending" and "windsor" not in json.dumps(cat).lower()
    # Páginas de marketing sem ligação: nada inventado
    m = c.get("/api/v1/marketing/ga4").json()
    assert m["connected"] is False and m["total"]["sessions"] == 0
    # só o servidor local de IA (Ollama) é consultado para o estado; nenhuma plataforma externa
    assert [x for x in fake.calls if x.url.host != "ollama"] == []


# ---------------------------------------------------------------- Google: OAuth, descoberta e sincronização


def test_google_oauth_descoberta_sincronizacao_e_paginas(tenant_a, tenant_b, creds, fake):
    c = client_for(tenant_a["admin_email"])
    # Um comercial não liga contas de marketing (só administradores)
    _, ro = make_user(Role.sales, tenant_a["tenant_id"])
    assert client_for(ro).post("/api/v1/integrations/oauth/google/start",
                               json={"purpose": "marketing"}).status_code == 403
    url, state, loc = _connect(c, "google")
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth")
    assert q["access_type"] == ["offline"] and q["code_challenge_method"] == ["S256"]
    assert "https://www.googleapis.com/auth/adwords" in q["scope"][0]
    assert "ligacao=ok" in loc and "/integracoes" in loc
    # O mesmo state não pode ser reutilizado
    r = TestClient(app).get("/api/v1/integrations/oauth/google/callback", params={"state": state, "code": "x"},
                            follow_redirects=False)
    assert "ligacao=erro" in r.headers["location"]
    ov = c.get("/api/v1/integrations").json()
    assert len(ov["connections"]) == 1 and ov["connections"][0]["account_email"] == "marketing@cliente-teste.example"
    assert "access_token" not in json.dumps(ov) and "ya29" not in json.dumps(ov)
    # Tokens guardados cifrados
    with system_session() as db:
        conn = db.scalar(select(IntegrationConnection).where(IntegrationConnection.tenant_id == tenant_a["tenant_id"]))
        assert conn.access_token_enc and "ya29" not in conn.access_token_enc
        assert decrypt(conn.refresh_token_enc) == "1//refresh-teste"
    kinds = {(a["kind"], a["external_id"]) for a in ov["assets"]}
    assert ("ga4_property", "properties/123") in kinds and ("gsc_site", "sc-domain:cliente-teste.example") in kinds
    assert ("gsc_site", "https://nao-verificado.example/") not in kinds
    assert ("gbp_location", "locations/77") in kinds
    # Google Ads: contas geridas pela MCC configurada + conta direta; nunca a própria MCC nem contas canceladas
    ads = {a["external_id"]: a for a in ov["assets"] if a["kind"] == "ads_customer"}
    assert set(ads) == {"7778889999", "4445556666"}
    assert ads["7778889999"]["settings"]["login_customer_id"] == "1112223333"
    assert all(a["enabled"] is False for a in ov["assets"])  # o administrador escolhe o que pertence ao cliente
    # GA4
    r = _enable_and_sync(c, "ga4_property")
    assert r["status"] == "ok" and r["rows"] == 2
    g = c.get("/api/v1/marketing/ga4").json()
    assert g["connected"] is True and g["total"]["sessions"] == 150 and g["total"]["revenue"] == 250.5
    assert g["channels"][0]["channel"] == "Organic Search"
    # Sincronizar outra vez não duplica (upsert)
    _enable_and_sync(c, "ga4_property")
    assert c.get("/api/v1/marketing/ga4").json()["total"]["sessions"] == 150
    # Google Ads (via MCC: cabeçalho login-customer-id verificado no simulador)
    r = _enable_and_sync(c, "ads_customer", "7778889999")
    assert r["status"] == "ok", r
    a = c.get("/api/v1/marketing/ads", params={"platform": "google_ads"}).json()
    assert a["total"]["spend"] == 20.0 and a["total"]["clicks"] == 75 and a["total"]["has_demo"] is False
    assert a["campaigns"][0]["campaign"] == "Pesquisa Marca" and a["total"]["conversion_value"] == 300.0
    # Search Console: totais diários + consultas; posição ponderada pelas impressões
    _enable_and_sync(c, "gsc_site")
    s = c.get("/api/v1/marketing/search-console").json()
    assert s["total"]["clicks"] == 30 and s["total"]["impressions"] == 400 and s["total"]["position"] == 5.0
    assert s["queries"][0]["query"] == "crm agência"
    # Business Profile: métricas + avaliações
    _enable_and_sync(c, "gbp_location")
    b = c.get("/api/v1/marketing/business-profile").json()
    assert b["totals"]["CALL_CLICKS"] == 5 and b["totals"]["WEBSITE_CLICKS"] == 0
    assert b["reviews_summary"] == {"average": 4.0, "count": 2}
    assert {r["reply"] for r in b["reviews"]} == {None, "Obrigado"}
    ov = c.get("/api/v1/marketing/overview").json()
    assert ov["ga4"]["connected"] and ov["ads"]["total"]["spend"] == 20.0
    # Registo das sincronizações
    runs = c.get("/api/v1/integrations/sync-runs").json()
    assert len(runs) >= 5 and all(r["status"] == "ok" for r in runs)
    # Catálogo: ligado
    cat = {i["key"]: i for i in c.get("/api/v1/integrations/catalog").json()}
    assert cat["ga4"]["status"] == "connected"
    # Ações de conversão do Google Ads (para as conversões offline)
    acts = c.get("/api/v1/integrations/google-ads/conversion-actions", params={"customer_id": "777-888-9999"}).json()
    assert acts[0]["resource_name"] == "customers/7778889999/conversionActions/555"
    # Isolamento: o cliente B não vê ligações, recursos nem dados do A
    cb = client_for(tenant_b["admin_email"])
    assert cb.get("/api/v1/integrations").json()["assets"] == []
    assert cb.get("/api/v1/marketing/ga4").json()["total"]["sessions"] == 0
    assert cb.patch(f"/api/v1/integrations/assets/{_asset(c, 'ga4_property')['id']}",
                    json={"enabled": False}).status_code == 404
    s2 = new_session()
    try:
        set_rls(s2, tenant_ids=[tenant_b["tenant_id"]])
        for table in ("integration_connections", "integration_assets", "sync_runs", "analytics_daily",
                      "search_console_daily", "business_metrics_daily", "business_reviews", "social_daily",
                      "oauth_states"):
            assert s2.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"),
                              {"t": tenant_a["tenant_id"]}).scalar() == 0, table
    finally:
        s2.close()
    # Desligar: retira a autorização na Google e apaga os dados sincronizados dessa ligação
    cid = c.get("/api/v1/integrations").json()["connections"][0]["id"]
    assert c.delete(f"/api/v1/integrations/connections/{cid}").json() == {"ok": True}
    assert fake.find("POST", "oauth2.googleapis.com/revoke")
    assert c.get("/api/v1/integrations").json()["assets"] == []
    assert c.get("/api/v1/marketing/ga4").json()["total"]["sessions"] == 0


def test_renovacao_do_token_e_autorizacao_retirada(tenant_a, creds, fake):
    c = client_for(tenant_a["admin_email"])
    _connect(c, "google")
    with system_session() as db:
        conn = db.scalar(select(IntegrationConnection).where(IntegrationConnection.tenant_id == tenant_a["tenant_id"]))
        conn.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    assert _enable_and_sync(c, "ga4_property")["status"] == "ok"
    reports = fake.find("POST", "runReport")
    assert reports[-1].headers["Authorization"].startswith("Bearer ya29.renovado")
    # A Google recusa o refresh token (autorização retirada pelo cliente): ligação fica em erro, sem exceção
    with system_session() as db:
        conn = db.scalar(select(IntegrationConnection).where(IntegrationConnection.tenant_id == tenant_a["tenant_id"]))
        conn.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    fake.add("POST", "https://oauth2.googleapis.com/token",
             lambda r: httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token revoked"}))
    a = _asset(c, "ga4_property")
    r = c.post(f"/api/v1/integrations/assets/{a['id']}/sync", json={"days": 7}).json()
    assert r["status"] == "error" and "Volte a ligar" in r["error"]
    assert c.get("/api/v1/integrations").json()["connections"][0]["status"] == "error"
    # Erro da plataforma num recurso não derruba a ligação
    fake.add("POST", "https://oauth2.googleapis.com/token", lambda r: {"access_token": "ya29.ok", "expires_in": 3599})
    fake.add("POST", "https://analyticsdata.googleapis.com/",
             lambda r: httpx.Response(403, json={"error": {"code": 403, "message": "User does not have access"}}))
    r = c.post(f"/api/v1/integrations/assets/{a['id']}/sync", json={"days": 7}).json()
    assert r["status"] == "error" and "does not have access" in r["error"]
    assert c.get("/api/v1/integrations").json()["connections"][0]["status"] == "active"


def test_state_expirado_e_cancelado(tenant_a, creds, fake):
    c = client_for(tenant_a["admin_email"])
    r = c.post("/api/v1/integrations/oauth/google/start", json={"purpose": "marketing"})
    state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
    with system_session() as db:
        db.execute(text("UPDATE oauth_states SET created_at = now() - interval '11 minutes' WHERE id = :s"),
                   {"s": state})
    r = TestClient(app).get("/api/v1/integrations/oauth/google/callback", params={"state": state, "code": "x"},
                            follow_redirects=False)
    assert "ligacao=erro" in r.headers["location"] and "expirou" in parse_qs(urlparse(
        r.headers["location"]).query)["motivo"][0]
    _, _, loc = _connect(c, "google", error="access_denied")
    assert "ligacao=erro" in loc
    # State de outro fornecedor ou inexistente
    r = TestClient(app).get("/api/v1/integrations/oauth/google/callback", params={"state": "falso", "code": "x"},
                            follow_redirects=False)
    assert "ligacao=erro" in r.headers["location"]
    assert c.get("/api/v1/integrations").json()["connections"] == []
    assert not fake.find("POST", "oauth2.googleapis.com/token")


# ---------------------------------------------------------------- Meta


def test_meta_oauth_contas_anuncios_paginas_e_instagram(tenant_a, creds, fake):
    c = client_for(tenant_a["admin_email"])
    url, _, loc = _connect(c, "meta")
    assert url.startswith("https://www.facebook.com/v27.0/dialog/oauth") and "ads_read" in url
    assert "ligacao=ok" in loc
    ov = c.get("/api/v1/integrations").json()
    assert ov["connections"][0]["account_name"] == "Gestor Meta"
    kinds = {(a["kind"], a["external_id"]) for a in ov["assets"]}
    assert {("meta_ad_account", "act_555"), ("meta_ad_account", "act_666"), ("fb_page", "321"),
            ("ig_account", "999")} <= kinds  # inclui a 2.ª página de resultados
    with system_session() as db:
        conn = db.scalar(select(IntegrationConnection).where(IntegrationConnection.tenant_id == tenant_a["tenant_id"]))
        assert decrypt(conn.access_token_enc) == "EAAlongo" and conn.refresh_token_enc is None
    _enable_and_sync(c, "meta_ad_account", "act_555")
    m = c.get("/api/v1/marketing/ads", params={"platform": "meta_ads"}).json()
    # Só a ação agregada "lead" conta (a variante do pixel não é somada em duplicado)
    assert m["total"]["spend"] == 40.1 and m["total"]["conversions"] == 4.0 and m["total"]["clicks"] == 80
    _enable_and_sync(c, "fb_page")
    _enable_and_sync(c, "ig_account")
    soc = {a["kind"]: a for a in c.get("/api/v1/marketing/social").json()["accounts"]}
    assert soc["fb_page"]["followers"] == 1500 and soc["ig_account"]["followers"] == 820
    # O token da Meta não tem renovação: ao expirar, pede para voltar a ligar
    with system_session() as db:
        conn = db.scalar(select(IntegrationConnection).where(IntegrationConnection.tenant_id == tenant_a["tenant_id"]))
        conn.expires_at = datetime.now(UTC) - timedelta(days=1)
    r = c.post(f"/api/v1/integrations/assets/{_asset(c, 'fb_page')['id']}/sync", json={"days": 1}).json()
    assert r["status"] == "error" and "Volte a ligar" in r["error"]


# ---------------------------------------------------------------- Conversões em modo de produção


def _hook_lead(c, tenant, **body):
    st = tenant["stages"]
    hook = c.post("/api/v1/webhooks", json={"name": "Ads", "pipeline_id": str(tenant["pipeline_id"]),
                                            "stage_id": str(st[0])}).json()
    r = TestClient(app).post(f"/api/v1/hooks/{hook['url'].rsplit('/', 1)[1]}",
                             headers={"X-DX-Webhook-Token": hook["secret"]}, json=body)
    assert r.status_code == 200, r.text
    return r.json()["opportunity_id"]


def _move(c, opp_id, stage_id, **updates):
    o = c.get(f"/api/v1/opportunities/{opp_id}").json()
    r = c.post(f"/api/v1/opportunities/{opp_id}/move",
               json={"stage_id": str(stage_id), "version": o["version"], "updates": updates})
    assert r.status_code == 200, r.text


def test_conversoes_envio_real_google_e_meta(tenant_a, creds, fake):
    c = client_for(tenant_a["admin_email"])
    base = {"google_enabled": True, "google_customer_id": "777-888-9999", "google_action_won": "Venda",
            "meta_enabled": True, "meta_pixel_id": "123456789"}
    r = c.put("/api/v1/conversions/settings", json={**base, "mode": "live"})
    assert r.status_code == 422 and "Integrações" in r.json()["detail"]
    st = c.get("/api/v1/conversions/settings").json()
    assert st["live_available"] is False and st["live_problems"]
    _connect(c, "google")
    r = c.put("/api/v1/conversions/settings", json={**base, "meta_capi_token": "EAAcapi-token-teste",
                                                    "meta_test_event_code": "TEST123", "mode": "live"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["mode"] == "live" and out["meta_capi_token_set"] is True and "EAAcapi" not in json.dumps(out)
    # O envio manual só existe em modo de produção (aqui está) — sem eventos ainda
    assert c.post("/api/v1/conversions/send").json()["sent"] == 0
    fake.add("POST", "https://googleads.googleapis.com/v26/customers/7778889999:uploadClickConversions",
             lambda r: {"results": [{"gclid": "GCLID9", "orderId": "x"}]})
    fake.add("POST", "https://graph.facebook.com/v27.0/123456789/events",
             lambda r: {"events_received": 1, "fbtrace_id": "trace"})
    opp = _hook_lead(c, tenant_a, email="live@x.example", name="Cliente Live", gclid="GCLID9", consent="sim")
    _move(c, opp, tenant_a["stages"][WON], value=990)
    evs = [e for e in c.get("/api/v1/conversions/events").json() if e["opportunity_id"] == opp]
    assert {e["status"] for e in evs} == {"queued"}
    r = c.post("/api/v1/conversions/send").json()
    assert r["sent"] == 2, r
    evs = {e["platform"]: e for e in c.get("/api/v1/conversions/events").json() if e["opportunity_id"] == opp}
    assert evs["google_ads"]["status"] == "sent" and evs["meta"]["status"] == "sent"
    up = json.loads(fake.find("POST", "uploadClickConversions")[-1].content)
    conv = up["conversions"][0]
    assert up["partialFailure"] is True and conv["gclid"] == "GCLID9" and conv["conversionValue"] == 990
    assert conv["conversionAction"] == "customers/7778889999/conversionActions/555"
    assert conv["orderId"] == f"{opp}:won" and conv["consent"] == {"adUserData": "GRANTED"}
    assert fake.find("POST", "uploadClickConversions")[-1].headers["login-customer-id"] == "1112223333"
    meta = _form(fake.find("POST", "123456789/events")[-1])
    assert meta["test_event_code"] == "TEST123" and meta["access_token"] == "EAAcapi-token-teste"
    assert json.loads(meta["data"])[0]["event_id"] == f"{opp}:won"
    # Recusa parcial do Google Ads: fica na fila com o motivo e volta a tentar
    fake.add("POST", "https://googleads.googleapis.com/v26/customers/7778889999:uploadClickConversions",
             lambda r: {"partialFailureError": {"message": "The click is too old."}})
    opp2 = _hook_lead(c, tenant_a, email="live2@x.example", name="Cliente Dois", gclid="GCLID10", consent="sim")
    _move(c, opp2, tenant_a["stages"][WON], value=10)
    r = c.post("/api/v1/conversions/send").json()
    assert r["sent"] == 1 and r["waiting"] == 1
    g2 = next(e for e in c.get("/api/v1/conversions/events").json()
              if e["opportunity_id"] == opp2 and e["platform"] == "google_ads")
    assert g2["status"] == "queued" and g2["attempts"] == 1 and "too old" in g2["reason"]
    # Voltar ao modo de teste: nada é enviado
    assert c.put("/api/v1/conversions/settings", json={**base, "mode": "test"}).status_code == 200
    assert c.post("/api/v1/conversions/send").status_code == 409


# ---------------------------------------------------------------- Calendários


def test_calendario_google_sem_convidados_atualiza_e_apaga(tenant_a, creds, fake):
    created = {}

    def create(req):
        body = json.loads(req.content)
        assert "attendees" not in body and _q(req)["sendUpdates"] == ["none"]
        created["body"] = body
        return {"id": "ev123"}

    fake.add("POST", "https://www.googleapis.com/calendar/v3/calendars/primary/events", create)
    fake.add("PATCH", "https://www.googleapis.com/calendar/v3/calendars/primary/events/ev123", lambda r: {"id": "ev123"})
    fake.add("DELETE", "https://www.googleapis.com/calendar/v3/calendars/primary/events/ev123",
             lambda r: httpx.Response(204))
    c = client_for(tenant_a["admin_email"])
    url, _, loc = _connect(c, "google", purpose="calendar")
    assert "calendar.events" in url and "adwords" not in url and "/configuracoes" in loc
    cal = c.get("/api/v1/integrations/calendar").json()
    assert len(cal["connections"]) == 1 and cal["connections"][0]["purpose"] == "calendar"
    # Ligação de calendário não aparece nas ligações de marketing
    assert c.get("/api/v1/integrations").json()["connections"] == []
    start = (datetime.now(LX) + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
    m = c.post("/api/v1/meetings", json={"title": "Reunião sync", "starts_at": start.isoformat(),
                                         "ends_at": (start + timedelta(hours=1)).isoformat()}).json()
    assert c.post("/api/v1/integrations/calendar/sync").json() == {"synced": 1, "errors": 0}
    assert created["body"]["summary"] == "Reunião sync"
    # Sem alterações: nada a enviar
    assert c.post("/api/v1/integrations/calendar/sync").json() == {"synced": 0, "errors": 0}
    c.patch(f"/api/v1/meetings/{m['id']}", json={"title": "Reunião alterada"})
    assert c.post("/api/v1/integrations/calendar/sync").json()["synced"] == 1
    assert json.loads(fake.find("PATCH", "events/ev123")[-1].content)["summary"] == "Reunião alterada"
    # Cancelar no CRM apaga do calendário
    c.patch(f"/api/v1/meetings/{m['id']}", json={"status": "cancelada"})
    c.post("/api/v1/integrations/calendar/sync")
    assert fake.find("DELETE", "events/ev123")
    # Eliminar uma reunião já sincronizada também retira o evento logo
    m2 = c.post("/api/v1/meetings", json={"title": "Outra", "starts_at": start.isoformat(),
                                          "ends_at": (start + timedelta(hours=1)).isoformat()}).json()
    c.post("/api/v1/integrations/calendar/sync")
    n = len(fake.find("DELETE", "events/ev123"))
    assert c.delete(f"/api/v1/meetings/{m2['id']}").json() == {"ok": True}
    assert len(fake.find("DELETE", "events/ev123")) == n + 1
    # Desligar o calendário
    cid = cal["connections"][0]["id"]
    assert c.delete(f"/api/v1/integrations/calendar/{cid}").json() == {"ok": True}
    assert c.get("/api/v1/integrations/calendar").json()["connections"] == []


def test_outlook_ligacao_e_envio(tenant_a, creds, fake):
    ms = "https://login.microsoftonline.com/common/oauth2/v2.0"
    fake.add("POST", f"{ms}/token", lambda r: {"access_token": "ms-at", "refresh_token": "ms-rt", "expires_in": 3600})
    fake.add("GET", "https://graph.microsoft.com/v1.0/me", lambda r: {"mail": "comercial@cliente-teste.example",
                                                                      "displayName": "Comercial"})
    fake.add("POST", "https://graph.microsoft.com/v1.0/me/events", lambda r: {"id": "AAMk1"})
    c = client_for(tenant_a["admin_email"])
    url, _, loc = _connect(c, "microsoft", purpose="calendar")
    assert url.startswith(f"{ms}/authorize") and "Calendars.ReadWrite" in url and "ligacao=ok" in loc
    start = datetime.now(LX) + timedelta(days=3)
    c.post("/api/v1/meetings", json={"title": "Outlook", "starts_at": start.isoformat(),
                                     "ends_at": (start + timedelta(hours=1)).isoformat()})
    assert c.post("/api/v1/integrations/calendar/sync").json()["synced"] == 1
    body = json.loads(fake.find("POST", "graph.microsoft.com/v1.0/me/events")[-1].content)
    assert body["subject"] == "Outlook" and "attendees" not in body
    # Marketing pela Microsoft não existe
    assert c.post("/api/v1/integrations/oauth/microsoft/start", json={"purpose": "marketing"}).status_code == 404


def test_agendador_sincroniza_recursos_ativos_e_envia_fila(tenant_a, creds, fake):
    from app.services import scheduler

    c = client_for(tenant_a["admin_email"])
    _connect(c, "google")
    a = _asset(c, "ga4_property")
    c.patch(f"/api/v1/integrations/assets/{a['id']}", json={"enabled": True})
    assert scheduler.run_data_sync() >= 1
    assert c.get("/api/v1/marketing/ga4").json()["total"]["sessions"] == 150
    runs = [r for r in c.get("/api/v1/integrations/sync-runs").json() if r["asset_id"] == a["id"]]
    assert runs and runs[0]["trigger"] == "auto"
    # Sincronizado há pouco: não volta a sincronizar antes do intervalo
    n = len(fake.find("POST", "runReport"))
    scheduler.run_data_sync()
    assert len(fake.find("POST", "runReport")) == n
    # Resposta num formato inesperado: fica registado como erro, sem derrubar o ciclo
    fake.add("POST", "https://analyticsdata.googleapis.com/", lambda r: {"rows": [{"dimensionValues": []}]})
    r = c.post(f"/api/v1/integrations/assets/{a['id']}/sync", json={"days": 3}).json()
    assert r["status"] == "error" and "inesperada" in r["error"]
    assert isinstance(scheduler.run_calendar_sync(), dict)
    assert set(scheduler.run_conversion_send()) == {"sent", "error", "waiting"}
