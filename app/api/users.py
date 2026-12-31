"""Profile management and administrator-only user management endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.user import (
    AdminUserCreate,
    AdminUserUpdate,
    PasswordChangeRequest,
    UserProfileUpdate,
    UserRead,
)
from app.services import auth_service

router = APIRouter(prefix="/users", tags=["Users & Profile"])


@router.get("/me", response_model=UserRead)
def read_own_profile(current_user: User = Depends(get_current_user)) -> UserRead:
    """Retrieve the authenticated user's profile information."""
    return UserRead.model_validate(current_user)


@router.patch("/me", response_model=UserRead)
def update_own_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserRead:
    """Allow any authenticated user to update their display name or email address."""
    try:
        updated = auth_service.update_own_profile(db, current_user, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return UserRead.model_validate(updated)


@router.post("/me/change-password")
def change_own_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Verify and rotate the authenticated user's password hash."""
    try:
        auth_service.change_own_password(db, current_user, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return {"message": "Password updated successfully."}


@router.get("", response_model=List[UserRead])
def list_all_users(
    search: Optional[str] = Query(default=None, max_length=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[UserRead]:
    """List platform accounts (restricted strictly to Administrators)."""
    users = auth_service.list_users(db, search=search)
    return [UserRead.model_validate(user) for user in users]


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminUserCreate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserRead:
    """Provision a new Admin or Staff account from the admin panel."""
    try:
        created = auth_service.create_user_as_admin(db, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return UserRead.model_validate(created)


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserRead:
    """Update a user's role or active flag with backend self-lockout checks."""
    try:
        updated = auth_service.update_user_as_admin(db, user_id, admin, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return UserRead.model_validate(updated)
