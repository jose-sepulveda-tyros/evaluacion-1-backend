"""Rotación, revocación y recuperación HTTP con almacenamiento aislado."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from tests.unit.test_database import _TEST_DB_CONFIG
from app.main import app
from presentation.dependencies import get_session
from presentation.auth_dependencies import get_mailer
from infrastructure.database import Base
from infrastructure.models import CuentaModel
from infrastructure.models.sesion_model import RefreshSessionModel, RecuperacionModel
from infrastructure.security.auth_settings import load_auth_settings

PASSWORD = "Contraseña anterior segura 2026!"
NEW_PASSWORD = "Contraseña nueva segura 2026!"


class TestMailbox:
    """Solo sustituye el transporte SMTP; el token se consume por HTTP real."""
    def __init__(self):
        self.messages = []

    def send_password_reset(self, correo, token):
        self.messages.append((correo, token))


class SessionLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine("sqlite:///" + str(Path(self.temp.name) / "sesiones.db"),
                                    connect_args={"check_same_thread": False})
        event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(self.engine)
        self.env = patch.dict(os.environ, {
            "JWT_SECRET_KEY": "secreto-aleatorio-solo-de-pruebas-sesiones-2026-abcdef",
            "APP_ENV": "development", "AUTH_COOKIE_SECURE": "false",
            "AUTH_TRUSTED_ORIGINS": "http://testserver", "SMTP_HOST": "localhost",
        })
        self.env.start()

        def session_override():
            with Session(self.engine) as session:
                yield session

        self.mailbox = TestMailbox()
        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_mailer] = lambda: self.mailbox
        self.client = TestClient(app)
        self.client.post("/auth/registro", json={"nombre": "Ana Pérez", "carrera": "Informática",
                         "correo": "ana@example.com", "password": PASSWORD})

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.env.stop()
        self.engine.dispose()
        self.temp.cleanup()

    def login(self, client=None, password=PASSWORD):
        response = (client or self.client).post("/auth/login", json={"correo": "ana@example.com", "password": password})
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def reset_request(self, correo="ana@example.com"):
        return self.client.post("/auth/recuperacion/solicitar", json={"correo": correo})

    def confirm_reset(self, token, password=NEW_PASSWORD):
        return self.client.post("/auth/recuperacion/confirmar", json={"token": token, "password": password})

    def test_login_sets_httponly_cookie_but_never_exposes_refresh_in_json_or_db(self):
        response = self.login()
        cookie = response.cookies.get("refresh_token")
        self.assertTrue(cookie)
        self.assertNotIn("refresh_token", response.json())
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertIn("Path=/auth", response.headers["set-cookie"])
        with Session(self.engine) as session:
            stored = session.scalar(select(RefreshSessionModel))
            self.assertNotEqual(stored.token_hash, cookie)
            self.assertEqual(len(stored.token_hash), 64)
            self.assertNotEqual(stored.csrf_hash, response.json()["csrf_token"])

    def test_production_uses_secure_cookie_and_rejects_insecure_configuration(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "AUTH_COOKIE_SECURE": "true",
                                   "AUTH_TRUSTED_ORIGINS": "https://reservas.example.com"}):
            response = self.login()
            self.assertIn("Secure", response.headers["set-cookie"])
            with patch.dict(os.environ, {"AUTH_COOKIE_SECURE": "false"}):
                with self.assertRaises(ValueError):
                    load_auth_settings()

    def test_refresh_rotates_cookie_and_old_token_revokes_entire_family(self):
        login = self.login()
        old_cookie = login.cookies.get("refresh_token")
        old_csrf = login.json()["csrf_token"]
        renewed = self.client.post("/auth/refresh", headers={"X-CSRF-Token": old_csrf})
        self.assertEqual(renewed.status_code, 200, renewed.text)
        new_cookie = renewed.cookies.get("refresh_token")
        self.assertNotEqual(old_cookie, new_cookie)
        self.assertNotEqual(old_csrf, renewed.json()["csrf_token"])
        replay = self.client.post("/auth/refresh", headers={"Cookie": "refresh_token=" + old_cookie, "X-CSRF-Token": old_csrf})
        self.assertEqual(replay.status_code, 401)
        self.assertEqual(self.client.post("/auth/refresh", headers={"Cookie": "refresh_token=" + new_cookie,
            "X-CSRF-Token": renewed.json()["csrf_token"]}).status_code, 401)

    def test_refresh_needs_cookie_and_session_bound_csrf(self):
        self.assertEqual(self.client.post("/auth/refresh").status_code, 401)
        login = self.login()
        self.assertEqual(self.client.post("/auth/refresh").status_code, 403)
        self.assertEqual(self.client.post("/auth/refresh", headers={"X-CSRF-Token": "incorrecto"}).status_code, 403)
        self.assertEqual(self.client.post("/auth/refresh", headers={"X-CSRF-Token": login.json()["csrf_token"]}).status_code, 200)

    def test_untrusted_origin_cannot_login_refresh_or_logout(self):
        self.assertEqual(self.client.post("/auth/login", headers={"Origin": "https://malicioso.example"},
            json={"correo": "ana@example.com", "password": PASSWORD}).status_code, 403)
        login = self.login()
        for path in ("/auth/refresh", "/auth/logout"):
            self.assertEqual(self.client.post(path, headers={"Origin": "https://malicioso.example",
                "X-CSRF-Token": login.json()["csrf_token"]}).status_code, 403)

    def test_logout_revokes_refresh_and_clears_cookie_access_lasts_until_expiry(self):
        login = self.login()
        cookie = login.cookies.get("refresh_token")
        csrf = login.json()["csrf_token"]
        response = self.client.post("/auth/logout", headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.assertEqual(self.client.post("/auth/refresh", headers={"Cookie": "refresh_token=" + cookie,
            "X-CSRF-Token": csrf}).status_code, 401)
        self.assertEqual(self.client.get("/auth/me", headers={"Authorization": "Bearer " + login.json()["access_token"]}).status_code, 200)

    def test_expired_or_inactive_sessions_cannot_refresh(self):
        login = self.login()
        with Session(self.engine) as session:
            row = session.scalar(select(RefreshSessionModel))
            row.expires_at = int(time.time()) - 1
            session.commit()
        self.assertEqual(self.client.post("/auth/refresh", headers={"X-CSRF-Token": login.json()["csrf_token"]}).status_code, 401)
        login = self.login()
        with Session(self.engine) as session:
            account = session.scalar(select(CuentaModel))
            account.activo = False
            session.commit()
        self.assertEqual(self.client.post("/auth/refresh", headers={"X-CSRF-Token": login.json()["csrf_token"]}).status_code, 401)

    def test_refresh_survives_new_service_and_keeps_absolute_expiration(self):
        login = self.login()
        with Session(self.engine) as session:
            expiry = session.scalar(select(RefreshSessionModel.expires_at))
        with TestClient(app) as other:
            renewed = other.post("/auth/refresh", headers={"Cookie": "refresh_token=" + login.cookies.get("refresh_token"),
                "X-CSRF-Token": login.json()["csrf_token"]})
        self.assertEqual(renewed.status_code, 200, renewed.text)
        with Session(self.engine) as session:
            self.assertEqual(set(session.scalars(select(RefreshSessionModel.expires_at))), {expiry})

    def test_reset_request_is_generic_and_token_is_delivered_only_to_mailbox(self):
        known = self.reset_request()
        unknown = self.reset_request("nadie@example.com")
        self.assertEqual(known.status_code, 202)
        self.assertEqual(known.json(), unknown.json())
        self.assertEqual(len(self.mailbox.messages), 1)
        correo, token = self.mailbox.messages[0]
        self.assertEqual(correo, "ana@example.com")
        self.assertNotIn(token, known.text)
        with Session(self.engine) as session:
            reset = session.scalar(select(RecuperacionModel))
            self.assertTrue(reset.jti)

    def test_reset_changes_password_once_and_invalidates_all_prior_credentials(self):
        first = self.login()
        with TestClient(app) as other:
            second = self.login(other)
        self.reset_request()
        first_reset = self.mailbox.messages[-1][1]
        self.reset_request()
        second_reset = self.mailbox.messages[-1][1]
        self.assertEqual(self.confirm_reset(first_reset).status_code, 204)
        self.assertEqual(self.confirm_reset(first_reset).status_code, 400)
        self.assertEqual(self.confirm_reset(second_reset).status_code, 400)
        for login in (first, second):
            self.assertEqual(self.client.get("/auth/me", headers={"Authorization": "Bearer " + login.json()["access_token"]}).status_code, 401)
            self.assertEqual(self.client.post("/auth/refresh", headers={"Cookie": "refresh_token=" + login.cookies.get("refresh_token"),
                "X-CSRF-Token": login.json()["csrf_token"]}).status_code, 401)
        self.assertEqual(self.client.post("/auth/login", json={"correo": "ana@example.com", "password": PASSWORD}).status_code, 401)
        self.login(password=NEW_PASSWORD)

    def test_access_token_cannot_reset_and_reset_token_cannot_access_api(self):
        login = self.login()
        self.assertEqual(self.confirm_reset(login.json()["access_token"]).status_code, 400)
        self.reset_request()
        token = self.mailbox.messages[-1][1]
        self.assertEqual(self.client.get("/auth/me", headers={"Authorization": "Bearer " + token}).status_code, 401)

    def test_reset_password_policy_does_not_consume_token_when_validation_fails(self):
        self.reset_request()
        token = self.mailbox.messages[-1][1]
        for password in ("a" * 11, 123):
            self.assertEqual(self.confirm_reset(token, password).status_code, 422)
        self.assertEqual(self.confirm_reset(token, "a" * 12).status_code, 204)

    def test_reset_expired_tampered_or_unknown_token_is_rejected(self):
        self.reset_request()
        token = self.mailbox.messages[-1][1]
        self.assertEqual(self.confirm_reset(token[:-10] + "manipulado").status_code, 400)
        with Session(self.engine) as session:
            reset = session.scalar(select(RecuperacionModel))
            reset.expires_at = int(time.time()) - 1
            session.commit()
        self.assertEqual(self.confirm_reset(token).status_code, 400)

    def test_reset_rate_limit_does_not_lock_account_login(self):
        for _ in range(3):
            self.assertEqual(self.reset_request().status_code, 202)
        self.assertEqual(self.reset_request().status_code, 429)
        self.login()


if __name__ == "__main__":
    unittest.main()
