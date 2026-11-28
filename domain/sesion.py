"""Resultados internos de sesiones; los secretos nunca se incluyen en repr."""
from dataclasses import dataclass, field
from domain.cuenta import Cuenta


@dataclass(frozen=True)
class SesionEmitida:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    csrf_token: str = field(repr=False)
    refresh_expires_at: int


@dataclass(frozen=True)
class SesionPersistida:
    cuenta: Cuenta
    expires_at: int


@dataclass(frozen=True)
class CorreoRecuperacion:
    correo: str
    token: str = field(repr=False)


class RecuperacionInvalidaError(ValueError):
    pass
