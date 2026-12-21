"""Fase 10: segurança (sessões, bloqueio, 2FA, recuperação de palavra-passe, administração de segurança),
RGPD (exportação, eliminação, retenção) e monitorização.

O SMTP é simulado (`mailer._smtp`); Qdrant e Ollama são simulados com `httpx.MockTransport`.
"""
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.db import system_session
from app.main import app
from app.models import (
    Activity,
    AuditLog,
    Contact,
    Conversation,
    DataErasure,
    Document,
    Lead,
    Message,
    Opportunity,
    PasswordReset,
    Role,
    TrackingTouch,
    User,
    UserSession,
    WebhookEvent,
)
from app.services import mailer, mfa, platform_http, storage

from .conftest import PASSWORD, client_for, make_tenant, make_user


def _anon() -> TestClient:
    c = TestClient(app)
    c.headers["X-DX-CSRF"] = "1"
    return c


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()

    def setv(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(s, k, v)
    return setv


class FakeSMTP:
    sent: list = []

    def __init__(self, host, port):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture
def smtp(monkeypatch, settings):
    FakeSMTP.sent = []
    monkeypatch.setattr(mailer, "_smtp", FakeSMTP)
    settings(smtp_host="smtp.test.example", smtp_from="crm@test.example")
    return FakeSMTP


# ---------------------------------------------------------------- sessões

def test_sessions_are_listed_and_revocable():
    tid, _, _ = make_tenant()
    _, email = make_user(Role.sales, tid)
    c1, c2 = client_for(email), client_for(email)
    rows = c1.get("/api/v1/auth/sessions").json()
    assert len(rows) == 2 and sum(r["current"] for r in rows) == 1
    other = next(r for r in rows if not r["current"])
    assert c1.delete(f"/api/v1/auth/sessions/{other['id']}").status_code == 200
    assert c2.get("/api/v1/auth/me").status_code == 401
    assert c1.get("/api/v1/auth/me").status_code == 200
    # Terminar a sessão atual invalida o cookie, mesmo que alguém o tenha copiado.
    cookie = c1.cookies.get("dx_session")
    c1.post("/api/v1/auth/logout")
    stolen = _anon()
    stolen.cookies.set("dx_session", cookie)
    assert stolen.get("/api/v1/auth/me").status_code == 401


def test_logout_all_and_password_change_revoke_other_sessions():
    tid, _, _ = make_tenant()
    _, email = make_user(Role.sales, tid)
    c1, c2 = client_for(email), client_for(email)
    r = c1.post("/api/v1/auth/password", json={"current_password": PASSWORD, "new_password": "NovaPalavra123"})
    assert r.status_code == 200
    assert c1.get("/api/v1/auth/me").status_code == 200  # a sessão atual continua
    assert c2.get("/api/v1/auth/me").status_code == 401
    c1.post("/api/v1/auth/logout-all")
    assert c1.get("/api/v1/auth/me").status_code == 401


def test_idle_session_expires(settings):
    tid, _, _ = make_tenant()
    _, email = make_user(Role.sales, tid)
    c = client_for(email)
    with system_session() as db:
        uid = db.scalar(select(User.id).where(User.email == email))
        for s in db.scalars(select(UserSession).where(UserSession.user_id == uid)):
            s.last_seen_at = datetime.now(UTC) - timedelta(minutes=500)
    settings(session_idle_minutes=120)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_purpose_token_is_not_a_session():
    tid, _, _ = make_tenant()
    uid, email = make_user(Role.sales, tid)
    from app.security import create_purpose_token, create_session_token

    c = _anon()
    c.cookies.set("dx_session", create_purpose_token(str(uid), 1, "mfa"))
    assert c.get("/api/v1/auth/me").status_code == 401
    c.cookies.set("dx_session", create_session_token(str(uid), 1))  # sem sessão registada
    assert c.get("/api/v1/auth/me").status_code == 401


def test_security_headers_and_no_store():
    tid, _, _ = make_tenant()
    _, email = make_user(Role.sales, tid)
    r = client_for(email).get("/api/v1/auth/me")
    assert r.headers["cache-control"] == "no-store"
    assert "camera=()" in r.headers["permissions-policy"]
    assert r.headers["x-frame-options"] == "DENY"


# ---------------------------------------------------------------- bloqueio

def test_lockout_after_failed_attempts_and_admin_unlock(settings):
    settings(login_lockout_attempts=5, login_lockout_minutes=15)
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    uid, email = make_user(Role.sales, tid)
    c = _anon()
    for _ in range(5):
        assert c.post("/api/v1/auth/login", json={"email": email, "password": "errada"}).status_code == 401
    r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 429 and "bloqueada" in r.json()["detail"]
    adm = client_for(admin_email)
    row = next(u for u in adm.get("/api/v1/admin/security/users").json() if u["id"] == str(uid))
    assert row["locked"]
    assert adm.post(f"/api/v1/admin/security/users/{uid}/unlock").status_code == 200
    assert c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    with system_session() as db:
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == "account_locked",
                                                   AuditLog.user_id == uid)) is not None


