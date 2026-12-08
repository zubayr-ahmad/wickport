import hashlib
import secrets

KEY_PREFIX_LENGTH = 16


def hash_key(raw: str) -> str:
    """Hash a high-entropy API key; these are random secrets rather than passwords."""
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_key() -> str:
    """Return a 256-bit secret to display exactly once during key creation."""
    return f"wickport_{secrets.token_urlsafe(32)}"
