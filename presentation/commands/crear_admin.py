"""Alta privilegiada local; nunca se expone por HTTP ni acepta claves por argv."""
import getpass
import sys

from pydantic import EmailStr, Field, ValidationError

from domain.cuenta import RegistroEnConflictoError
from infrastructure.database import SessionLocal
from infrastructure.repositories.cuenta_repository import CuentaRepository
from infrastructure.security.passwords import Argon2PasswordHasher
from presentation.schemas.dtos.auth import PasswordPolicy


class AdminCrear(PasswordPolicy):
    correo: EmailStr = Field(max_length=254)


def main() -> int:
    correo = input("Correo del administrador: ").strip()
    password = getpass.getpass("Contraseña (mínimo 12 caracteres): ")
    confirmation = getpass.getpass("Repite la contraseña: ")
    if password != confirmation:
        print("Las contraseñas no coinciden", file=sys.stderr)
        return 1
    try:
        datos = AdminCrear(correo=correo, password=password)
    except ValidationError:
        print("Revisa el correo y la contraseña (entre 12 y 1024 caracteres)", file=sys.stderr)
        return 1
    try:
        with SessionLocal() as session:
            CuentaRepository(session).crear_admin(
                str(datos.correo).lower(),
                Argon2PasswordHasher().hash_password(datos.password.get_secret_value()),
            )
    except RegistroEnConflictoError:
        print("No se pudo crear: ya existe una cuenta con ese correo", file=sys.stderr)
        return 1
    print("Administrador creado. Inicia sesión en POST /auth/login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
