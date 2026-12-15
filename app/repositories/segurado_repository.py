import json
from datetime import UTC, datetime
from math import ceil
from typing import Any

from redis import Redis
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import (
    decrypt_text,
    encrypt_text,
    hash_cpf,
    hash_matricula,
    hash_nome,
)
from app.models.segurado import Segurado
from app.schemas.pagination import Page, PageMeta
from app.schemas.segurado import (
    EnderecoCreate,
    SeguradoCreate,
    SeguradoRead,
    StatusRecenseado,
)
from app.services.cache_service import CacheService


def _conditions(filters: dict[str, Any]) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if filters["nome_hash"]:
        conditions.append(Segurado.nome_hash == filters["nome_hash"])
    if filters["cpf_hash"]:
        conditions.append(Segurado.cpf_hash == filters["cpf_hash"])
    if filters["status_validacao"]:
        conditions.append(
            Segurado.status_validacao == filters["status_validacao"]
        )
    if filters["status"]:
        conditions.append(Segurado.status == filters["status"])
    return conditions


def _serialize_address(address: EnderecoCreate | None) -> str | None:
    if address is None:
        return None
    return json.dumps(
        address.model_dump(mode="json"),
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _encrypted_values(payload: SeguradoCreate) -> dict[str, Any]:
    address = _serialize_address(payload.endereco)
    return {
        "nome_encrypted": encrypt_text(payload.nome),
        "nome_hash": hash_nome(payload.nome),
        "cpf_encrypted": encrypt_text(payload.cpf),
        "cpf_hash": hash_cpf(payload.cpf),
        "telefone_encrypted": (
            encrypt_text(payload.telefone) if payload.telefone else None
        ),
        "endereco_encrypted": encrypt_text(address) if address else None,
    }


def _new_record(payload: SeguradoCreate) -> Segurado:
    return Segurado(
        **_encrypted_values(payload),
        matricula_encrypted=(
            encrypt_text(payload.matricula) if payload.matricula else None
        ),
        matricula_hash=hash_matricula(payload.matricula) if payload.matricula else None,
        data_nascimento=payload.data_nascimento,
        idade=payload.idade,
        status_validacao="pendente",
        status=StatusRecenseado.PENDENTE.value,
    )


def _cache_record(record: Segurado) -> dict[str, Any]:
    return {
        "id": record.id,
        "nome_encrypted": record.nome_encrypted,
        "cpf_encrypted": record.cpf_encrypted,
        "telefone_encrypted": record.telefone_encrypted,
        "endereco_encrypted": record.endereco_encrypted,
        "matricula_encrypted": record.matricula_encrypted,
        "data_nascimento": (
            record.data_nascimento.isoformat() if record.data_nascimento else None
        ),
        "idade": record.idade,
        "is_demo": record.is_demo,
        "status_validacao": record.status_validacao,
        "status": record.status,
    }


def _read_record(record: dict[str, Any]) -> SeguradoRead:
    address = record["endereco_encrypted"]
    matricula = record["matricula_encrypted"]
    phone = record["telefone_encrypted"]
    return SeguradoRead(
        id=record["id"],
        nome=decrypt_text(record["nome_encrypted"]),
        cpf=decrypt_text(record["cpf_encrypted"]),
        telefone=decrypt_text(phone) if phone else None,
        matricula=decrypt_text(matricula) if matricula else None,
        data_nascimento=record["data_nascimento"],
        idade=record["idade"],
        endereco=json.loads(decrypt_text(address)) if address else None,
        is_demo=record["is_demo"],
        status_validacao=record["status_validacao"],
        status=record["status"],
    )


def _fetch_record(db: Session, segurado_id: int) -> dict[str, Any] | None:
    record = db.get(Segurado, segurado_id)
    return _cache_record(record) if record is not None else None


def get_by_id(
    db: Session, redis_client: Redis, segurado_id: int
) -> SeguradoRead | None:
    cache = CacheService(redis_client)
    record = cache.get_or_fetch(
        cache.make_item_key(segurado_id),
        settings.redis_cache_ttl_seconds,
        lambda: _fetch_record(db, segurado_id),
    )
    return _read_record(record) if record is not None else None


def create(
    db: Session, redis_client: Redis, payload: SeguradoCreate
) -> SeguradoRead:
    record = _new_record(payload)
    db.add(record)
    db.commit()
    db.refresh(record)
    CacheService(redis_client).invalidate_segurado(record.id)
    return _read_record(_cache_record(record))


def update_status(
    db: Session,
    redis_client: Redis,
    segurado_id: int,
    new_status: StatusRecenseado,
) -> SeguradoRead | None:
    record = db.get(Segurado, segurado_id)
    if record is None:
        return None
    record.status = new_status.value
    record.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(record)
    CacheService(redis_client).invalidate_segurado(record.id)
    return _read_record(_cache_record(record))


def _fetch_page(
    db: Session, filters: dict[str, Any], page: int, limit: int
) -> dict[str, Any]:
    conditions = _conditions(filters)
    query = select(Segurado).where(*conditions)
    count_query = select(func.count()).select_from(Segurado).where(*conditions)
    total = db.scalar(count_query) or 0
    records = db.scalars(
        query.order_by(Segurado.created_at.desc(), Segurado.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return {"records": [_cache_record(record) for record in records], "total": total}


def list_page(
    db: Session,
    redis_client: Redis,
    scope_id: str,
    page: int,
    limit: int,
    nome: str | None,
    cpf: str | None,
    status_validacao: str | None,
    status: str | None,
) -> Page[SeguradoRead]:
    filters = {
        "nome_hash": hash_nome(nome) if nome else None,
        "cpf_hash": hash_cpf(cpf) if cpf else None,
        "status_validacao": status_validacao,
        "status": status,
    }
    cache = CacheService(redis_client)
    key = cache.make_list_key(scope_id, filters, page, limit)
    data = cache.get_or_fetch(
        key,
        settings.redis_cache_ttl_seconds,
        lambda: _fetch_page(db, filters, page, limit),
    )
    records = data["records"] if data is not None else []
    total = data["total"] if data is not None else 0
    return Page[SeguradoRead](
        data=[_read_record(record) for record in records],
        meta=PageMeta(
            page=page,
            limit=limit,
            total=total,
            total_pages=ceil(total / limit),
        ),
    )
