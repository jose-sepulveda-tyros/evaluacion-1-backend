"""Casos de uso de reservas asociados obligatoriamente a una cuenta actual."""
from dataclasses import replace

from domain.cuenta import Cuenta
from .autorizacion import exigir_estudiante_propio
from .reserva_service import ReservaService


class ReservaAutorizadaService:
    def __init__(self, service: ReservaService, cuenta: Cuenta):
        self.service = service
        self.cuenta = cuenta

    def crear_reserva(self, datos):
        exigir_estudiante_propio(self.cuenta, datos.estudiante_id)
        return self.service.crear_reserva(datos)

    def listar_reservas(self, consulta):
        if self.cuenta.rol != "admin":
            if consulta.estudiante_id is not None:
                exigir_estudiante_propio(self.cuenta, consulta.estudiante_id)
            consulta = replace(consulta, estudiante_id=self.cuenta.estudiante_id)
        return self.service.listar_reservas(consulta)

    def obtener_reserva(self, reserva_id):
        reserva = self.service.obtener_reserva(reserva_id)
        exigir_estudiante_propio(self.cuenta, reserva.estudiante_id)
        return reserva

    def actualizar_reserva(self, reserva_id, datos):
        # Autorizar y escribir bajo el mismo bloqueo evita cambios de dueño
        # entre la comprobación del permiso y la actualización.
        self.service.reserva_repository.bloquear_reglas()
        self.obtener_reserva(reserva_id)
        exigir_estudiante_propio(self.cuenta, datos.estudiante_id)
        return self.service.actualizar_reserva(reserva_id, datos)

    def eliminar_reserva(self, reserva_id):
        self.service.reserva_repository.bloquear_reglas()
        self.obtener_reserva(reserva_id)
        self.service.eliminar_reserva(reserva_id)
