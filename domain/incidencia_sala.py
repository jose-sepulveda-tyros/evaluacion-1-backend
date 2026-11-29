from dataclasses import dataclass
from datetime import date


@dataclass
class NuevaIncidenciaSala:
    """Datos de una incidencia que aún no se guarda: todavía no tiene ID."""

    sala_id: int
    reporte: str
    fecha: date
    resuelto: bool


@dataclass
class IncidenciaSala(NuevaIncidenciaSala):
    """Incidencia ya persistida: el ID lo asigna la base de datos y es obligatorio."""

    id: int
