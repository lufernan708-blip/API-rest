import unittest
from datetime import UTC, datetime
from unittest.mock import Mock

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_text
from app.db.base import Base
from app.models.segurado import Segurado
from app.schemas.segurado import SeguradoCreate, StatusRecenseado
from app.services.segurado_service import (
    create_segurado,
    get_segurado,
    update_recenseado_status,
)


class SeguradoServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.redis = Mock()
        self.redis.get.return_value = None

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_persists_sensitive_fields_encrypted_and_reads_them_decrypted(self) -> None:
        payload = SeguradoCreate(
            nome="Pessoa de Teste",
            cpf="529.982.247-25",
            telefone="+55 11 99999-9999",
            matricula="MAT-123",
            idade=34,
            endereco={
                "logradouro": "Rua de Teste",
                "bairro": "Centro",
                "cidade": "Recife",
                "uf": "PE",
                "cep": "50010-000",
            },
        )

        created = create_segurado(self.db, self.redis, payload)
        stored = self.db.scalar(select(Segurado).where(Segurado.id == created.id))
        if stored is None:
            self.fail("Segurado recém-criado não encontrado")
        if stored.telefone_encrypted is None:
            self.fail("Telefone criptografado não foi armazenado")
        if stored.endereco_encrypted is None:
            self.fail("Endereço criptografado não foi armazenado")
        read = get_segurado(self.db, self.redis, created.id)
        if read.endereco is None:
            self.fail("Endereço descriptografado não foi retornado")

        self.assertNotEqual(stored.cpf_encrypted, payload.cpf)
        self.assertNotEqual(stored.nome_encrypted, payload.nome)
        self.assertNotEqual(stored.matricula_encrypted, payload.matricula)
        self.assertEqual(decrypt_text(stored.nome_encrypted), payload.nome)
        self.assertEqual(
            decrypt_text(stored.matricula_encrypted), payload.matricula
        )
        self.assertEqual(decrypt_text(stored.cpf_encrypted), "52998224725")
        self.assertEqual(
            decrypt_text(stored.telefone_encrypted), "+55 11 99999-9999"
        )
        self.assertIn("Rua de Teste", decrypt_text(stored.endereco_encrypted))
        self.assertEqual(read.cpf, "52998224725")
        self.assertEqual(read.nome, payload.nome)
        self.assertEqual(read.telefone, "+55 11 99999-9999")
        self.assertEqual(read.matricula, payload.matricula)
        self.assertEqual(read.endereco.logradouro, "Rua de Teste")
        self.assertNotIn("nome_encrypted", read.model_dump())
        self.assertNotIn("matricula_hash", read.model_dump())
        self.assertNotIn("52998224725", self.redis.set.call_args.args[1])
        self.assertNotIn("Pessoa de Teste", self.redis.set.call_args.args[1])
        self.assertNotIn("MAT-123", self.redis.set.call_args.args[1])
        self.assertNotIn("Rua de Teste", self.redis.set.call_args.args[1])

    def test_status_changes_both_ways_and_invalidates_item_and_lists(self) -> None:
        created = create_segurado(
            self.db,
            self.redis,
            SeguradoCreate(nome="Pessoa Teste", cpf="52998224725", idade=34),
        )
        stored = self.db.get(Segurado, created.id)
        if stored is None:
            self.fail("Segurado recém-criado não encontrado")
        stored.updated_at = datetime(2020, 1, 1, tzinfo=UTC)
        self.db.commit()
        self.redis.delete.reset_mock()
        self.redis.incr.reset_mock()

        active = update_recenseado_status(
            self.db, self.redis, created.id, StatusRecenseado.ATIVO
        )

        self.assertEqual(active.status, StatusRecenseado.ATIVO)
        updated_record = self.db.get(Segurado, created.id)
        if updated_record is None:
            self.fail("Segurado atualizado não encontrado")
        updated_at = updated_record.updated_at.replace(tzinfo=UTC)
        self.assertGreater(updated_at, datetime(2020, 1, 1, tzinfo=UTC))
        self.redis.delete.assert_called_once_with(f"segurados:id:{created.id}")
        self.redis.incr.assert_called_once()

        pending = update_recenseado_status(
            self.db, self.redis, created.id, StatusRecenseado.PENDENTE
        )
        self.assertEqual(pending.status, StatusRecenseado.PENDENTE)

    def test_status_change_returns_404_for_missing_record(self) -> None:
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as error:
            update_recenseado_status(
                self.db, self.redis, 999, StatusRecenseado.ATIVO
            )

        self.assertEqual(error.exception.status_code, 404)
