from fastapi import HTTPException, status
from redis import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.repositories import segurado_repository
from app.schemas.pagination import Page
from app.schemas.segurado import SeguradoCreate, SeguradoRead, StatusRecenseado


def _not_found(entity: str = "Segurado") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{entity} não encontrado",
    )


def create_segurado(
    db: Session, redis_client: Redis, payload: SeguradoCreate
) -> SeguradoRead:
    try:
        return segurado_repository.create(db, redis_client, payload)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe segurado com este CPF ou matrícula",
        ) from None


def get_segurado(
    db: Session, redis_client: Redis, segurado_id: int
) -> SeguradoRead:
    record = segurado_repository.get_by_id(db, redis_client, segurado_id)
    if record is None:
        raise _not_found()
    return record


def list_segurados(
    db: Session,
    redis_client: Redis,
    scope_id: str,
    page: int,
    limit: int,
    nome: str | None,
    cpf: str | None,
    status_validacao: str | None,
    recenseado_status: str | None,
) -> Page[SeguradoRead]:
    return segurado_repository.list_page(
        db,
        redis_client,
        scope_id,
        page,
        limit,
        nome,
        cpf,
        status_validacao,
        recenseado_status,
    )


def update_recenseado_status(
    db: Session,
    redis_client: Redis,
    segurado_id: int,
    new_status: StatusRecenseado,
) -> SeguradoRead:
    record = segurado_repository.update_status(
        db, redis_client, segurado_id, new_status
    )
    if record is None:
        raise _not_found("Recenseado")
    return record
