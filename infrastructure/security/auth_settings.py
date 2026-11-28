"""Cookies seguras por defecto; HTTP solo se permite en desarrollo explícito."""
import os
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, model_validator


class AuthSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    app_env: Literal["development", "production"] = "production"
    cookie_secure: bool = True
    trusted_origins: tuple[str, ...]

    @model_validator(mode="after")
    def validar_produccion(self):
        if not self.trusted_origins:
            raise ValueError("Configura AUTH_TRUSTED_ORIGINS con los orígenes exactos de la aplicación")
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("Las cookies de producción requieren Secure y HTTPS")
        for origin in self.trusted_origins:
            parsed = urlsplit(origin)
            if (parsed.scheme not in ("http", "https") or not parsed.hostname
                    or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password):
                raise ValueError("Un origen debe incluir solo esquema, host y puerto opcional")
            if self.app_env == "production" and parsed.scheme != "https":
                raise ValueError("Los orígenes de producción requieren HTTPS")
        return self


def load_auth_settings() -> AuthSettings:
    return AuthSettings(
        app_env=os.environ.get("APP_ENV", "production"),
        cookie_secure=os.environ.get("AUTH_COOKIE_SECURE", "true"),
        trusted_origins=tuple(item.strip() for item in os.environ.get("AUTH_TRUSTED_ORIGINS", "").split(",") if item.strip()),
    )