# ---------------------------------------------------------------- 2FA

def _enable_2fa(c: TestClient) -> tuple[str, list[str]]:
    setup = c.post("/api/v1/auth/2fa/setup").json()
    assert setup["qr"].startswith("data:image/svg+xml") and setup["otpauth_uri"].startswith("otpauth://totp/")
    assert c.post("/api/v1/auth/2fa/enable", json={"code": "000000"}).status_code == 400
    r = c.post("/api/v1/auth/2fa/enable", json={"code": mfa.current_code(setup["secret"])})
    assert r.status_code == 200, r.text
    codes = r.json()["recovery_codes"]
    assert len(codes) == 10
    return setup["secret"], codes


def test_totp_primitives():
    secret = mfa.new_secret()
    now = time.time()
    code = mfa.current_code(secret, now)
    assert mfa.verify(secret, code, now) is not None
    assert mfa.verify(secret, code, now + 120) is None
    assert mfa.verify(secret, "abc") is None
    codes, hashes = mfa.new_recovery_codes(3)
    left = mfa.use_recovery_code(hashes, codes[1].upper())
    assert left is not None and len(left) == 2
    assert mfa.use_recovery_code(left, codes[1]) is None


def test_two_factor_login_flow():
    tid, _, _ = make_tenant()
    _, email = make_user(Role.sales, tid)
    c = client_for(email)
    secret, codes = _enable_2fa(c)
    assert c.get("/api/v1/auth/me").json()["mfa_enabled"] is True
    with system_session() as db:
        u = db.scalar(select(User).where(User.email == email))
        assert u.totp_secret_enc and secret not in u.totp_secret_enc  # cifrado
        assert all(code not in str(u.recovery_codes) for code in codes)  # só hashes

    fresh = _anon()
    r = fresh.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    body = r.json()
    assert r.status_code == 200 and body["mfa_required"] and "dx_session" not in r.cookies
    assert fresh.get("/api/v1/auth/me").status_code == 401
    assert fresh.post("/api/v1/auth/login/mfa", json={"mfa_token": body["mfa_token"], "code": "123456"}).status_code == 401
    # O código já usado para ativar não pode ser reutilizado; o seguinte sim.
    used = mfa.current_code(secret)
    nxt = mfa.current_code(secret, time.time() + 30)
    if used != nxt:
        assert fresh.post("/api/v1/auth/login/mfa",
                          json={"mfa_token": body["mfa_token"], "code": used}).status_code == 401
    r = fresh.post("/api/v1/auth/login/mfa", json={"mfa_token": body["mfa_token"], "code": nxt})
    assert r.status_code == 200, r.text
    assert fresh.get("/api/v1/auth/me").status_code == 200
    assert fresh.get("/api/v1/auth/sessions").json()[0]["mfa"] is True

    # Código de recuperação: uso único.
    other = _anon()
    tok = other.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).json()["mfa_token"]
    assert other.post("/api/v1/auth/login/mfa", json={"mfa_token": tok, "code": codes[0]}).status_code == 200
    third = _anon()
    tok = third.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).json()["mfa_token"]
    assert third.post("/api/v1/auth/login/mfa", json={"mfa_token": tok, "code": codes[0]}).status_code == 401
    assert c.get("/api/v1/auth/2fa").json()["recovery_codes_left"] == 9

    # Desativar exige palavra-passe e código.
    assert c.post("/api/v1/auth/2fa/disable", json={"password": "errada", "code": codes[1]}).status_code == 400
    assert c.post("/api/v1/auth/2fa/disable", json={"password": PASSWORD, "code": codes[1]}).status_code == 200
    r = _anon().post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200 and "mfa_required" not in r.json()


