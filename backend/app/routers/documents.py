"""Documentos anexados a contactos, empresas e oportunidades (e campos personalizados do tipo Ficheiros)."""
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_, select

from ..audit import activity, audit
from ..config import get_settings
from ..deps import ADMIN_ROLES, Ctx, get_ctx, writer
from ..models import Company, Document, Opportunity, User
from ..services import storage
from .leads import _get_contact
from .opportunities import get_opportunity, scope_opportunities

router = APIRouter(prefix="/documents", tags=["Documentos"])

CATEGORIES = ["Contrato", "Proposta", "Fatura", "Orçamento", "Briefing", "Identificação", "Outro"]


def doc_out(d: Document, users: dict) -> dict:
    return {"id": str(d.id), "filename": d.filename, "content_type": d.content_type, "size": d.size,
            "category": d.category, "contact_id": str(d.contact_id) if d.contact_id else None,
            "company_id": str(d.company_id) if d.company_id else None,
            "opportunity_id": str(d.opportunity_id) if d.opportunity_id else None,
            "uploaded_by": str(d.uploaded_by) if d.uploaded_by else None,
            "uploaded_by_name": users.get(d.uploaded_by), "is_demo": d.is_demo,
            "created_at": d.created_at.isoformat() if d.created_at else None}


def _users(ctx: Ctx) -> dict:
    return {u.id: u.name for u in ctx.db.scalars(select(User)).all()}


def _company(ctx: Ctx, cid: uuid.UUID) -> Company:
    c = ctx.db.get(Company, cid)
    if not c or (ctx.active_tenant_id and c.tenant_id != ctx.active_tenant_id):
        raise HTTPException(404, "Empresa não encontrada.")
    return c


def visible_documents(ctx: Ctx, q):
    if ctx.active_tenant_id:
        q = q.where(Document.tenant_id == ctx.active_tenant_id)
    from ..models import Role
    if ctx.user.role == Role.sales:
        opp_ids = scope_opportunities(ctx, select(Opportunity.id))
        contact_ids = scope_opportunities(ctx, select(Opportunity.contact_id))
        q = q.where(or_(Document.opportunity_id.in_(opp_ids),
                        Document.contact_id.in_(contact_ids) & Document.opportunity_id.is_(None),
                        Document.uploaded_by == ctx.user.id))
    return q


def get_document(ctx: Ctx, did: uuid.UUID) -> Document:
    d = ctx.db.scalar(visible_documents(ctx, select(Document).where(Document.id == did)))
    if not d:
        raise HTTPException(404, "Documento não encontrado.")
    return d


@router.get("/categories")
def categories(ctx: Ctx = Depends(get_ctx)):  # noqa: ARG001
    return {"categories": CATEGORIES, "max_mb": get_settings().max_upload_mb,
            "extensions": sorted(storage.ALLOWED)}


@router.get("")
def list_documents(contact_id: uuid.UUID | None = None, company_id: uuid.UUID | None = None,
                   opportunity_id: uuid.UUID | None = None, ids: str | None = Query(default=None),
                   ctx: Ctx = Depends(get_ctx)):
    q = visible_documents(ctx, select(Document)).order_by(Document.created_at.desc()).limit(300)
    if contact_id:
        c = _get_contact(ctx, contact_id)
        opp_ids = select(Opportunity.id).where(Opportunity.contact_id == c.id)
        q = q.where(or_(Document.contact_id == c.id, Document.opportunity_id.in_(opp_ids)))
    if company_id:
        q = q.where(Document.company_id == _company(ctx, company_id).id)
    if opportunity_id:
        q = q.where(Document.opportunity_id == get_opportunity(ctx, opportunity_id).id)
    if ids:
        try:
            wanted = [uuid.UUID(x) for x in ids.split(",") if x.strip()][:50]
        except ValueError:
            raise HTTPException(422, "Identificadores inválidos.") from None
        q = q.where(Document.id.in_(wanted))
    users = _users(ctx)
    return [doc_out(d, users) for d in ctx.db.scalars(q).all()]


