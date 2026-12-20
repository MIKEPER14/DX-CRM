"""Integração com a Infinity Response.

A Infinity Response é uma plataforma em marca branca da HighLevel (parceira HighLevel). A integração por API usa
exclusivamente a API oficial da HighLevel (LeadConnector), documentada em https://marketplace.gohighlevel.com/docs:
- `POST https://services.leadconnectorhq.com/contacts/upsert` (cria ou atualiza; `locationId` obrigatório);
- `POST https://services.leadconnectorhq.com/contacts/search` (pesquisa paginada, `pageLimit` até 500).
Cabeçalhos: `Authorization: Bearer <token de integração privada da subconta>` e `Version` (por omissão `v3`).
Nenhum outro endpoint é usado.

Sem token (ou se a conta não tiver acesso à API), a integração continua a funcionar por:
- importação/exportação CSV ou Excel com mapeamento de colunas configurável;
- webhook autorizado (`/api/v1/public/infinity/<chave>`) chamado por um workflow da Infinity Response.

Duplicados e ciclos: `ExternalContactLink` liga o contacto do CRM ao ID externo; a impressão digital (`last_hash`)
dos dados trocados impede reenviar o que acabou de chegar e reenviar o que não mudou.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import activity, audit
from ..models import Contact, ExternalContactLink, ExternalCrmConnection, Lead, LeadStatus
from ..security import decrypt, encrypt, random_token
from . import platform_http as http
from .ingest import find_contact, normalize_phone
from .platform_http import PlatformError
from .tabular import read_table, write_csv, write_xlsx

PROVIDER = "infinity_response"
BASE = "https://services.leadconnectorhq.com"
DEFAULT_VERSION = "v3"
MAX_PULL = 2000

# Estado da lead no CRM -> etiqueta na Infinity Response (editável por empresa).
DEFAULT_STATUS_MAP = {"nova": "dx-nova", "contactada": "dx-contactada", "qualificada": "dx-qualificada",
                      "perdida": "dx-perdida", "convertida": "dx-cliente"}
# Campo do CRM -> cabeçalho da coluna nos ficheiros CSV/Excel (editável; por omissão os nomes de exportação habituais).
DEFAULT_CSV_MAP = {"external_id": "Contact Id", "first_name": "First Name", "last_name": "Last Name",
                   "email": "Email", "phone": "Phone", "company_name": "Company Name", "tags": "Tags",
                   "source": "Source"}
CSV_FIELDS = {"external_id": "ID na Infinity Response", "first_name": "Nome", "last_name": "Apelido",
              "email": "Email", "phone": "Telefone", "company_name": "Empresa", "tags": "Etiquetas",
              "source": "Origem"}


class InfinityError(ValueError):
    pass


# ---------------------------------------------------------------- ligação


def get_or_create(db: Session, tenant_id: uuid.UUID) -> ExternalCrmConnection:
    c = db.scalar(select(ExternalCrmConnection).where(ExternalCrmConnection.tenant_id == tenant_id,
                                                      ExternalCrmConnection.provider == PROVIDER))
    if not c:
        c = ExternalCrmConnection(tenant_id=tenant_id, provider=PROVIDER, mode="test", status="pending",
                                  webhook_key="dxi_" + random_token(18), webhook_secret_enc=encrypt(random_token(24)),
                                  config={"api_version": DEFAULT_VERSION, "status_map": DEFAULT_STATUS_MAP,
                                          "csv_map": DEFAULT_CSV_MAP})
        db.add(c)
        db.flush()
    return c


def token(c: ExternalCrmConnection) -> str | None:
    if not c.secrets_enc:
        return None
    try:
        return json.loads(decrypt(c.secrets_enc)).get("token")
    except Exception:  # noqa: BLE001
        return None


def set_token(c: ExternalCrmConnection, value: str | None) -> None:
    if value is None:
        return
    c.secrets_enc = encrypt(json.dumps({"token": value.strip()})) if value.strip() else None


def webhook_secret(c: ExternalCrmConnection) -> str:
    return decrypt(c.webhook_secret_enc)


def missing(c: ExternalCrmConnection) -> list[str]:
    out = []
    if not (c.config or {}).get("location_id"):
        out.append("ID da subconta (Location ID)")
    if not token(c):
        out.append("Token de integração privada")
    return out


def status_map(c: ExternalCrmConnection) -> dict:
    return {**DEFAULT_STATUS_MAP, **((c.config or {}).get("status_map") or {})}


def csv_map(c: ExternalCrmConnection) -> dict:
    return {**DEFAULT_CSV_MAP, **((c.config or {}).get("csv_map") or {})}


def _api(c: ExternalCrmConnection, method: str, path: str, **kw) -> dict:
    if c.is_demo:
        raise InfinityError("Ligação de demonstração: não comunica com a Infinity Response.")
    if miss := missing(c):
        raise InfinityError("Configuração incompleta: " + ", ".join(miss) + ".")
    headers = {"Authorization": f"Bearer {token(c)}", "Version": (c.config or {}).get("api_version") or DEFAULT_VERSION,
               "Accept": "application/json"}
    return http.request(method, f"{BASE}{path}", headers=headers, **kw)


def test(c: ExternalCrmConnection) -> int | None:
    """Pesquisa só de leitura com 1 resultado: valida token, versão e subconta."""
    try:
        data = _api(c, "POST", "/contacts/search", json={"locationId": (c.config or {}).get("location_id"), "pageLimit": 1, "page": 1})
    except PlatformError as e:
        c.status, c.last_error = "error", str(e)[:500]
        raise
    c.status, c.last_error = "ok", None
    return data.get("total")


# ---------------------------------------------------------------- mapeamento


def _latest_lead(db: Session, contact: Contact) -> Lead | None:
    return db.scalar(select(Lead).where(Lead.contact_id == contact.id).order_by(Lead.received_at.desc()).limit(1))


def outgoing(db: Session, c: ExternalCrmConnection, contact: Contact, link: ExternalContactLink | None) -> dict:
    """Dados enviados para a Infinity Response (apenas campos documentados do upsert)."""
    smap = status_map(c)
    lead = _latest_lead(db, contact)
    status_tag = smap.get(lead.status.value) if lead and lead.status else None
    managed = set(smap.values())
    remote = [t for t in (link.remote_tags if link else []) if t not in managed]
    tags = sorted(set(remote) | set(contact.tags or []) | ({status_tag} if status_tag else set()))
    data = {"firstName": contact.first_name or None, "lastName": contact.last_name or None,
            "email": (contact.email or "").strip().lower() or None, "phone": contact.phone or contact.whatsapp or None,
            "source": "DX-CRM", "tags": tags}
    return {k: v for k, v in data.items() if v not in (None, "")}


def fingerprint(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _link(db: Session, tenant_id, *, external_id: str | None = None, contact_id=None) -> ExternalContactLink | None:
    q = select(ExternalContactLink).where(ExternalContactLink.tenant_id == tenant_id,
                                          ExternalContactLink.provider == PROVIDER)
    if external_id:
        return db.scalar(q.where(ExternalContactLink.external_id == external_id))
    return db.scalar(q.where(ExternalContactLink.contact_id == contact_id))


def _split_tags(v) -> list[str]:
    if isinstance(v, list):
        return [str(t).strip()[:120] for t in v if str(t).strip()]
    if isinstance(v, str):
        return [t.strip()[:120] for t in v.split(",") if t.strip()]
    return []


def remote_from_payload(p: dict) -> dict:
    """Aceita o formato da API (camelCase) e o formato plano dos webhooks de workflow (snake_case)."""
    def g(*keys):
        for k in keys:
            if p.get(k) not in (None, ""):
                return p[k]
        return None
    contact = p.get("contact") if isinstance(p.get("contact"), dict) else None
    if contact:
        p = {**p, **contact}
    return {"id": g("contact_id", "contactId", "id"), "firstName": g("firstName", "first_name"),
            "lastName": g("lastName", "last_name"), "email": g("email"), "phone": g("phone"),
            "companyName": g("companyName", "company_name"), "source": g("source"),
            "tags": _split_tags(g("tags"))}


def apply_inbound(db: Session, c: ExternalCrmConnection, remote: dict, *, origin: str, user_id=None) -> str:
    """Cria ou atualiza o contacto no CRM a partir de dados da Infinity Response. Devolve created/updated/unchanged/
    skipped. Os dados que o CRM já tem não são apagados; etiquetas são acrescentadas."""
    ext_id = str(remote.get("id") or "").strip()[:120] or None
    email = (remote.get("email") or "").strip().lower() or None
    phone = normalize_phone(remote.get("phone")) if remote.get("phone") else None
    if not (ext_id or email or phone):
        return "skipped"
    link = _link(db, c.tenant_id, external_id=ext_id) if ext_id else None
    contact = db.get(Contact, link.contact_id) if link else None
    if contact is None:
        contact = find_contact(db, c.tenant_id, email, phone)
    created = contact is None
    before = None
    if created:
        if not (email or phone):
            return "skipped"
        contact = Contact(tenant_id=c.tenant_id, first_name=(remote.get("firstName") or "")[:120],
                          last_name=(remote.get("lastName") or "")[:120], email=email, phone=phone,
                          company_name=(remote.get("companyName") or None), tags=[], first_source="infinity_response",
                          last_source="infinity_response")
        db.add(contact)
        db.flush()
    else:
        before = (contact.first_name, contact.last_name, contact.email, contact.phone, contact.company_name,
                  tuple(sorted(contact.tags or [])))
        if not contact.first_name and remote.get("firstName"):
            contact.first_name = remote["firstName"][:120]
        if not contact.last_name and remote.get("lastName"):
            contact.last_name = remote["lastName"][:120]
        if not contact.email and email:
            contact.email = email
        if not contact.phone and phone:
            contact.phone = phone
        if not contact.company_name and remote.get("companyName"):
            contact.company_name = remote["companyName"][:200]

    smap = status_map(c)
    reverse = {v: k for k, v in smap.items()}
    remote_tags = remote.get("tags") or []
    plain = [t for t in remote_tags if t not in reverse][:30]
    contact.tags = sorted(set(contact.tags or []) | {t[:60] for t in plain})
    status_changed = False
    for t in remote_tags:
        if t in reverse:
            lead = _latest_lead(db, contact)
            new = LeadStatus(reverse[t])
            if lead and lead.status != new:
                lead.status = new
                status_changed = True
            break

    if ext_id:
        if link is None:
            link = _link(db, c.tenant_id, contact_id=contact.id)
            if link is None:
                link = ExternalContactLink(tenant_id=c.tenant_id, provider=PROVIDER, contact_id=contact.id,
                                           external_id=ext_id)
                db.add(link)
            else:
                link.external_id = ext_id
        link.remote_tags = remote_tags[:50]
    db.flush()
    if link is not None:
        # O que acabou de chegar não volta a ser enviado (evita ciclos).
        link.last_hash = fingerprint(outgoing(db, c, contact, link))
        link.last_direction = "in"
    after = (contact.first_name, contact.last_name, contact.email, contact.phone, contact.company_name,
             tuple(sorted(contact.tags or [])))
    if created:
        activity(db, "infinity_import", tenant_id=c.tenant_id, contact_id=contact.id, user_id=user_id,
                 data={"origin": origin})
        return "created"
    if before != after or status_changed:
        activity(db, "infinity_update", tenant_id=c.tenant_id, contact_id=contact.id, user_id=user_id,
                 data={"origin": origin})
        return "updated"
    return "unchanged"


# ---------------------------------------------------------------- API: enviar e importar


def push(db: Session, c: ExternalCrmConnection, user_id, contact_ids: list[uuid.UUID] | None = None,
         limit: int = 500) -> dict:
    """Envia contactos novos ou alterados. Em modo de teste apenas conta o que seria enviado."""
    q = select(Contact).where(Contact.tenant_id == c.tenant_id, Contact.is_demo.is_(c.is_demo))
    if contact_ids:
        q = q.where(Contact.id.in_(contact_ids))
    counts = {"sent": 0, "would_send": 0, "unchanged": 0, "skipped": 0, "errors": 0}
    errors: list[str] = []
    for contact in db.scalars(q.order_by(Contact.updated_at.desc()).limit(limit)).all():
        if not (contact.email or contact.phone or contact.whatsapp):
            counts["skipped"] += 1
            continue
        link = _link(db, c.tenant_id, contact_id=contact.id)
        data = outgoing(db, c, contact, link)
        h = fingerprint(data)
        if link and link.last_hash == h:
            counts["unchanged"] += 1
            continue
        if c.mode != "live" or c.is_demo:
            counts["would_send"] += 1
            continue
        try:
            res = _api(c, "POST", "/contacts/upsert", json={"locationId": (c.config or {}).get("location_id"), **data})
        except PlatformError as e:
            if e.auth:
                c.status, c.last_error = "error", str(e)[:500]
                raise
            counts["errors"] += 1
            errors.append(f"{contact.email or contact.phone}: {e}")
            continue
        ext_id = str(((res.get("contact") or {}).get("id")) or "")[:120]
        if ext_id:
            other = _link(db, c.tenant_id, external_id=ext_id)
            if other and other.contact_id != contact.id:
                errors.append(f"{contact.email or contact.phone}: já ligado a outro contacto do CRM.")
                counts["errors"] += 1
                continue
            if link is None:
                link = ExternalContactLink(tenant_id=c.tenant_id, provider=PROVIDER, contact_id=contact.id,
                                           external_id=ext_id, remote_tags=data.get("tags", []))
                db.add(link)
            link.external_id = ext_id
            link.last_hash, link.last_direction = h, "out"
            db.flush()
        counts["sent"] += 1
    if c.mode == "live" and not c.is_demo:
        c.last_push_at = datetime.now(UTC)
        c.status = "ok" if not errors else c.status
    c.stats = {**(c.stats or {}), "last_push": counts}
    audit(db, "infinity_push", user_id=user_id, tenant_id=c.tenant_id, entity="external_crm_connection",
          entity_id=c.id, data={**counts, "mode": c.mode})
    return {**counts, "error_details": errors[:50], "mode": c.mode}


def pull(db: Session, c: ExternalCrmConnection, user_id, max_contacts: int = MAX_PULL) -> dict:
    """Importa contactos da subconta (só leitura na Infinity Response)."""
    counts = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    page, page_limit, seen = 1, 100, 0
    while seen < max_contacts:
        try:
            data = _api(c, "POST", "/contacts/search", json={
                "locationId": (c.config or {}).get("location_id"), "pageLimit": page_limit, "page": page})
        except PlatformError as e:
            c.status, c.last_error = "error", str(e)[:500]
            raise
        rows = data.get("contacts") or []
        for r in rows:
            counts[apply_inbound(db, c, remote_from_payload(r), origin="api", user_id=user_id)] += 1
        seen += len(rows)
        if len(rows) < page_limit:
            break
        page += 1
    c.last_pull_at, c.status, c.last_error = datetime.now(UTC), "ok", None
    c.stats = {**(c.stats or {}), "last_pull": counts}
    audit(db, "infinity_pull", user_id=user_id, tenant_id=c.tenant_id, entity="external_crm_connection",
          entity_id=c.id, data=counts)
    return counts


# ---------------------------------------------------------------- ficheiros


def import_file(db: Session, c: ExternalCrmConnection, filename: str, raw: bytes, user_id) -> dict:
    headers, rows = read_table(filename, raw)
    norm = {h.strip().lower(): i for i, h in enumerate(headers)}
    cmap = csv_map(c)
    idx = {field: norm.get(str(col).strip().lower()) for field, col in cmap.items()}
    if idx.get("email") is None and idx.get("phone") is None:
        raise InfinityError("O ficheiro não tem coluna de email nem de telefone (verifique o mapeamento de colunas).")
    counts = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}

    def cell(row, field):
        i = idx.get(field)
        return row[i].strip() if i is not None and i < len(row) and row[i] else None

    for row in rows[:20000]:
        remote = {"id": cell(row, "external_id"), "firstName": cell(row, "first_name"),
                  "lastName": cell(row, "last_name"), "email": cell(row, "email"), "phone": cell(row, "phone"),
                  "companyName": cell(row, "company_name"), "tags": _split_tags(cell(row, "tags"))}
        counts[apply_inbound(db, c, remote, origin="ficheiro", user_id=user_id)] += 1
    c.stats = {**(c.stats or {}), "last_import": counts}
    audit(db, "infinity_import_file", user_id=user_id, tenant_id=c.tenant_id, entity="external_crm_connection",
          entity_id=c.id, data=counts)
    return {**counts, "total": len(rows), "columns": {f: (headers[i] if i is not None else None) for f, i in idx.items()}}


def export_file(db: Session, c: ExternalCrmConnection, fmt: str = "csv", consent_only: bool = False) -> bytes:
    cmap = csv_map(c)
    order = ["external_id", "first_name", "last_name", "email", "phone", "company_name", "tags", "source"]
    headers = [cmap[f] for f in order]
    q = select(Contact).where(Contact.tenant_id == c.tenant_id, Contact.is_demo.is_(c.is_demo))
    if consent_only:
        q = q.where(Contact.consent_marketing.is_(True))
    rows = []
    for ct in db.scalars(q.order_by(Contact.created_at)).all():
        link = _link(db, c.tenant_id, contact_id=ct.id)
        out = outgoing(db, c, ct, link)
        rows.append([link.external_id if link else "", ct.first_name or "", ct.last_name or "", ct.email or "",
                     ct.phone or ct.whatsapp or "", ct.company_name or "", ", ".join(out.get("tags", [])), "DX-CRM"])
    return write_xlsx(headers, rows, sheet="Contactos") if fmt == "xlsx" else write_csv(headers, rows, delimiter=",")  # vírgula: formato habitual de importação da plataforma
