"""Contratos públicos de autenticación; nunca aceptan privilegios del cliente."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from .validaciones import TextoSinNul


class PasswordPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: SecretStr = Field(min_length=12, max_length=1024)


class RegistroCrear(PasswordPolicy):
    nombre: TextoSinNul = Field(min_length=3, max_length=80)
    carrera: TextoSinNul = Field(min_length=3, max_length=80)
    correo: EmailStr = Field(max_length=254)

    @field_validator("correo")
    @classmethod
    def normalizar_correo(cls, value: str) -> str:
        return value.lower()


class LoginCrear(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correo: EmailStr = Field(max_length=254)
    # Login acepta contraseñas incorrectas cortas para responder el mismo 401.
    password: SecretStr = Field(min_length=1, max_length=1024)

    @field_validator("correo")
    @classmethod
    def normalizar_correo(cls, value: str) -> str:
        return value.lower()


class CuentaRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(gt=0)
    correo: EmailStr
    rol: Literal["estudiante", "admin"]
    estudiante_id: int | None
    activo: bool


class TokenRespuesta(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(gt=0)
    csrf_token: str


class RecuperacionSolicitar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correo: EmailStr = Field(max_length=254)


class RecuperacionConfirmar(PasswordPolicy):
    token: str = Field(min_length=1, max_length=4096)


class MensajeRecuperacion(BaseModel):
    message: str = "Si la cuenta existe y está activa, recibirás instrucciones por correo"
