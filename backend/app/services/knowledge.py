"""Base de conhecimento por empresa (RAG): textos e documentos divididos em excertos, vetores no Qdrant.

Fluxo: criar fonte (estado `pending`) → o worker indexa (`index_pending`) → pesquisa por semelhança filtrada pela
empresa. O texto dos excertos vive no PostgreSQL (com RLS); o Qdrant só guarda vetores e identificadores.
"""
from __future__ import annotations

import io
import logging
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import new_session, set_rls
from ..models import KnowledgeChunk, KnowledgeSource
from . import llm, storage, vectorstore
from .modules import tenant_has

log = logging.getLogger("dxcrm.knowledge")

MAX_TEXT = 400_000  # caracteres por fonte
CHUNK = 900
OVERLAP = 150
TEXT_EXT = {"txt", "md", "csv"}
FILE_EXT = TEXT_EXT | {"pdf", "docx"}


class KnowledgeError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in FILE_EXT:
        raise KnowledgeError("Formato não suportado. Use PDF, DOCX, TXT, MD ou CSV.")
    if ext in TEXT_EXT:
        if b"\x00" in data[:4096]:
            raise KnowledgeError("O ficheiro não parece ser de texto.")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
    elif ext == "pdf":
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join((p.extract_text() or "") for p in reader.pages[:500])
        except (PdfReadError, ValueError, KeyError) as e:
            raise KnowledgeError("Não foi possível ler o PDF.") from e
    else:
        import docx

        try:
            d = docx.Document(io.BytesIO(data))
        except Exception as e:  # noqa: BLE001 — ficheiro corrompido
            raise KnowledgeError("Não foi possível ler o documento Word.") from e
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        text = "\n".join(parts)
    text = re.sub(r"[ \t]+", " ", text.replace("\r", "")).strip()
    if not text:
        raise KnowledgeError("O documento não tem texto extraível (PDF digitalizado como imagem?).")
    return text[:MAX_TEXT]


def chunk_text(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    cur = ""
    for p in paras:
        while len(p) > size:  # parágrafo enorme: cortar por frases/tamanho
            cut = p.rfind(". ", 0, size)
            cut = cut + 1 if cut > size // 2 else size
            pieces = p[:cut].strip()
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(pieces)
            p = p[max(0, cut - overlap):].strip()
        if len(cur) + len(p) + 2 > size and cur:
            chunks.append(cur)
            cur = (cur[-overlap:] + "\n\n" if overlap else "") + p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return [c for c in chunks if c.strip()]


def create_text(db: Session, tenant_id: uuid.UUID, title: str, text: str, user_id, is_demo: bool) -> KnowledgeSource:
    text = (text or "").strip()
    if not text:
        raise KnowledgeError("Escreva o conteúdo.")
    src = KnowledgeSource(tenant_id=tenant_id, title=title.strip()[:200], kind="text", text=text[:MAX_TEXT],
                          created_by=user_id, is_demo=is_demo)
    db.add(src)
    db.flush()
    return src


def create_file(db: Session, tenant_id: uuid.UUID, title: str | None, filename: str, data: bytes, user_id,
                is_demo: bool) -> KnowledgeSource:
    name = storage.safe_filename(filename)
    if len(data) > 15 * 1024 * 1024:
        raise KnowledgeError("Ficheiro demasiado grande (máximo 15 MB).")
    text = extract_text(name, data)
    ext = name.rsplit(".", 1)[-1].lower()
    if ext in ("pdf", "docx", "txt", "csv"):
        try:
            storage.validate(name, data)
        except storage.StorageError as e:
            raise KnowledgeError(str(e)) from e
    key, _ = storage.save(tenant_id, data)
    src = KnowledgeSource(tenant_id=tenant_id, title=(title or name).strip()[:200], kind="file", filename=name,
                          storage_key=key, text=text, created_by=user_id, is_demo=is_demo)
    db.add(src)
    db.flush()
    return src


def index_source(db: Session, src: KnowledgeSource) -> int:
    """Divide, calcula os vetores e guarda. Lança llm.AiUnavailable / vectorstore.VectorError."""
    llm.ensure_allowed(db, src.tenant_id)
    parts = chunk_text(src.text)
    if not parts:
        raise KnowledgeError("Sem texto para indexar.")
    vectors: list[list[float]] = []
    for i in range(0, len(parts), 16):
        vectors.extend(llm.embed([f"{src.title}\n{p}" for p in parts[i: i + 16]]))
    dim = len(vectors[0])
    vectorstore.delete_source(src.id)
    db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.source_id == src.id))
    rows = [KnowledgeChunk(id=uuid.uuid4(), tenant_id=src.tenant_id, source_id=src.id, idx=i, text=p)
            for i, p in enumerate(parts)]
    db.add_all(rows)
    db.flush()
    vectorstore.upsert(dim, [{"id": str(r.id), "vector": v,
                              "payload": {"tenant_id": str(src.tenant_id), "source_id": str(src.id), "idx": r.idx}}
                             for r, v in zip(rows, vectors)])
    src.status, src.error, src.chunk_count = "indexed", None, len(rows)
    src.embed_model, src.indexed_at = llm.embed_model(), datetime.now(UTC)
    return len(rows)


