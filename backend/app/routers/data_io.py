"""Importação (CSV/Excel) e exportação (CSV/Excel) de contactos, empresas e oportunidades."""
import json
import re
import unicodedata
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..audit import audit
from ..config import get_settings
from ..deps import Ctx, writer
from ..models import Company, Contact, Opportunity, Pipeline, Role, Stage, User
from ..services.access import ensure_pipeline_access
from ..services.companies import find_or_create_company, link_contact
from ..services.custom_fields import list_fields, validate_values, with_formulas
from ..services.ingest import (
    IngestError,
    find_contact,
    ingest_lead,
    normalize,
    normalize_phone,
)
from ..services.tabular import TabularError, read_table, write_csv, write_xlsx
from .opportunities import owners_map, scope_opportunities

router = APIRouter(tags=["Importação e exportação"])

# Campos de destino disponíveis na importação de contactos.
IMPORT_FIELDS = {
    "first_name": "Nome",
    "last_name": "Apelido",
    "full_name": "Nome completo",
    "email": "Email",
    "phone": "Telefone",
    "whatsapp": "WhatsApp",
    "company_name": "Empresa",
    "nif": "NIF",
    "website": "Website",
    "location": "Localização",
    "postal_code": "Código postal",
    "sector": "Setor de atividade",
    "service": "Serviço pretendido",
    "budget": "Orçamento",
    "value": "Valor da oportunidade",
    "message": "Mensagem",
    "notes": "Notas internas",
    "tags": "Tags (separadas por vírgulas)",
    "consent": "Consentimento de marketing",
    "source": "Origem",
    "campaign": "Campanha",
    "owner_email": "Email do comercial responsável",
    "utm_source": "utm_source",
    "utm_medium": "utm_medium",
    "utm_campaign": "utm_campaign",
    "utm_content": "utm_content",
    "utm_term": "utm_term",
    "gclid": "gclid",
    "fbclid": "fbclid",
}