def test_mfa_required_role_blocks_until_enrolled(settings):
    settings(mfa_required_roles="client_admin")
    tid, _, _ = make_tenant()
    _, email = make_user(Role.client_admin, tid)
    c = client_for(email)
    assert c.get("/api/v1/auth/me").json()["mfa_setup_required"] is True
    r = c.get("/api/v1/contacts")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_setup_required"
    secret, codes = _enable_2fa(c)
    assert c.get("/api/v1/contacts").status_code == 200
    r = c.post("/api/v1/auth/2fa/disable", json={"password": PASSWORD, "code": codes[0]})
    assert r.status_code == 403


def test_admin_resets_2fa_and_cannot_touch_dx_staff():
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    uid, email = make_user(Role.sales, tid)
    staff_id, _ = make_user(Role.super_admin)
    user = client_for(email)
    _enable_2fa(user)
    adm = client_for(admin_email)
    ids = {u["id"] for u in adm.get("/api/v1/admin/security/users").json()}
    assert str(staff_id) not in ids and str(uid) in ids
    assert adm.post(f"/api/v1/admin/security/users/{staff_id}/reset-2fa").status_code in (403, 404)
    assert adm.post(f"/api/v1/admin/security/users/{uid}/reset-2fa").status_code == 200
    assert user.get("/api/v1/auth/me").status_code == 401  # sessões terminadas
    r = _anon().post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert "mfa_required" not in r.json()


def test_tenant_isolation_in_security_admin():
    ta, _, _ = make_tenant()
    tb, _, _ = make_tenant()
    _, admin_a = make_user(Role.client_admin, ta)
    other_id, _ = make_user(Role.sales, tb)
    adm = client_for(admin_a)
    assert adm.post(f"/api/v1/admin/security/users/{other_id}/revoke-sessions").status_code == 404
    assert adm.post(f"/api/v1/admin/security/users/{other_id}/reset-link").status_code == 404


# ---------------------------------------------------------------- recuperação de palavra-passe

def test_forgot_and_reset_password(smtp):
    tid, _, _ = make_tenant()
    uid, email = make_user(Role.sales, tid)
    old = client_for(email)
    c = _anon()
    unknown = c.post("/api/v1/auth/password/forgot", json={"email": "ninguem@test.example"}).json()
    r = c.post("/api/v1/auth/password/forgot", json={"email": email.upper()})
    assert r.status_code == 200 and r.json()["message"] == unknown["message"]  # resposta igual
    assert len(smtp.sent) == 1
    body = smtp.sent[0].get_content()
    token = body.split("token=")[1].split()[0]
    with system_session() as db:
        row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == uid))
        assert row.token_hash != token and token not in row.token_hash  # só o hash
    assert c.post("/api/v1/auth/password/reset", json={"token": token, "new_password": "fraca"}).status_code == 400
    assert c.post("/api/v1/auth/password/reset",
                  json={"token": token, "new_password": "Redefinida2026"}).status_code == 200
    assert c.post("/api/v1/auth/password/reset",
                  json={"token": token, "new_password": "Outra2026Pass"}).status_code == 400  # uso único
    assert old.get("/api/v1/auth/me").status_code == 401  # sessões terminadas
    assert c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": email, "password": "Redefinida2026"}).status_code == 200


def test_forgot_without_smtp_sends_nothing_and_admin_link_works(monkeypatch, settings):
    settings(smtp_host="", smtp_from="")
    sent = []
    monkeypatch.setattr(mailer, "_smtp", lambda *a: sent.append(a))
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    uid, email = make_user(Role.sales, tid)
    assert _anon().post("/api/v1/auth/password/forgot", json={"email": email}).status_code == 200
    assert sent == []
    link = client_for(admin_email).post(f"/api/v1/admin/security/users/{uid}/reset-link").json()["link"]
    assert "/redefinir-palavra-passe?token=" in link
    token = link.split("token=")[1]
    r = _anon().post("/api/v1/auth/password/reset", json={"token": token, "new_password": "PeloAdmin2026"})
    assert r.status_code == 200