def index_pending(limit: int = 5) -> int:
    """Worker: indexa fontes pendentes (uma transação por fonte, RLS da empresa dona)."""
    db = new_session()
    done = 0
    try:
        with db.begin():
            set_rls(db, bypass=True)
            ids = db.scalars(select(KnowledgeSource.id).where(KnowledgeSource.status == "pending")
                             .order_by(KnowledgeSource.created_at).limit(limit)).all()
        for sid in ids:
            with db.begin():
                set_rls(db, bypass=True)
                src = db.get(KnowledgeSource, sid, with_for_update={"skip_locked": True})
                if not src or src.status != "pending":
                    continue
                set_rls(db, tenant_ids=[src.tenant_id])
                if not tenant_has(db, src.tenant_id, "ia"):
                    src.status, src.error = "error", "Módulo de IA não contratado."
                    continue
                try:
                    with db.begin_nested():
                        index_source(db, src)
                    done += 1
                except (llm.AiUnavailable, vectorstore.VectorError, KnowledgeError) as e:
                    src.status, src.error = "error", str(e)[:500]
                except Exception as e:  # noqa: BLE001
                    log.exception("Falha ao indexar %s", sid)
                    src.status, src.error = "error", f"Erro inesperado ({e.__class__.__name__})."
    finally:
        db.close()
    return done


def remove(db: Session, src: KnowledgeSource) -> None:
    try:
        vectorstore.delete_source(src.id)
    except vectorstore.VectorError:
        if src.status == "indexed":
            raise
    if src.storage_key:
        storage.delete(src.storage_key)
    db.delete(src)


def search(db: Session, tenant_id: uuid.UUID, query: str, limit: int = 5) -> list[dict]:
    """Pesquisa semântica na base de conhecimento da empresa. Os textos vêm do PostgreSQL com RLS."""
    query = (query or "").strip()[:1000]
    if not query:
        return []
    llm.ensure_allowed(db, tenant_id)
    vec = llm.embed([query])[0]
    hits = vectorstore.search(tenant_id, vec, limit)
    if not hits:
        return []
    ids = [uuid.UUID(h["id"]) for h in hits]
    rows = {c.id: (c, s) for c, s in db.execute(
        select(KnowledgeChunk, KnowledgeSource).join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
        .where(KnowledgeChunk.id.in_(ids), KnowledgeChunk.tenant_id == tenant_id)).all()}
    out = []
    for h in hits:
        cs = rows.get(uuid.UUID(h["id"]))
        if not cs:
            continue
        c, s = cs
        out.append({"source_id": str(s.id), "title": s.title, "text": c.text, "score": round(h["score"], 3),
                    "chunk": c.idx})
    return out
