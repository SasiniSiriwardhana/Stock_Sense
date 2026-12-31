"""Authentication, profile management, and admin RBAC user service.

The first registered account in an empty database is automatically promoted to
``UserRole.ADMIN`` so fresh deployments have an immediate administrator without
embedding default credentials in source code. Subsequent public registrations
always receive the least-privileged ``UserRole.STAFF`` role.
"""

from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User, UserRole
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import (
    AdminUserCreate,
    AdminUserUpdate,
    PasswordChangeRequest,
    UserProfileUpdate,
    UserRead,
)


def _normalize_email(email: str) -> str:
    """Normalize email addresses to lowercase to avoid case-duplicate accounts."""
    return email.strip().lower()


def _issue_token_bundle(user: User) -> TokenResponse:
    """Create paired access and refresh tokens for a validated user account."""
    settings = get_settings()
    access_token = create_access_token(subject=str(user.id), role=user.role.value)
    refresh_token = create_refresh_token(subject=str(user.id))
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in_minutes=settings.access_token_expire_minutes,
        user=UserRead.model_validate(user),
    )


def register_user(db: Session, payload: RegisterRequest) -> Tuple[User, TokenResponse]:
    """Register a new account and return both the ORM user and initial JWT bundle."""
    email = _normalize_email(str(payload.email))
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing:
        raise ConflictError("An account with this email address already exists.")

    # Bootstrap the very first user on a fresh installation as Admin
    user_count = db.execute(select(func.count(User.id))).scalar_one()
    assigned_role = UserRole.ADMIN if user_count == 0 else UserRole.STAFF

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=assigned_role,
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return user, _issue_token_bundle(user)


def authenticate_user(db: Session, payload: LoginRequest) -> Tuple[User, TokenResponse]:
    """Validate credentials against Argon2 hash and issue fresh JWT tokens."""
    email = _normalize_email(str(payload.email))
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()

    # Return an identical error for unknown email or bad password to prevent user enumeration
    if not user or not verify_password(payload.password, user.password_hash):
        raise AuthenticationError("Invalid email address or password.")

    if not user.is_active:
        raise AuthenticationError("This account has been deactivated. Contact an administrator.")

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    return user, _issue_token_bundle(user)


def refresh_access_tokens(db: Session, refresh_token: str) -> TokenResponse:
    """Validate a refresh token and rotate a fresh access/refresh token pair."""
    payload = decode_token(refresh_token, expected_type="refresh")
    if not payload:
        raise AuthenticationError("Refresh token is invalid or has expired.")

    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise AuthenticationError("User account is unavailable or deactivated.")

    return _issue_token_bundle(user)


def update_own_profile(db: Session, current_user: User, payload: UserProfileUpdate) -> User:
    """Update the signed-in user's display name or unique email address."""
    if payload.email is not None:
        normalized = _normalize_email(str(payload.email))
        if normalized != current_user.email:
            duplicate = db.execute(
                select(User).where(User.email == normalized, User.id != current_user.id)
            ).scalar_one_or_none()
            if duplicate:
                raise ConflictError("Another account is already registered with that email.")
            current_user.email = normalized

    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()

    db.commit()
    db.refresh(current_user)
    return current_user


def change_own_password(db: Session, current_user: User, payload: PasswordChangeRequest) -> None:
    """Verify the existing password before replacing the stored Argon2 hash."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise ValidationError("Current password is incorrect.")

    if payload.current_password == payload.new_password:
        raise ValidationError("New password must be different from your current password.")

    current_user.password_hash = hash_password(payload.new_password)
    db.commit()


def list_users(db: Session, search: Optional[str] = None) -> List[User]:
    """Return all user accounts ordered by creation time for admin management."""
    stmt = select(User).order_by(User.created_at.desc())
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(User.full_name).like(pattern) | func.lower(User.email).like(pattern))
    return list(db.execute(stmt).scalars().all())


def create_user_as_admin(db: Session, payload: AdminUserCreate) -> User:
    """Allow an administrator to provision a Staff or Admin account directly."""
    email = _normalize_email(str(payload.email))
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing:
        raise ConflictError("A user with this email address already exists.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user_as_admin(db: Session, target_user_id: int, acting_admin: User, payload: AdminUserUpdate) -> User:
    """Modify a managed user's role, name, or active status with self-lockout protection."""
    user = db.get(User, target_user_id)
    if not user:
        raise NotFoundError("User account not found.")

    # Prevent administrators from accidentally locking themselves out of the platform
    if user.id == acting_admin.id:
        if payload.is_active is False:
            raise ValidationError("You cannot deactivate your own administrator account.")
        if payload.role is not None and payload.role != UserRole.ADMIN:
            raise ValidationError("You cannot remove administrator privileges from your own account.")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active

    db.commit()
    db.refresh(user)
    return user
