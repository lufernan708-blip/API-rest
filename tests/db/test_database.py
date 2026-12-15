import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import status
from pydantic import SecretStr
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.crypto import (
    decrypt_text,
    encrypt_text,
    hash_cpf,
    hash_matricula,
    hash_nome,
)
from app.core.security import verify_password
from app.models.segurado import Segurado
from app.models.user import RefreshToken, User


def _cpf_for(index: int) -> str:
    digits = list(f"{index + 100_000_000:09d}")
    for position in (9, 10):
        total = sum(
            int(value) * (position + 1 - offset)
            for offset, value in enumerate(digits[:position])
        )
        digits.append(str(0 if total * 10 % 11 == 10 else total * 10 % 11))
    return "".join(digits)


def _payload(index: int, cpf: str | None = None) -> dict[str, object]:
    return {
        "nome": f"Pessoa Ficticia {index}",
        "cpf": cpf or _cpf_for(index),
        "telefone": f"+55119000{index:05d}",
        "matricula": f"TEST-{index:05d}",
        "idade": 30,
        "endereco": {
            "logradouro": f"Rua Ficticia {index}",
            "bairro": "Centro",
            "cidade": "Cidade Teste",
            "uf": "PE",
            "cep": "50010-000",
        },
    }


def _add_segurado(db_session: Session, index: int, created_at: datetime) -> Segurado:
    payload = _payload(index)
    record = Segurado(
        nome_encrypted=encrypt_text(str(payload["nome"])),
        nome_hash=hash_nome(str(payload["nome"])),
        cpf_encrypted=encrypt_text(str(payload["cpf"])),
        cpf_hash=hash_cpf(str(payload["cpf"])),
        telefone_encrypted=encrypt_text(str(payload["telefone"])),
        endereco_encrypted=encrypt_text(json.dumps(payload["endereco"])),
        matricula_encrypted=encrypt_text(str(payload["matricula"])),
        matricula_hash=hash_matricula(str(payload["matricula"])),
        idade=30,
        is_demo=False,
        status_validacao="pendente",
        status="ativo" if index % 5 == 0 else "pendente",
        created_at=created_at,
    )
    db_session.add(record)
    return record


def _plan_uses_index(plan, index_name: str) -> bool:
    return index_name in json.dumps(plan)


def test_migrations_create_expected_schema(db_engine, db_session, db_evidence):
    revision = db_session.scalar(text("SELECT version_num FROM alembic_version"))
    inspector = inspect(db_engine)
    tables = set(inspector.get_table_names())
    users = {column["name"]: column for column in inspector.get_columns("users")}
    records = {
        column["name"]: column for column in inspector.get_columns("segurados")
    }
    indexes = {
        index["name"]
        for table in ("users", "segurados")
        for index in inspector.get_indexes(table)
    }

    assert revision == "0004_recenseado_status"
    assert {"users", "refresh_tokens", "segurados"} <= tables
    assert users["email"]["nullable"] is False
    assert records["status"]["nullable"] is False
    assert "pendente" in records["status"]["default"]
    assert {"ix_users_email", "ix_users_created_at", "ix_segurados_status"} <= indexes
    assert {"ix_segurados_created_at", "ix_segurados_cpf_hash"} <= indexes
    assert inspector.get_foreign_keys("refresh_tokens")[0]["referred_table"] == "users"
    assert any(
        check["name"] == "ck_segurados_status"
        for check in inspector.get_check_constraints("segurados")
    )
    db_evidence.record("migrations_and_indexes", head=True, expected_schema=True)


def test_status_defaults_to_pending_in_postgresql(db_session, db_evidence):
    db_session.execute(
        text(
            "INSERT INTO segurados "
            "(nome, nome_hash, cpf_encrypted, cpf_hash) "
            "VALUES ('ciphertext', 'name-hash', 'ciphertext', 'cpf-hash')"
        )
    )
    value = db_session.scalar(text("SELECT status FROM segurados"))

    assert value == "pendente"
    db_evidence.record("database_status_default", default_applied=True)


def test_email_unique_and_required_columns_reject_invalid_rows(db_session, db_evidence):
    db_session.add_all(
        [
            User(email="duplicate@example.test", password_hash="masked-test-hash"),
            User(email="duplicate@example.test", password_hash="masked-test-hash"),
        ]
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, is_active) "
                "VALUES (:id, NULL, 'masked-test-hash', TRUE)"
            ),
            {"id": uuid4()},
        )
    db_session.rollback()
    db_evidence.record("email_unique_and_not_null", duplicate_rejected=True)


