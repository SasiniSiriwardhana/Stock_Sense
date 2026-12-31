"""Authentication API endpoints for registration, login, token refresh, and logout."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.dependencies import ACCESS_COOKIE_NAME, get_current_user
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, RefreshTokenRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserRead
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])
REFRESH_COOKIE_NAME = "refresh_token"


def _set_auth_cookies(response: Response, tokens: TokenResponse) -> None:
    """Attach HttpOnly JWT cookies so SSR pages and HTMX calls stay authenticated."""
    settings = get_settings()
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=tokens.access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=tokens.refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/v1/auth",
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    """Create a new user account and immediately return authenticated session tokens."""
    try:
        _user, tokens = auth_service.register_user(db, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    _set_auth_cookies(response, tokens)
    return tokens


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate an existing account and set both bearer JSON tokens and cookies."""
    try:
        _user, tokens = auth_service.authenticate_user(db, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    _set_auth_cookies(response, tokens)
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest = RefreshTokenRequest(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Rotate access and refresh tokens using either request body or HttpOnly cookie."""
    token_value = payload.refresh_token or request.cookies.get(REFRESH_COOKIE_NAME)
    if not token_value:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is required.")

    try:
        tokens = auth_service.refresh_access_tokens(db, token_value)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    _set_auth_cookies(response, tokens)
    return tokens


@router.post("/logout")
def logout(response: Response) -> dict:
    """Clear browser authentication cookies to terminate the current web session."""
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    return {"message": "Signed out successfully."}


@router.get("/me", response_model=UserRead)
def get_me(current_user: User = Depends(get_current_user)) -> UserRead:
    """Return profile details for the currently authenticated account."""
    return UserRead.model_validate(current_user)
