"""Transacciones de cuentas y control de intentos compartido por las réplicas."""
import hashlib

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from domain.cuenta import Cuenta, IntentosExcedidosError, RegistroEnConflictoError
from infrastructure.mappers.cuenta_mapper import a_dominio
from infrastructure.models import CuentaModel, EstudianteModel, IntentoLoginModel


class CuentaRepository:
    def __init__(self, session: Session):
        self.session = session

    def obtener(self, user_id: int) -> Cuenta | None:
        model = self.session.get(CuentaModel, user_id)
        return a_dominio(model) if model is not None else None

    def por_correo(self, correo: str) -> Cuenta | None:
        model = self.session.scalar(select(CuentaModel).where(CuentaModel.correo == correo.lower()))
        return a_dominio(model) if model is not None else None

    def perfil_activo(self, cuenta: Cuenta) -> bool:
        if cuenta.rol == "admin" and cuenta.estudiante_id is None:
            return True
        profile = self.session.get(EstudianteModel, cuenta.estudiante_id)
        return profile is not None and profile.activo

    def _bloquear(self, key: int) -> None:
        if self.session.get_bind().dialect.name == "postgresql":
            self.session.execute(text("SELECT pg_advisory_xact_lock(1108, :key)"), {"key": key})

    def registrar_estudiante(self, correo: str, password_hash: str, nombre: str, carrera: str) -> Cuenta:
        try:
            self._bloquear(2)
            # No vincular un perfil preexistente solo por conocer su correo.
            existing = self.session.scalar(
                select(EstudianteModel.id).where(func.lower(EstudianteModel.correo) == correo)
            )
            if existing is not None or self.por_correo(correo) is not None:
                raise RegistroEnConflictoError("No se pudo completar el registro con esos datos")
            profile = EstudianteModel(nombre=nombre, carrera=carrera, correo=correo, activo=True)
            self.session.add(profile)
            self.session.flush()
            account = CuentaModel(correo=correo, password_hash=password_hash, rol="estudiante",
                                  estudiante_id=profile.id, activo=True, credential_version=0)
            self.session.add(account)
            self.session.flush()
            result = a_dominio(account)
            self.session.commit()
            return result
        except IntegrityError:
            self.session.rollback()
            raise RegistroEnConflictoError("No se pudo completar el registro con esos datos") from None
        except Exception:
            self.session.rollback()
            raise

    def crear_admin(self, correo: str, password_hash: str) -> Cuenta:
        try:
            account = CuentaModel(correo=correo.lower(), password_hash=password_hash, rol="admin",
                                  estudiante_id=None, activo=True, credential_version=0)
            self.session.add(account)
            self.session.flush()
            result = a_dominio(account)
            self.session.commit()
            return result
        except IntegrityError:
            self.session.rollback()
            raise RegistroEnConflictoError("Ya existe una cuenta con esos datos") from None
        except Exception:
            self.session.rollback()
            raise

    def consumir_intento(self, correo: str, client_ip: str, now: int, *,
                        scope: str = "login", account_limit: int = 5, ip_limit: int = 30) -> None:
        """5 intentos por correo+IP/15 min y 30 por IP/min, incluso si son exitosos.

        Solo se guardan claves SHA-256 de agrupación, nunca la contraseña ni el
        token. El bloqueo transaccional hace atómico el contador en PostgreSQL.
        """
        try:
            self._bloquear(3)
            self.session.execute(delete(IntentoLoginModel).where(IntentoLoginModel.inicio < now - 900))
            policies = ((f"{scope}:cuenta:{client_ip}:{correo}", account_limit, 900),
                        (f"{scope}:ip:{client_ip}", ip_limit, 60))
            counters = []
            retry_after = 0
            for scope, limit, window in policies:
                key = hashlib.sha256(scope.encode()).hexdigest()
                counter = self.session.get(IntentoLoginModel, key)
                if counter is None:
                    counter = IntentoLoginModel(clave=key, inicio=now, cantidad=0)
                    self.session.add(counter)
                elif now >= counter.inicio + window:
                    counter.inicio = now
                    counter.cantidad = 0
                if counter.cantidad >= limit:
                    retry_after = max(retry_after, counter.inicio + window - now)
                counters.append(counter)
            if not retry_after:
                for counter in counters:
                    counter.cantidad += 1
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        if retry_after:
            raise IntentosExcedidosError(max(1, retry_after))
