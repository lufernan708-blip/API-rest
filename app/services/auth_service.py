from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_needs_rehash,
    token_digest,
    verify_password,
)
from app.models.user import RefreshToken, User
from app.schemas.auth import LoginRequest, TokenPair, UserCreate


def register_user(db: Session, payload: UserCreate) -> User:
    user = User(
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe um usuário com este e-mail",
        ) from None
    db.refresh(user)
    return user


def _issue_pair(db: Session, user: User) -> TokenPair:
    refresh_token = create_refresh_token(str(user.id))
    claims = decode_token(refresh_token)
    expires_at = datetime.fromtimestamp(claims["exp"], tz=UTC)
    db.add(
        RefreshToken(
            token_hash=token_digest(refresh_token),
            user_id=user.id,
            expires_at=expires_at,
        )
    )
    return TokenPair(
        access_token=create_access_token(str(user.id)),
        refresh_token=refresh_token,
    )


def login(db: Session, payload: LoginRequest) -> TokenPair:
    user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    tokens = _issue_pair(db, user)
    db.commit()
    return tokens


def rotate_refresh_token(db: Session, raw_token: str) -> TokenPair:
    try:
        claims = decode_token(raw_token)
        if claims.get("type") != "refresh":
            raise ValueError("Tipo de token inválido")
        subject = claims.get("sub")
        if not isinstance(subject, str):
            raise ValueError("Sujeito do token inválido")
        user_id = UUID(subject)
    except (JWTError, KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token inválido"
        ) from None

    stored_token = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_digest(raw_token))
        .with_for_update()
    )
    if stored_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expirado, revogado ou já utilizado",
        )

    now = datetime.now(UTC)
    expires_at = stored_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if (
        stored_token.user_id != user_id
        or stored_token.revoked_at is not None
        or expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expirado, revogado ou já utilizado",
        )

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário inativo ou inexistente"
        )

    stored_token.revoked_at = now
    tokens = _issue_pair(db, user)
    db.commit()
    return tokens
