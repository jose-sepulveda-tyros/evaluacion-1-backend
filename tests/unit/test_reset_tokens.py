"""El permiso de recuperación no es intercambiable con un access JWT."""
import hashlib
import hmac
import time
import unittest

import jwt
from domain.sesion import RecuperacionInvalidaError
from infrastructure.security.reset_tokens import ResetTokenManager
from infrastructure.security.access_tokens import AccessTokenManager

SECRET = "clave-exclusiva-tests-reset-jwt-2026-abcdef-123456"


class ResetTokenTests(unittest.TestCase):
    def setUp(self):
        self.manager = ResetTokenManager(SECRET)
        now = int(time.time())
        self.payload = {"sub": "2", "iat": now - 10, "exp": now + 300,
            "iss": "reservas-api", "aud": "reservas-api:password-reset",
            "purpose": "password_reset", "jti": "a" * 32, "ver": 0}
        self.signing_key = hmac.new(SECRET.encode(), b"reservas-password-reset-v1", hashlib.sha256).digest()

    def signed(self, payload, algorithm="HS256"):
        return jwt.encode(payload, self.signing_key, algorithm=algorithm)

    def test_reset_expiration_is_ten_minutes_and_jti_is_unique(self):
        first = self.manager.validate_token(self.manager.create_token(2, 3))
        second = self.manager.validate_token(self.manager.create_token(2, 3))
        self.assertEqual(first.exp - first.iat, 600)
        self.assertEqual(first.ver, 3)
        self.assertNotEqual(first.jti, second.jti)

    def test_expired_reset_jwt_is_rejected_without_waiting(self):
        payload = {**self.payload, "iat": self.payload["iat"] - 600, "exp": self.payload["iat"] - 1}
        with self.assertRaises(RecuperacionInvalidaError):
            self.manager.validate_token(self.signed(payload))

    def test_missing_claims_are_rejected(self):
        for claim in self.payload:
            with self.subTest(claim=claim):
                payload = dict(self.payload)
                del payload[claim]
                with self.assertRaises(RecuperacionInvalidaError):
                    self.manager.validate_token(self.signed(payload))

    def test_wrong_types_purpose_audience_and_lifetime_are_rejected(self):
        for key, value in (("sub", None), ("sub", "0"), ("ver", True), ("ver", -1),
            ("purpose", "access"), ("aud", "reservas-api"), ("iss", "otra-api"),
            ("exp", self.payload["iat"] + 601), ("iat", str(self.payload["iat"])), ("jti", "")):
            with self.subTest(key=key, value=value):
                with self.assertRaises(RecuperacionInvalidaError):
                    self.manager.validate_token(self.signed({**self.payload, key: value}))

    def test_other_key_unsigned_tokens_and_access_tokens_are_rejected(self):
        tokens = (
            jwt.encode(self.payload, "otra-clave-exclusiva-de-tests-2026-abcdef", algorithm="HS256"),
            jwt.encode(self.payload, "", algorithm="none"),
            AccessTokenManager(SECRET).create_token(2),
        )
        for token in tokens:
            with self.subTest(token_kind=token.split(".")[0]):
                with self.assertRaises(RecuperacionInvalidaError):
                    self.manager.validate_token(token)

    def test_missing_or_short_secret_is_rejected(self):
        for key in (None, "", "corta", " " * 32):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    ResetTokenManager(key)
