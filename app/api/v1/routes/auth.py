from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.dependencias import ParametrosComuns
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    TokenPair,
    UserCreate,
    UserRead,
)
from app.services.auth_service import login, register_user, rotate_refresh_token

router = APIRouter(
    prefix="/auth",
    tags=["autenticação"],
    dependencies=[Depends(ParametrosComuns)],
)
DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/register", response_model=UserRead, status_code=status.HTTP_201_CREATED
)
def register(payload: UserCreate, db: DbSession) -> User:
    return register_user(db, payload)


@router.post("/login", response_model=TokenPair)
def authenticate(payload: LoginRequest, db: DbSession) -> TokenPair:
    return login(db, payload)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: DbSession) -> TokenPair:
    return rotate_refresh_token(db, payload.refresh_token)
