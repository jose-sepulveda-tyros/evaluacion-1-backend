"""Cuentas de demostración: hash seguro, sin contraseñas en el código y repetibles."""
import unittest

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from tests.unit.test_database import _TEST_DB_CONFIG  # noqa: F401  (fija DB_* de prueba)
from infrastructure.database import Base
from infrastructure.models import CuentaModel
from infrastructure.repositories.cuenta_repository import CuentaRepository
from infrastructure.security.passwords import Argon2PasswordHasher
from infrastructure.seeders.cuentas import (
    ConfiguracionCuentasError, CORREO_ADMIN, CORREO_ESTUDIANTE, sembrar_cuentas,
)
from infrastructure.seeders.seed import sembrar

ENTORNO = {"SEED_ADMIN_PASSWORD": "clave-admin-de-prueba", "SEED_ESTUDIANTE_PASSWORD": "clave-estudiante-prueba"}


class SeedersCuentasTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def cuenta(self, correo):
        return self.session.scalar(select(CuentaModel).where(CuentaModel.correo == correo))

    def test_crea_admin_y_estudiante_vinculado_guardando_solo_hashes(self):
        sembrar(self.session)
        resultado = sembrar_cuentas(self.session, ENTORNO)
        self.assertEqual(resultado, {CORREO_ADMIN: "creada", CORREO_ESTUDIANTE: "creada"})
        admin, alumno = self.cuenta(CORREO_ADMIN), self.cuenta(CORREO_ESTUDIANTE)
        self.assertEqual((admin.rol, admin.estudiante_id), ("admin", None))
        self.assertEqual(alumno.rol, "estudiante")
        self.assertIsNotNone(alumno.estudiante_id)
        self.assertEqual((admin.activo, admin.credential_version), (True, 0))
        hasher = Argon2PasswordHasher()
        for cuenta, clave in ((admin, ENTORNO["SEED_ADMIN_PASSWORD"]), (alumno, ENTORNO["SEED_ESTUDIANTE_PASSWORD"])):
            self.assertNotIn(clave, cuenta.password_hash)
            self.assertTrue(cuenta.password_hash.startswith("$argon2id$"))
            self.assertTrue(hasher.verify_password(clave, cuenta.password_hash))

    def test_las_cuentas_sembradas_sirven_con_el_repositorio_de_la_aplicacion(self):
        sembrar(self.session)
        sembrar_cuentas(self.session, ENTORNO)
        cuentas = CuentaRepository(self.session)
        admin, alumno = cuentas.por_correo(CORREO_ADMIN), cuentas.por_correo(CORREO_ESTUDIANTE)
        self.assertEqual((admin.rol, admin.estudiante_id), ("admin", None))
        self.assertEqual(alumno.rol, "estudiante")
        self.assertTrue(cuentas.perfil_activo(admin) and cuentas.perfil_activo(alumno))

    def test_repetir_la_carga_no_duplica_ni_cambia_contrasenas(self):
        sembrar(self.session)
        sembrar_cuentas(self.session, ENTORNO)
        hash_original = self.cuenta(CORREO_ADMIN).password_hash
        resultado = sembrar_cuentas(self.session, {**ENTORNO, "SEED_ADMIN_PASSWORD": "otra-clave-larga-123"})
        self.assertEqual(set(resultado.values()), {"existente"})
        self.assertEqual(self.session.scalar(select(func.count()).select_from(CuentaModel)), 2)
        self.assertEqual(self.cuenta(CORREO_ADMIN).password_hash, hash_original)

    def test_sin_contrasenas_o_demasiado_cortas_no_crea_nada(self):
        for entorno in ({}, {**ENTORNO, "SEED_ADMIN_PASSWORD": "corta"}, {**ENTORNO, "SEED_ESTUDIANTE_PASSWORD": ""}):
            with self.subTest(entorno=sorted(entorno)):
                with self.assertRaises(ConfiguracionCuentasError):
                    sembrar_cuentas(self.session, entorno)
                self.assertEqual(self.session.scalar(select(func.count()).select_from(CuentaModel)), 0)

    def test_sin_estudiante_de_ejemplo_crea_solo_el_admin(self):
        resultado = sembrar_cuentas(self.session, ENTORNO)
        self.assertEqual(resultado[CORREO_ADMIN], "creada")
        self.assertTrue(resultado[CORREO_ESTUDIANTE].startswith("omitida"))
        self.assertIsNone(self.cuenta(CORREO_ESTUDIANTE))

    def test_funciona_aunque_las_tablas_de_negocio_ya_tengan_datos(self):
        sembrar(self.session)
        self.assertEqual(sembrar(self.session), dict.fromkeys(["salas", "estudiantes", "reservas", "incidencias"], 0))
        self.assertEqual(sembrar_cuentas(self.session, ENTORNO)[CORREO_ADMIN], "creada")


if __name__ == "__main__":
    unittest.main()

