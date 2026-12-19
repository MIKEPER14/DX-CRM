"""Campos personalizados: definição, validação de valores e fórmulas controladas.

Os valores ficam na coluna JSONB `custom` de contactos, empresas e oportunidades, indexados pela `key` do campo.
As fórmulas nunca usam `eval`: são analisadas com `ast` e só aceitam números, referências a campos numéricos,
as quatro operações, parênteses e sinal negativo.
"""
import ast
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CustomField

ENTITIES = {"contact": "Contactos", "company": "Empresas", "opportunity": "Oportunidades"}

FIELD_TYPES = {
    "text": "Texto",
    "textarea": "Texto longo",
    "number": "Número",
    "currency": "Moeda (EUR)",
    "date": "Data",
    "select": "Lista",
    "multiselect": "Seleção múltipla",
    "checkbox": "Checkbox",
    "url": "URL",
    "file": "Ficheiros",
    "formula": "Fórmula",
}

MAX_FILES_PER_FIELD = 10

NUMERIC_TYPES = {"number", "currency"}

# Campos nativos numéricos que as fórmulas podem usar, por entidade.
BUILTIN_NUMERIC = {
    "opportunity": {"value": "Valor potencial", "lead_score": "Lead Scoring"},
    "contact": {},
    "company": {},
}

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
URL_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)

_ALLOWED_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.USub,
    ast.UAdd,
    ast.Constant,
    ast.Name,
    ast.Load,
)


def slugify_key(label: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if not s or not s[0].isalpha():
        s = "campo_" + s
    return s[:60]


def parse_formula(formula: str, allowed_names: set[str]) -> ast.Expression:
    """Valida a fórmula. Levanta ValueError com mensagem em português."""
    if not formula or len(formula) > 500:
        raise ValueError("A fórmula é obrigatória e tem no máximo 500 caracteres.")
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError:
        raise ValueError("Fórmula inválida: verifique os parênteses e operadores.") from None
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ValueError("Só são permitidos números, campos numéricos e as operações + - * / ( ).")
        if isinstance(node, ast.Constant) and not isinstance(node.value, int | float):
            raise ValueError("Só são permitidos valores numéricos.")
        if isinstance(node, ast.Name) and node.id not in allowed_names:
            raise ValueError(f"Campo desconhecido ou não numérico na fórmula: {node.id}")
    return tree


def formula_names(formula: str) -> set[str]:
    try:
        return {n.id for n in ast.walk(ast.parse(formula, mode="eval")) if isinstance(n, ast.Name)}
    except SyntaxError:
        return set()


def _eval(node, values: dict) -> float | None:
    if isinstance(node, ast.Expression):
        return _eval(node.body, values)
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        v = values.get(node.id)
        return None if v is None else float(v)
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, values)
        if v is None:
            return None
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left, values), _eval(node.right, values)
        if a is None or b is None:
            return None
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            return None if b == 0 else a / b  # divisão por zero: sem resultado
    return None


def evaluate_formula(formula: str, values: dict) -> float | None:
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError:
        return None
    result = _eval(tree, values)
    return None if result is None else round(result, 4)


def list_fields(
    db: Session, tenant_id: uuid.UUID, entity: str, *, include_archived: bool = False
) -> list[CustomField]:
    q = select(CustomField).where(CustomField.tenant_id == tenant_id, CustomField.entity == entity)
    if not include_archived:
        q = q.where(CustomField.archived.is_(False))
    return list(db.scalars(q.order_by(CustomField.position, CustomField.label)))


def numeric_names(fields: list[CustomField], entity: str) -> set[str]:
    return {f.key for f in fields if f.type in NUMERIC_TYPES} | set(BUILTIN_NUMERIC.get(entity, {}))