@router.post("", status_code=201)
async def upload(file: UploadFile = File(...), contact_id: uuid.UUID | None = Form(default=None),
                 company_id: uuid.UUID | None = Form(default=None),
                 opportunity_id: uuid.UUID | None = Form(default=None), category: str | None = Form(default=None),
                 ctx: Ctx = Depends(writer)):
    if not any((contact_id, company_id, opportunity_id)):
        raise HTTPException(422, "Associe o documento a um contacto, empresa ou oportunidade.")
    if category and category not in CATEGORIES:
        raise HTTPException(422, "Categoria inválida.")
    contact = _get_contact(ctx, contact_id) if contact_id else None
    opp = get_opportunity(ctx, opportunity_id) if opportunity_id else None
    company = _company(ctx, company_id) if company_id else None
    if opp and contact and opp.contact_id != contact.id:
        raise HTTPException(422, "A oportunidade não pertence a este contacto.")
    owner = contact or opp or company
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    try:
        name, ctype = storage.validate(file.filename or "ficheiro", data)
    except storage.StorageError as e:
        raise HTTPException(422, str(e)) from None
    key, digest = storage.save(owner.tenant_id, data)
    d = Document(tenant_id=owner.tenant_id, contact_id=contact.id if contact else (opp.contact_id if opp else None),
                 company_id=company.id if company else None, opportunity_id=opp.id if opp else None, filename=name,
                 content_type=ctype, size=len(data), sha256=digest, storage_key=key, category=category,
                 uploaded_by=ctx.user.id, is_demo=owner.is_demo)
    ctx.db.add(d)
    ctx.db.flush()
    if d.contact_id or d.opportunity_id:
        activity(ctx.db, "document_added", tenant_id=d.tenant_id, contact_id=d.contact_id,
                 opportunity_id=d.opportunity_id, user_id=ctx.user.id,
                 data={"document_id": str(d.id), "filename": name, "category": category}, is_demo=d.is_demo)
    audit(ctx.db, "document_uploaded", user_id=ctx.user.id, tenant_id=d.tenant_id, entity="document",
          entity_id=d.id, data={"filename": name, "size": d.size})
    return doc_out(d, _users(ctx))


@router.get("/{did}/download")
def download(did: uuid.UUID, inline: bool = False, ctx: Ctx = Depends(get_ctx)):
    d = get_document(ctx, did)
    try:
        path = storage.path_for(d.storage_key)
    except storage.StorageError:
        raise HTTPException(404, "Ficheiro indisponível.") from None
    if not path.exists():
        raise HTTPException(404, "O ficheiro não foi encontrado no armazenamento.")
    audit(ctx.db, "document_downloaded", user_id=ctx.user.id, tenant_id=d.tenant_id, entity="document", entity_id=d.id)
    # Só PDF e imagens podem abrir no browser; tudo o resto é sempre descarregado.
    can_inline = inline and d.content_type in ("application/pdf", "image/png", "image/jpeg", "image/webp")
    disp = "inline" if can_inline else "attachment"
    ascii_name = d.filename.encode("ascii", "ignore").decode() or "ficheiro"
    return FileResponse(path, media_type=d.content_type, headers={
        "Content-Disposition": f'{disp}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(d.filename)}',
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/{did}")
def delete_document(did: uuid.UUID, ctx: Ctx = Depends(writer)):
    d = get_document(ctx, did)
    if ctx.user.role not in ADMIN_ROLES and d.uploaded_by != ctx.user.id:
        raise HTTPException(403, "Só pode eliminar documentos que carregou.")
    key = d.storage_key
    if d.contact_id or d.opportunity_id:
        activity(ctx.db, "document_deleted", tenant_id=d.tenant_id, contact_id=d.contact_id,
                 opportunity_id=d.opportunity_id, user_id=ctx.user.id, data={"filename": d.filename},
                 is_demo=d.is_demo)
    audit(ctx.db, "document_deleted", user_id=ctx.user.id, tenant_id=d.tenant_id, entity="document", entity_id=d.id,
          data={"filename": d.filename})
    ctx.db.delete(d)
    ctx.db.flush()
    storage.delete(key)
    return {"ok": True}
