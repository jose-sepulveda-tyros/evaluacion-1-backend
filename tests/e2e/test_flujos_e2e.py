"""Pruebas End-to-End por HTTP real contra api-reservas (8000) y Mailpit (8025)."""
import os
import socket
import time
import unittest
from uuid import uuid4

import httpx2
from dotenv import dotenv_values
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

from infrastructure.models import CuentaModel
from infrastructure.security.passwords import Argon2PasswordHasher

_ENV_FILE = dotenv_values(".env")
API_BASE_URL = "http://127.0.0.1:8000"
MAILPIT_BASE_URL = "http://127.0.0.1:8025"

_PG_USER = _ENV_FILE.get("DB_USER") or os.environ.get("DB_USER", "reservas")
_PG_PASSWORD = _ENV_FILE.get("DB_PASSWORD") or os.environ.get("DB_PASSWORD", "")
_PG_DB = _ENV_FILE.get("DB_NAME") or os.environ.get("DB_NAME", "reservas")
_PG_PORT = int(_ENV_FILE.get("DB_PORT") or os.environ.get("DB_PORT", "5432"))

ADMIN_E2E_EMAIL = "admin.e2e.qa@example.com"
ADMIN_E2E_PASSWORD = "AdminE2E_ClaveSegura2026!"


def _servicios_e2e_activos() -> bool:
    for port in (8000, 8025, _PG_PORT):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1.0):
                pass
        except OSError:
            return False
    return bool(_PG_PASSWORD)


def _pg_engine():
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=_PG_USER,
        password=_PG_PASSWORD,
        host="127.0.0.1",
        port=_PG_PORT,
        database=_PG_DB,
    )
    return create_engine(url)


def _extraer_refresh_cookie(response: httpx2.Response) -> str:
    valor = response.cookies.get("refresh_token")
    if valor:
        return valor
    raw = response.headers.get("set-cookie", "")
    for parte in raw.split(";"):
        parte = parte.strip()
        if parte.startswith("refresh_token="):
            return parte.split("=", 1)[1]
    raise AssertionError("No se recibió la cookie HttpOnly refresh_token")