def _coerce(f: CustomField, value):
    """Converte e valida um valor para o tipo do campo. Devolve o valor JSON a guardar."""
    if value is None or value == "" or value == []:
        return None
    t = f.type
    if t in ("text", "textarea"):
        s = str(value).strip()
        limit = 255 if t == "text" else 5000
        if len(s) > limit:
            raise ValueError(f"máximo de {limit} caracteres")
        return s
    if t in NUMERIC_TYPES:
        try:
            d = Decimal(str(value).replace(",", "."))
        except InvalidOperation:
            raise ValueError("tem de ser um número") from None
        if not d.is_finite():
            raise ValueError("tem de ser um número")
        return float(round(d, 2)) if t == "currency" else float(d)
    if t == "date":
        try:
            return date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            raise ValueError("data inválida (AAAA-MM-DD)") from None
    if t == "select":
        s = str(value)
        if s not in (f.options or []):
            raise ValueError("opção inválida")
        return s
    if t == "multiselect":
        items = value if isinstance(value, list) else [value]
        bad = [str(i) for i in items if str(i) not in (f.options or [])]
        if bad:
            raise ValueError(f"opções inválidas: {', '.join(bad)}")
        return list(dict.fromkeys(str(i) for i in items))
    if t == "checkbox":
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in ("1", "true", "sim", "yes", "on"):
            return True
        if s in ("0", "false", "nao", "não", "no", "off"):
            return False
        raise ValueError("tem de ser verdadeiro ou falso")
    if t == "url":
        s = str(value).strip()
        if not URL_RE.match(s) or len(s) > 500:
            raise ValueError("URL inválido (deve começar por http:// ou https://)")
        return s
    if t == "file":
        return _coerce_files(f, value)
    raise ValueError("este campo é calculado e não pode ser editado")


def _coerce_files(f: CustomField, value) -> list[str] | None:
    """Lista de documentos (ids) já carregados para esta empresa."""
    from sqlalchemy import select
    from sqlalchemy.orm import object_session

    from ..models import Document

    items = value if isinstance(value, list) else [value]
    try:
        ids = list(dict.fromkeys(uuid.UUID(str(i)) for i in items if i not in (None, "")))
    except ValueError:
        raise ValueError("referência de ficheiro inválida") from None
    if not ids:
        return None
    if len(ids) > MAX_FILES_PER_FIELD:
        raise ValueError(f"máximo de {MAX_FILES_PER_FIELD} ficheiros")
    db = object_session(f)
    if db is not None:
        found = set(db.scalars(select(Document.id).where(Document.id.in_(ids), Document.tenant_id == f.tenant_id)))
        if len(found) != len(ids):
            raise ValueError("ficheiro inexistente ou de outra empresa")
    return [str(i) for i in ids]


def validate_values(
    fields: list[CustomField], current: dict | None, incoming: dict, *, pipeline_id: uuid.UUID | None = None
) -> dict:
    """Junta `incoming` aos valores atuais, validando cada campo. Erros devolvem 422 com detalhe por campo."""
    by_key = {f.key: f for f in fields}
    result = dict(current or {})
    errors: dict[str, str] = {}
    for key, value in incoming.items():
        f = by_key.get(key)
        if not f:
            errors[key] = "campo personalizado desconhecido"
            continue
        if f.pipeline_id and pipeline_id and f.pipeline_id != pipeline_id:
            errors[key] = "campo não disponível neste funil"
            continue
        try:
            v = _coerce(f, value)
        except ValueError as e:
            errors[key] = str(e)
            continue
        if v is None:
            result.pop(key, None)
        else:
            result[key] = v
    for f in fields:
        if f.required and f.type != "formula" and not f.hidden and key_applies(f, pipeline_id):
            if result.get(f.key) in (None, "", []) and f.key in incoming:
                errors[f.key] = "campo obrigatório"
    if errors:
        raise HTTPException(
            422,
            {
                "message": "Verifique os campos personalizados.",
                "field_errors": {k: f"{by_key[k].label if k in by_key else k}: {v}" for k, v in errors.items()},
            },
        )
    return result


def key_applies(f: CustomField, pipeline_id: uuid.UUID | None) -> bool:
    return f.pipeline_id is None or pipeline_id is None or f.pipeline_id == pipeline_id


def with_formulas(fields: list[CustomField], values: dict | None, builtins: dict | None = None) -> dict:
    """Valores para apresentação: os guardados mais os resultados das fórmulas."""
    out = dict(values or {})
    base = {**(builtins or {}), **{k: v for k, v in out.items() if isinstance(v, int | float)}}
    for f in fields:
        if f.type == "formula" and f.formula:
            out[f.key] = evaluate_formula(f.formula, base)
    return out


def field_out(f: CustomField) -> dict:
    return {
        "id": str(f.id),
        "tenant_id": str(f.tenant_id),
        "entity": f.entity,
        "key": f.key,
        "label": f.label,
        "type": f.type,
        "options": f.options or [],
        "formula": f.formula,
        "required": f.required,
        "hidden": f.hidden,
        "archived": f.archived,
        "position": f.position,
        "pipeline_id": str(f.pipeline_id) if f.pipeline_id else None,
        "is_demo": f.is_demo,
    }
