import uuid
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from jwt import InvalidTokenError
from sqlalchemy import func as sqlfunc
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.models import Account, AuditLog, User
from app.schemas.auth import (
    LoginResponse,
    MessageOut,
    RefreshRequest,
    TokenPair,
    UserCreate,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
    )


def _create_default_accounts(db, user_id: uuid.UUID) -> None:
    demo_initial = Decimal(str(settings.demo_initial_balance))
    db.add(
        Account(
            user_id=user_id,
            account_type="demo",
            base_currency="USDT",
            initial_balance=demo_initial,
            current_balance=demo_initial,
        )
    )
    db.add(
        Account(
            user_id=user_id,
            account_type="live",
            base_currency="USDT",
            initial_balance=Decimal(0),
            current_balance=Decimal(0),
            trading_enabled=False,
        )
    )


@router.post("/register", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession) -> LoginResponse:
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
    )
    db.add(user)
    db.flush()
    _create_default_accounts(db, user.id)
    db.add(AuditLog(action="user_registered", entity_type="user", entity_id=str(user.id)))
    tokens = _issue_tokens(user)
    return LoginResponse(**tokens.model_dump(), user=UserOut.model_validate(user))


@router.post("/login", response_model=LoginResponse)
def login(payload: UserCreate, db: DbSession) -> LoginResponse:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    tokens = _issue_tokens(user)
    return LoginResponse(**tokens.model_dump(), user=UserOut.model_validate(user))


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: DbSession) -> TokenPair:
    try:
        token_payload = decode_token(payload.refresh_token, expected_type="refresh")
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
        ) from None
    user = db.get(User, token_payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    return _issue_tokens(user)


@router.get("/me", response_model=UserOut)
def me(current_user: CurrentUser) -> UserOut:
    return UserOut.model_validate(current_user)


@router.post("/logout", response_model=MessageOut)
def logout(current_user: CurrentUser) -> MessageOut:
    return MessageOut(message="Logged out. Discard tokens client-side.")


@router.get("/bootstrap-status", response_model=MessageOut)
def bootstrap_status(db: DbSession) -> MessageOut:
    user_count = db.scalar(sqlfunc.select(sqlfunc.count()).select_from(User)) or 0
    return MessageOut(message=f"users_registered={user_count}")
