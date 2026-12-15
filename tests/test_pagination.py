import unittest
from datetime import UTC, datetime
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.crypto import encrypt_text, hash_cpf, hash_nome
from app.db.base import Base
from app.models.segurado import Segurado
from app.schemas.segurado import StatusRecenseado
from app.services.segurado_service import list_segurados


class PaginationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.redis = Mock()
        self.redis.get.return_value = None
        self.db.add_all(
            [
                self._record(1, "11111111111", datetime(2025, 1, 1, tzinfo=UTC)),
                self._record(2, "22222222222", datetime(2025, 2, 1, tzinfo=UTC)),
                self._record(3, "33333333333", datetime(2025, 2, 1, tzinfo=UTC)),
            ]
        )
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    @staticmethod
    def _record(record_id: int, cpf: str, created_at: datetime) -> Segurado:
        name = f"Segurado {record_id}"
        return Segurado(
            id=record_id,
            nome_encrypted=encrypt_text(name),
            nome_hash=hash_nome(name),
            cpf_encrypted=encrypt_text(cpf),
            cpf_hash=hash_cpf(cpf),
            telefone_encrypted=None,
            endereco_encrypted=None,
            matricula_encrypted=None,
            matricula_hash=None,
            idade=30,
            is_demo=False,
            status_validacao="pendente",
            status=(
                StatusRecenseado.ATIVO.value
                if record_id == 3
                else StatusRecenseado.PENDENTE.value
            ),
            created_at=created_at,
        )

    def test_returns_stable_pages_and_the_public_response_shape(self) -> None:
        page = list_segurados(
            self.db, self.redis, "user-1", 1, 1, None, None, None, None
        )

        self.assertEqual([item.id for item in page.data], [3])
        self.assertEqual(page.meta.total, 3)
        self.assertEqual(page.meta.total_pages, 3)
        self.assertEqual(
            page.model_dump(mode="json", by_alias=True)["meta"],
            {"page": 1, "limit": 1, "total": 3, "totalPages": 3},
        )
        cached_value = self.redis.set.call_args.args[1]
        self.assertNotIn("33333333333", cached_value)

    def test_filters_by_recenseado_status_and_exact_name(self) -> None:
        page = list_segurados(
            self.db, self.redis, "user-1", 1, 10, "Segurado 3", None, None, "ativo"
        )

        self.assertEqual([item.id for item in page.data], [3])
        self.assertEqual(page.meta.total, 1)
