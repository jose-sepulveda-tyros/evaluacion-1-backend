"""El ID es obligatorio en entidades persistidas y no existe antes de guardar."""
import unittest
from dataclasses import fields

from domain.estudiante import Estudiante, NuevoEstudiante
from domain.incidencia_sala import IncidenciaSala, NuevaIncidenciaSala
from domain.reserva import Reserva, NuevaReserva
from domain.sala import Sala, NuevaSala


class EntidadesIdTests(unittest.TestCase):
    def test_entidad_nueva_no_tiene_campo_id(self):
        for nueva in (NuevaSala, NuevoEstudiante, NuevaReserva, NuevaIncidenciaSala):
            with self.subTest(entidad=nueva.__name__):
                self.assertNotIn("id", [campo.name for campo in fields(nueva)])

    def test_entidad_persistida_exige_id(self):
        with self.assertRaises(TypeError):
            Sala(nombre="Sala Norte", capacidad=6, ubicacion="Piso 1", equipamiento=[])
        with self.assertRaises(TypeError):
            Estudiante(nombre="Ana", carrera="Informática", correo="a@example.com", activo=True)

    def test_persistida_extiende_la_nueva_y_conserva_datos(self):
        sala = Sala(id=7, nombre="Sala Norte", capacidad=6, ubicacion="Piso 1", equipamiento=["Pizarra"])
        self.assertIsInstance(sala, NuevaSala)
        self.assertEqual(sala.id, 7)
        for persistida in (Reserva, IncidenciaSala):
            self.assertTrue(issubclass(persistida, (NuevaReserva, NuevaIncidenciaSala)))


if __name__ == "__main__":
    unittest.main()