# Sinónimos para sugerir o mapeamento automaticamente a partir dos cabeçalhos.
_HEADER_HINTS = {
    "first_name": ["nome", "primeiro nome", "first name", "firstname"],
    "last_name": ["apelido", "sobrenome", "ultimo nome", "last name", "lastname"],
    "full_name": ["nome completo", "full name", "name", "contacto"],
    "email": ["email", "e-mail", "correio eletronico", "mail"],
    "phone": ["telefone", "telemovel", "phone", "mobile", "tel", "contacto telefonico"],
    "whatsapp": ["whatsapp"],
    "company_name": ["empresa", "company", "organizacao", "entidade"],
    "nif": ["nif", "nipc", "vat", "contribuinte"],
    "website": ["website", "site", "url"],
    "location": ["localidade", "cidade", "localizacao", "city", "concelho"],
    "postal_code": ["codigo postal", "cp", "zip", "postal code"],
    "sector": ["setor", "sector", "atividade", "industria"],
    "service": ["servico", "interesse", "service"],
    "budget": ["orcamento", "budget"],
    "value": ["valor", "valor oportunidade", "value", "montante"],
    "message": ["mensagem", "message", "comentarios"],
    "notes": ["notas", "observacoes", "notes"],
    "tags": ["tags", "etiquetas"],
    "consent": ["consentimento", "rgpd", "consent", "aceita marketing"],
    "source": ["origem", "source", "fonte"],
    "campaign": ["campanha", "campaign"],
    "owner_email": ["comercial", "responsavel", "owner"],
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def suggest_mapping(headers: list[str], custom_fields) -> dict[str, str]:
    targets = {k: [_norm(k.replace("_", " ")), *(_norm(h) for h in hints)] for k, hints in _HEADER_HINTS.items()}
    for k in IMPORT_FIELDS:
        targets.setdefault(k, [_norm(k.replace("_", " "))])
    for f in custom_fields:
        if f.type != "formula":
            targets[f"custom:{f.key}"] = [_norm(f.label), _norm(f.key.replace("_", " "))]
    out, used = {}, set()
    for h in headers:
        nh = _norm(h)
        for target, names in targets.items():
            if target not in used and nh in names:
                out[h] = target
                used.add(target)
                break
    return out


async def _read_upload(file: UploadFile) -> tuple[list[str], list[list[str]]]:
    raw = await file.read(5 * 1024 * 1024 + 1)
    try:
        return read_table(file.filename or "", raw)
    except TabularError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/import/contacts/preview")
async def import_preview(file: UploadFile = File(...), ctx: Ctx = Depends(writer)):
    tenant_id = ctx.require_tenant()
    headers, rows = await _read_upload(file)
    fields = list_fields(ctx.db, tenant_id, "contact")
    return {
        "headers": headers,
        "rows": rows[:10],
        "total_rows": len(rows),
        "suggested_mapping": suggest_mapping(headers, fields),
        "targets": {**IMPORT_FIELDS, **{f"custom:{f.key}": f"{f.label} (personalizado)" for f in fields
                                        if f.type != "formula"}},
    }


def _apply_contact_fields(contact: Contact, row: dict, data: dict) -> None:
    for k in ("first_name", "last_name", "email", "phone"):
        if not getattr(contact, k) and data.get(k):
            setattr(contact, k, data[k])
    for k, limit in (("website", 300), ("location", 200), ("postal_code", 20), ("nif", 20), ("sector", 120)):
        if data.get(k) and not getattr(contact, k):
            setattr(contact, k, str(data[k])[:limit])
    if row.get("whatsapp") and not contact.whatsapp:
        contact.whatsapp = normalize_phone(row["whatsapp"])
    if row.get("notes") and not contact.notes:
        contact.notes = str(row["notes"])[:10000]
    if data.get("consent") is not None:
        contact.consent_marketing = data["consent"]
        contact.consent_at = func.now()


@router.post("/import/contacts")
async def import_contacts(
    file: UploadFile = File(...),
    mapping: str = Form(..., description='JSON {"Cabeçalho": "campo_destino"}'),
    pipeline_id: uuid.UUID | None = Form(default=None),
    stage_id: uuid.UUID | None = Form(default=None),
    tags: str = Form(default=""),
    dry_run: bool = Form(default=True),
    ctx: Ctx = Depends(writer),
):
    """Importa contactos. Com funil indicado cria também lead e oportunidade (sem duplicar oportunidades abertas).

    `dry_run=true` (predefinição) valida tudo e devolve o resultado sem gravar nada.
    """
    tenant_id = ctx.require_tenant()
    try:
        mapping_d = json.loads(mapping)
        assert isinstance(mapping_d, dict)
    except (ValueError, AssertionError):
        raise HTTPException(422, "Mapeamento inválido.") from None
    fields = list_fields(ctx.db, tenant_id, "contact")
    valid_targets = set(IMPORT_FIELDS) | {f"custom:{f.key}" for f in fields if f.type != "formula"}
    bad = [t for t in mapping_d.values() if t and t not in valid_targets]
    if bad:
        raise HTTPException(422, f"Campos de destino inválidos: {', '.join(bad)}")
    if not {"email", "phone", "full_name", "first_name"} & set(mapping_d.values()):
        raise HTTPException(422, "Mapeie pelo menos o email ou o telefone.")

    pipeline = stage = None
    if pipeline_id:
        pipeline = ensure_pipeline_access(ctx, ctx.db.get(Pipeline, pipeline_id))
        if pipeline.tenant_id != tenant_id:
            raise HTTPException(422, "Funil inválido.")
        stages = [s for s in pipeline.stages if not s.archived]
        stage = next((s for s in stages if s.id == stage_id), None) if stage_id else (stages[0] if stages else None)
        if not stage:
            raise HTTPException(422, "Fase inválida.")
    extra_tags = [t.strip()[:60] for t in tags.split(",") if t.strip()][:10]
    users = {u.email.lower(): u for u in ctx.db.scalars(select(User).where(User.tenant_id == tenant_id,
                                                                           User.is_active.is_(True)))}

    headers, rows = await _read_upload(file)
    idx = {h: i for i, h in enumerate(headers)}
    unknown = [h for h in mapping_d if h not in idx]
    if unknown:
        raise HTTPException(422, f"Colunas inexistentes no ficheiro: {', '.join(unknown)}")

    summary = {"total": len(rows), "created": 0, "updated": 0, "opportunities_created": 0, "errors": [],
               "warnings": []}
    outer = ctx.db.begin_nested()
    for n, r in enumerate(rows, start=2):  # linha 1 = cabeçalhos
        row = {t: r[idx[h]] for h, t in mapping_d.items() if t and r[idx[h]] not in ("", None)}
        if not row:
            continue
        custom_in = {k[7:]: v for k, v in row.items() if k.startswith("custom:")}
        payload = {k: v for k, v in row.items() if not k.startswith("custom:") and k in IMPORT_FIELDS}
        try:
            data = normalize(payload)
        except IngestError as e:
            summary["errors"].append({"row": n, "message": str(e)})
            continue
        if row.get("email") and not data.get("email"):
            summary["warnings"].append({"row": n, "message": f"Email inválido ignorado: {row['email']}"})
        owner = None
        if row.get("owner_email"):
            owner = users.get(str(row["owner_email"]).strip().lower())
            if not owner:
                summary["warnings"].append({"row": n, "message": f"Comercial não encontrado: {row['owner_email']}"})
        value = None
        if row.get("value"):
            try:
                value = Decimal(re.sub(r"[^\d.,-]", "", str(row["value"])).replace(",", "."))
            except InvalidOperation:
                summary["warnings"].append({"row": n, "message": f"Valor inválido ignorado: {row['value']}"})
        sp = ctx.db.begin_nested()
        try:
            if pipeline:
                res = ingest_lead(ctx.db, tenant_id=tenant_id, data=data, pipeline=pipeline, stage=stage,
                                  source=row.get("source") or "importacao", channel="importacao",
                                  owner_id=owner.id if owner else None, extra_tags=extra_tags,
                                  user_id=ctx.user.id)
                contact = ctx.db.get(Contact, res.contact_id)
                created = res.contact_created
                opp_created = res.opportunity_created
                if res.opportunity_created:
                    if value is not None and value >= 0:
                        ctx.db.get(Opportunity, res.opportunity_id).value = value
            else:
                opp_created = False
                contact = find_contact(ctx.db, tenant_id, data.get("email"), data.get("phone"))
                created = contact is None
                if created:
                    contact = Contact(tenant_id=tenant_id, first_name=data.get("first_name") or "",
                                      last_name=data.get("last_name") or "", email=data.get("email"),
                                      phone=data.get("phone"), first_source=row.get("source") or "importacao",
                                      last_source=row.get("source") or "importacao", tags=[], custom={})
                    ctx.db.add(contact)
                contact.tags = list(dict.fromkeys([*(contact.tags or []), *extra_tags, *(data.get("tags") or [])]))[:30]
                if data.get("company_name") and not contact.company_id:
                    link_contact(contact, find_or_create_company(ctx.db, tenant_id, data["company_name"]))
            _apply_contact_fields(contact, row, data)
            if custom_in:
                contact.custom = validate_values(fields, contact.custom, custom_in)
            ctx.db.flush()
            sp.commit()
            summary["created" if created else "updated"] += 1
            summary["opportunities_created"] += int(opp_created)
        except HTTPException as e:
            sp.rollback()
            detail = e.detail if isinstance(e.detail, str) else "; ".join(
                (e.detail.get("field_errors") or {}).values()) or e.detail.get("message", "Erro")
            summary["errors"].append({"row": n, "message": detail})
        except Exception as e:  # noqa: BLE001 - uma linha inválida não interrompe a importação
            sp.rollback()
            summary["errors"].append({"row": n, "message": f"Erro inesperado: {type(e).__name__}"})
    if dry_run:
        outer.rollback()
    else:
        outer.commit()
        audit(ctx.db, "contacts_imported", user_id=ctx.user.id, tenant_id=tenant_id, entity="import",
              data={k: (len(v) if isinstance(v, list) else v) for k, v in summary.items()}
              | {"file": (file.filename or "")[:120]})
    summary["dry_run"] = dry_run
    summary["errors"] = summary["errors"][:500]
    summary["warnings"] = summary["warnings"][:500]
    return summary


# ---------- Exportação ----------


def _fmt_dt(v) -> str:
    if not v:
        return ""
    tz = ZoneInfo(get_settings().timezone)
    return v.astimezone(tz).strftime("%d/%m/%Y %H:%M")


def _respond(headers: list[str], rows: list[list], fmt: str, name: str) -> Response:
    stamp = datetime.now(ZoneInfo(get_settings().timezone)).strftime("%Y%m%d-%H%M")
    if fmt == "xlsx":
        return Response(write_xlsx(headers, rows, name), headers={
            "Content-Disposition": f'attachment; filename="dx-crm-{name}-{stamp}.xlsx"'},
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return Response(write_csv(headers, rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="dx-crm-{name}-{stamp}.csv"'})


def _export_tenant(ctx: Ctx) -> uuid.UUID:
    return ctx.require_tenant()


@router.get("/export/contacts")
def export_contacts(
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    search: str | None = None,
    company_id: uuid.UUID | None = None,
    ctx: Ctx = Depends(writer),
):
    tenant_id = _export_tenant(ctx)
    q = select(Contact).where(Contact.tenant_id == tenant_id)
    if ctx.user.role == Role.sales:
        mine = scope_opportunities(ctx, select(Opportunity.contact_id))
        q = q.where(Contact.id.in_(mine))
    if company_id:
        q = q.where(Contact.company_id == company_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Contact.first_name.ilike(like), Contact.last_name.ilike(like), Contact.email.ilike(like),
                        Contact.phone.ilike(like), Contact.company_name.ilike(like)))
    fields = list_fields(ctx.db, tenant_id, "contact")
    headers = ["Nome", "Apelido", "Email", "Telefone", "WhatsApp", "Empresa", "NIF", "Website", "Localização",
               "Código postal", "Setor", "Tags", "Consentimento marketing", "Primeira origem", "Última origem",
               "Notas", "Criado em", "Demonstração", *[f.label for f in fields]]
    rows = []
    for c in ctx.db.scalars(q.order_by(Contact.created_at.desc()).limit(50000)):
        cv = with_formulas(fields, c.custom)
        rows.append([c.first_name, c.last_name, c.email, c.phone, c.whatsapp, c.company_name, c.nif, c.website,
                     c.location, c.postal_code, c.sector, c.tags or [],
                     "" if c.consent_marketing is None else c.consent_marketing, c.first_source, c.last_source,
                     c.notes, _fmt_dt(c.created_at), c.is_demo, *[cv.get(f.key) for f in fields]])
    audit(ctx.db, "contacts_exported", user_id=ctx.user.id, tenant_id=tenant_id, entity="export",
          data={"rows": len(rows), "format": format})
    return _respond(headers, rows, format, "contactos")


@router.get("/export/companies")
def export_companies(
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    search: str | None = None,
    ctx: Ctx = Depends(writer),
):
    tenant_id = _export_tenant(ctx)
    q = select(Company).where(Company.tenant_id == tenant_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Company.name.ilike(like), Company.nif.ilike(like), Company.email.ilike(like)))
    fields = list_fields(ctx.db, tenant_id, "company")
    owners = owners_map(ctx)
    counts = dict(ctx.db.execute(select(Contact.company_id, func.count()).where(Contact.tenant_id == tenant_id)
                                 .group_by(Contact.company_id)).all())
    headers = ["Nome", "NIF", "Website", "Email", "Telefone", "Setor", "Dimensão", "Localização", "Código postal",
               "Responsável", "Tags", "Contactos", "Notas", "Criada em", "Demonstração", *[f.label for f in fields]]
    rows = []
    for c in ctx.db.scalars(q.order_by(Company.name).limit(50000)):
        cv = with_formulas(fields, c.custom)
        rows.append([c.name, c.nif, c.website, c.email, c.phone, c.sector, c.size, c.location, c.postal_code,
                     owners.get(c.owner_id), c.tags or [], counts.get(c.id, 0), c.notes, _fmt_dt(c.created_at),
                     c.is_demo, *[cv.get(f.key) for f in fields]])
    audit(ctx.db, "companies_exported", user_id=ctx.user.id, tenant_id=tenant_id, entity="export",
          data={"rows": len(rows), "format": format})
    return _respond(headers, rows, format, "empresas")


@router.get("/export/opportunities")
def export_opportunities(
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    pipeline_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, pattern="^(open|won|lost)$"),
    ctx: Ctx = Depends(writer),
):
    tenant_id = _export_tenant(ctx)
    q = scope_opportunities(ctx, select(Opportunity).where(Opportunity.tenant_id == tenant_id))
    if pipeline_id:
        ensure_pipeline_access(ctx, ctx.db.get(Pipeline, pipeline_id))
        q = q.where(Opportunity.pipeline_id == pipeline_id)
    if status:
        q = q.where(Opportunity.status == status)
    q = q.options(selectinload(Opportunity.contact), selectinload(Opportunity.stage))
    fields = list_fields(ctx.db, tenant_id, "opportunity")
    owners = owners_map(ctx)
    pipelines = {p.id: p.name for p in ctx.db.scalars(select(Pipeline).where(Pipeline.tenant_id == tenant_id))}
    headers = ["Título", "Contacto", "Email", "Telefone", "Empresa", "Funil", "Fase", "Estado", "Valor (EUR)",
               "Probabilidade (%)", "Valor ponderado (EUR)", "Responsável", "Prioridade", "Lead Scoring", "Origem",
               "Campanha", "Tags", "Próxima ação", "Data próxima ação", "Fecho previsto", "Motivo de perda",
               "Criada em", "Fechada em", "Demonstração", *[f.label for f in fields]]
    status_pt = {"open": "Aberta", "won": "Ganha", "lost": "Perdida"}
    rows = []
    for o in ctx.db.scalars(q.order_by(Opportunity.created_at.desc()).limit(50000)):
        st: Stage = o.stage
        c = o.contact
        value = float(o.value or 0)
        cv = with_formulas([f for f in fields if f.pipeline_id in (None, o.pipeline_id)], o.custom,
                           {"value": value, "lead_score": o.lead_score})
        rows.append([o.title, c.full_name if c else "", c.email if c else "", c.phone if c else "",
                     c.company_name if c else "", pipelines.get(o.pipeline_id), st.name if st else "",
                     status_pt.get(o.status.value, o.status.value), value, st.probability if st else 0,
                     round(value * (st.probability if st else 0) / 100, 2), owners.get(o.owner_id), o.priority,
                     o.lead_score, o.source, o.campaign, o.tags or [], o.next_action, _fmt_dt(o.next_action_at),
                     o.expected_close_date.strftime("%d/%m/%Y") if o.expected_close_date else "", o.lost_reason,
                     _fmt_dt(o.created_at), _fmt_dt(o.closed_at), o.is_demo, *[cv.get(f.key) for f in fields]])
    audit(ctx.db, "opportunities_exported", user_id=ctx.user.id, tenant_id=tenant_id, entity="export",
          data={"rows": len(rows), "format": format})
    return _respond(headers, rows, format, "oportunidades")
