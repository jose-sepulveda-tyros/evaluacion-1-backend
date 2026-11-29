"""Cuentas de demostración (un admin y un estudiante) sin contraseñas en el repositorio.

Complementa al comando interactivo `presentation.commands.crear_admin`: sirve para
preparar cuentas de prueba de forma no interactiva (demostración, pruebas E2E, entorno
desplegado). Las contraseñas llegan por variables de entorno al ejecutar el comando y
solo se guardan como hash Argon2id; no se imprimen ni se escriben en archivos. A
diferencia de la carga de datos de negocio, esta carga es independiente y repetible:
crea solo las cuentas que faltan, así que también sirve en un entorno que ya tiene datos.
"""
import os
from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.models import CuentaModel, EstudianteModel
from infrastructure.security.passwords import Argon2PasswordHasher

LARGO_MINIMO = 12  # Misma política que el registro y el restablecimiento.
CORREO_ADMIN = "admin.demo@example.com"
# El estudiante de demostración es el de los datos de ejemplo (infrastructure/seeders/datos.py).
CORREO_ESTUDIANTE = "camila.rojas@example.com"


class ConfiguracionCuentasError(RuntimeError):
    """Faltan las contraseñas de demostración o no cumplen la política."""


def _contrasena(entorno: Mapping[str, str], nombre: str) -> str:
    valor = entorno.get(nombre, "")
    if len(valor) < LARGO_MINIMO:
        raise ConfiguracionCuentasError(
            f"Define {nombre} con al menos {LARGO_MINIMO} caracteres en el entorno del comando."
        )
    return valor


def sembrar_cuentas(
    session: Session, entorno: Mapping[str, str] | None = None, hasher: Argon2PasswordHasher | None = None
) -> dict[str, str]:
    """Devuelve el resultado por cuenta: 'creada', 'existente' u 'omitida (...)'."""
    entorno = os.environ if entorno is None else entorno
    clave_admin = _contrasena(entorno, "SEED_ADMIN_PASSWORD")
    clave_estudiante = _contrasena(entorno, "SEED_ESTUDIANTE_PASSWORD")
    hasher = hasher or Argon2PasswordHasher()
    resultado: dict[str, str] = {}

    def existe(correo: str) -> bool:
        return session.scalar(select(CuentaModel.id).where(CuentaModel.correo == correo)) is not None

    def crear(correo: str, clave: str, rol: str, estudiante_id: int | None = None) -> None:
        session.add(CuentaModel(
            correo=correo, password_hash=hasher.hash_password(clave), rol=rol,
            estudiante_id=estudiante_id, activo=True, credential_version=0,
        ))

    try:
        if existe(CORREO_ADMIN):
            resultado[CORREO_ADMIN] = "existente"
        else:
            crear(CORREO_ADMIN, clave_admin, "admin")
            resultado[CORREO_ADMIN] = "creada"

        if existe(CORREO_ESTUDIANTE):
            resultado[CORREO_ESTUDIANTE] = "existente"
        else:
            estudiante_id = session.scalar(
                select(EstudianteModel.id).where(EstudianteModel.correo == CORREO_ESTUDIANTE)
            )
            vinculado = session.scalar(
                select(CuentaModel.id).where(CuentaModel.estudiante_id == estudiante_id)
            ) if estudiante_id is not None else None
            if estudiante_id is None or vinculado is not None:
                resultado[CORREO_ESTUDIANTE] = "omitida (falta el estudiante de ejemplo o ya tiene cuenta)"
            else:
                crear(CORREO_ESTUDIANTE, clave_estudiante, "estudiante", estudiante_id)
                resultado[CORREO_ESTUDIANTE] = "creada"
        session.commit()
    except Exception:
        session.rollback()
        raise
    return resultado
