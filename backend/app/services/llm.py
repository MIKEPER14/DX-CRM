"""Cliente dos modelos de linguagem: Ollama local por omissão, API compatível com OpenAI como opção.

Regras:
- Por omissão tudo corre no computador da Digital Xperience (Ollama). Nenhum serviço pago é obrigatório.
- Com `AI_PROVIDER=openai` os dados saem do computador: só é permitido nas empresas que o autorizem
  explicitamente (`AiSettings.allow_external`).
- O modelo nunca recebe acesso à base de dados: só texto e os resultados das ferramentas validadas no backend.
- Os testes substituem o transporte HTTP (`platform_http.set_transport`), como nas restantes integrações.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AiSettings
from . import platform_http


class AiUnavailable(Exception):
    """A IA não pode ser usada (desligada, modelo em falta ou servidor parado). Mensagem legível em português."""


@dataclass
class ChatResult:
    content: str
    tool_calls: list[dict] = field(default_factory=list)  # [{"id", "name", "arguments": dict}]
    model: str = ""
    duration_ms: int = 0


def external() -> bool:
    return get_settings().ai_provider == "openai"


def chat_model() -> str:
    return get_settings().ai_chat_model


def embed_model() -> str:
    return get_settings().ai_embed_model


def tenant_settings(db: Session, tenant_id: uuid.UUID) -> AiSettings:
    st = db.get(AiSettings, tenant_id)
    return st or AiSettings(tenant_id=tenant_id, enabled=True, allow_external=False, scoring={})


def ensure_allowed(db: Session, tenant_id: uuid.UUID | None) -> None:
    """Confirma que a empresa pode usar a IA com o fornecedor configurado."""
    if tenant_id is None:
        return
    st = tenant_settings(db, tenant_id)
    if not st.enabled:
        raise AiUnavailable("A Inteligência Artificial está desativada para esta empresa (Configuração da IA).")
    if external() and not st.allow_external:
        raise AiUnavailable("Esta empresa não autorizou o envio de dados para um fornecedor de IA externo. "
                            "Use o Ollama local ou autorize em Configuração da IA.")


def _client() -> httpx.Client:
    s = get_settings()
    transport = platform_http._transport  # noqa: SLF001 — simulador dos testes
    return httpx.Client(timeout=httpx.Timeout(float(s.ai_timeout_seconds), connect=5.0), transport=transport,
                        trust_env=external() and transport is None, headers={"User-Agent": "DX-CRM/0.9"})


def _base() -> str:
    s = get_settings()
    return (s.ai_external_base_url if external() else s.ollama_url).rstrip("/")


def _headers() -> dict:
    key = get_settings().ai_external_api_key
    return {"Authorization": f"Bearer {key}"} if external() and key else {}


def _post(path: str, body: dict) -> dict:
    url = _base() + path
    if not _base():
        raise AiUnavailable("Fornecedor de IA externo sem endereço (AI_EXTERNAL_BASE_URL).")
    try:
        with _client() as c:
            r = c.post(url, json=body, headers=_headers())
    except httpx.TimeoutException as e:
        raise AiUnavailable("O modelo de IA demorou demasiado a responder. Tente de novo ou use um modelo mais "
                            "pequeno.") from e
    except httpx.HTTPError as e:
        raise AiUnavailable("Não foi possível ligar ao servidor de IA "
                            f"({'fornecedor externo' if external() else 'Ollama'}). Confirme que está a correr.") from e
    if r.status_code == 404 and not external():
        raise AiUnavailable(f"Modelo não instalado no Ollama. Execute: ollama pull {body.get('model')}")
    if r.status_code >= 400:
        try:
            msg = r.json().get("error")
            msg = msg.get("message") if isinstance(msg, dict) else msg
        except ValueError:
            msg = r.text[:200]
        raise AiUnavailable(f"O servidor de IA devolveu um erro: {str(msg or r.status_code)[:300]}")
    try:
        return r.json()
    except ValueError as e:
        raise AiUnavailable("Resposta inválida do servidor de IA.") from e


_THINK = re.compile(r"<think>.*?</think>", re.S)


def clean(text: str | None) -> str:
    return _THINK.sub("", text or "").strip()


# ---------------------------------------------------------------- Conversa


def _to_ollama(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_name": m.get("name"), "content": m["content"]})
        elif m.get("tool_calls"):
            out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": [
                {"type": "function", "function": {"name": t["name"], "arguments": t["arguments"]}}
                for t in m["tool_calls"]]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _to_openai(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m.get("tool_call_id"), "content": m["content"]})
        elif m.get("tool_calls"):
            out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": [
                {"id": t["id"], "type": "function",
                 "function": {"name": t["name"], "arguments": json.dumps(t["arguments"], ensure_ascii=False)}}
                for t in m["tool_calls"]]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _args(v) -> dict:
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            d = json.loads(v or "{}")
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}
    return {}


def chat(messages: list[dict], tools: list[dict] | None = None, *, temperature: float = 0.2,
         json_mode: bool = False) -> ChatResult:
    """Uma volta de conversa. `tools` no formato JSON Schema (type=function)."""
    s = get_settings()
    t0 = time.monotonic()
    if external():
        body: dict = {"model": s.ai_chat_model, "messages": _to_openai(messages), "temperature": temperature}
        if tools:
            body["tools"] = tools
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = _post("/chat/completions", body)
        msg = ((data.get("choices") or [{}])[0]).get("message") or {}
        calls = [{"id": c.get("id") or uuid.uuid4().hex, "name": (c.get("function") or {}).get("name", ""),
                  "arguments": _args((c.get("function") or {}).get("arguments"))} for c in msg.get("tool_calls") or []]
        content = msg.get("content") or ""
    else:
        body = {"model": s.ai_chat_model, "messages": _to_ollama(messages), "stream": False,
                "options": {"temperature": temperature, "num_ctx": 8192}}
        if tools:
            body["tools"] = tools
        if json_mode:
            body["format"] = "json"
        if s.ai_think in ("true", "false"):
            body["think"] = s.ai_think == "true"
        data = _post("/api/chat", body)
        msg = data.get("message") or {}
        calls = [{"id": uuid.uuid4().hex, "name": (c.get("function") or {}).get("name", ""),
                  "arguments": _args((c.get("function") or {}).get("arguments"))} for c in msg.get("tool_calls") or []]
        content = msg.get("content") or ""
    return ChatResult(content=clean(content), tool_calls=calls, model=s.ai_chat_model,
                      duration_ms=int((time.monotonic() - t0) * 1000))


def complete(system: str, user: str, *, temperature: float = 0.3) -> ChatResult:
    return chat([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=temperature)


def complete_json(system: str, user: str) -> tuple[dict, ChatResult]:
    """Pede uma resposta em JSON. Devolve ({} se não for JSON válido, resultado)."""
    res = chat([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=0.2,
               json_mode=True)
    text = res.content
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m.group(0) if m else text)
    except ValueError:
        data = {}
    return (data if isinstance(data, dict) else {}), res


# ---------------------------------------------------------------- Embeddings


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    s = get_settings()
    if external():
        data = _post("/embeddings", {"model": s.ai_embed_model, "input": texts})
        vecs = [d.get("embedding") for d in sorted(data.get("data") or [], key=lambda d: d.get("index", 0))]
    else:
        data = _post("/api/embed", {"model": s.ai_embed_model, "input": texts})
        vecs = data.get("embeddings") or []
    if len(vecs) != len(texts) or not all(isinstance(v, list) and v for v in vecs):
        raise AiUnavailable("O modelo de embeddings não devolveu vetores válidos.")
    return vecs


# ---------------------------------------------------------------- Estado


def status() -> dict:
    """Estado do servidor de IA e dos modelos configurados (sem segredos)."""
    s = get_settings()
    out = {"provider": "openai" if external() else "ollama", "chat_model": s.ai_chat_model,
           "embed_model": s.ai_embed_model, "reachable": False, "chat_ready": False, "embed_ready": False,
           "models": [], "error": None, "external": external()}
    if external():
        out["reachable"] = bool(s.ai_external_base_url and s.ai_external_api_key)
        out["chat_ready"] = out["embed_ready"] = out["reachable"]
        if not out["reachable"]:
            out["error"] = "Defina AI_EXTERNAL_BASE_URL e AI_EXTERNAL_API_KEY no .env."
        return out
    try:
        with _client() as c:
            r = c.get(s.ollama_url.rstrip("/") + "/api/tags", timeout=5.0)
        r.raise_for_status()
        names = [m.get("name") or m.get("model") or "" for m in (r.json().get("models") or [])]
    except (httpx.HTTPError, ValueError):
        out["error"] = f"Ollama não responde em {s.ollama_url}."
        return out

    def has(model: str) -> bool:
        base = model if ":" in model else f"{model}:latest"
        return model in names or base in names

    out.update(reachable=True, models=names, chat_ready=has(s.ai_chat_model), embed_ready=has(s.ai_embed_model))
    missing = [m for m, ok in ((s.ai_chat_model, out["chat_ready"]), (s.ai_embed_model, out["embed_ready"])) if not ok]
    if missing:
        out["error"] = "Modelos em falta: " + ", ".join(missing) + ". Execute: " + \
            " && ".join(f"ollama pull {m}" for m in missing)
    return out
