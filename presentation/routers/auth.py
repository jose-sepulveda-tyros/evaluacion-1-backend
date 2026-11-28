import time
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, Response, status

from domain.cuenta import Cuenta
from domain.cuenta import PermisoDenegadoError
from infrastructure.security.access_tokens import ACCESS_TOKEN_LIFETIME_SECONDS
from infrastructure.security.auth_settings import load_auth_settings
from infrastructure.notifications.smtp_mailer import enviar_recuperacion_seguro
from presentation.auth_dependencies import AccountDep, AuthServiceDep, get_mailer
from presentation.schemas.dtos.auth import (
    CuentaRespuesta, LoginCrear, RegistroCrear, TokenRespuesta,
    RecuperacionSolicitar, RecuperacionConfirmar, MensajeRecuperacion,
)
from presentation.schemas.dtos.error import ErrorRespuesta

router = APIRouter(prefix="/auth", tags=["Autenticación"], responses={
    422: {"model": ErrorRespuesta, "description": "Datos inválidos"},
})


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    settings = load_auth_settings()
    if ((origin is not None and origin not in settings.trusted_origins)
            or request.headers.get("sec-fetch-site") == "cross-site"):
        raise PermisoDenegadoError("Origen no autorizado")


def _session_response(session, response: Response) -> TokenRespuesta:
    settings = load_auth_settings()
    response.set_cookie("refresh_token", session.refresh_token,
        max_age=max(0, session.refresh_expires_at - int(time.time())),
        expires=datetime.fromtimestamp(session.refresh_expires_at, timezone.utc),
        httponly=True, secure=settings.cookie_secure, samesite="strict", path="/auth")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenRespuesta(access_token=session.access_token, csrf_token=session.csrf_token,
                          expires_in=ACCESS_TOKEN_LIFETIME_SECONDS)


def _clear_cookie(response: Response):
    response.delete_cookie("refresh_token", path="/auth", httponly=True,
                           secure=load_auth_settings().cookie_secure, samesite="strict")
    response.headers["Cache-Control"] = "no-store"


@router.post("/registro", response_model=CuentaRespuesta, status_code=status.HTTP_201_CREATED,
             responses={409: {"model": ErrorRespuesta, "description": "No se pudo completar el registro"}})
def registrar(datos: RegistroCrear, service: AuthServiceDep, response: Response) -> Cuenta:
    """Crea una cuenta de estudiante y su perfil en una única transacción."""
    response.headers["Cache-Control"] = "no-store"
    return service.registrar(nombre=datos.nombre, carrera=datos.carrera,
                             correo=str(datos.correo), password=datos.password.get_secret_value())


@router.post("/login", response_model=TokenRespuesta, responses={
    401: {"model": ErrorRespuesta, "description": "Credenciales inválidas"},
    429: {"model": ErrorRespuesta, "description": "Límite de intentos; consultar Retry-After"},
    403: {"model": ErrorRespuesta, "description": "Origen no autorizado"},
})
def login(datos: LoginCrear, service: AuthServiceDep, request: Request, response: Response) -> TokenRespuesta:
    """Acceso de 15 minutos, refresh HttpOnly de 7 días y comprobante CSRF."""
    _check_origin(request)
    client_ip = request.client.host if request.client else "unknown"
    session = service.login(str(datos.correo), datos.password.get_secret_value(), client_ip)
    return _session_response(session, response)


@router.post("/refresh", response_model=TokenRespuesta, responses={
    401: {"model": ErrorRespuesta, "description": "Refresh inválido, vencido o reutilizado"},
    403: {"model": ErrorRespuesta, "description": "CSRF u origen inválidos"},
})
def refresh(service: AuthServiceDep, request: Request, response: Response,
            csrf: Annotated[str, Header(alias="X-CSRF-Token", max_length=256)] = "") -> TokenRespuesta:
    """Consume y rota el refresh. Reutilizar uno antiguo revoca su familia."""
    _check_origin(request)
    session = service.refresh(request.cookies.get("refresh_token", ""), csrf)
    return _session_response(session, response)


@router.post("/logout", status_code=204, response_class=Response, responses={
    401: {"model": ErrorRespuesta, "description": "Refresh inválido o vencido"},
    403: {"model": ErrorRespuesta, "description": "CSRF u origen inválidos"},
})
def logout(service: AuthServiceDep, request: Request,
           csrf: Annotated[str, Header(alias="X-CSRF-Token", max_length=256)] = "") -> Response:
    """Revoca la familia refresh. El access existente conserva su vencimiento."""
    _check_origin(request)
    service.logout(request.cookies.get("refresh_token", ""), csrf)
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.post("/recuperacion/solicitar", response_model=MensajeRecuperacion, status_code=202,
             responses={429: {"model": ErrorRespuesta, "description": "Demasiadas solicitudes"},
                        403: {"model": ErrorRespuesta, "description": "Origen no autorizado"}})
def solicitar_recuperacion(datos: RecuperacionSolicitar, service: AuthServiceDep,
    request: Request, response: Response, tasks: BackgroundTasks, mailer=Depends(get_mailer)) -> MensajeRecuperacion:
    """Responde igual para cuentas conocidas/desconocidas; entrega el permiso por SMTP."""
    _check_origin(request)
    correo = service.solicitar_recuperacion(str(datos.correo), request.client.host if request.client else "unknown")
    if correo is not None:
        tasks.add_task(enviar_recuperacion_seguro, mailer, correo.correo, correo.token)
    response.headers["Cache-Control"] = "no-store"
    return MensajeRecuperacion()


@router.post("/recuperacion/confirmar", status_code=204, response_class=Response, responses={
    400: {"model": ErrorRespuesta, "description": "Permiso inválido, vencido o ya utilizado"},
    429: {"model": ErrorRespuesta, "description": "Demasiados intentos"},
    403: {"model": ErrorRespuesta, "description": "Origen no autorizado"},
})
def confirmar_recuperacion(datos: RecuperacionConfirmar, service: AuthServiceDep, request: Request) -> Response:
    """Cambia la contraseña una vez e invalida access, refresh y permisos anteriores."""
    _check_origin(request)
    service.confirmar_recuperacion(datos.token, datos.password.get_secret_value(),
                                  request.client.host if request.client else "unknown")
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.get("/me", response_model=CuentaRespuesta, responses={
    401: {"model": ErrorRespuesta, "description": "Token o cuenta no válidos"},
})
def usuario_actual(cuenta: AccountDep, response: Response) -> Cuenta:
    """Obtiene la cuenta vigente desde PostgreSQL, sin contraseñas ni hashes."""
    response.headers["Cache-Control"] = "no-store"
    return cuenta
