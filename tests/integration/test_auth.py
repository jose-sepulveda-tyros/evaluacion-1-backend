"""Flujo HTTP real en proceso con BD aislada; nunca usa la BD de desarrollo."""
import os
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout, redirect_stderr

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from tests.unit.test_database import _TEST_DB_CONFIG
from app.main import app
from presentation.dependencies import get_session
from infrastructure.database import Base
from infrastructure.models import EstudianteModel, SalaModel
from infrastructure.models.cuenta_model import CuentaModel, IntentoLoginModel
from infrastructure.security.passwords import Argon2PasswordHasher


TEST_SECRET = "clave-jwt-exclusiva-de-tests-no-usar-en-produccion-2026"
PASSWORD = "Una contraseña segura 2026!"


class AuthFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine(
            "sqlite:///" + str(Path(self.temp.name) / "auth.db"),
            connect_args={"check_same_thread": False},
        )
        event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(self.engine)
        self.env = patch.dict(os.environ, {"JWT_SECRET_KEY": TEST_SECRET,
            "APP_ENV": "development", "AUTH_COOKIE_SECURE": "false",
            "AUTH_TRUSTED_ORIGINS": "http://testserver", "SMTP_HOST": "localhost"})
        self.env.start()

        def session_override():
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_session] = session_override
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.env.stop()
        self.engine.dispose()
        self.temp.cleanup()

    def register(self, correo="ana@example.com", **extra):
        return self.client.post("/auth/registro", json={
            "nombre": "Ana Pérez", "carrera": "Informática",
            "correo": correo, "password": PASSWORD, **extra,
        })

    def login(self, correo="ana@example.com", password=PASSWORD):
        return self.client.post("/auth/login", json={"correo": correo, "password": password})

    def headers(self, correo="ana@example.com"):
        response = self.login(correo)
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    def admin_headers(self):
        with Session(self.engine) as session:
            session.add(CuentaModel(
                correo="admin@example.com", password_hash=Argon2PasswordHasher().hash_password(PASSWORD),
                rol="admin", estudiante_id=None, activo=True, credential_version=0,
            ))
            session.commit()
        return self.headers("admin@example.com")

    def test_registration_creates_profile_and_hashed_account_atomically(self):
        response = self.register()
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertEqual(data["rol"], "estudiante")
        self.assertGreater(data["id"], 0)
        self.assertGreater(data["estudiante_id"], 0)
        self.assertNotIn("password", data)
        self.assertNotIn("password_hash", data)
        with Session(self.engine) as session:
            cuenta = session.scalar(select(CuentaModel))
            self.assertTrue(cuenta.password_hash.startswith("$argon2id$"))
            self.assertEqual(session.get(EstudianteModel, cuenta.estudiante_id).correo, "ana@example.com")

    def test_duplicate_case_insensitive_email_does_not_create_orphan_profile(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.register("ANA@example.com").status_code, 409)
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(EstudianteModel)), 1)
            self.assertEqual(session.scalar(select(func.count()).select_from(CuentaModel)), 1)

    def test_register_cannot_claim_existing_student_profile(self):
        with Session(self.engine) as session:
            session.add(EstudianteModel(nombre="Ana Pérez", carrera="Informática", correo="ana@example.com", activo=True))
            session.commit()
        self.assertEqual(self.register().status_code, 409)
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(CuentaModel)), 0)

    def test_registration_validates_password_email_and_forbids_privileges(self):
        for extra in ({"password": "a" * 11}, {"password": 123}, {"correo": "no-correo"},
                      {"rol": "admin"}, {"estudiante_id": 1}, {"activo": True}):
            with self.subTest(extra=extra):
                response = self.register(**extra)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertNotIn(PASSWORD, response.text)
        self.assertEqual(self.register(password="a" * 12).status_code, 201)

    def test_login_and_me_do_not_expose_hash_or_cache_tokens(self):
        self.register()
        response = self.login("ANA@example.com")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["token_type"], "bearer")
        self.assertEqual(response.json()["expires_in"], 900)
        self.assertEqual(response.headers["cache-control"], "no-store")
        me = self.client.get("/auth/me", headers=self.headers())
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["correo"], "ana@example.com")
        self.assertNotIn("password", me.text)

    def test_invalid_credentials_are_generic_and_inactive_user_is_rejected(self):
        self.register()
        wrong = self.login(password="incorrecta")
        unknown = self.login("nadie@example.com")
        with Session(self.engine) as session:
            cuenta = session.scalar(select(CuentaModel))
            cuenta.activo = False
            session.commit()
        inactive = self.login()
        for response in (wrong, unknown, inactive):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json(), wrong.json())
            self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_persisted_login_limit_survives_new_client_and_returns_retry_after(self):
        for _ in range(5):
            self.assertEqual(self.login(password="incorrecta").status_code, 401)
        with TestClient(app) as other_client:
            response = other_client.post("/auth/login", json={"correo": "ana@example.com", "password": PASSWORD})
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["retry-after"]), 0)
        with Session(self.engine) as session:
            self.assertGreater(session.scalar(select(func.count()).select_from(IntentoLoginModel)), 0)

    def test_expired_login_window_allows_new_attempt_without_sleep(self):
        self.register()
        for _ in range(5):
            self.login(password="incorrecta")
        self.assertEqual(self.login().status_code, 429)
        with Session(self.engine) as session:
            for counter in session.scalars(select(IntentoLoginModel)):
                counter.inicio = int(time.time()) - 901
            session.commit()
        self.assertEqual(self.login().status_code, 200)

    def test_ip_limit_also_limits_attempts_across_different_emails(self):
        for n in range(30):
            response = self.login(f"desconocido{n}@example.com", "incorrecta")
            self.assertEqual(response.status_code, 401, response.text)
        self.assertEqual(self.login("otra@example.com").status_code, 429)

    def test_missing_malformed_and_deleted_account_tokens_return_401(self):
        self.register()
        headers = self.headers()
        for auth in ({}, {"Authorization": "Bearer incorrecto"}, {"Authorization": "Basic abc"}):
            response = self.client.get("/auth/me", headers=auth)
            self.assertEqual(response.status_code, 401)
        with Session(self.engine) as session:
            cuenta = session.scalar(select(CuentaModel))
            session.delete(cuenta)
            session.commit()
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 401)

    def test_deactivated_profile_or_changed_credentials_invalidates_access(self):
        self.register()
        headers = self.headers()
        with Session(self.engine) as session:
            cuenta = session.scalar(select(CuentaModel))
            cuenta.credential_version += 1
            session.commit()
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 401)
        headers = self.headers()
        with Session(self.engine) as session:
            profile = session.scalar(select(EstudianteModel))
            profile.activo = False
            session.commit()
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 401)

    def test_all_business_endpoints_require_token(self):
        for method, path in (("GET", "/reservas"), ("GET", "/salas"), ("GET", "/estudiantes"),
                             ("GET", "/incidencias"), ("GET", "/reservas/1"),
                             ("POST", "/salas"), ("PUT", "/reservas/1"), ("DELETE", "/reservas/1")):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.client.request(method, path).status_code, 401)

    def test_admin_can_manage_rooms_student_gets_403(self):
        self.register()
        student = self.headers()
        data = {"nombre": "Sala segura", "capacidad": 4, "ubicacion": "Piso 1", "equipamiento": []}
        self.assertEqual(self.client.post("/salas", json=data, headers=student).status_code, 403)
        self.assertEqual(self.client.post("/salas", json=data, headers=self.admin_headers()).status_code, 201)
        self.assertEqual(self.client.get("/salas", headers=student).status_code, 200)
        self.assertEqual(self.client.get("/estudiantes", headers=student).status_code, 403)

    def test_admin_command_creates_hashed_account_without_academic_profile(self):
        from presentation.commands import crear_admin
        output = io.StringIO()
        with patch.object(crear_admin, "SessionLocal", side_effect=lambda: Session(self.engine)), \
             patch("builtins.input", return_value="ADMIN@example.com"), \
             patch.object(crear_admin.getpass, "getpass", side_effect=[PASSWORD, PASSWORD]), \
             redirect_stdout(output):
            self.assertEqual(crear_admin.main(), 0)
        with Session(self.engine) as session:
            account = session.scalar(select(CuentaModel))
            self.assertEqual(account.rol, "admin")
            self.assertEqual(account.correo, "admin@example.com")
            self.assertIsNone(account.estudiante_id)
            self.assertTrue(Argon2PasswordHasher().verify_password(PASSWORD, account.password_hash))
        self.assertNotIn(PASSWORD, output.getvalue())

    def test_admin_command_rejects_short_or_mismatched_password_without_creating_account(self):
        from presentation.commands import crear_admin
        for passwords in (("corta", "corta"), (PASSWORD, "otra")):
            with self.subTest(passwords_match=passwords[0] == passwords[1]), \
                 patch("builtins.input", return_value="admin@example.com"), \
                 patch.object(crear_admin.getpass, "getpass", side_effect=passwords), \
                 redirect_stderr(io.StringIO()):
                self.assertEqual(crear_admin.main(), 1)
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(CuentaModel)), 0)

    def test_student_can_only_create_list_update_and_delete_own_reservations(self):
        first = self.register().json()
        second = self.register("otro@example.com").json()
        student = self.headers()
        other = self.headers("otro@example.com")
        admin = self.admin_headers()
        room = self.client.post("/salas", json={"nombre": "Sala segura", "capacidad": 4,
            "ubicacion": "Piso 1", "equipamiento": []}, headers=admin).json()
        data = {"sala_id": room["id"], "estudiante_id": first["estudiante_id"],
                "fecha": "2026-12-10", "hora_inicio": "10:00", "hora_fin": "11:00",
                "cantidad_personas": 2, "estado": "activa"}
        created = self.client.post("/reservas", json=data, headers=student)
        self.assertEqual(created.status_code, 201, created.text)
        path = "/reservas/" + str(created.json()["id"])
        self.assertEqual(self.client.get("/reservas", headers=other).json()["total"], 0)
        self.assertEqual(self.client.get("/reservas", headers=admin).json()["total"], 1)
        self.assertEqual(self.client.get("/reservas?estudiante_id=" + str(first["estudiante_id"]), headers=other).status_code, 403)
        for method in ("GET", "PUT", "DELETE"):
            self.assertEqual(self.client.request(method, path, json=data if method == "PUT" else None, headers=other).status_code, 403)
        reassigned = {**data, "estudiante_id": second["estudiante_id"]}
        self.assertEqual(self.client.put(path, json=reassigned, headers=student).status_code, 403)
        self.assertEqual(self.client.post("/reservas", json=reassigned, headers=student).status_code, 403)
        self.assertEqual(self.client.put(path, json=data, headers=student).status_code, 200)
        self.assertEqual(self.client.delete(path, headers=student).status_code, 204)

    def test_incidence_management_and_student_profile_permissions(self):
        first = self.register().json()
        second = self.register("otro@example.com").json()
        student = self.headers()
        self.assertEqual(self.client.get("/estudiantes/" + str(first["estudiante_id"]), headers=student).status_code, 200)
        self.assertEqual(self.client.get("/estudiantes/" + str(second["estudiante_id"]), headers=student).status_code, 403)
        self.assertEqual(self.client.get("/incidencias", headers=student).status_code, 403)
        self.assertEqual(self.client.put("/incidencias/1", json={"resuelto": True}, headers=student).status_code, 403)

    def test_student_cannot_create_already_resolved_incident(self):
        self.register()
        student = self.headers()
        admin = self.admin_headers()
        room = self.client.post("/salas", json={"nombre": "Sala segura", "capacidad": 4,
            "ubicacion": "Piso 1", "equipamiento": []}, headers=admin).json()
        payload = {"sala_id": room["id"], "reporte": "Falta un plumón", "fecha": "2026-12-10", "resuelto": True}
        self.assertEqual(self.client.post("/incidencias", json=payload, headers=student).status_code, 403)
        self.assertEqual(self.client.post("/incidencias", json={**payload, "resuelto": False}, headers=student).status_code, 201)
        self.assertEqual(self.client.post("/incidencias", json=payload, headers=admin).status_code, 201)

    def test_openapi_has_bearer_security_and_auth_responses(self):
        spec = self.client.get("/openapi.json").json()
        self.assertIn("BearerAuth", spec["components"]["securitySchemes"])
        self.assertIn("401", spec["paths"]["/reservas"]["get"]["responses"])
        self.assertIn("403", spec["paths"]["/reservas"]["get"]["responses"])
        self.assertTrue(spec["paths"]["/reservas"]["get"]["security"])
        self.assertFalse(spec["paths"]["/auth/login"]["post"].get("security"))


if __name__ == "__main__":
    unittest.main()
