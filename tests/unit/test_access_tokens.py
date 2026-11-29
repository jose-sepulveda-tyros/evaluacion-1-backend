import json
import unittest
from base64 import urlsafe_b64encode
from datetime import datetime, timezone

import jwt

from infrastructure.security.access_tokens import (
    AccessTokenManager,
    InvalidAccessTokenError,
)


# Clave exclusiva de pruebas; no debe usarse en un entorno desplegado.
TEST_SECRET = "clave-exclusiva-de-pruebas-jwt-2026-abcdef-no-usar-en-produccion-123456789"


class AccessTokenTests(unittest.TestCase):
    def setUp(self):
        self.manager = AccessTokenManager(TEST_SECRET)
        now = int(datetime.now(timezone.utc).timestamp())
        self.payload = {
            "sub": "2",
            "iat": now - 10,
            "exp": now + 300,
            "iss": "reservas-api",
            "aud": "reservas-api",
            "purpose": "access",
            "jti": "identificador-unico-de-prueba",
            "ver": 0,
        }

    def test_created_token_identifies_user_and_expires_in_fifteen_minutes(self):
        token = self.manager.create_token(2)
        claims = self.manager.validate_token(token)

        self.assertEqual(claims.sub, "2")
        self.assertEqual(claims.purpose, "access")
        self.assertEqual(claims.exp - claims.iat, 900)
        self.assertNotIn("password", claims.model_dump())
        decoded = jwt.decode(
            token, TEST_SECRET, algorithms=["HS256"],
            issuer="reservas-api", audience="reservas-api",
        )
        self.assertEqual(decoded["sub"], "2")

    def test_tokens_have_different_identifiers(self):
        first = self.manager.validate_token(self.manager.create_token(2))
        second = self.manager.validate_token(self.manager.create_token(2))

        self.assertNotEqual(first.jti, second.jti)

    def test_altered_payload_without_new_signature_is_rejected(self):
        token = self.manager.create_token(2)
        header, _, signature = token.split(".")
        forged_payload = urlsafe_b64encode(
            json.dumps({**self.payload, "sub": "1"}).encode()
        ).rstrip(b"=").decode()

        with self.assertRaises(InvalidAccessTokenError):
            self.manager.validate_token(f"{header}.{forged_payload}.{signature}")

    def test_other_signing_key_is_rejected(self):
        token = jwt.encode(self.payload, "otra-clave-de-prueba-de-32-bytes-minimo", algorithm="HS256")

        with self.assertRaises(InvalidAccessTokenError):
            self.manager.validate_token(token)

    def test_unsigned_or_unapproved_algorithm_is_rejected(self):
        for algorithm, key in (("none", ""), ("HS384", TEST_SECRET)):
            with self.subTest(algorithm=algorithm):
                token = jwt.encode(self.payload, key, algorithm=algorithm)
                with self.assertRaises(InvalidAccessTokenError):
                    self.manager.validate_token(token)

    def test_expired_token_is_rejected_without_waiting(self):
        self.payload.update(iat=self.payload["iat"] - 900, exp=self.payload["iat"] - 1)
        token = jwt.encode(self.payload, TEST_SECRET, algorithm="HS256")

        with self.assertRaises(InvalidAccessTokenError):
            self.manager.validate_token(token)

    def test_missing_required_claim_is_rejected(self):
        for claim in ("sub", "iat", "exp", "iss", "aud", "purpose", "jti", "ver"):
            with self.subTest(claim=claim):
                payload = dict(self.payload)
                del payload[claim]
                token = jwt.encode(payload, TEST_SECRET, algorithm="HS256")
                with self.assertRaises(InvalidAccessTokenError):
                    self.manager.validate_token(token)

    def test_wrong_purpose_issuer_or_audience_is_rejected(self):
        for claim, value in (("purpose", "reset"), ("iss", "otra-api"), ("aud", "otra-api")):
            with self.subTest(claim=claim):
                payload = {**self.payload, claim: value}
                token = jwt.encode(payload, TEST_SECRET, algorithm="HS256")
                with self.assertRaises(InvalidAccessTokenError):
                    self.manager.validate_token(token)

    def test_invalid_claim_types_and_subjects_are_rejected(self):
        for claim, value in (("sub", None), ("sub", ""), ("sub", "0"), ("sub", "-2"),
                             ("sub", 2), ("exp", str(self.payload["exp"])),
                             ("iat", True), ("jti", "")):
            with self.subTest(claim=claim, value=value):
                payload = {**self.payload, claim: value}
                token = jwt.encode(payload, TEST_SECRET, algorithm="HS256")
                with self.assertRaises(InvalidAccessTokenError):
                    self.manager.validate_token(token)

    def test_future_issue_time_or_excessive_lifetime_is_rejected(self):
        for changes in ({"iat": self.payload["exp"] - 10},
                        {"exp": self.payload["iat"] + 901}):
            with self.subTest(changes=changes):
                token = jwt.encode({**self.payload, **changes}, TEST_SECRET, algorithm="HS256")
                with self.assertRaises(InvalidAccessTokenError):
                    self.manager.validate_token(token)

    def test_malformed_token_is_rejected(self):
        for token in ("", "no-es-un-jwt", "a.b.c"):
            with self.subTest(token=token):
                with self.assertRaises(InvalidAccessTokenError):
                    self.manager.validate_token(token)

    def test_missing_or_short_secret_is_configuration_error(self):
        for secret in (None, "", "corta", " " * 32):
            with self.subTest(secret=secret):
                with self.assertRaises(ValueError):
                    AccessTokenManager(secret)

    def test_configured_issuer_and_audience_are_used_for_issuance_and_validation(self):
        manager = AccessTokenManager(TEST_SECRET, issuer="emisor-uct", audience="api-uct")
        token = manager.create_token(2)

        claims = manager.validate_token(token)
        self.assertEqual(claims.iss, "emisor-uct")
        self.assertEqual(claims.aud, "api-uct")
        with self.assertRaises(InvalidAccessTokenError):
            self.manager.validate_token(token)

    def test_invalid_user_id_cannot_be_used_to_create_token(self):
        for user_id in (None, 0, -1, True, "2"):
            with self.subTest(user_id=user_id):
                with self.assertRaises(ValueError):
                    self.manager.create_token(user_id)


if __name__ == "__main__":
    unittest.main()