@unittest.skipUnless(_servicios_e2e_activos(), "Docker Compose (API, Postgres, Mailpit) no está levantado")
class FlujosEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = _pg_engine()
        Session = sessionmaker(bind=cls.engine)
        hasher = Argon2PasswordHasher()
        with Session() as session:
            admin = session.scalar(select(CuentaModel).where(CuentaModel.correo == ADMIN_E2E_EMAIL))
            if admin is None:
                session.add(
                    CuentaModel(
                        correo=ADMIN_E2E_EMAIL,
                        password_hash=hasher.hash_password(ADMIN_E2E_PASSWORD),
                        rol="admin",
                        estudiante_id=None,
                        activo=True,
                        credential_version=0,
                    )
                )
            else:
                admin.password_hash = hasher.hash_password(ADMIN_E2E_PASSWORD)
                admin.activo = True
            session.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        with cls.engine.begin() as conn:
            conn.execute(text("DELETE FROM incidencias WHERE reporte LIKE 'E2E-%'"))
            conn.execute(
                text(
                    "DELETE FROM reservas WHERE sala_id IN (SELECT id FROM salas WHERE nombre LIKE 'E2E-%') "
                    "OR estudiante_id IN (SELECT id FROM estudiantes WHERE correo LIKE 'e2e.%')"
                )
            )
            conn.execute(text("DELETE FROM salas WHERE nombre LIKE 'E2E-%'"))
            conn.execute(
                text("DELETE FROM cuentas WHERE correo LIKE 'e2e.%' OR correo = :adm"),
                {"adm": ADMIN_E2E_EMAIL},
            )
            conn.execute(text("DELETE FROM estudiantes WHERE correo LIKE 'e2e.%'"))
        cls.engine.dispose()

    def test_flujo_1_registro_login_refresh_rotacion_y_logout(self) -> None:
        sufijo = uuid4().hex[:8]
        correo = f"e2e.auth.{sufijo}@example.com"
        password = "ClaveEstudianteE2E_2026!"

        with httpx2.Client(base_url=API_BASE_URL, timeout=10.0) as client:
            r_reg = client.post(
                "/auth/registro",
                json={
                    "nombre": f"Estudiante E2E {sufijo}",
                    "carrera": "Ingeniería Informática",
                    "correo": correo,
                    "password": password,
                },
            )
            self.assertEqual(r_reg.status_code, 201, r_reg.text)
            cuenta = r_reg.json()
            self.assertEqual(cuenta["rol"], "estudiante")
            self.assertIsNotNone(cuenta["estudiante_id"])

            r_login = client.post("/auth/login", json={"correo": correo, "password": password})
            self.assertEqual(r_login.status_code, 200, r_login.text)
            tokens_1 = r_login.json()
            refresh_1 = _extraer_refresh_cookie(r_login)

            r_me = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens_1['access_token']}"})
            self.assertEqual(r_me.status_code, 200)
            self.assertEqual(r_me.json()["correo"], correo)

            # Rotación de refresh token con X-CSRF-Token y cookie
            r_ref = client.post(
                "/auth/refresh",
                headers={
                    "X-CSRF-Token": tokens_1["csrf_token"],
                    "Cookie": f"refresh_token={refresh_1}",
                },
            )
            self.assertEqual(r_ref.status_code, 200, r_ref.text)
            refresh_2 = _extraer_refresh_cookie(r_ref)
            self.assertNotEqual(refresh_1, refresh_2)

            # Reutilizar refresh antiguo revoca la familia -> 401
            r_reuse = client.post(
                "/auth/refresh",
                headers={
                    "X-CSRF-Token": tokens_1["csrf_token"],
                    "Cookie": f"refresh_token={refresh_1}",
                },
            )
            self.assertEqual(r_reuse.status_code, 401)

            # Nuevo login y cierre de sesión -> 204
            r_login_2 = client.post("/auth/login", json={"correo": correo, "password": password})
            self.assertEqual(r_login_2.status_code, 200)
            tokens_3 = r_login_2.json()
            refresh_3 = _extraer_refresh_cookie(r_login_2)

            r_logout = client.post(
                "/auth/logout",
                headers={
                    "X-CSRF-Token": tokens_3["csrf_token"],
                    "Cookie": f"refresh_token={refresh_3}",
                },
            )
            self.assertEqual(r_logout.status_code, 204)

    def test_flujo_2_ciclo_vida_sala_reserva_conflicto_e_incidencia(self) -> None:
        sufijo = uuid4().hex[:8]
        correo_est = f"e2e.res.{sufijo}@example.com"
        pass_est = "ClaveReservaE2E_2026!"

        with httpx2.Client(base_url=API_BASE_URL, timeout=10.0) as client:
            r_adm = client.post("/auth/login", json={"correo": ADMIN_E2E_EMAIL, "password": ADMIN_E2E_PASSWORD})
            self.assertEqual(r_adm.status_code, 200, r_adm.text)
            hdr_admin = {"Authorization": f"Bearer {r_adm.json()['access_token']}"}

            r_sala = client.post(
                "/salas",
                headers=hdr_admin,
                json={
                    "nombre": f"E2E-Sala-{sufijo}",
                    "capacidad": 5,
                    "ubicacion": "Pabellón Central",
                    "equipamiento": ["Proyector", "Pizarra"],
                },
            )
            self.assertEqual(r_sala.status_code, 201, r_sala.text)
            sala_id = r_sala.json()["id"]

            r_reg = client.post(
                "/auth/registro",
                json={
                    "nombre": f"Camila E2E {sufijo}",
                    "carrera": "Ingeniería Civil",
                    "correo": correo_est,
                    "password": pass_est,
                },
            )
            self.assertEqual(r_reg.status_code, 201)
            est_id = r_reg.json()["estudiante_id"]

            r_est = client.post("/auth/login", json={"correo": correo_est, "password": pass_est})
            self.assertEqual(r_est.status_code, 200)
            hdr_est = {"Authorization": f"Bearer {r_est.json()['access_token']}"}

            payload_reserva = {
                "sala_id": sala_id,
                "estudiante_id": est_id,
                "fecha": "2026-12-20",
                "hora_inicio": "10:00:00",
                "hora_fin": "11:30:00",
                "cantidad_personas": 3,
            }
            r_res = client.post("/reservas", headers=hdr_est, json=payload_reserva)
            self.assertEqual(r_res.status_code, 201, r_res.text)
            reserva_id = r_res.json()["id"]

            # Reserva superpuesta -> 409 Conflict
            r_dup = client.post("/reservas", headers=hdr_est, json=payload_reserva)
            self.assertEqual(r_dup.status_code, 409)

            # Estudiante reporta incidencia pendiente -> 201
            r_inc = client.post(
                "/incidencias",
                headers=hdr_est,
                json={
                    "sala_id": sala_id,
                    "reporte": f"E2E-{sufijo} Proyector sin señal HDMI",
                    "fecha": "2026-12-20",
                },
            )
            self.assertEqual(r_inc.status_code, 201, r_inc.text)
            inc_id = r_inc.json()["id"]
            self.assertFalse(r_inc.json()["resuelto"])

            # Admin marca incidencia como resuelta -> 200
            r_resuelta = client.put(f"/incidencias/{inc_id}", headers=hdr_admin, json={"resuelto": True})
            self.assertEqual(r_resuelta.status_code, 200)
            self.assertTrue(r_resuelta.json()["resuelto"])

            # Estudiante elimina su reserva -> 204
            r_del = client.delete(f"/reservas/{reserva_id}", headers=hdr_est)
            self.assertEqual(r_del.status_code, 204)

    def test_flujo_3_recuperacion_contrasena_via_mailpit(self) -> None:
        sufijo = uuid4().hex[:8]
        correo = f"e2e.rec.{sufijo}@example.com"
        clave_inicial = "ClaveInicialE2E_2026!"
        clave_nueva = "ClaveNuevaE2E_2026!"

        with (
            httpx2.Client(base_url=API_BASE_URL, timeout=10.0) as api,
            httpx2.Client(base_url=MAILPIT_BASE_URL, timeout=10.0) as mailpit,
        ):
            r_reg = api.post(
                "/auth/registro",
                json={
                    "nombre": f"Usuario Rec {sufijo}",
                    "carrera": "Auditoría",
                    "correo": correo,
                    "password": clave_inicial,
                },
            )
            self.assertEqual(r_reg.status_code, 201)

            r_sol = api.post("/auth/recuperacion/solicitar", json={"correo": correo})
            self.assertEqual(r_sol.status_code, 202)

            mensaje_id = None
            for _ in range(20):
                msgs = mailpit.get("/api/v1/messages").json().get("messages", [])
                for msg in msgs:
                    destinatarios = [t.get("Address", "").lower() for t in msg.get("To", [])]
                    if correo in destinatarios:
                        mensaje_id = msg["ID"]
                        break
                if mensaje_id:
                    break
                time.sleep(0.25)

            self.assertIsNotNone(mensaje_id, "Mailpit no recibió el correo de recuperación")

            cuerpo = mailpit.get(f"/api/v1/message/{mensaje_id}").json().get("Text", "")
            lineas = [linea.strip() for linea in cuerpo.splitlines() if linea.strip()]
            idx_cierre = next(
                i for i, linea in enumerate(lineas) if linea.startswith("Si no solicitaste este cambio")
            )
            token_recuperacion = lineas[idx_cierre - 1]
            self.assertGreater(len(token_recuperacion), 20)

            r_conf = api.post(
                "/auth/recuperacion/confirmar",
                json={"token": token_recuperacion, "password": clave_nueva},
            )
            self.assertEqual(r_conf.status_code, 204, r_conf.text)

            r_old = api.post("/auth/login", json={"correo": correo, "password": clave_inicial})
            self.assertEqual(r_old.status_code, 401)

            r_new = api.post("/auth/login", json={"correo": correo, "password": clave_nueva})
            self.assertEqual(r_new.status_code, 200)

