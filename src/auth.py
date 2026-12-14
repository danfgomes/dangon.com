import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import cast

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.database import get_db
from src.models import User
from src.schemas.auth import TokenPayload

password_hasher = PasswordHash.recommended()

DUMMY_HASH = "$argon2id$v=19$m=65536,t=3,p=4$Ke04ppvRwTWi1kkItmHb9g$r7yis/cN3wg/UpebnSI3kY98UQuEu+7EMvCTyRzygX4"

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/users/token")


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hasher.verify(plain_password, hashed_password)


def generate_reset_token() -> str:
    return secrets.token_urlsafe(32)


def hash_reset_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def generate_verification_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_verification_code(email: str, code: str) -> str:
    key = settings.SECRET_KEY.get_secret_value().encode()
    msg = f"{email.strip().lower()}:{code.strip()}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def verify_verification_code(email: str, code: str, expected_hash: str) -> bool:
    computed = hash_verification_code(email, code)
    return hmac.compare_digest(computed, expected_hash)


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(
            minutes=settings.access_token_ex,
        )
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(
        to_encode,
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.algorithm,
    )
    return encoded_jwt


def verify_access_token(token: str) -> TokenPayload | None:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=[settings.algorithm],
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.InvalidTokenError:
        return None
    else:
        return cast(TokenPayload, {"sub": payload["sub"], "role": payload["role"]})


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User | None:
    user = (
        (await db.execute(select(User).where(func.lower(User.email) == email.lower())))
        .scalars()
        .first()
    )

    if not user:
        verify_password(password, DUMMY_HASH)
        return None

    if not verify_password(password, user.password):
        return None

    return user


async def get_token_payload(token: str = Depends(oauth2_scheme)) -> TokenPayload:
    token_data = verify_access_token(token)
    if not token_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token_data


async def get_current_user(
    token_data: TokenPayload = Depends(get_token_payload),
    db: AsyncSession = Depends(get_db),
) -> User:
    user = await db.get(User, int(token_data["sub"]))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def get_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if getattr(current_user, "role", "user") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not an administrator",
        )
    return current_user
