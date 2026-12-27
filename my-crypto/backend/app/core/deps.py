from typing import Annotated, Generator

import redis as redis_lib
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.db.models import User
from app.db.session import SessionLocal

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

redis_client: redis_lib.Redis | None = None


def get_redis() -> redis_lib.Redis:
    global redis_client
    if redis_client is None:
        redis_client = redis_lib.Redis.from_url(
            _redis_url(), decode_responses=True, socket_connect_timeout=5
        )
    return redis_client


def _redis_url() -> str:
    from app.core.config import settings

    return settings.redis_url


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    token: Annotated[str | None, Depends(oauth2_scheme)], db: DbSession
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_error
    try:
        payload = decode_token(token, expected_type="access")
    except InvalidTokenError:
        raise credentials_error from None
    user = db.get(User, payload["sub"])
    if user is None or not user.is_active:
        raise credentials_error
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