def test_invalid_status_is_rejected_by_database_check(db_session, db_evidence):
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO segurados "
                "(nome, nome_hash, cpf_encrypted, cpf_hash, status) "
                "VALUES ('ciphertext', 'name-hash', 'ciphertext', 'cpf-hash', 'invalid')"
            )
        )
    db_session.rollback()
    db_evidence.record("invalid_status_constraint", rejected=True)


def test_deleting_user_cascades_to_refresh_tokens(db_session, db_evidence):
    user = User(email="cascade@example.test", password_hash="masked-test-hash")
    db_session.add(user)
    db_session.flush()
    db_session.add(
        RefreshToken(
            token_hash=hashlib.sha256(b"fake-refresh-token").hexdigest(),
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
    )
    db_session.commit()

    db_session.execute(
        text("DELETE FROM users WHERE id = :id"),
        {"id": user.id},
    )

    assert db_session.scalar(select(RefreshToken.id)) is None
    db_evidence.record("foreign_key_cascade", child_removed=True)


def test_api_create_persists_encrypted_values_and_returns_plaintext(
    api_client, db_session, db_evidence
):
    payload = _payload(1)
    response = api_client.post("/api/v1/segurados", json=payload)
    assert response.status_code == status.HTTP_201_CREATED
    result = response.json()
    stored = db_session.execute(
        text(
            "SELECT nome, cpf_encrypted, telefone_encrypted, endereco_encrypted, "
            "matricula FROM segurados WHERE id = :id"
        ),
        {"id": result["id"]},
    ).mappings().one()

    assert result["nome"] == payload["nome"]
    assert result["cpf"] == payload["cpf"]
    assert result["telefone"] == payload["telefone"]
    assert result["matricula"] == payload["matricula"]
    assert stored["nome"] != payload["nome"]
    assert stored["cpf_encrypted"] != payload["cpf"]
    assert stored["telefone_encrypted"] != payload["telefone"]
    assert stored["matricula"] != payload["matricula"]
    assert decrypt_text(stored["nome"]) == payload["nome"]
    assert decrypt_text(stored["cpf_encrypted"]) == payload["cpf"]
    assert decrypt_text(stored["telefone_encrypted"]) == payload["telefone"]
    assert decrypt_text(stored["matricula"]) == payload["matricula"]
    stored_row = db_session.scalar(
        text("SELECT row_to_json(s)::text FROM segurados AS s WHERE id = :id"),
        {"id": result["id"]},
    )
    for value in (payload["nome"], payload["cpf"], payload["telefone"], payload["matricula"]):
        assert value not in stored_row
    db_evidence.record("api_ciphertext_round_trip", stored_encrypted=True, response_plaintext=True)


def test_same_cpf_uses_random_ciphertext_but_remains_unique(
    api_client, db_session, db_evidence
):
    cpf = _cpf_for(2)
    first = encrypt_text(cpf)
    second = encrypt_text(cpf)
    created = api_client.post("/api/v1/segurados", json=_payload(2, cpf))
    duplicate = api_client.post("/api/v1/segurados", json=_payload(3, cpf))
    found = api_client.get("/api/v1/segurados", params={"cpf": cpf})

    assert first != second
    assert created.status_code == status.HTTP_201_CREATED
    assert duplicate.status_code == status.HTTP_409_CONFLICT
    assert found.status_code == status.HTTP_200_OK
    assert found.json()["meta"]["total"] == 1
    assert db_session.scalar(select(Segurado.cpf_hash)) == hash_cpf(cpf)
    db_evidence.record(
        "cpf_random_iv_and_unique_hash",
        randomized_ciphertext=True,
        duplicate_rejected=True,
        hash_search_found_one=True,
    )


def test_password_is_hashed_and_login_succeeds(api_client, db_session, db_evidence):
    password = "Fake-test-password-42"
    registered = api_client.post(
        "/api/v1/auth/register",
        json={"email": "login-test@example.com", "password": password},
    )
    logged_in = api_client.post(
        "/api/v1/auth/login",
        json={"email": "login-test@example.com", "password": password},
    )
    password_hash = db_session.scalar(
        select(User.password_hash).where(User.email == "login-test@example.com")
    )

    assert registered.status_code == status.HTTP_201_CREATED
    assert "password_hash" not in registered.json()
    assert logged_in.status_code == status.HTTP_200_OK
    assert password_hash != password
    assert verify_password(password, password_hash)
    db_evidence.record("password_hash_and_login", hashed=True, login_succeeded=True)


def test_status_api_updates_timestamps_and_validates_errors(
    api_client, db_session, db_evidence
):
    created = api_client.post("/api/v1/segurados", json=_payload(4)).json()
    before = db_session.execute(
        text("SELECT created_at, updated_at FROM segurados WHERE id = :id"),
        {"id": created["id"]},
    ).one()
    active = api_client.patch(
        f"/api/v1/recenseados/{created['id']}/status",
        json={"status": "ativo"},
    )
    after = db_session.execute(
        text("SELECT created_at, updated_at, status FROM segurados WHERE id = :id"),
        {"id": created["id"]},
    ).one()
    pending = api_client.patch(
        f"/api/v1/recenseados/{created['id']}/status",
        json={"status": "pendente"},
    )
    missing = api_client.patch(
        "/api/v1/recenseados/999999/status",
        json={"status": "ativo"},
    )
    invalid = api_client.patch(
        f"/api/v1/recenseados/{created['id']}/status",
        json={"status": "invalid"},
    )

    assert active.status_code == status.HTTP_200_OK
    assert active.json()["status"] == "ativo"
    assert after.status == "ativo"
    assert after.created_at == before.created_at
    assert after.updated_at > before.updated_at
    assert pending.status_code == status.HTTP_200_OK
    assert pending.json()["status"] == "pendente"
    assert missing.status_code == status.HTTP_404_NOT_FOUND
    assert invalid.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    db_evidence.record("status_api_and_timestamps", both_directions=True, errors_404_422=True)


def test_pagination_boundaries_ordering_and_status_filter(
    api_client, db_session, db_evidence
):
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    db_session.add_all(_add_segurado(db_session, index, created_at) for index in range(1, 26))
    db_session.commit()
    db_evidence.statements.clear()

    first = api_client.get("/api/v1/recenseados", params={"page": 1, "limit": 10})
    first_selects = [
        statement for statement in db_evidence.statements if statement.upper().startswith("SELECT")
    ]
    second = api_client.get("/api/v1/recenseados", params={"page": 2, "limit": 10})
    third = api_client.get("/api/v1/recenseados", params={"page": 3, "limit": 10})
    active = api_client.get(
        "/api/v1/recenseados", params={"page": 1, "limit": 100, "status": "ativo"}
    )
    excessive_limit = api_client.get("/api/v1/recenseados", params={"limit": 101})
    zero_page = api_client.get("/api/v1/recenseados", params={"page": 0})

    pages = [first.json(), second.json(), third.json()]
    ids = [row["id"] for page in pages for row in page["data"]]
    assert [len(page["data"]) for page in pages] == [10, 10, 5]
    assert pages[0]["meta"]["total"] == 25
    assert pages[2]["meta"]["totalPages"] == 3
    assert ids == sorted(ids, reverse=True)
    assert len(set(ids)) == 25
    assert active.json()["meta"]["total"] == 5
    assert all(row["status"] == "ativo" for row in active.json()["data"])
    assert excessive_limit.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert zero_page.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert len(first_selects) == 2
    db_evidence.record(
        "pagination_and_n_plus_one",
        page_sizes=[10, 10, 5],
        unique_ids=25,
        active_count=5,
        first_page_selects=len(first_selects),
    )


def test_redis_miss_hit_ttl_and_encrypted_payload(
    api_client, redis_client, db_evidence
):
    created = api_client.post("/api/v1/segurados", json=_payload(5)).json()
    db_evidence.statements.clear()
    first = api_client.get("/api/v1/recenseados", params={"page": 1, "limit": 10})
    first_selects = sum(
        statement.upper().startswith("SELECT")
        for statement in db_evidence.statements
    )
    db_evidence.statements.clear()
    second = api_client.get("/api/v1/recenseados", params={"page": 1, "limit": 10})
    keys = [
        key
        for key in redis_client.keys("segurados:list:*")
        if key != "segurados:list:version"
    ]
    cached = " ".join(redis_client.get(key) or "" for key in keys)

    assert first.status_code == second.status_code == status.HTTP_200_OK
    assert first_selects > 0
    assert db_evidence.statements == []
    assert keys
    assert redis_client.ttl(keys[0]) > 0
    assert _payload(5)["cpf"] not in cached
    assert _payload(5)["telefone"] not in cached
    assert _payload(5)["nome"] not in cached
    assert first.json()["data"][0]["id"] == created["id"]
    db_evidence.record(
        "redis_miss_hit_ttl_and_masking",
        miss_queried_database=True,
        hit_avoided_database=True,
        key_exists=True,
        ttl_positive=True,
        sensitive_plaintext_absent=True,
    )


def test_status_change_invalidates_item_and_list_cache(
    api_client, redis_client, db_evidence
):
    created = api_client.post("/api/v1/segurados", json=_payload(6)).json()
    record_id = created["id"]
    item_key = f"segurados:id:{record_id}"
    api_client.get(f"/api/v1/segurados/{record_id}")
    api_client.get("/api/v1/recenseados", params={"status": "pendente"})
    previous_version = int(redis_client.get("segurados:list:version") or 0)

    changed = api_client.patch(
        f"/api/v1/recenseados/{record_id}/status",
        json={"status": "ativo"},
    )
    assert redis_client.get(item_key) is None
    refreshed = api_client.get(f"/api/v1/segurados/{record_id}")

    assert changed.status_code == status.HTTP_200_OK
    assert int(redis_client.get("segurados:list:version")) > previous_version
    assert refreshed.json()["status"] == "ativo"
    db_evidence.record("status_invalidates_cache", item_removed=True, lists_versioned=True)


def test_redis_connection_failure_falls_back_to_database(
    api_client, redis_client, monkeypatch, db_evidence
):
    created = api_client.post("/api/v1/segurados", json=_payload(7)).json()

    def redis_unavailable(*_args, **_kwargs):
        raise RedisConnectionError("test-only Redis outage")

    monkeypatch.setattr(redis_client, "get", redis_unavailable)
    response = api_client.get(f"/api/v1/segurados/{created['id']}")

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["id"] == created["id"]
    db_evidence.record("redis_outage_fallback", database_read_succeeded=True)


def test_wrong_encryption_key_fails_without_exposing_plaintext(
    api_client, monkeypatch, db_evidence
):
    created = api_client.post("/api/v1/segurados", json=_payload(8)).json()
    wrong_key = base64.b64encode(b"x" * 32).decode("ascii")
    monkeypatch.setattr(crypto.settings, "encryption_key", SecretStr(wrong_key))

    response = api_client.get(f"/api/v1/segurados/{created['id']}")

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert _payload(8)["cpf"] not in response.text
    assert _payload(8)["telefone"] not in response.text
    db_evidence.record("wrong_key_failure", controlled_error=True, plaintext_hidden=True)


def test_query_parameters_do_not_execute_sql_injection(api_client, db_evidence):
    api_client.post("/api/v1/segurados", json=_payload(9))
    name_attack = api_client.get(
        "/api/v1/recenseados",
        params={"nome": "' OR 1=1 --"},
    )
    status_attack = api_client.get(
        "/api/v1/recenseados",
        params={"status": "ativo' OR 1=1 --"},
    )

    assert name_attack.status_code == status.HTTP_200_OK
    assert name_attack.json()["meta"]["total"] == 0
    assert status_attack.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    db_evidence.record("sql_injection_parameters", no_data_exposed=True, invalid_status_rejected=True)


def test_application_database_role_is_not_superuser(db_session, db_evidence):
    is_superuser = db_session.scalar(
        text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    )

    assert is_superuser is False
    db_evidence.record("application_role", superuser=False)


def test_explain_uses_email_and_status_indexes(db_session, db_evidence):
    db_session.execute(
        text(
            "INSERT INTO users (id, email, password_hash, is_active) "
            "SELECT md5(i::text)::uuid, 'lookup-' || i || '@example.test', "
            "'masked-test-hash', TRUE FROM generate_series(1, 20000) AS i"
        )
    )
    db_session.execute(
        text(
            "INSERT INTO segurados "
            "(nome, nome_hash, cpf_encrypted, cpf_hash, status, status_validacao) "
            "SELECT 'ciphertext', md5(i::text), 'ciphertext', "
            "md5('cpf:' || i::text), CASE WHEN i = 1 THEN 'ativo' "
            "ELSE 'pendente' END, 'pendente' "
            "FROM generate_series(1, 20000) AS i"
        )
    )
    db_session.execute(text("ANALYZE users"))
    db_session.execute(text("ANALYZE segurados"))
    email_plan = db_session.scalar(
        text(
            "EXPLAIN (FORMAT JSON) SELECT id FROM users "
            "WHERE email = 'lookup-19999@example.test'"
        )
    )
    status_plan = db_session.scalar(
        text("EXPLAIN (FORMAT JSON) SELECT id FROM segurados WHERE status = 'ativo'")
    )

    assert _plan_uses_index(email_plan, "ix_users_email")
    assert _plan_uses_index(status_plan, "ix_segurados_status")
    db_evidence.record("explain_indexes", email_index_used=True, status_index_used=True)


def test_delete_endpoint_is_not_available(api_client, db_evidence):
    created = api_client.post("/api/v1/segurados", json=_payload(10)).json()
    response = api_client.delete(f"/api/v1/segurados/{created['id']}")

    assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    db_evidence.record("delete_endpoint", supported=False, not_applicable=True)
