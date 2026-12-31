"""Password hashing and JWT token lifecycle management.

Uses Argon2id via ``argon2-cffi`` because it provides strong memory-hard
protection against GPU brute-force attacks. JWT tokens carry explicit ``type``
claims (``access`` vs ``refresh``) so refresh tokens cannot be replayed as API
bearer credentials.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jose import JWTError, jwt

from app.config import get_settings

# Tuned Argon2id hasher instance reused safely across concurrent requests
_password_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


def hash_password(plain_password: str) -> str:
    """Return a salted Argon2id hash suitable for persistent database storage."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash in constant time."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(subject: str, role: str, extra_claims: Optional[Dict[str, Any]] = None) -> str:
    """Mint a short-lived signed JWT access token bound to a user ID and role."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.access_token_expire_minutes)

    payload: Dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if extra_claims:
        # Prevent callers from accidentally overriding security-critical JWT claims
        protected_keys = {"sub", "role", "type", "iat", "exp"}
        for key, value in extra_claims.items():
            if key not in protected_keys:
                payload[key] = value

    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(subject: str) -> str:
    """Mint a longer-lived refresh token restricted to obtaining new access tokens."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.refresh_token_expire_days)

    payload: Dict[str, Any] = {
        "sub": str(subject),
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: str = "access") -> Optional[Dict[str, Any]]:
    """Validate a JWT signature, expiration, and token type claim.

    Returns ``None`` on any verification failure so callers can translate failed
    tokens into consistent 401 responses without leaking cryptographic details.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None

    # Enforce strict separation between access tokens and refresh tokens
    if payload.get("type") != expected_type:
        return None
    if not payload.get("sub"):
        return None

    return payload
