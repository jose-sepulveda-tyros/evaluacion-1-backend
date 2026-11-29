from dataclasses import dataclass
from datetime import date, time
from typing import Literal


@dataclass
class NuevaReserva:
    """Datos de una reserva que aún no se guarda: todavía no tiene ID."""

    sala_id: int
    estudiante_id: int
    fecha: date
    hora_inicio: time
    hora_fin: time
    cantidad_personas: int
    estado: Literal["activa", "cancelada"]


@dataclass
class Reserva(NuevaReserva):
    """Reserva ya persistida: el ID lo asigna la base de datos y es obligatorio."""

    id: int
