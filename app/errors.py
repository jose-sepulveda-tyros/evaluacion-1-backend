"""Convierte los errores de servicios y validación al contrato HTTP del proyecto."""

from fastapi import FastAPI, Request
from domain.errors import ConflictoPersistenciaError
from domain.sesion import RecuperacionInvalidaError
from domain.cuenta import (
    CredencialesInvalidasError, PermisoDenegadoError,
    RegistroEnConflictoError, IntentosExcedidosError,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from presentation.schemas.dtos.error import DetalleValidacion, ErrorDetalle, ErrorRespuesta
from application.services.estudiante_service import EstudianteNoEncontradoError
from application.services.incidencia_service import IncidenciaNoEncontradaError
from application.services.reserva_service import (
    CapacidadExcedidaError,
    RecursoRelacionadoNoEncontradoError,
    HorarioInvalidoError,
    LimiteReservasError,
    ReservaNoEncontradaError,
    ReservaSuperpuestaError,
)


from application.services.sala_service import CapacidadEnConflictoError, SalaNoEncontradaError


def registrar_manejadores(app: FastAPI) -> None:
    def auth_error(status: int, code: str, message: str, headers=None):
        data = ErrorRespuesta(error=ErrorDetalle(code=code, message=message))
        return JSONResponse(status_code=status, content=data.model_dump(mode="json"),
                            headers={"Cache-Control": "no-store", **(headers or {})})

    @app.exception_handler(CredencialesInvalidasError)
    async def credenciales_invalidas(request: Request, exc: CredencialesInvalidasError):
        return auth_error(401, "INVALID_CREDENTIALS", "Credenciales inválidas",
                          {"WWW-Authenticate": "Bearer"})

    @app.exception_handler(RecuperacionInvalidaError)
    async def recuperacion_invalida(request: Request, exc: RecuperacionInvalidaError):
        return auth_error(400, "INVALID_RESET_TOKEN", "Permiso de recuperación inválido o vencido")

    @app.exception_handler(PermisoDenegadoError)
    async def permiso_denegado(request: Request, exc: PermisoDenegadoError):
        return auth_error(403, "FORBIDDEN", str(exc))

    @app.exception_handler(RegistroEnConflictoError)
    async def registro_en_conflicto(request: Request, exc: RegistroEnConflictoError):
        return auth_error(409, "REGISTRATION_CONFLICT", str(exc))

    @app.exception_handler(IntentosExcedidosError)
    async def intentos_excedidos(request: Request, exc: IntentosExcedidosError):
        return auth_error(429, "TOO_MANY_ATTEMPTS", str(exc),
                          {"Retry-After": str(exc.retry_after)})

    @app.exception_handler(ConflictoPersistenciaError)
    async def conflicto_persistencia(request: Request, exc: ConflictoPersistenciaError) -> JSONResponse:
        respuesta = ErrorRespuesta(error=ErrorDetalle(code="PERSISTENCE_CONFLICT", message=str(exc)))
        return JSONResponse(status_code=409, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(ReservaNoEncontradaError)
    async def reserva_no_encontrada(
        request: Request, exc: ReservaNoEncontradaError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="RESOURCE_NOT_FOUND", message=str(exc))
        )
        return JSONResponse(status_code=404, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(RecursoRelacionadoNoEncontradoError)
    async def recurso_relacionado_no_encontrado(
        request: Request, exc: RecursoRelacionadoNoEncontradoError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="RESOURCE_NOT_FOUND", message=str(exc))
        )
        return JSONResponse(status_code=404, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(CapacidadExcedidaError)
    async def capacidad_excedida(
        request: Request, exc: CapacidadExcedidaError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="ROOM_CAPACITY_EXCEEDED", message=str(exc))
        )
        return JSONResponse(status_code=400, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(HorarioInvalidoError)
    async def horario_invalido(
        request: Request, exc: HorarioInvalidoError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="INVALID_TIME_RANGE", message=str(exc))
        )
        return JSONResponse(status_code=400, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(ReservaSuperpuestaError)
    async def reserva_superpuesta(
        request: Request, exc: ReservaSuperpuestaError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="RESERVATION_OVERLAP", message=str(exc))
        )
        return JSONResponse(status_code=409, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(LimiteReservasError)
    async def limite_reservas(
        request: Request, exc: LimiteReservasError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="DAILY_RESERVATION_LIMIT", message=str(exc))
        )
        return JSONResponse(status_code=400, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(SalaNoEncontradaError)
    async def sala_no_encontrada(request: Request, exc: SalaNoEncontradaError) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="RESOURCE_NOT_FOUND", message=str(exc))
        )
        return JSONResponse(status_code=404, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(CapacidadEnConflictoError)
    async def capacidad_en_conflicto(
        request: Request, exc: CapacidadEnConflictoError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="ROOM_CAPACITY_CONFLICT", message=str(exc))
        )
        return JSONResponse(status_code=409, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(EstudianteNoEncontradoError)
    async def estudiante_no_encontrado(
        request: Request, exc: EstudianteNoEncontradoError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="RESOURCE_NOT_FOUND", message=str(exc))
        )
        return JSONResponse(status_code=404, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(IncidenciaNoEncontradaError)
    async def incidencia_no_encontrada(
        request: Request, exc: IncidenciaNoEncontradaError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(code="RESOURCE_NOT_FOUND", message=str(exc))
        )
        return JSONResponse(status_code=404, content=respuesta.model_dump(mode="json"))

    @app.exception_handler(RequestValidationError)
    async def datos_invalidos(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        respuesta = ErrorRespuesta(
            error=ErrorDetalle(
                code="VALIDATION_ERROR",
                message="Los datos de la solicitud no son válidos",
                details=[
                    DetalleValidacion(
                        campo=list(error["loc"]),
                        mensaje=error["msg"],
                        tipo=error["type"],
                    )
                    for error in exc.errors()
                ],
            )
        )
        return JSONResponse(status_code=422, content=respuesta.model_dump(mode="json"))
