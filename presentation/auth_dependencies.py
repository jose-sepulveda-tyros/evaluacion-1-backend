"""Identidad autenticada y permisos de entrada, reutilizables por los routers."""
import os
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from application.services.auth_service import AuthService
from application.services.autorizacion import exigir_administrador
from application.services.reserva_autorizada_service import ReservaAutorizadaService
from domain.cuenta import Cuenta, CredencialesInvalidasError
from infrastructure.repositories.cuenta_repository import CuentaRepository
from infrastructure.security.access_tokens import AccessTokenManager
from infrastructure.security.passwords import Argon2PasswordHasher, dummy_password_hash
from infrastructure.security.reset_tokens import ResetTokenManager
from infrastructure.repositories.sesion_repository import SesionRepository
from infrastructure.notifications.smtp_mailer import SMTPMailer, load_smtp_settings
from presentation.dependencies import SessionDep, get_reserva_service

bearer = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


def get_token_manager() -> AccessTokenManager:
    return AccessTokenManager(
        os.environ.get("JWT_SECRET_KEY", ""),
        issuer=os.environ.get("JWT_ISSUER", "reservas-api"),
        audience=os.environ.get("JWT_AUDIENCE", "reservas-api"),
    )


def get_auth_service(session: SessionDep) -> AuthService:
    return AuthService(CuentaRepository(session), Argon2PasswordHasher(),
                       get_token_manager(), dummy_password_hash(), SesionRepository(session),
                       ResetTokenManager(os.environ.get("JWT_SECRET_KEY", ""),
                           issuer=os.environ.get("JWT_ISSUER", "reservas-api"),
                           audience=os.environ.get("JWT_AUDIENCE", "reservas-api")))


def get_mailer() -> SMTPMailer:
    return SMTPMailer(load_smtp_settings())


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_current_account(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    service: AuthServiceDep,
) -> Cuenta:
    if credentials is None:
        raise CredencialesInvalidasError("Credenciales inválidas")
    return service.autenticar(credentials.credentials)


AccountDep = Annotated[Cuenta, Depends(get_current_account)]


def require_admin(cuenta: AccountDep) -> Cuenta:
    exigir_administrador(cuenta)
    return cuenta


def get_authorized_reservation_service(cuenta: AccountDep, session: SessionDep) -> ReservaAutorizadaService:
    return ReservaAutorizadaService(get_reserva_service(session), cuenta)
