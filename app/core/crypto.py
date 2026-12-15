import base64
import hashlib
import hmac
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


def _key() -> bytes:
    return base64.b64decode(settings.encryption_key.get_secret_value())


def encrypt_text(value: str) -> str:
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(_key()).encrypt(nonce, value.encode("utf-8"), None)
    return base64.b64encode(nonce + encrypted).decode("ascii")


def decrypt_text(value: str) -> str:
    encrypted = base64.b64decode(value, validate=True)
    if len(encrypted) < 29:
        raise ValueError("Dados criptografados inválidos")
    try:
        plaintext = AESGCM(_key()).decrypt(encrypted[:12], encrypted[12:], None)
    except InvalidTag as exc:
        raise ValueError("Dados criptografados inválidos") from exc
    return plaintext.decode("utf-8")


def hash_cpf(cpf: str) -> str:
    return _hash_value("cpf", cpf)


def hash_nome(nome: str) -> str:
    normalized = " ".join(nome.split()).casefold()
    return _hash_value("nome", normalized)


def hash_matricula(matricula: str) -> str:
    return _hash_value("matricula", matricula)


def _hash_value(field: str, value: str) -> str:
    key = _key()
    context = field.encode("utf-8")
    search_key = hmac.new(key, context + b"-search-key", hashlib.sha256).digest()
    message = context + b":" + value.encode("utf-8")
    digest = hmac.new(search_key, message, hashlib.sha256)
    return digest.hexdigest()
