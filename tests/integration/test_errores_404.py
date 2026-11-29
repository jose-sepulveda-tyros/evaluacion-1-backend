"""Regresión HTTP: un ID inexistente responde 404 (base SQLite temporal)."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from tests.unit.test_database import _TEST_DB_CONFIG
from app.main import app
from presentation.dependencies import get_session
from infrastructure.database import Base
from infrastructure.models import (
    CuentaModel, EstudianteModel, IncidenciaSalaModel, ReservaModel, SalaModel,
)
from infrastructure.security.passwords import Argon2PasswordHasher

CORREO = "admin.404@example.com"
PASSWORD = "Clave solo para pruebas 404!"
NO_EXISTE = 999999


class RecursosInexistentesTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(self.engine.dispose)
        event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(self.engine)

        entorno = patch.dict(os.environ, {
            "JWT_SECRET_KEY": "secreto-solo-de-pruebas-errores-404-2026-abcdefgh",
            "APP_ENV": "development", "AUTH_COOKIE_SECURE": "false",
            "AUTH_TRUSTED_ORIGINS": "http://testserver", "SMTP_HOST": "localhost",
        })
        entorno.start()
        self.addCleanup(entorno.stop)

        # Datos que sí existen: así lo único que falta es el ID de cada caso.
        with Session(self.engine) as session:
            sala = SalaModel(nombre="Sala A", capacidad=4, ubicacion="Piso 1", equipamiento=[])
            estudiante = EstudianteModel(
                nombre="Ana Pérez", carrera="Informática", correo="ana@example.com", activo=True
            )
            admin = CuentaModel(
                correo=CORREO, password_hash=Argon2PasswordHasher().hash_password(PASSWORD),
                rol="admin", estudiante_id=None, activo=True, credential_version=0,
            )
            session.add_all([sala, estudiante, admin])
            session.commit()
            self.sala_id, self.estudiante_id = sala.id, estudiante.id

        def session_override():
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_session] = session_override
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

        login = self.client.post("/auth/login", json={"correo": CORREO, "password": PASSWORD})
        self.assertEqual(login.status_code, 200, login.text)
        self.client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    def reserva(self, **cambios):
        datos = {
            "sala_id": self.sala_id, "estudiante_id": self.estudiante_id,
            "fecha": "2026-12-10", "hora_inicio": "10:00", "hora_fin": "11:00",
            "cantidad_personas": 2, "estado": "activa",
        }
        return {**datos, **cambios}

    def assert_404(self, respuesta):
        self.assertEqual(respuesta.status_code, 404, respuesta.text)
        self.assertEqual(respuesta.json()["error"]["code"], "RESOURCE_NOT_FOUND")
        self.assertIn(str(NO_EXISTE), respuesta.json()["error"]["message"])

    def total(self, modelo):
        with Session(self.engine) as session:
            return session.scalar(select(func.count()).select_from(modelo))

    def test_consultar_actualizar_o_eliminar_un_id_inexistente_responde_404(self):
        sala = {"nombre": "Sala B", "capacidad": 4, "ubicacion": "Piso 2", "equipamiento": []}
        casos = [
            ("GET", f"/salas/{NO_EXISTE}", None),
            ("PUT", f"/salas/{NO_EXISTE}", sala),
            ("GET", f"/estudiantes/{NO_EXISTE}", None),
            ("GET", f"/reservas/{NO_EXISTE}", None),
            ("PUT", f"/reservas/{NO_EXISTE}", self.reserva()),
            ("DELETE", f"/reservas/{NO_EXISTE}", None),
            ("PUT", f"/incidencias/{NO_EXISTE}", {"resuelto": True}),
        ]
        for metodo, ruta, cuerpo in casos:
            with self.subTest(metodo=metodo, ruta=ruta):
                self.assert_404(self.client.request(metodo, ruta, json=cuerpo))

    def test_crear_con_un_recurso_relacionado_inexistente_responde_404_sin_guardar(self):
        incidencia = {"sala_id": NO_EXISTE, "reporte": "Pizarra rota", "fecha": "2026-12-10"}
        casos = [
            ("reserva sin sala", "/reservas", self.reserva(sala_id=NO_EXISTE), ReservaModel),
            ("reserva sin estudiante", "/reservas", self.reserva(estudiante_id=NO_EXISTE), ReservaModel),
            ("incidencia sin sala", "/incidencias", incidencia, IncidenciaSalaModel),
        ]
        for nombre, ruta, cuerpo, modelo in casos:
            with self.subTest(nombre):
                self.assert_404(self.client.post(ruta, json=cuerpo))
                self.assertEqual(self.total(modelo), 0)


if __name__ == "__main__":
    unittest.main()