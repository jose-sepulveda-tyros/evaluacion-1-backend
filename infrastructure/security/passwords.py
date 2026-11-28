"""Hashing de contraseñas para los servicios de autenticación."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from functools import lru_cache
import secrets


class Argon2PasswordHasher:
    """Genera hashes Argon2id con una sal aleatoria administrada por la librería."""

    def __init__(self):
        self._hasher = PasswordHasher()

    def hash_password(self, password: str) -> str:
        """Devuelve el hash que se podrá almacenar en lugar de la contraseña."""
        return self._hasher.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        """Compara una contraseña con un hash obtenido del almacenamiento."""
        try:
            return self._hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    """Mismo coste Argon2 para credenciales de cuentas que no existen."""
    return Argon2PasswordHasher().hash_password(secrets.token_urlsafe(32))
