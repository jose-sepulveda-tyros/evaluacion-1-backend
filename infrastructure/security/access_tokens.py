"""Emisión y validación criptográfica de JWT de acceso de corta duración."""

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from domain.cuenta import InvalidAccessTokenError


ACCESS_TOKEN_LIFETIME_SECONDS = 15 * 60


class AccessTokenClaims(BaseModel):
    """Contrato tipado del contenido del token, validado tras verificar la firma."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    sub: str = Field(pattern=r"^[1-9][0-9]*$", max_length=20)
    iat: int = Field(gt=0)
    exp: int = Field(gt=0)
    iss: str = Field(min_length=1)
    aud: str = Field(min_length=1)
    purpose: Literal["access"]
    jti: str = Field(min_length=1, max_length=128)
    ver: int = Field(ge=0)


class AccessTokenManager:
    """Acepta exclusivamente HS256, con emisor, audiencia y propósito conocidos.

    La clave debe provenir de la configuración privada del entorno. Validar un
    token no comprueba que el usuario siga activo ni concede permisos: esas
    comprobaciones corresponden al servicio y a la persistencia de sesiones.
    """

    def __init__(
        self,
        secret_key: str,
        *,
        issuer: str = "reservas-api",
        audience: str = "reservas-api",
    ):
        if (
            not isinstance(secret_key, str)
            or not secret_key.strip()
            or len(secret_key.encode("utf-8")) < 32
        ):
            raise ValueError("Configura una clave JWT aleatoria de al menos 32 bytes")
        if not issuer or not audience:
            raise ValueError("El emisor y la audiencia JWT son obligatorios")
        self._secret_key = secret_key
        self._issuer = issuer
        self._audience = audience

    def create_token(self, user_id: int, *, credential_version: int = 0) -> str:
        """Emite acceso para el ID de una cuenta previamente autenticada."""
        if type(user_id) is not int or user_id <= 0:
            raise ValueError("El identificador del usuario debe ser un entero positivo")
        now = int(datetime.now(timezone.utc).timestamp())
        claims = AccessTokenClaims(
            sub=str(user_id),
            iat=now,
            exp=now + ACCESS_TOKEN_LIFETIME_SECONDS,
            iss=self._issuer,
            aud=self._audience,
            purpose="access",
            jti=uuid4().hex,
            ver=credential_version,
        )
        return jwt.encode(claims.model_dump(), self._secret_key, algorithm="HS256")

    def validate_token(self, token: str) -> AccessTokenClaims:
        """Verifica firma y claims; devuelve un modelo Pydantic inmutable."""
        try:
            payload = jwt.decode(
                token,
                self._secret_key,
                algorithms=["HS256"],
                issuer=self._issuer,
                audience=self._audience,
                options={
                    "require": ["sub", "iat", "exp", "iss", "aud", "purpose", "jti", "ver"],
                    "strict_aud": True,
                },
            )
            claims = AccessTokenClaims.model_validate(payload)
            if not 0 < claims.exp - claims.iat <= ACCESS_TOKEN_LIFETIME_SECONDS:
                raise InvalidAccessTokenError("Token de acceso inválido o vencido")
            return claims
        except (jwt.InvalidTokenError, ValidationError):
            raise InvalidAccessTokenError("Token de acceso inválido o vencido") from None
