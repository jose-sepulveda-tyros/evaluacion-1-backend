"""Pruebas de integración reales contra PostgreSQL y migraciones Alembic."""
import os
import socket
import unittest
from datetime import date, time
from unittest.mock import patch

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from infrastructure import models  # noqa: F401
from infrastructure.database import Base
from infrastructure.models import CuentaModel, EstudianteModel, ReservaModel, SalaModel
from infrastructure.seeders.cuentas import CORREO_ADMIN, CORREO_ESTUDIANTE, sembrar_cuentas
from infrastructure.seeders.seed import sembrar

_ENV_FILE = dotenv_values(".env")
_PG_USER = _ENV_FILE.get("DB_USER") or os.environ.get("DB_USER", "reservas")
_PG_PASSWORD = _ENV_FILE.get("DB_PASSWORD") or os.environ.get("DB_PASSWORD", "")
_PG_HOST = "127.0.0.1"
_PG_PORT = int(_ENV_FILE.get("DB_PORT") or os.environ.get("DB_PORT", "5432"))
_TEST_PG_DB = "reservas_integration_ci"


def _postgres_disponible() -> bool:
    if not _PG_PASSWORD:
        return False
    try:
        with socket.create_connection((_PG_HOST, _PG_PORT), timeout=1.5):
            return True
    except OSError:
        return False


def _url_db(database: str) -> URL:
    return URL.create(
        drivername="postgresql+psycopg2",
        username=_PG_USER,
        password=_PG_PASSWORD,
        host=_PG_HOST,
        port=_PG_PORT,
        database=database,
    )


@unittest.skipUnless(_postgres_disponible(), "PostgreSQL local no está accesible en 127.0.0.1:5432")
class PostgresAlembicIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.admin_engine = create_engine(_url_db("postgres"), isolation_level="AUTOCOMMIT")
        with cls.admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{_TEST_PG_DB}"'))
            conn.execute(text(f'CREATE DATABASE "{_TEST_PG_DB}"'))
        cls.pg_engine = create_engine(_url_db(_TEST_PG_DB))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.pg_engine.dispose()
        with cls.admin_engine.connect() as conn:
            conn.execute(text(
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{_TEST_PG_DB}' AND pid <> pg_backend_pid()"
            ))
            conn.execute(text(f'DROP DATABASE IF EXISTS "{_TEST_PG_DB}"'))
        cls.admin_engine.dispose()

    def test_01_alembic_upgrade_downgrade_upgrade_en_postgres_real(self) -> None:
        config = Config("alembic.ini")
        with patch("infrastructure.database.engine", self.pg_engine):
            command.upgrade(config, "head")
            tablas = set(inspect(self.pg_engine).get_table_names())
            self.assertEqual(
                tablas,
                {
                    "alembic_version",
                    "salas",
                    "estudiantes",
                    "reservas",
                    "incidencias",
                    "cuentas",
                    "intentos_login",
                    "sesiones_refresh",
                    "recuperaciones",
                },
            )
            with self.pg_engine.connect() as conn:
                ctx = MigrationContext.configure(conn)
                self.assertEqual(ctx.get_current_revision(), "0003")
                self.assertEqual(compare_metadata(ctx, Base.metadata), [])

            command.downgrade(config, "base")
            self.assertEqual(inspect(self.pg_engine).get_table_names(), ["alembic_version"])

            command.upgrade(config, "head")
            with self.pg_engine.connect() as conn:
                self.assertEqual(MigrationContext.configure(conn).get_current_revision(), "0003")

    def test_02_restricciones_check_unique_y_fk_en_postgres(self) -> None:
        Session = sessionmaker(bind=self.pg_engine)
        with Session() as session:
            sala = SalaModel(nombre="Sala PG Norte", capacidad=4, ubicacion="Piso 2", equipamiento=["Pizarra"])
            est = EstudianteModel(
                nombre="Diego Soto", carrera="Informática", correo="diego.pg@example.com", activo=True
            )
            cuenta = CuentaModel(
                correo="cuenta.pg@example.com",
                password_hash="hash_inicial_1",
                rol="admin",
                estudiante_id=None,
                activo=True,
                credential_version=0,
            )
            session.add_all([sala, est, cuenta])
            session.commit()

            # Violación de restricción UNIQUE en cuentas.correo
            session.add(
                CuentaModel(
                    correo="cuenta.pg@example.com",
                    password_hash="hash_inicial_2",
                    rol="admin",
                    estudiante_id=None,
                    activo=True,
                    credential_version=0,
                )
            )
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

            # Violación de CHECK constraint ck_cuentas_perfil (estudiante sin estudiante_id)
            session.add(
                CuentaModel(
                    correo="sin.perfil@example.com",
                    password_hash="hash_inicial_3",
                    rol="estudiante",
                    estudiante_id=None,
                    activo=True,
                    credential_version=0,
                )
            )
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

            # Violación de Foreign Key inexistente en reservas
            session.add(
                ReservaModel(
                    sala_id=999999,
                    estudiante_id=est.id,
                    fecha=date(2026, 12, 10),
                    hora_inicio=time(10, 0),
                    hora_fin=time(11, 0),
                    cantidad_personas=2,
                    estado="activa",
                )
            )
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

    def test_03_seeders_datos_y_cuentas_idempotentes_en_postgres(self) -> None:
        with self.pg_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE incidencias, reservas, sesiones_refresh, recuperaciones, "
                    "intentos_login, cuentas, estudiantes, salas RESTART IDENTITY CASCADE"
                )
            )

        Session = sessionmaker(bind=self.pg_engine)
        entorno_seed = {
            "SEED_ADMIN_PASSWORD": "AdminDemoClaveSegura2026!",
            "SEED_ESTUDIANTE_PASSWORD": "EstDemoClaveSegura2026!",
        }
        with Session() as session:
            insertados = sembrar(session)
            self.assertGreater(insertados["salas"], 0)
            self.assertGreater(insertados["estudiantes"], 0)

            cuentas_1 = sembrar_cuentas(session, entorno=entorno_seed)
            self.assertEqual(cuentas_1[CORREO_ADMIN], "creada")
            self.assertEqual(cuentas_1[CORREO_ESTUDIANTE], "creada")

            # Segunda ejecución no duplica registros
            self.assertFalse(any(sembrar(session).values()))
            cuentas_2 = sembrar_cuentas(session, entorno=entorno_seed)
            self.assertEqual(cuentas_2[CORREO_ADMIN], "existente")
            self.assertEqual(cuentas_2[CORREO_ESTUDIANTE], "existente")
