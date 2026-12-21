"""Autenticação de dois fatores (TOTP, RFC 6238) e códigos de recuperação. Sem dependências externas de rede."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

import segno

from ..config import get_settings
from ..security import decrypt, encrypt

DIGITS = 6
STEP = 30


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % 10**DIGITS
    return str(value).zfill(DIGITS)


def current_code(secret: str, at: float | None = None) -> str:
    return _code(secret, int((at or time.time()) // STEP))


def verify(secret: str, code: str, at: float | None = None, window: int = 1) -> int | None:
    """Devolve o contador aceite (para impedir reutilização) ou None."""
    code = (code or "").replace(" ", "")
    if not code.isdigit() or len(code) != DIGITS:
        return None
    counter = int((at or time.time()) // STEP)
    for d in range(-window, window + 1):
        if hmac.compare_digest(_code(secret, counter + d), code):
            return counter + d
    return None


def otpauth_uri(secret: str, account: str) -> str:
    issuer = get_settings().mfa_issuer
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


def qr_svg(uri: str) -> str:
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2)


def encrypt_secret(secret: str) -> str:
    return encrypt(secret)


def decrypt_secret(value: str) -> str:
    return decrypt(value)


def _hash_recovery(code: str) -> str:
    norm = code.replace("-", "").replace(" ", "").lower()
    return hmac.new(get_settings().secret_key.encode(), norm.encode(), hashlib.sha256).hexdigest()


def new_recovery_codes(n: int = 10) -> tuple[list[str], list[str]]:
    """(códigos para mostrar uma vez, hashes para guardar)."""
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(n)]
    return codes, [_hash_recovery(c) for c in codes]


def use_recovery_code(hashes: list[str], code: str) -> list[str] | None:
    """Se o código for válido, devolve a lista sem ele (uso único)."""
    h = _hash_recovery(code)
    for stored in hashes:
        if hmac.compare_digest(stored, h):
            return [x for x in hashes if x != stored]
    return None


def required_for(role: str) -> bool:
    roles = {r.strip() for r in get_settings().mfa_required_roles.split(",") if r.strip()}
    return role in roles