def test_expired_reset_token_is_rejected():
    tid, _, _ = make_tenant()
    uid, _ = make_user(Role.sales, tid)
    from app.security import token_hash

    with system_session() as db:
        db.add(PasswordReset(user_id=uid, token_hash=token_hash("expirado"),
                             expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    r = _anon().post("/api/v1/auth/password/reset", json={"token": "expirado", "new_password": "Qualquer2026x"})
    assert r.status_code == 400


# ---------------------------------------------------------------- RGPD

def _site(db, tid):
    from app.models import TrackingSite

    site = TrackingSite(tenant_id=tid, name="Site", public_key=uuid.uuid4().hex)
    db.add(site)
    db.flush()
    return site.id


def _hook(db, tid):
    from app.models import Pipeline, Stage, Webhook
    from app.security import encrypt

    pid = db.scalar(select(Pipeline.id).where(Pipeline.tenant_id == tid))
    sid = db.scalar(select(Stage.id).where(Stage.pipeline_id == pid))
    w = Webhook(tenant_id=tid, public_id=uuid.uuid4().hex, secret_encrypted=encrypt("x"), name="Site",
                pipeline_id=pid, stage_id=sid)
    db.add(w)
    db.flush()
    return w.id


def _person(tid):
    with system_session() as db:
        c = Contact(tenant_id=tid, first_name="Ana", last_name="Teste", email="ana.rgpd@test.example",
                    phone="+351910000000", notes="Prefere contacto à tarde", consent_marketing=True)
        db.add(c)
        db.flush()
        db.add(Lead(tenant_id=tid, contact_id=c.id, source="website", message="Quero um orçamento, Ana",
                    attribution={"utm_source": "google"}, qualification={"orcamento": "1000"}))
        db.add(Activity(tenant_id=tid, contact_id=c.id, type="note", data={"text": "Ligou a Ana"}))
        db.add(TrackingTouch(tenant_id=tid, site_id=_site(db, tid), visitor_id="v1", source="google", attribution={},
                             consent={"analytics": True}, contact_id=c.id))
        key, sha = storage.save(tid, b"%PDF-1.4 teste")
        db.add(Document(tenant_id=tid, contact_id=c.id, filename="cc-ana.pdf", content_type="application/pdf",
                        size=14, sha256=sha, storage_key=key, category="outro"))
        return c.id, key


def test_gdpr_export_and_erasure():
    tid, pid, stages = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    _, sales_email = make_user(Role.sales, tid)
    cid, key = _person(tid)
    with system_session() as db:
        db.add(Opportunity(tenant_id=tid, contact_id=cid, pipeline_id=pid, stage_id=stages[0], title="Site",
                           value=1500))
    adm = client_for(admin_email)
    r = adm.get(f"/api/v1/privacy/contacts/{cid}/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["contacto"]["email"] == "ana.rgpd@test.example"
    assert data["leads"][0]["message"] == "Quero um orçamento, Ana"
    assert data["documentos"][0]["filename"] == "cc-ana.pdf" and "storage_key" not in data["documentos"][0]
    assert len(data["oportunidades"]) == 1 and len(data["origens_tracking"]) == 1

    sales = client_for(sales_email)
    assert sales.get(f"/api/v1/privacy/contacts/{cid}/export").status_code == 403
    assert sales.post(f"/api/v1/privacy/contacts/{cid}/erase",
                      json={"reason": "Pedido", "confirm": "ELIMINAR"}).status_code == 403
    assert adm.post(f"/api/v1/privacy/contacts/{cid}/erase",
                    json={"reason": "Pedido do titular", "confirm": "sim"}).status_code == 400
    r = adm.post(f"/api/v1/privacy/contacts/{cid}/erase", json={"reason": "Pedido do titular", "confirm": "ELIMINAR"})
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["documentos"] == 1
    assert not storage.path_for(key).exists()
    with system_session() as db:
        c = db.get(Contact, cid)
        assert c.anonymized_at and c.email is None and c.phone is None and c.notes is None
        assert c.first_name == "Contacto"
        lead = db.scalar(select(Lead).where(Lead.contact_id == cid))
        assert lead.message is None and lead.attribution == {}
        assert db.scalar(select(Activity).where(Activity.contact_id == cid)).data == {"anonimizado": True}
        assert db.scalar(select(TrackingTouch).where(TrackingTouch.contact_id == cid)) is None
        assert float(db.scalar(select(Opportunity.value).where(Opportunity.contact_id == cid))) == 1500.0
        er = db.scalar(select(DataErasure).where(DataErasure.contact_id == cid))
        assert er.source == "pedido"
        log = db.scalar(select(AuditLog).where(AuditLog.action == "gdpr_erasure", AuditLog.entity_id == str(cid)))
        assert "ana" not in str(log.data).lower()
    assert adm.post(f"/api/v1/privacy/contacts/{cid}/erase",
                    json={"reason": "Outra vez", "confirm": "ELIMINAR"}).status_code == 409
    assert adm.get("/api/v1/privacy/erasures").json()[0]["contact_id"] == str(cid)


def test_gdpr_erasure_clears_conversations():
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    with system_session() as db:
        from app.models import Channel

        ch = Channel(tenant_id=tid, kind="webchat", name="Chat", external_id=uuid.uuid4().hex)
        db.add(ch)
        db.flush()
        c = Contact(tenant_id=tid, first_name="Rui", last_name="Chat")
        db.add(c)
        db.flush()
        convs = []
        for i in range(2):
            conv = Conversation(tenant_id=tid, channel_id=ch.id, contact_id=c.id, external_thread_id=f"t{i}",
                                display_name="Rui")
            db.add(conv)
            db.flush()
            db.add(Message(tenant_id=tid, conversation_id=conv.id, direction="in", sender="contact",
                           body="O meu NIF é 123456789"))
            convs.append(conv.id)
        cid = c.id
    r = client_for(admin_email).post(f"/api/v1/privacy/contacts/{cid}/erase",
                                     json={"reason": "Pedido", "confirm": "ELIMINAR"})
    assert r.status_code == 200, r.text
    with system_session() as db:
        assert {m.body for m in db.scalars(select(Message).where(Message.conversation_id.in_(convs)))} == {"[eliminado]"}
        assert {c.display_name for c in db.scalars(select(Conversation).where(Conversation.id.in_(convs)))} == {None}


def test_gdpr_cross_tenant_is_invisible():
    ta, _, _ = make_tenant()
    tb, _, _ = make_tenant()
    _, admin_a = make_user(Role.client_admin, ta)
    cid, _ = _person(tb)
    adm = client_for(admin_a)
    assert adm.get(f"/api/v1/privacy/contacts/{cid}/export").status_code == 404
    assert adm.post(f"/api/v1/privacy/contacts/{cid}/erase",
                    json={"reason": "x" * 5, "confirm": "ELIMINAR"}).status_code == 404


def test_retention_settings_preview_and_run():
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    adm = client_for(admin_email)
    s = adm.get("/api/v1/privacy/settings").json()
    assert all(v == 0 for v in s["retention"].values())  # tudo desligado por omissão
    assert adm.put("/api/v1/privacy/settings", json={"retention": {"tracking_days": 7}}).status_code == 422
    assert adm.put("/api/v1/privacy/settings", json={"retention": {"inexistente": 40}}).status_code == 422
    assert adm.put("/api/v1/privacy/settings",
                   json={"retention": {"inactive_contacts_months": 2}}).status_code == 422
    old = datetime.now(UTC) - timedelta(days=100)
    with system_session() as db:
        wid = _hook(db, tid)
        db.add(WebhookEvent(tenant_id=tid, webhook_id=wid, idempotency_key="a", status="processed",
                            payload={"email": "x@test.example"}, received_at=old))
        db.add(WebhookEvent(tenant_id=tid, webhook_id=wid, idempotency_key="b", status="processed", payload={}))
        db.add(TrackingTouch(tenant_id=tid, site_id=_site(db, tid), visitor_id="v", source="x", attribution={}, consent={}, occurred_at=old))
        stale = Contact(tenant_id=tid, first_name="Antigo", last_name="Cliente", email="antigo@test.example")
        db.add(stale)
        db.flush()
        stale.updated_at = datetime.now(UTC) - timedelta(days=400)
        stale_id = stale.id
    pv = adm.post("/api/v1/privacy/settings/preview",
                  json={"retention": {"webhook_events_days": 30, "tracking_days": 30,
                                      "inactive_contacts_months": 12}}).json()
    assert pv["webhook_events_days"] == 1 and pv["tracking_days"] == 1 and pv["inactive_contacts_months"] == 1
    r = adm.put("/api/v1/privacy/settings", json={"retention": {"webhook_events_days": 30, "tracking_days": 30,
                                                                "inactive_contacts_months": 12}})
    assert r.status_code == 200
    assert adm.post("/api/v1/privacy/settings/run", json={}).status_code == 400
    res = adm.post("/api/v1/privacy/settings/run", json={"confirm": True}).json()
    assert res["webhook_events_days"] == 1 and res["inactive_contacts_months"] == 1
    with system_session() as db:
        assert db.get(Contact, stale_id).email is None
        assert db.scalar(select(DataErasure.source).where(DataErasure.contact_id == stale_id)) == "retencao"


def test_retention_job_runs_for_all_tenants():
    from app.services import privacy

    tid, _, _ = make_tenant()
    with system_session() as db:
        privacy.get_settings_row(db, tid).retention = {"webhook_events_days": 30}
        db.add(WebhookEvent(tenant_id=tid, webhook_id=_hook(db, tid), idempotency_key="c", status="processed",
                            payload={}, received_at=datetime.now(UTC) - timedelta(days=90)))
    with system_session() as db:
        out = privacy.run_all(db)
        assert out["tenants"] >= 1
    with system_session() as db:
        assert db.scalar(select(WebhookEvent.id).where(WebhookEvent.tenant_id == tid)) is None


# ---------------------------------------------------------------- administração e monitorização

def test_permissions_matrix_and_overview():
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    _, sales_email = make_user(Role.sales, tid)
    adm = client_for(admin_email)
    m = adm.get("/api/v1/admin/permissions").json()
    assert {r["key"] for r in m["roles"]} == {r.value for r in Role}
    assert any("RGPD" == row["group"] for row in m["rows"])
    ov = adm.get("/api/v1/admin/security/overview").json()
    assert {c["key"] for c in ov["checks"]} >= {"https", "cookie_secure", "mfa_required", "smtp"}
    assert client_for(sales_email).get("/api/v1/admin/security/users").status_code == 403


class FakeRedis:
    def __init__(self):
        self.d = {}

    def set(self, k, v, ex=None, nx=False):
        self.d[k] = v.encode() if isinstance(v, str) else v
        return True

    def get(self, k):
        return self.d.get(k)

    def ping(self):
        return True

    def incr(self, k):
        self.d[k] = int(self.d.get(k, 0)) + 1
        return self.d[k]

    def expire(self, k, s):
        return True

    def info(self, section=None):
        return {"used_memory_human": "1M"}


def test_system_status_super_admin_only(tmp_path, settings, monkeypatch):
    from app import ratelimit
    from app.services import scheduler

    fake = FakeRedis()
    monkeypatch.setattr(ratelimit, "_redis", lambda: fake)
    monkeypatch.setattr(scheduler, "_redis", lambda: fake)
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/collections":
            return httpx.Response(200, json={"result": {"collections": []}})
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:14b"}]})
        return httpx.Response(404)

    (tmp_path / "dxcrm-20261221-020000.dump").write_bytes(b"x" * 10)
    (tmp_path / "last_backup.json").write_text('{"status": "ok", "finished_at": "2026-12-21T02:00:05Z"}')
    settings(backups_dir=str(tmp_path))
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    _, super_email = make_user(Role.super_admin)
    assert client_for(admin_email).get("/api/v1/admin/system/status").status_code == 403
    platform_http.set_transport(httpx.MockTransport(handler))
    try:
        scheduler._heartbeat()
        st = client_for(super_email).get("/api/v1/admin/system/status").json()
    finally:
        platform_http.set_transport(None)
    assert st["version"] == "1.0.0"
    assert st["components"]["database"]["ok"], st["components"]
    assert st["components"]["database"]["detail"]["migration"]
    assert st["components"]["worker"]["ok"] and st["components"]["redis"]["ok"]
    assert st["components"]["qdrant"]["ok"] and st["components"]["ollama"]["ok"]
    assert st["backups"]["last"]["name"] == "dxcrm-20261221-020000.dump"
    assert st["backups"]["status"]["status"] == "ok"
    assert set(st["queues"]) >= {"automation_pending", "failed_logins_24h", "active_sessions"}


def test_admin_deactivation_revokes_sessions():
    tid, _, _ = make_tenant()
    _, admin_email = make_user(Role.client_admin, tid)
    uid, email = make_user(Role.sales, tid)
    user = client_for(email)
    adm = client_for(admin_email)
    assert adm.patch(f"/api/v1/users/{uid}", json={"is_active": False}).status_code == 200
    with system_session() as db:
        assert db.scalar(select(UserSession.id).where(UserSession.user_id == uid,
                                                      UserSession.revoked_at.is_(None))) is None
    assert user.get("/api/v1/auth/me").status_code == 401
    _ = uuid  # noqa
