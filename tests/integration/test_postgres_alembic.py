"""Pruebas de integración contra PostgreSQL real, preparado con las migraciones Alembic.

Cada prueba crea su propia base temporal, la migra y la elimina al terminar:
no dependen del orden y nunca usan DB_NAME. No se usan mocks de la base,
de los repositorios, del hashing ni de los tokens.

Requiere PostgreSQL en ejecución:
    docker compose up -d postgres
Si no está disponible, las pruebas FALLAN (no se omiten).
"""
import os
import secrets
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg2
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from dotenv import dotenv_values
from psycopg2 import sql
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

# Debe ir primero: permite importar la aplicación aunque no exista .env.
from tests.unit.test_database import _TEST_DB_CONFIG  # noqa: F401
from application.services.auth_service import AuthService
from domain.cuenta import CredencialesInvalidasError, RegistroEnConflictoError
from domain.sesion import RecuperacionInvalidaError
from infrastructure.database import Base
from infrastructure.models import (
    CuentaModel, EstudianteModel, RecuperacionModel, RefreshSessionModel,
    ReservaModel, SalaModel,
)
from infrastructure.repositories.cuenta_repository import CuentaRepository
from infrastructure.repositories.sesion_repository import SesionRepository
from infrastructure.security.access_tokens import AccessTokenManager
from infrastructure.security.passwords import Argon2PasswordHasher
from infrastructure.security.reset_tokens import ResetTokenManager
from infrastructure.seeders.cuentas import CORREO_ADMIN, CORREO_ESTUDIANTE, sembrar_cuentas
from infrastructure.seeders.seed import sembrar

ROOT = Path(__file__).resolve().parents[2]
IP = "127.0.0.1"


def _servidor() -> dict:
    """Datos del servidor; el entorno tiene prioridad sobre .env (útil en CI)."""
    valores = {**dotenv_values(ROOT / ".env"), **os.environ}
    if not valores.get("DB_USER") or not valores.get("DB_PASSWORD"):
        raise RuntimeError("Integración: define DB_USER y DB_PASSWORD en el entorno o en .env")
    return {
        "host": valores.get("DB_HOST") or "localhost",
        "port": int(valores.get("DB_PORT") or "5432"),
        "user": valores["DB_USER"],
        "password": valores["DB_PASSWORD"],
    }


def _clave() -> str:
    return "It-" + secrets.token_urlsafe(24)


class PostgresAlembicIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        servidor = _servidor()
        try:
            conexion = psycopg2.connect(dbname="postgres", connect_timeout=5, **servidor)
        except psycopg2.OperationalError as error:
            raise RuntimeError(
                "Integración: no se pudo conectar a PostgreSQL. Revisa .env y ejecuta: "
                "docker compose up -d postgres"
            ) from error
        conexion.autocommit = True
        self.addCleanup(conexion.close)

        nombre = f"reservas_it_{uuid4().hex[:12]}_test"
        with conexion.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre)))

        def eliminar() -> None:
            # Solo elimina la base que esta prueba acaba de crear.
            with conexion.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nombre))
                )

        self.addCleanup(eliminar)
        self.engine = create_engine(URL.create(
            "postgresql+psycopg2", username=servidor["user"], password=servidor["password"],
            host=servidor["host"], port=servidor["port"], database=nombre,
        ))
        self.addCleanup(self.engine.dispose)

        secreto = secrets.token_urlsafe(48)
        self.access_tokens = AccessTokenManager(secreto)
        self.reset_tokens = ResetTokenManager(secreto)
        self.hasher = Argon2PasswordHasher()
        self._migrar("upgrade", "head")

    # ---------- Ayudas ----------

    def _migrar(self, accion: str, destino: str) -> None:
        config = Config(str(ROOT / "alembic.ini"))
        # migrations/env.py usa este engine: se apunta a la base temporal.
        with patch("infrastructure.database.engine", self.engine):
            getattr(command, accion)(config, destino)

    def _revision(self):
        with self.engine.connect() as conexion:
            return MigrationContext.configure(conexion).get_current_revision()

    def _ejecutar(self, metodo: str, *argumentos):
        """Cada llamada usa una sesión nueva, como una solicitud distinta de la API."""
        with Session(self.engine) as session:
            servicio = AuthService(
                CuentaRepository(session), self.hasher, self.access_tokens,
                self.hasher.hash_password(_clave()), SesionRepository(session), self.reset_tokens,
            )
            return getattr(servicio, metodo)(*argumentos)

    def _registrar(self, correo="ana.it@example.com"):
        clave = _clave()
        with Session(self.engine) as session:
            servicio = AuthService(
                CuentaRepository(session), self.hasher, self.access_tokens,
                "sin-uso", SesionRepository(session), self.reset_tokens,
            )
            cuenta = servicio.registrar(
                nombre="Ana", carrera="Informática", correo=correo, password=clave
            )
        return cuenta, clave

    def _contar(self, modelo) -> int:
        with Session(self.engine) as session:
            return session.scalar(select(func.count()).select_from(modelo))

    def _filas(self, modelo):
        with Session(self.engine) as session:
            return list(session.scalars(select(modelo)))

    # ---------- Migraciones, restricciones y datos iniciales ----------

    def test_alembic_upgrade_downgrade_upgrade_en_postgres_real(self) -> None:
        tablas = {
            "alembic_version", "salas", "estudiantes", "reservas", "incidencias",
            "cuentas", "intentos_login", "sesiones_refresh", "recuperaciones",
        }
        self.assertEqual(set(inspect(self.engine).get_table_names()), tablas)
        self.assertEqual(self._revision(), "0003")
        with self.engine.connect() as conexion:
            contexto = MigrationContext.configure(conexion)
            self.assertEqual(compare_metadata(contexto, Base.metadata), [])

        self._migrar("downgrade", "base")
        self.assertEqual(inspect(self.engine).get_table_names(), ["alembic_version"])

        self._migrar("upgrade", "head")
        self.assertEqual(self._revision(), "0003")
        self.assertEqual(set(inspect(self.engine).get_table_names()), tablas)

    def test_restricciones_check_unique_y_fk_en_postgres(self) -> None:
        def admin(correo):
            return CuentaModel(correo=correo, password_hash="hash", rol="admin",
                               estudiante_id=None, activo=True, credential_version=0)

        with Session(self.engine) as session:
            estudiante = EstudianteModel(
                nombre="Diego", carrera="Informática", correo="diego.it@example.com", activo=True
            )
            session.add_all([estudiante, admin("cuenta.it@example.com")])
            session.commit()
            estudiante_id = estudiante.id

        casos = {
            "correo único": (admin("cuenta.it@example.com"), "cuentas_correo_key"),
            "perfil obligatorio": (CuentaModel(
                correo="sin.perfil@example.com", password_hash="hash", rol="estudiante",
                estudiante_id=None, activo=True, credential_version=0,
            ), "ck_cuentas_perfil"),
            "sala inexistente": (ReservaModel(
                sala_id=999999, estudiante_id=estudiante_id, fecha=date(2026, 12, 10),
                hora_inicio=time(10), hora_fin=time(11), cantidad_personas=2, estado="activa",
            ), "sala_id"),
        }
        for nombre, (fila, restriccion) in casos.items():
            with self.subTest(nombre), Session(self.engine) as session:
                session.add(fila)
                with self.assertRaises(IntegrityError) as capturado:
                    session.commit()
                # Debe fallar por la restricción esperada, no por otro motivo.
                self.assertIn(restriccion, str(capturado.exception.orig))
        self.assertEqual(self._contar(CuentaModel), 1)
        self.assertEqual(self._contar(ReservaModel), 0)

    def test_seeders_de_datos_y_cuentas_son_idempotentes_en_postgres(self) -> None:
        entorno = {"SEED_ADMIN_PASSWORD": _clave(), "SEED_ESTUDIANTE_PASSWORD": _clave()}
        with Session(self.engine) as session:
            insertados = sembrar(session)
            self.assertGreater(insertados["salas"], 0)
            self.assertGreater(insertados["estudiantes"], 0)
            primera = sembrar_cuentas(session, entorno=entorno)
            self.assertEqual(primera[CORREO_ADMIN], "creada")
            self.assertEqual(primera[CORREO_ESTUDIANTE], "creada")
        totales = [self._contar(m) for m in (SalaModel, EstudianteModel, ReservaModel, CuentaModel)]

        with Session(self.engine) as session:
            self.assertFalse(any(sembrar(session).values()))
            segunda = sembrar_cuentas(session, entorno=entorno)
            self.assertEqual(segunda[CORREO_ADMIN], "existente")
            self.assertEqual(segunda[CORREO_ESTUDIANTE], "existente")
        self.assertEqual(
            [self._contar(m) for m in (SalaModel, EstudianteModel, ReservaModel, CuentaModel)], totales
        )

    # ---------- Autenticación, sesiones y recuperación ----------

    def test_registro_y_login_persisten_hash_sin_duplicados_ni_huerfanos(self) -> None:
        cuenta, clave = self._registrar("ana.it@example.com")
        guardada = self._filas(CuentaModel)[0]
        self.assertTrue(guardada.password_hash.startswith("$argon2id$"))
        self.assertNotIn(clave, guardada.password_hash)
        self.assertEqual(guardada.estudiante_id, self._filas(EstudianteModel)[0].id)

        with self.assertRaises(RegistroEnConflictoError):
            self._registrar("ANA.IT@example.com")
        self.assertEqual(self._contar(CuentaModel), 1)
        self.assertEqual(self._contar(EstudianteModel), 1)

        with self.assertRaises(CredencialesInvalidasError):
            self._ejecutar("login", "ana.it@example.com", _clave(), IP)
        self.assertEqual(self._contar(RefreshSessionModel), 0)

        sesion = self._ejecutar("login", "ana.it@example.com", clave, IP)
        self.assertEqual(self._ejecutar("autenticar", sesion.access_token).id, cuenta.id)

    def test_refresh_se_persiste_como_hash_rota_y_su_reuso_revoca_la_familia(self) -> None:
        _, clave = self._registrar()
        primera = self._ejecutar("login", "ana.it@example.com", clave, IP)
        fila = self._filas(RefreshSessionModel)[0]
        self.assertNotIn(primera.refresh_token, (fila.token_hash, fila.csrf_hash))
        self.assertEqual(len(fila.token_hash), 64)

        segunda = self._ejecutar("refresh", primera.refresh_token, primera.csrf_token)
        filas = self._filas(RefreshSessionModel)
        self.assertEqual(len(filas), 2)
        self.assertEqual(len({f.family_id for f in filas}), 1)
        self.assertEqual(sum(f.used_at is not None for f in filas), 1)
        self.assertTrue(all(f.revoked_at is None for f in filas))

        with self.assertRaises(CredencialesInvalidasError):
            self._ejecutar("refresh", primera.refresh_token, primera.csrf_token)
        # La revocación quedó confirmada en la base aunque la solicitud terminó en error.
        self.assertTrue(all(f.revoked_at is not None for f in self._filas(RefreshSessionModel)))
        with self.assertRaises(CredencialesInvalidasError):
            self._ejecutar("refresh", segunda.refresh_token, segunda.csrf_token)

    def test_recuperacion_consume_permisos_y_revoca_sesiones_en_la_base(self) -> None:
        _, clave = self._registrar()
        sesion = self._ejecutar("login", "ana.it@example.com", clave, IP)
        usado = self._ejecutar("solicitar_recuperacion", "ana.it@example.com", IP).token
        pendiente = self._ejecutar("solicitar_recuperacion", "ana.it@example.com", IP).token
        self.assertTrue(all(r.consumed_at is None for r in self._filas(RecuperacionModel)))

        nueva = _clave()
        self._ejecutar("confirmar_recuperacion", usado, nueva, IP)

        cuenta = self._filas(CuentaModel)[0]
        self.assertEqual(cuenta.credential_version, 1)
        self.assertTrue(self.hasher.verify_password(nueva, cuenta.password_hash))
        self.assertFalse(self.hasher.verify_password(clave, cuenta.password_hash))
        permisos = self._filas(RecuperacionModel)
        self.assertEqual(len(permisos), 2)
        self.assertTrue(all(r.consumed_at is not None for r in permisos))
        self.assertTrue(all(f.revoked_at is not None for f in self._filas(RefreshSessionModel)))

        for token in (usado, pendiente):
            with self.assertRaises(RecuperacionInvalidaError):
                self._ejecutar("confirmar_recuperacion", token, _clave(), IP)
        with self.assertRaises(CredencialesInvalidasError):
            self._ejecutar("autenticar", sesion.access_token)
        self.assertEqual(self._filas(CuentaModel)[0].password_hash, cuenta.password_hash)

    def test_dos_confirmaciones_simultaneas_consumen_el_permiso_una_sola_vez(self) -> None:
        self._registrar()
        token = self._ejecutar("solicitar_recuperacion", "ana.it@example.com", IP).token
        barrera = threading.Barrier(2)

        def confirmar(_):
            clave = _clave()
            claims = self.reset_tokens.validate_token(token)
            password_hash = self.hasher.hash_password(clave)
            with Session(self.engine) as session:
                barrera.wait(timeout=10)
                try:
                    SesionRepository(session).confirmar_recuperacion(
                        claims, password_hash, claims.iat
                    )
                except RecuperacionInvalidaError:
                    return "rechazada"
            return "aceptada"

        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = sorted(hilos.map(confirmar, range(2)))
        self.assertEqual(resultados, ["aceptada", "rechazada"])
        self.assertEqual(self._filas(CuentaModel)[0].credential_version, 1)
