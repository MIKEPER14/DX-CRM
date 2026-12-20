"""Base de conhecimento (RAG) por empresa: textos e documentos indexados localmente (Ollama + Qdrant)."""
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import ratelimit
from ..audit import audit
from ..deps import Ctx, admin, get_ctx
from ..models import KnowledgeChunk, KnowledgeSource, Tenant
from ..services import knowledge as kb
from ..services import llm, vectorstore

router = APIRouter(prefix="/knowledge", tags=["Base de conhecimento"])


def _out(s: KnowledgeSource) -> dict:
    return {"id": str(s.id), "title": s.title, "kind": s.kind, "filename": s.filename, "status": s.status,
            "error": s.error, "chunk_count": s.chunk_count, "characters": len(s.text or ""),
            "embed_model": s.embed_model, "created_at": s.created_at.isoformat() if s.created_at else None,
            "indexed_at": s.indexed_at.isoformat() if s.indexed_at else None, "is_demo": s.is_demo}


def _get(ctx: Ctx, sid: uuid.UUID) -> KnowledgeSource:
    s = ctx.db.get(KnowledgeSource, sid)
    if not s or s.tenant_id != ctx.require_tenant():
        raise HTTPException(404, "Documento não encontrado.")
    return s


def _demo(ctx: Ctx, tid) -> bool:
    t = ctx.db.get(Tenant, tid)
    return bool(t and t.is_demo)


@router.get("")
def list_sources(ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    rows = ctx.db.scalars(select(KnowledgeSource).where(KnowledgeSource.tenant_id == tid)
                          .order_by(KnowledgeSource.created_at.desc())).all()
    return [_out(s) for s in rows]


class TextIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    text: str = Field(min_length=10, max_length=kb.MAX_TEXT)


@router.post("/text", status_code=201)
def add_text(body: TextIn, ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    try:
        s = kb.create_text(ctx.db, tid, body.title, body.text, ctx.user.id, _demo(ctx, tid))
    except kb.KnowledgeError as e:
        raise HTTPException(422, str(e)) from e
    audit(ctx.db, "knowledge_added", user_id=ctx.user.id, tenant_id=tid, entity="knowledge_source", entity_id=s.id,
          data={"title": s.title})
    return _out(s)


@router.post("/upload", status_code=201)
async def upload(file: UploadFile = File(...), title: str | None = Form(default=None), ctx: Ctx = Depends(admin)):
    tid = ctx.require_tenant()
    data = await file.read(15 * 1024 * 1024 + 1)
    try:
        s = kb.create_file(ctx.db, tid, title, file.filename or "documento.txt", data, ctx.user.id, _demo(ctx, tid))
    except kb.KnowledgeError as e:
        raise HTTPException(422, str(e)) from e
    audit(ctx.db, "knowledge_added", user_id=ctx.user.id, tenant_id=tid, entity="knowledge_source", entity_id=s.id,
          data={"title": s.title, "filename": s.filename})
    return _out(s)


@router.get("/{sid}")
def get_source(sid: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    s = _get(ctx, sid)
    chunks = ctx.db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.source_id == s.id)
                            .order_by(KnowledgeChunk.idx).limit(50)).all()
    return {**_out(s), "preview": (s.text or "")[:3000],
            "chunks": [{"idx": c.idx, "text": c.text} for c in chunks]}


@router.post("/{sid}/reindex")
def reindex(sid: uuid.UUID, ctx: Ctx = Depends(admin)):
    s = _get(ctx, sid)
    s.status, s.error = "pending", None
    return _out(s)


@router.delete("/{sid}")
def delete_source(sid: uuid.UUID, ctx: Ctx = Depends(admin)):
    s = _get(ctx, sid)
    title = s.title
    try:
        kb.remove(ctx.db, s)
    except vectorstore.VectorError as e:
        raise HTTPException(503, f"Não foi possível apagar os vetores: {e}") from e
    audit(ctx.db, "knowledge_deleted", user_id=ctx.user.id, tenant_id=ctx.active_tenant_id, entity="knowledge_source",
          entity_id=sid, data={"title": title})
    return {"ok": True}


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    limit: int = Field(5, ge=1, le=10)


@router.post("/search")
def search(body: SearchIn, ctx: Ctx = Depends(get_ctx)):
    tid = ctx.require_tenant()
    if not ratelimit.hit(f"kb:{ctx.user.id}", 30, 60):
        raise HTTPException(429, "Demasiadas pesquisas num minuto.")
    try:
        return {"results": kb.search(ctx.db, tid, body.query, body.limit)}
    except llm.AiUnavailable as e:
        raise HTTPException(503, str(e)) from e
    except vectorstore.VectorError as e:
        raise HTTPException(503, str(e)) from e
