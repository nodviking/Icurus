"""Short, URL-friendly ids (p7-style in the documents; random here) and unguessable tokens."""

import hashlib
import secrets

_ALPHABET = "abcdefghijkmnopqrstuvwxyz23456789"


def short_id(prefix: str, n: int = 8) -> str:
    return prefix + "".join(secrets.choice(_ALPHABET) for _ in range(n))


def token(n: int = 32) -> str:
    return secrets.token_urlsafe(n)


def digest(value: str) -> str:
    """Tokens are stored as hashes, so a database leak does not leak live links or sessions."""
    return hashlib.sha256(value.encode()).hexdigest()
