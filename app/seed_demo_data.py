"""Importa os segurados fictícios fornecidos para demonstração local."""

import json
import re
from typing import Any

from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import encrypt_text, hash_cpf, hash_nome
from app.db.session import SessionLocal
from app.models.segurado import Segurado
from app.services.cache_service import CacheService

DEMO_RECORDS: list[dict[str, Any]] = [
    {
        "id": 1,
        "nome": "Rafael Almeida Costa",
        "idade": 34,
        "cpf": "123.456.789-01",
        "endereco": {
            "logradouro": "Rua das Flores, 142",
            "bairro": "Centro",
            "cidade": "Recife",
            "uf": "PE",
            "cep": "50010-000",
        },
    },
    {
        "id": 2,
        "nome": "Camila Ferreira Mendes",
        "idade": 28,
        "cpf": "234.567.890-12",
        "endereco": {
            "logradouro": "Avenida Brasil, 890, Apto 302",
            "bairro": "Boa Viagem",
            "cidade": "Recife",
            "uf": "PE",
            "cep": "51011-000",
        },
    },
    {
        "id": 3,
        "nome": "Bruno Henrique Silva",
        "idade": 45,
        "cpf": "345.678.901-23",
        "endereco": {
            "logradouro": "Rua sete de Setembro, 55",
            "bairro": "Jardim Paulista",
            "cidade": "Paulista",
            "uf": "PE",
            "cep": "53413-000",
        },
    },
    {
        "id": 4,
        "nome": "Patrícia Souza Lima",
        "idade": 52,
        "cpf": "456.789.012-34",
        "endereco": {
            "logradouro": "Rua do Sol, 210",
            "bairro": "Varadouro",
            "cidade": "Olinda",
            "uf": "PE",
            "cep": "53010-000",
        },
    },
    {
        "id": 5,
        "nome": "Lucas Gabriel Rocha",
        "idade": 23,
        "cpf": "567.890.123-45",
        "endereco": {
            "logradouro": "Travessa da Paz, 78",
            "bairro": "Piedade",
            "cidade": "Jaboatão dos Guararapes",
            "uf": "PE",
            "cep": "54400-000",
        },
    },
    {
        "id": 6,
        "nome": "Fernanda Cristina Oliveira",
        "idade": 41,
        "cpf": "678.901.234-56",
        "endereco": {
            "logradouro": "Rua XV de Novembro, 1024",
            "bairro": "Centro",
            "cidade": "Natal",
            "uf": "RN",
            "cep": "59010-000",
        },
    },
    {
        "id": 7,
        "nome": "Thiago Augusto Pereira",
        "idade": 39,
        "cpf": "789.012.345-67",
        "endereco": {
            "logradouro": "Avenida Rui Barbosa, 415",
            "bairro": "Graças",
            "cidade": "Recife",
            "uf": "PE",
            "cep": "52011-000",
        },
    },
    {
        "id": 8,
        "nome": "Juliana Martins Santos",
        "idade": 29,
        "cpf": "890.123.456-78",
        "endereco": {
            "logradouro": "Rua Capitão José da Luz, 33",
            "bairro": "Centro",
            "cidade": "Caruaru",
            "uf": "PE",
            "cep": "55002-000",
        },
    },
]


def _normalize_demo_cpf(value: str) -> str:
    """Valida apenas o formato; os CPFs desta fixture são identificadores fictícios."""
    if re.fullmatch(r"[\d.\-\s]+", value) is None:
        raise ValueError(f"CPF de demonstração contém caracteres inválidos: {value}")
    digits = re.sub(r"\D", "", value)
    if len(digits) != 11:
        raise ValueError(f"CPF de demonstração deve ter 11 dígitos: {value}")
    return digits


def seed_demo_records(db: Session) -> int:
    """Insere ou atualiza os registros de demonstração de forma idempotente."""
    for record in DEMO_RECORDS:
        cpf = _normalize_demo_cpf(record["cpf"])
        cpf_hash = hash_cpf(cpf)
        existing = db.scalar(select(Segurado).where(Segurado.cpf_hash == cpf_hash))
        if existing is None:
            existing = db.get(Segurado, record["id"])
        if existing is not None and (
            not existing.is_demo or existing.cpf_hash != cpf_hash
        ):
            raise ValueError(
                f"Não é possível importar {record['nome']}: "
                f"CPF ou id {record['id']} já pertence a um registro não demonstrativo."
            )

        values = {
            "id": record["id"],
            "nome_encrypted": encrypt_text(record["nome"]),
            "nome_hash": hash_nome(record["nome"]),
            "cpf_encrypted": encrypt_text(cpf),
            "cpf_hash": cpf_hash,
            "telefone_encrypted": None,
            "endereco_encrypted": encrypt_text(
                json.dumps(
                    record["endereco"],
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            ),
            "matricula_encrypted": None,
            "matricula_hash": None,
            "data_nascimento": None,
            "idade": record["idade"],
            "is_demo": True,
            "status_validacao": "pendente",
            "status": "pendente",
        }
        if existing is None:
            db.add(Segurado(**values))
        else:
            for field, value in values.items():
                if field != "id":
                    setattr(existing, field, value)

    try:
        db.flush()
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('segurados', 'id'), "
                    "(SELECT COALESCE(MAX(id), 1) FROM segurados), "
                    "EXISTS (SELECT 1 FROM segurados))"
                )
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise RuntimeError(
            "Falha ao importar os dados de demonstração por conflito de unicidade."
        ) from exc
    return len(DEMO_RECORDS)


def main() -> None:
    db = SessionLocal()
    try:
        imported = seed_demo_records(db)
    finally:
        db.close()

    cache = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        cache_service = CacheService(cache)
        cache_service.invalidate_lists()
        for record in DEMO_RECORDS:
            cache_service.invalidate_segurado(record["id"])
    finally:
        cache.close()
    print(f"{imported} registros fictícios importados/atualizados.")


if __name__ == "__main__":
    main()
