"""JWT de recuperación: clave derivada, propósito y audiencia propios."""
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from domain.sesion import RecuperacionInvalidaError

RESET_LIFETIME_SECONDS = 10 * 60


class ResetClaims(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    sub: str = Field(pattern=r"^[1-9][0-9]*$", max_length=20)
    iat: int = Field(gt=0)
    exp: int = Field(gt=0)
    iss: str = Field(min_length=1)
    aud: str = Field(min_length=1)
    purpose: Literal["password_reset"]
    jti: str = Field(pattern=r"^[0-9a-f]{32}$")
    ver: int = Field(ge=0)


class ResetTokenManager:
    def __init__(self, secret_key: str, *, issuer="reservas-api", audience="reservas-api"):
        if not isinstance(secret_key, str) or not secret_key.strip() or len(secret_key.encode()) < 32:
            raise ValueError("Configura una clave JWT aleatoria de al menos 32 bytes")
        self._key = hmac.new(secret_key.encode(), b"reservas-password-reset-v1", hashlib.sha256).digest()
        self._issuer = issuer
        self._audience = audience + ":password-reset"

    def create_token(self, user_id: int, credential_version: int) -> str:
        if type(user_id) is not int or user_id <= 0:
            raise ValueError("ID de cuenta inválido")
        now = int(datetime.now(timezone.utc).timestamp())
        claims = ResetClaims(sub=str(user_id), iat=now, exp=now + RESET_LIFETIME_SECONDS,
                             iss=self._issuer, aud=self._audience, purpose="password_reset",
                             jti=uuid4().hex, ver=credential_version)
        return jwt.encode(claims.model_dump(), self._key, algorithm="HS256")

    def validate_token(self, token: str) -> ResetClaims:
        try:
            payload = jwt.decode(token, self._key, algorithms=["HS256"], issuer=self._issuer,
                audience=self._audience, options={"require": ["sub", "iat", "exp", "iss", "aud", "purpose", "jti", "ver"], "strict_aud": True})
            claims = ResetClaims.model_validate(payload)
            if not 0 < claims.exp - claims.iat <= RESET_LIFETIME_SECONDS:
                raise RecuperacionInvalidaError("Permiso de recuperación inválido o vencido")
            return claims
        except (jwt.InvalidTokenError, ValidationError):
            raise RecuperacionInvalidaError("Permiso de recuperación inválido o vencido") from None
