from fastapi import APIRouter, Request, Response, status

from domain.cuenta import Cuenta
from infrastructure.security.access_tokens import ACCESS_TOKEN_LIFETIME_SECONDS
from presentation.auth_dependencies import AccountDep, AuthServiceDep
from presentation.schemas.dtos.auth import CuentaRespuesta, LoginCrear, RegistroCrear, TokenRespuesta
from presentation.schemas.dtos.error import ErrorRespuesta

router = APIRouter(prefix="/auth", tags=["Autenticación"], responses={
    422: {"model": ErrorRespuesta, "description": "Datos inválidos"},
})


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
})
def login(datos: LoginCrear, service: AuthServiceDep, request: Request, response: Response) -> TokenRespuesta:
    """Autentica y entrega acceso de 15 minutos. No entrega refresh todavía."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    client_ip = request.client.host if request.client else "unknown"
    token = service.login(str(datos.correo), datos.password.get_secret_value(), client_ip)
    return TokenRespuesta(access_token=token, expires_in=ACCESS_TOKEN_LIFETIME_SECONDS)


@router.get("/me", response_model=CuentaRespuesta, responses={
    401: {"model": ErrorRespuesta, "description": "Token o cuenta no válidos"},
})
def usuario_actual(cuenta: AccountDep, response: Response) -> Cuenta:
    """Obtiene la cuenta vigente desde PostgreSQL, sin contraseñas ni hashes."""
    response.headers["Cache-Control"] = "no-store"
    return cuenta
