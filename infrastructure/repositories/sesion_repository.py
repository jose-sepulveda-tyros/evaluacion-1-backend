"""Rotación y recuperación atómicas; todos los cambios de credenciales usan lock 4."""
import hmac
from uuid import uuid4

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from domain.cuenta import CredencialesInvalidasError, PermisoDenegadoError
from domain.sesion import RecuperacionInvalidaError, SesionPersistida
from infrastructure.mappers.cuenta_mapper import a_dominio
from infrastructure.models import CuentaModel, RefreshSessionModel, RecuperacionModel
from .cuenta_repository import CuentaRepository

REFRESH_LIFETIME_SECONDS = 7 * 24 * 60 * 60


class SesionRepository:
    def __init__(self, session: Session):
        self.session = session

    def _lock(self):
        if self.session.get_bind().dialect.name == "postgresql":
            self.session.execute(text("SELECT pg_advisory_xact_lock(1108, 4)"))

    def _account(self, user_id, version):
        account = self.session.get(CuentaModel, user_id, populate_existing=True)
        if (account is None or not account.activo or account.credential_version != version
                or not CuentaRepository(self.session).perfil_activo(a_dominio(account))):
            raise CredencialesInvalidasError("Credenciales inválidas")
        return account

    def crear_sesion(self, user_id, version, token_hash, csrf_hash, now):
        try:
            self._lock()
            account = self._account(user_id, version)
            expiry = now + REFRESH_LIFETIME_SECONDS
            self.session.add(RefreshSessionModel(id=uuid4().hex, cuenta_id=user_id,
                family_id=uuid4().hex, token_hash=token_hash, csrf_hash=csrf_hash,
                created_at=now, expires_at=expiry, used_at=None, revoked_at=None,
                credential_version=version))
            result = SesionPersistida(a_dominio(account), expiry)
            self.session.commit()
            return result
        except Exception:
            self.session.rollback()
            raise

    def _find(self, token_hash, csrf_hash, now):
        row = self.session.scalar(select(RefreshSessionModel)
            .where(RefreshSessionModel.token_hash == token_hash).with_for_update())
        if row is None or row.revoked_at is not None or row.expires_at <= now:
            raise CredencialesInvalidasError("Credenciales inválidas")
        if not hmac.compare_digest(row.csrf_hash, csrf_hash):
            raise PermisoDenegadoError("Falta una comprobación CSRF válida")
        return row

    def _revoke_family(self, family_id, now):
        self.session.execute(update(RefreshSessionModel)
            .where(RefreshSessionModel.family_id == family_id, RefreshSessionModel.revoked_at.is_(None))
            .values(revoked_at=now))

    def rotar(self, token_hash, csrf_hash, new_hash, new_csrf_hash, now):
        try:
            self._lock()
            row = self._find(token_hash, csrf_hash, now)
            if row.used_at is not None:
                # Confirmar la revocación ANTES del error: un rollback no debe
                # permitir que sobreviva el descendiente de un refresh robado.
                self._revoke_family(row.family_id, now)
                self.session.commit()
                raise CredencialesInvalidasError("Credenciales inválidas")
            account = self._account(row.cuenta_id, row.credential_version)
            row.used_at = now
            self.session.add(RefreshSessionModel(id=uuid4().hex, cuenta_id=row.cuenta_id,
                family_id=row.family_id, token_hash=new_hash, csrf_hash=new_csrf_hash,
                created_at=now, expires_at=row.expires_at, used_at=None, revoked_at=None,
                credential_version=row.credential_version))
            result = SesionPersistida(a_dominio(account), row.expires_at)
            self.session.commit()
            return result
        except Exception:
            self.session.rollback()
            raise

    def cerrar(self, token_hash, csrf_hash, now):
        try:
            self._lock()
            row = self._find(token_hash, csrf_hash, now)
            self._revoke_family(row.family_id, now)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def guardar_recuperacion(self, claims):
        try:
            self._lock()
            self._account(int(claims.sub), claims.ver)
            self.session.add(RecuperacionModel(jti=claims.jti, cuenta_id=int(claims.sub),
                created_at=claims.iat, expires_at=claims.exp, credential_version=claims.ver,
                consumed_at=None))
            self.session.commit()
            return True
        except CredencialesInvalidasError:
            self.session.rollback()
            return False
        except Exception:
            self.session.rollback()
            raise

    def confirmar_recuperacion(self, claims, password_hash, now):
        try:
            self._lock()
            row = self.session.get(RecuperacionModel, claims.jti, populate_existing=True)
            if (row is None or row.consumed_at is not None or row.expires_at <= now
                    or row.cuenta_id != int(claims.sub) or row.credential_version != claims.ver
                    or row.expires_at != claims.exp):
                raise RecuperacionInvalidaError("Permiso de recuperación inválido o vencido")
            try:
                account = self._account(row.cuenta_id, claims.ver)
            except CredencialesInvalidasError:
                raise RecuperacionInvalidaError("Permiso de recuperación inválido o vencido") from None
            account.password_hash = password_hash
            account.credential_version += 1
            self.session.execute(update(RecuperacionModel)
                .where(RecuperacionModel.cuenta_id == account.id, RecuperacionModel.consumed_at.is_(None))
                .values(consumed_at=now))
            self.session.execute(update(RefreshSessionModel)
                .where(RefreshSessionModel.cuenta_id == account.id, RefreshSessionModel.revoked_at.is_(None))
                .values(revoked_at=now))
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
