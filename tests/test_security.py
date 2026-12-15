import unittest
from passlib.context import CryptContext

from app.core.security import (
    hash_password,
    password_needs_rehash,
    verify_password,
)


class PasswordTests(unittest.TestCase):
    def test_hashes_and_verifies_passwords_with_argon2(self) -> None:
        password_hash = hash_password("a-long-test-password")

        self.assertTrue(password_hash.startswith("$argon2id$"))
        self.assertTrue(verify_password("a-long-test-password", password_hash))
        self.assertFalse(verify_password("wrong-password", password_hash))

    def test_legacy_bcrypt_hashes_need_rehash(self) -> None:
        legacy_hash = CryptContext(schemes=["bcrypt"]).hash("a-long-test-password")

        self.assertTrue(verify_password("a-long-test-password", legacy_hash))
        self.assertTrue(password_needs_rehash(legacy_hash))

