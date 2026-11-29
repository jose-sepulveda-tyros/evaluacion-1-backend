from dataclasses import dataclass


@dataclass
class NuevaSala:
    """Datos de una sala que aún no se guarda: todavía no tiene ID."""

    nombre: str
    capacidad: int
    ubicacion: str
    equipamiento: list[str]


@dataclass
class Sala(NuevaSala):
    """Sala ya persistida: el ID lo asigna la base de datos y es obligatorio."""

    id: int
