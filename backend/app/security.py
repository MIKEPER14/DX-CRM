"""Palavras-passe, sessões (JWT em cookie httpOnly) e encriptação de credenciais."""
import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from cryptography.fernet import Fernet

from .config import get_settings

SESSION_COOKIE = "dx_session"
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def validate_password_strength(password: str) -> str | None:
    if len(password) < 10:
        return "A palavra-passe deve ter pelo menos 10 caracteres."
    if password.lower() == password or password.upper() == password or not any(c.isdigit() for c in password):
        return "A palavra-passe deve combinar maiúsculas, minúsculas e números."
    return None


def _secret() -> str:
    key = get_settings().secret_key
    if not key or len(key) < 32:
        raise RuntimeError("SECRET_KEY em falta ou demasiado curta (mínimo 32 caracteres). Ver .env.example.")
    return key


def create_session_token(user_id: str, session_version: int, sid: str | None = None) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "sv": session_version,
        "iat": now,
        "exp": now + timedelta(minutes=get_settings().session_minutes),
    }
    if sid:
        payload["sid"] = sid
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


def decode_session_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, _secret(), algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    # Tokens com finalidade própria (ex.: passo 2FA) nunca valem como sessão.
    return None if payload.get("purpose") else payload


def create_purpose_token(user_id: str, session_version: int, purpose: str, minutes: int = 5) -> str:
    now = datetime.now(UTC)
    payload = {"sub": user_id, "sv": session_version, "purpose": purpose, "iat": now,
               "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


def decode_purpose_token(token: str, purpose: str) -> dict | None:
    try:
        payload = jwt.decode(token, _secret(), algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("purpose") == purpose else None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if not key:
        raise RuntimeError("ENCRYPTION_KEY em falta. Ver .env.example.")
    try:
        return Fernet(key.encode())
    except ValueError:
        # Aceitar qualquer segredo longo e derivar uma chave Fernet válida.
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def random_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)
