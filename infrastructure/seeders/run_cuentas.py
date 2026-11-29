"""Uso: python -m infrastructure.seeders.run_cuentas (después de alembic upgrade head).

Las contraseñas se pasan solo al ejecutar el comando, nunca por archivo versionado:

    docker compose exec -e SEED_ADMIN_PASSWORD='...' -e SEED_ESTUDIANTE_PASSWORD='...' \\
        api python -m infrastructure.seeders.run_cuentas
"""
import sys

from infrastructure.database import SessionLocal
from .cuentas import ConfiguracionCuentasError, sembrar_cuentas


def main() -> int:
    try:
        with SessionLocal() as session:
            resultado = sembrar_cuentas(session)
    except ConfiguracionCuentasError as error:
        print(f"Carga omitida: {error}", file=sys.stderr)
        return 1
    for cuenta, estado in resultado.items():
        print(f"{cuenta}: {estado}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
