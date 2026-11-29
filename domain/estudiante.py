from dataclasses import dataclass


@dataclass
class NuevoEstudiante:
    """Datos de un estudiante que aún no se guarda: todavía no tiene ID."""

    nombre: str
    carrera: str
    correo: str
    activo: bool


@dataclass
class Estudiante(NuevoEstudiante):
    """Estudiante ya persistido: el ID lo asigna la base de datos y es obligatorio."""

    id: int
