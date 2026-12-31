"""Authentication request/response Pydantic schemas."""

from typing import Optional

from pydantic import BaseModel, EmailStr, Field

from app.schemas.user import UserRead


class RegisterRequest(BaseModel):
    """Payload accepted during self-service account registration."""

    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """Credentials submitted to exchange for JWT access and refresh tokens."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class RefreshTokenRequest(BaseModel):
    """Payload carrying a refresh token to rotate access credentials."""

    refresh_token: Optional[str] = None


class TokenResponse(BaseModel):
    """JWT token bundle alongside public metadata for the authenticated user."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserRead
