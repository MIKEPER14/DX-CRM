"""Autorização OAuth 2.0 junto da Google, Meta e Microsoft.

As credenciais da APLICAÇÃO vêm do `.env`; cada cliente autoriza a sua conta e os tokens ficam cifrados na base de
dados (Fernet, ENCRYPTION_KEY). Nunca são devolvidos ao browser.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import IntegrationConnection
from ..security import decrypt, encrypt
from .platform_http import PlatformError, request

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"

SCOPES = {
    ("google", "marketing"): [
        "openid", "email",
        "https://www.googleapis.com/auth/analytics.readonly",
        "https://www.googleapis.com/auth/adwords",
        "https://www.googleapis.com/auth/webmasters.readonly",
        "https://www.googleapis.com/auth/business.manage",
    ],
    ("google", "calendar"): ["openid", "email", "https://www.googleapis.com/auth/calendar.events"],
    ("meta", "marketing"): [
        "ads_read", "business_management", "pages_show_list", "pages_read_engagement", "instagram_basic",
    ],
    ("microsoft", "calendar"): ["openid", "email", "offline_access", "User.Read", "Calendars.ReadWrite"],
}

PROVIDER_LABELS = {"google": "Google", "meta": "Meta", "microsoft": "Microsoft"}


def missing_settings(provider: str) -> list[str]:
    s = get_settings()
    need = {
        "google": [("GOOGLE_CLIENT_ID", s.google_client_id), ("GOOGLE_CLIENT_SECRET", s.google_client_secret)],
        "meta": [("META_APP_ID", s.meta_app_id), ("META_APP_SECRET", s.meta_app_secret)],
        "microsoft": [("MICROSOFT_CLIENT_ID", s.microsoft_client_id),
                      ("MICROSOFT_CLIENT_SECRET", s.microsoft_client_secret)],
    }[provider]
    return [name for name, value in need if not value]


def google_ads_missing() -> list[str]:
    s = get_settings()
    return [n for n, v in (("GOOGLE_ADS_DEVELOPER_TOKEN", s.google_ads_developer_token),) if not v]


def redirect_uri(provider: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/v1/integrations/oauth/{provider}/callback"


def new_state() -> tuple[str, str, str]:
    """(state, code_verifier, code_challenge) — PKCE S256."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return secrets.token_urlsafe(32), verifier, challenge


def _ms_base() -> str:
    return f"https://login.microsoftonline.com/{get_settings().microsoft_tenant or 'common'}/oauth2/v2.0"


def _meta_base() -> str:
    return f"https://graph.facebook.com/{get_settings().meta_graph_version}"


def authorize_url(provider: str, purpose: str, state: str, challenge: str) -> str:
    s = get_settings()
    scopes = SCOPES[(provider, purpose)]
    if provider == "google":
        q = {"client_id": s.google_client_id, "redirect_uri": redirect_uri(provider), "response_type": "code",
             "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent",
             "include_granted_scopes": "true", "state": state, "code_challenge": challenge,
             "code_challenge_method": "S256"}
        return f"{GOOGLE_AUTH}?{urlencode(q)}"
    if provider == "meta":
        q = {"client_id": s.meta_app_id, "redirect_uri": redirect_uri(provider), "response_type": "code",
             "scope": ",".join(scopes), "state": state}
        return f"https://www.facebook.com/{s.meta_graph_version}/dialog/oauth?{urlencode(q)}"
    if provider == "microsoft":
        q = {"client_id": s.microsoft_client_id, "redirect_uri": redirect_uri(provider), "response_type": "code",
             "response_mode": "query", "scope": " ".join(scopes), "state": state, "code_challenge": challenge,
             "code_challenge_method": "S256"}
        return f"{_ms_base()}/authorize?{urlencode(q)}"
    raise ValueError(provider)


