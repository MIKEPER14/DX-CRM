"""Armazenamento de ficheiros: validação do tipo real (assinatura), tamanho e caminho seguro.

Os ficheiros ficam em `UPLOADS_DIR/<empresa>/<uuid>`; o nome original nunca é usado no caminho.
"""
import hashlib
import re
import unicodedata
import uuid
from pathlib import Path

from ..config import get_settings

# extensão -> (content-type, verificação da assinatura)
ALLOWED: dict[str, tuple[str, str]] = {
    "pdf": ("application/pdf", "pdf"),
    "png": ("image/png", "png"),
    "jpg": ("image/jpeg", "jpeg"),
    "jpeg": ("image/jpeg", "jpeg"),
    "webp": ("image/webp", "webp"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "zip"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "zip"),
    "odt": ("application/vnd.oasis.opendocument.text", "zip"),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", "zip"),
    "doc": ("application/msword", "ole"),
    "xls": ("application/vnd.ms-excel", "ole"),
    "csv": ("text/csv", "text"),
    "txt": ("text/plain", "text"),
}


class StorageError(ValueError):
    pass


def _sig_ok(kind: str, head: bytes) -> bool:
    if kind == "pdf":
        return head.startswith(b"%PDF-")
    if kind == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if kind == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if kind == "zip":
        return head.startswith(b"PK\x03\x04")
    if kind == "ole":
        return head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    if kind == "text":
        return b"\x00" not in head
    return False


def safe_filename(name: str) -> str:
    name = unicodedata.normalize("NFC", Path(name or "ficheiro").name)
    name = re.sub(r"[\x00-\x1f\x7f/\\:*?\"<>|]", "_", name).strip(" .") or "ficheiro"
    if len(name) > 150:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 150 - len(ext) - 1] + "." + ext) if dot else name[:150]
    return name


def validate(filename: str, data: bytes) -> tuple[str, str]:
    """Devolve (nome seguro, content-type) ou lança StorageError."""
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    if not data:
        raise StorageError("O ficheiro está vazio.")
    if len(data) > max_bytes:
        raise StorageError(f"O ficheiro excede o limite de {get_settings().max_upload_mb} MB.")
    name = safe_filename(filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise StorageError("Tipo de ficheiro não permitido. Aceites: " + ", ".join(sorted(ALLOWED)) + ".")
    ctype, kind = ALLOWED[ext]
    if not _sig_ok(kind, data[:4096]):
        raise StorageError("O conteúdo do ficheiro não corresponde à extensão indicada.")
    return name, ctype


def root() -> Path:
    p = Path(get_settings().uploads_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(tenant_id: uuid.UUID, data: bytes) -> tuple[str, str]:
    key = f"{tenant_id}/{uuid.uuid4()}"
    path = root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key, hashlib.sha256(data).hexdigest()


def path_for(key: str) -> Path:
    base = root()
    p = (base / key).resolve()
    if base not in p.parents:
        raise StorageError("Caminho inválido.")
    return p


def delete(key: str) -> None:
    try:
        path_for(key).unlink(missing_ok=True)
    except StorageError:
        pass
