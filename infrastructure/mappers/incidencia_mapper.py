from domain.incidencia_sala import IncidenciaSala, NuevaIncidenciaSala
from infrastructure.models.incidencia_sala_model import IncidenciaSalaModel


def a_modelo(entidad: NuevaIncidenciaSala) -> IncidenciaSalaModel:
    """Convierte a modelo sin ID: lo genera la base de datos."""
    return IncidenciaSalaModel(
        sala_id=entidad.sala_id,
        reporte=entidad.reporte,
        fecha=entidad.fecha,
        resuelto=entidad.resuelto,
    )


def a_dominio(modelo: IncidenciaSalaModel) -> IncidenciaSala:
    return IncidenciaSala(
        id=modelo.id,
        sala_id=modelo.sala_id,
        reporte=modelo.reporte,
        fecha=modelo.fecha,
        resuelto=modelo.resuelto,
    )
