import unittest

from app.core.crypto import (
    decrypt_text,
    encrypt_text,
    hash_cpf,
    hash_matricula,
    hash_nome,
)


class CryptoTests(unittest.TestCase):
    def test_encrypts_with_a_random_nonce_and_decrypts(self) -> None:
        first = encrypt_text("52998224725")
        second = encrypt_text("52998224725")

        self.assertNotEqual(first, second)
        self.assertEqual(decrypt_text(first), "52998224725")

    def test_cpf_hash_is_deterministic(self) -> None:
        self.assertEqual(hash_cpf("52998224725"), hash_cpf("52998224725"))

    def test_name_hash_matches_normalized_exact_names(self) -> None:
        self.assertEqual(hash_nome(" Maria  da Silva "), hash_nome("maria da silva"))

    def test_registration_hash_is_deterministic(self) -> None:
        self.assertEqual(hash_matricula("MAT-123"), hash_matricula("MAT-123"))