def exchange_code(provider: str, purpose: str, code: str, verifier: str | None) -> dict:
    """Troca o código pelo token. Devolve {access_token, refresh_token?, expires_in?, scope?}."""
    s = get_settings()
    if provider == "google":
        return request("POST", GOOGLE_TOKEN, data={
            "code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
            "redirect_uri": redirect_uri(provider), "grant_type": "authorization_code", "code_verifier": verifier})
    if provider == "microsoft":
        return request("POST", f"{_ms_base()}/token", data={
            "code": code, "client_id": s.microsoft_client_id, "client_secret": s.microsoft_client_secret,
            "redirect_uri": redirect_uri(provider), "grant_type": "authorization_code", "code_verifier": verifier,
            "scope": " ".join(SCOPES[(provider, purpose)])})
    if provider == "meta":
        short = request("GET", f"{_meta_base()}/oauth/access_token", params={
            "client_id": s.meta_app_id, "client_secret": s.meta_app_secret,
            "redirect_uri": redirect_uri(provider), "code": code})
        # Token de longa duração (cerca de 60 dias); a Meta não emite refresh tokens.
        return request("GET", f"{_meta_base()}/oauth/access_token", params={
            "grant_type": "fb_exchange_token", "client_id": s.meta_app_id, "client_secret": s.meta_app_secret,
            "fb_exchange_token": short["access_token"]})
    raise ValueError(provider)


def account_info(provider: str, access_token: str) -> tuple[str | None, str | None]:
    """(email, nome) da conta que autorizou."""
    auth = {"Authorization": f"Bearer {access_token}"}
    if provider == "google":
        d = request("GET", GOOGLE_USERINFO, headers=auth)
        return d.get("email"), d.get("name") or d.get("email")
    if provider == "microsoft":
        d = request("GET", "https://graph.microsoft.com/v1.0/me", headers=auth)
        return d.get("mail") or d.get("userPrincipalName"), d.get("displayName")
    if provider == "meta":
        d = request("GET", f"{_meta_base()}/me", params={"fields": "id,name", "access_token": access_token})
        return None, d.get("name")
    raise ValueError(provider)


def store_tokens(conn: IntegrationConnection, tok: dict) -> None:
    conn.access_token_enc = encrypt(tok["access_token"])
    if tok.get("refresh_token"):
        conn.refresh_token_enc = encrypt(tok["refresh_token"])
    exp = tok.get("expires_in")
    conn.expires_at = datetime.now(UTC) + timedelta(seconds=int(exp)) if exp else None
    if tok.get("scope"):
        conn.scopes = [x for x in str(tok["scope"]).replace(",", " ").split() if x]


def access_token(db: Session, conn: IntegrationConnection) -> str:
    """Token válido para chamar a API; renova-o com o refresh token quando está a expirar."""
    if conn.status == "revoked" or not conn.access_token_enc:
        raise PlatformError("Ligação desligada. Volte a ligar a conta em Integrações.", auth=True)
    if conn.expires_at is None or conn.expires_at > datetime.now(UTC) + timedelta(minutes=2):
        return decrypt(conn.access_token_enc)
    if conn.provider == "meta" or not conn.refresh_token_enc:
        conn.status, conn.last_error = "error", "A autorização expirou. Volte a ligar a conta."
        raise PlatformError(conn.last_error, auth=True)
    s = get_settings()
    try:
        if conn.provider == "google":
            tok = request("POST", GOOGLE_TOKEN, data={
                "client_id": s.google_client_id, "client_secret": s.google_client_secret,
                "refresh_token": decrypt(conn.refresh_token_enc), "grant_type": "refresh_token"})
        else:
            tok = request("POST", f"{_ms_base()}/token", data={
                "client_id": s.microsoft_client_id, "client_secret": s.microsoft_client_secret,
                "refresh_token": decrypt(conn.refresh_token_enc), "grant_type": "refresh_token",
                "scope": " ".join(SCOPES[(conn.provider, conn.purpose)])})
    except PlatformError as e:
        if e.auth or e.status in (400, 401):
            conn.status, conn.last_error = "error", "A autorização foi retirada ou expirou. Volte a ligar a conta."
            raise PlatformError(conn.last_error, auth=True) from e
        raise
    tok.pop("scope", None)  # manter os scopes concedidos inicialmente
    store_tokens(conn, tok)
    conn.status, conn.last_error = "active", None
    db.flush()
    return tok["access_token"]


def revoke(conn: IntegrationConnection) -> None:
    """Retira a autorização na plataforma (melhor esforço; a ligação é apagada de qualquer forma)."""
    try:
        if conn.provider == "google" and (conn.refresh_token_enc or conn.access_token_enc):
            request("POST", GOOGLE_REVOKE, data={"token": decrypt(conn.refresh_token_enc or conn.access_token_enc)})
        elif conn.provider == "meta" and conn.access_token_enc:
            request("DELETE", f"{_meta_base()}/me/permissions",
                    params={"access_token": decrypt(conn.access_token_enc)})
    except Exception:  # noqa: BLE001
        pass
