"""Cliente HTTP comum para as APIs oficiais (Google, Meta, Microsoft).

Os testes substituem o transporte por um simulador (`set_transport`), para que nenhum teste fale com as plataformas.
"""
from __future__ import annotations

import httpx

_transport: httpx.BaseTransport | None = None
TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class PlatformError(Exception):
    """Erro devolvido por uma plataforma, com uma mensagem legível em português."""

    def __init__(self, message: str, status: int | None = None, auth: bool = False):
        super().__init__(message)
        self.status = status
        self.auth = auth  # True quando a autorização expirou ou foi retirada (é preciso voltar a ligar)


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


def client() -> httpx.Client:
    # Com o simulador dos testes, ignorar proxies do ambiente (senão o httpx encaminhava para a rede real).
    return httpx.Client(timeout=TIMEOUT, transport=_transport, trust_env=_transport is None,
                        headers={"User-Agent": "DX-CRM/0.5"})


def _message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:300] or f"HTTP {resp.status_code}"
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        msg = err.get("message") or err.get("status") or ""
        details = err.get("details") or []
        # Google Ads: a mensagem útil vem dentro de details[].errors[].message
        for d in details if isinstance(details, list) else []:
            for e in (d.get("errors") or []) if isinstance(d, dict) else []:
                if e.get("message"):
                    msg = f"{msg} — {e['message']}" if msg else e["message"]
                    break
        return str(msg)[:400] or f"HTTP {resp.status_code}"
    if isinstance(err, str):
        return (data.get("error_description") or err)[:400]
    return f"HTTP {resp.status_code}"


def check(resp: httpx.Response) -> dict:
    if resp.status_code >= 400:
        auth = resp.status_code == 401 or (resp.status_code == 400 and "invalid_grant" in resp.text)
        raise PlatformError(_message(resp), resp.status_code, auth=auth)
    if not resp.content:
        return {}
    try:
        return resp.json()
    except ValueError as e:
        raise PlatformError("Resposta inválida da plataforma.", resp.status_code) from e


def request(method: str, url: str, **kw) -> dict:
    try:
        with client() as c:
            return check(c.request(method, url, **kw))
    except httpx.HTTPError as e:
        raise PlatformError(f"Sem ligação à plataforma ({e.__class__.__name__}).") from e


def request_bytes(method: str, url: str, max_bytes: int, **kw) -> tuple[bytes, str]:
    """Descarrega um ficheiro (ex.: multimédia recebida no WhatsApp). Devolve (conteúdo, content-type)."""
    try:
        with client() as c:
            resp = c.request(method, url, **kw)
    except httpx.HTTPError as e:
        raise PlatformError(f"Sem ligação à plataforma ({e.__class__.__name__}).") from e
    if resp.status_code >= 400:
        check(resp)
    if len(resp.content) > max_bytes:
        raise PlatformError("Ficheiro demasiado grande.")
    return resp.content, resp.headers.get("content-type", "application/octet-stream")
