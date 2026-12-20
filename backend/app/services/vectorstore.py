"""Qdrant (API REST) para a base de conhecimento.

Cada ponto guarda `tenant_id` no payload e todas as pesquisas filtram por ele. Depois da pesquisa, os excertos são
lidos do PostgreSQL com RLS ativo (`knowledge.search`), pelo que uma falha no filtro nunca expõe outra empresa.
A coleção inclui o modelo e a dimensão no nome, para que mudar de modelo de embeddings não misture vetores.
"""
from __future__ import annotations

import re
import uuid

import httpx

from ..config import get_settings
from . import platform_http


class VectorError(Exception):
    pass


_ready: set[str] = set()


def collection(dim: int) -> str:
    s = get_settings()
    model = re.sub(r"[^a-z0-9]+", "_", s.ai_embed_model.lower()).strip("_")
    return f"{s.qdrant_collection}_{model}_{dim}"


def _req(method: str, path: str, body: dict | None = None, ok404: bool = False) -> dict | None:
    url = get_settings().qdrant_url.rstrip("/") + path
    transport = platform_http._transport  # noqa: SLF001
    try:
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=5.0), transport=transport, trust_env=False) as c:
            r = c.request(method, url, json=body)
    except httpx.HTTPError as e:
        raise VectorError(f"Não foi possível ligar ao Qdrant ({get_settings().qdrant_url}).") from e
    if r.status_code == 404 and ok404:
        return None
    if r.status_code >= 400:
        try:
            msg = (r.json().get("status") or {}).get("error")
        except (ValueError, AttributeError):
            msg = None
        raise VectorError(f"Qdrant: {msg or r.text[:200] or r.status_code}")
    return r.json() if r.content else {}


def ensure_collection(dim: int) -> str:
    name = collection(dim)
    if name in _ready:
        return name
    if _req("GET", f"/collections/{name}", ok404=True) is None:
        _req("PUT", f"/collections/{name}", {"vectors": {"size": dim, "distance": "Cosine"}})
        for f in ("tenant_id", "source_id"):
            _req("PUT", f"/collections/{name}/index?wait=true", {"field_name": f, "field_schema": "keyword"})
    _ready.add(name)
    return name


def upsert(dim: int, points: list[dict]) -> None:
    name = ensure_collection(dim)
    for i in range(0, len(points), 64):
        _req("PUT", f"/collections/{name}/points?wait=true", {"points": points[i: i + 64]})


def delete_source(source_id: uuid.UUID, dim: int | None = None) -> None:
    """Apaga os vetores de uma fonte em todas as coleções do modelo atual (ou só na da dimensão indicada)."""
    names = [collection(dim)] if dim else _model_collections()
    for name in names:
        _req("POST", f"/collections/{name}/points/delete?wait=true",
             {"filter": {"must": [{"key": "source_id", "match": {"value": str(source_id)}}]}}, ok404=True)


def _model_collections() -> list[str]:
    data = _req("GET", "/collections") or {}
    prefix = collection(0).rsplit("_", 1)[0] + "_"
    return [c["name"] for c in (data.get("result") or {}).get("collections", []) if c.get("name", "").startswith(prefix)]


def search(tenant_id: uuid.UUID, vector: list[float], limit: int = 5) -> list[dict]:
    name = collection(len(vector))
    data = _req("POST", f"/collections/{name}/points/search", {
        "vector": vector, "limit": limit, "with_payload": True,
        "filter": {"must": [{"key": "tenant_id", "match": {"value": str(tenant_id)}}]}}, ok404=True)
    if data is None:
        return []
    return [{"id": str(p["id"]), "score": float(p.get("score") or 0), "payload": p.get("payload") or {}}
            for p in data.get("result") or [] if (p.get("payload") or {}).get("tenant_id") == str(tenant_id)]


def healthy() -> bool:
    try:
        _req("GET", "/collections")
        return True
    except VectorError:
        return False
