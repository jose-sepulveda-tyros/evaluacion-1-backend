import unittest

from infrastructure.security.passwords import Argon2PasswordHasher


class PasswordHasherTests(unittest.TestCase):
    def setUp(self):
        self.hasher = Argon2PasswordHasher()

    def test_hash_uses_argon2id_and_accepts_correct_password(self):
        password = "Una contraseña de prueba 2026!"
        password_hash = self.hasher.hash_password(password)

        self.assertTrue(password_hash.startswith("$argon2id$"))
        self.assertNotEqual(password_hash, password)
        self.assertTrue(self.hasher.verify_password(password, password_hash))

    def test_same_password_produces_different_hashes(self):
        password = "Otra contraseña de prueba!"
        first = self.hasher.hash_password(password)
        second = self.hasher.hash_password(password)

        self.assertNotEqual(first, second)
        self.assertTrue(self.hasher.verify_password(password, first))
        self.assertTrue(self.hasher.verify_password(password, second))

    def test_wrong_password_is_rejected(self):
        password_hash = self.hasher.hash_password("Contraseña correcta!")

        self.assertFalse(
            self.hasher.verify_password("Contraseña incorrecta!", password_hash)
        )

    def test_invalid_hash_is_rejected_without_crashing(self):
        for invalid_hash in ("", "texto sin hash", "$argon2id$hash-incompleto"):
            with self.subTest(invalid_hash=invalid_hash):
                self.assertFalse(
                    self.hasher.verify_password("Contraseña de prueba!", invalid_hash)
                )

    def test_password_whitespace_is_preserved(self):
        password_hash = self.hasher.hash_password("  Contraseña con espacios!  ")

        self.assertTrue(
            self.hasher.verify_password("  Contraseña con espacios!  ", password_hash)
        )
        self.assertFalse(
            self.hasher.verify_password("Contraseña con espacios!", password_hash)
        )

    def test_long_unicode_password_is_not_truncated(self):
        password = "contraseña-áéíóú-" * 20
        password_hash = self.hasher.hash_password(password)

        self.assertTrue(self.hasher.verify_password(password, password_hash))
        self.assertFalse(self.hasher.verify_password(password + "x", password_hash))


if __name__ == "__main__":
    unittest.main()
