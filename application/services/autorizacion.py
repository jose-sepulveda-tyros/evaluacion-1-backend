"""Permisos del negocio; los IDs del cliente nunca sustituyen la identidad."""
from domain.cuenta import Cuenta, PermisoDenegadoError


def exigir_administrador(cuenta: Cuenta) -> None:
    if cuenta.rol != "admin":
        raise PermisoDenegadoError("No tienes permiso para realizar esta operación")


def exigir_estudiante_propio(cuenta: Cuenta, estudiante_id: int) -> None:
    if cuenta.rol != "admin" and cuenta.estudiante_id != estudiante_id:
        raise PermisoDenegadoError("No tienes permiso para acceder a los datos de otro estudiante")


def exigir_estado_inicial_incidencia(cuenta: Cuenta, resuelto: bool) -> None:
    if resuelto:
        exigir_administrador(cuenta)
