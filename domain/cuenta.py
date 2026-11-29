"""Cuenta autenticada, separada del perfil académico del estudiante."""
from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class Cuenta:
    id: int
    correo: str
    rol: Literal["estudiante", "admin"]
    estudiante_id: int | None
    activo: bool
    credential_version: int
    password_hash: str = field(repr=False)


class CredencialesInvalidasError(ValueError):
    pass


class InvalidAccessTokenError(ValueError):
    """JWT de acceso inválido o vencido."""


class PermisoDenegadoError(ValueError):
    pass


class RegistroEnConflictoError(ValueError):
    pass


class IntentosExcedidosError(ValueError):
    def __init__(self, retry_after: int):
        super().__init__("Demasiados intentos; inténtalo más tarde")
        self.retry_after = retry_after
