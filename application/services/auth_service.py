"""Registro y autenticación; no depende de FastAPI ni devuelve modelos ORM."""
import time
import hashlib
import secrets

from domain.cuenta import Cuenta, CredencialesInvalidasError, InvalidAccessTokenError
from domain.sesion import CorreoRecuperacion, SesionEmitida


class AuthService:
    def __init__(self, repository, password_hasher, token_manager, dummy_password_hash: str,
                 session_repository, reset_token_manager):
        self.repository = repository
        self.password_hasher = password_hasher
        self.token_manager = token_manager
        self.dummy_password_hash = dummy_password_hash
        self.session_repository = session_repository
        self.reset_token_manager = reset_token_manager

    def registrar(self, *, nombre: str, carrera: str, correo: str, password: str) -> Cuenta:
        return self.repository.registrar_estudiante(
            correo.lower(), self.password_hasher.hash_password(password), nombre, carrera,
        )

    def login(self, correo: str, password: str, client_ip: str) -> SesionEmitida:
        correo = correo.lower()
        self.repository.consumir_intento(correo, client_ip, int(time.time()))
        account = self.repository.por_correo(correo)
        stored_hash = account.password_hash if account is not None else self.dummy_password_hash
        valid = self.password_hasher.verify_password(password, stored_hash)
        if not valid or account is None or not account.activo or not self.repository.perfil_activo(account):
            raise CredencialesInvalidasError("Credenciales inválidas")
        refresh, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
        session = self.session_repository.crear_sesion(account.id, account.credential_version,
            self._hash(refresh), self._hash(csrf), int(time.time()))
        return self._emitir(session, refresh, csrf)

    @staticmethod
    def _hash(value: str) -> str:
        # Un refresh tiene alta entropía aleatoria; SHA-256 aquí no sustituye
        # Argon2id para las contraseñas humanas.
        return hashlib.sha256(value.encode()).hexdigest()

    def _emitir(self, session, refresh, csrf) -> SesionEmitida:
        token = self.token_manager.create_token(session.cuenta.id,
            credential_version=session.cuenta.credential_version)
        return SesionEmitida(token, refresh, csrf, session.expires_at)

    def refresh(self, refresh_token: str, csrf_token: str) -> SesionEmitida:
        if not refresh_token:
            raise CredencialesInvalidasError("Credenciales inválidas")
        new_refresh, new_csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
        session = self.session_repository.rotar(self._hash(refresh_token), self._hash(csrf_token),
            self._hash(new_refresh), self._hash(new_csrf), int(time.time()))
        return self._emitir(session, new_refresh, new_csrf)

    def logout(self, refresh_token: str, csrf_token: str) -> None:
        if not refresh_token:
            raise CredencialesInvalidasError("Credenciales inválidas")
        self.session_repository.cerrar(self._hash(refresh_token), self._hash(csrf_token), int(time.time()))

    def solicitar_recuperacion(self, correo: str, client_ip: str) -> CorreoRecuperacion | None:
        correo = correo.lower()
        self.repository.consumir_intento(correo, client_ip, int(time.time()),
            scope="reset_request", account_limit=3, ip_limit=10)
        account = self.repository.por_correo(correo)
        if account is None or not account.activo or not self.repository.perfil_activo(account):
            return None
        token = self.reset_token_manager.create_token(account.id, account.credential_version)
        claims = self.reset_token_manager.validate_token(token)
        if not self.session_repository.guardar_recuperacion(claims):
            return None
        return CorreoRecuperacion(account.correo, token)

    def confirmar_recuperacion(self, token: str, password: str, client_ip: str) -> None:
        self.repository.consumir_intento("confirmacion", client_ip, int(time.time()),
            scope="reset_confirm", account_limit=10, ip_limit=30)
        claims = self.reset_token_manager.validate_token(token)
        password_hash = self.password_hasher.hash_password(password)
        self.session_repository.confirmar_recuperacion(claims, password_hash, int(time.time()))

    def autenticar(self, token: str) -> Cuenta:
        try:
            claims = self.token_manager.validate_token(token)
        except InvalidAccessTokenError:
            raise CredencialesInvalidasError("Credenciales inválidas") from None
        account = self.repository.obtener(int(claims.sub))
        if (account is None or not account.activo or account.credential_version != claims.ver
                or not self.repository.perfil_activo(account)):
            raise CredencialesInvalidasError("Credenciales inválidas")
        return account
