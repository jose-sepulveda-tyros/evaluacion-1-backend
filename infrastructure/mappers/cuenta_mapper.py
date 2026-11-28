from domain.cuenta import Cuenta
from infrastructure.models.cuenta_model import CuentaModel


def a_dominio(modelo: CuentaModel) -> Cuenta:
    return Cuenta(
        id=modelo.id, correo=modelo.correo, rol=modelo.rol,
        estudiante_id=modelo.estudiante_id, activo=modelo.activo,
        credential_version=modelo.credential_version, password_hash=modelo.password_hash,
    )
