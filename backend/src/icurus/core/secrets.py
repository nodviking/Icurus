"""Encryption of stored third-party keys (STAC connections, R-14), with a key derived from the
server secret. Encrypted keys are never returned to the browser or passed to the model."""

import base64
import hashlib

from cryptography.fernet import Fernet

from icurus.core.config import settings


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"icurus-keys:{settings().secret_key}".encode()).digest()))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()
