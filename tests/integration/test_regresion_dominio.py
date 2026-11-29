"""Pruebas de regresión de reglas de negocio, autorización por rol y contratos HTTP."""
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from tests.unit.test_database import _TEST_DB_CONFIG  # noqa: F401
from app.main import app
from domain.cuenta import Cuenta
from infrastructure.database import Base
from presentation.auth_dependencies import get_current_account
from presentation.dependencies import get_session


class RegresionAutorizacionYReglasTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.cuenta_activa = Cuenta(
            id=1,
            correo="admin@example.com",
            rol="admin",
            estudiante_id=None,
            activo=True,
            credential_version=0,
            password_hash="hash_admin_prueba",
        )

        def override_session():
            with self.Session() as session:
                yield session

        def override_account():
            return self.cuenta_activa

        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_current_account] = override_account
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()

    def test_regresion_estudiante_no_puede_crear_sala_ni_resolver_incidencia(self) -> None:
        r_sala = self.client.post(
            "/salas",
            json={"nombre": "Sala Beta", "capacidad": 4, "ubicacion": "Edificio B", "equipamiento": ["TV"]},
        )
        self.assertEqual(r_sala.status_code, 201)
        sala_id = r_sala.json()["id"]

        r_est = self.client.post(
            "/estudiantes",
            json={"nombre": "Laura Mena", "carrera": "Derecho", "correo": "laura@example.com", "activo": True},
        )
        self.assertEqual(r_est.status_code, 201)
        est_id = r_est.json()["id"]

        self.cuenta_activa = Cuenta(
            id=2,
            correo="laura@example.com",
            rol="estudiante",
            estudiante_id=est_id,
            activo=True,
            credential_version=0,
            password_hash="hash_estudiante_prueba",
        )

        # Estudiante intenta crear sala -> 403
        r_forbid_sala = self.client.post(
            "/salas",
            json={"nombre": "Sala Ilegal", "capacidad": 2, "ubicacion": "Piso 1"},
        )
        self.assertEqual(r_forbid_sala.status_code, 403)

        # Estudiante intenta reportar incidencia ya marcada como resuelta -> 403
        r_forbid_inc = self.client.post(
            "/incidencias",
            json={"sala_id": sala_id, "reporte": "Cable HDMI roto", "fecha": "2026-12-01", "resuelto": True},
        )
        self.assertEqual(r_forbid_inc.status_code, 403)

        # Estudiante reporta incidencia pendiente -> 201
        r_inc = self.client.post(
            "/incidencias",
            json={"sala_id": sala_id, "reporte": "Cable HDMI roto", "fecha": "2026-12-01"},
        )
        self.assertEqual(r_inc.status_code, 201)
        inc_id = r_inc.json()["id"]

        # Estudiante intenta marcar incidencia como resuelta -> 403
        r_put_forbid = self.client.put(f"/incidencias/{inc_id}", json={"resuelto": True})
        self.assertEqual(r_put_forbid.status_code, 403)

    def test_regresion_superposicion_capacidad_y_campos_extra_en_reservas(self) -> None:
        sala = self.client.post(
            "/salas", json={"nombre": "Cubículo 1", "capacidad": 2, "ubicacion": "Biblioteca"}
        ).json()
        est = self.client.post(
            "/estudiantes",
            json={"nombre": "Mateo Gil", "carrera": "Civil", "correo": "mateo@example.com", "activo": True},
        ).json()

        # Campo extra prohibido por ConfigDict(extra="forbid") -> 422
        r_extra = self.client.post(
            "/reservas",
            json={
                "sala_id": sala["id"],
                "estudiante_id": est["id"],
                "fecha": "2026-12-15",
                "hora_inicio": "09:00:00",
                "hora_fin": "10:00:00",
                "cantidad_personas": 2,
                "rol": "admin",
            },
        )
        self.assertEqual(r_extra.status_code, 422)

        # Excede capacidad de la sala (3 > 2) -> 400
        r_cap = self.client.post(
            "/reservas",
            json={
                "sala_id": sala["id"],
                "estudiante_id": est["id"],
                "fecha": "2026-12-15",
                "hora_inicio": "09:00:00",
                "hora_fin": "10:00:00",
                "cantidad_personas": 3,
            },
        )
        self.assertEqual(r_cap.status_code, 400)

        # Reserva válida -> 201
        r_ok = self.client.post(
            "/reservas",
            json={
                "sala_id": sala["id"],
                "estudiante_id": est["id"],
                "fecha": "2026-12-15",
                "hora_inicio": "09:00:00",
                "hora_fin": "10:00:00",
                "cantidad_personas": 2,
            },
        )
        self.assertEqual(r_ok.status_code, 201)

        # Reserva superpuesta en la misma sala y horario -> 409
        r_conflicto = self.client.post(
            "/reservas",
            json={
                "sala_id": sala["id"],
                "estudiante_id": est["id"],
                "fecha": "2026-12-15",
                "hora_inicio": "09:30:00",
                "hora_fin": "10:30:00",
                "cantidad_personas": 1,
            },
        )
        self.assertEqual(r_conflicto.status_code, 409)
