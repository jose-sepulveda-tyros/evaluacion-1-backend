"""Registro y autenticación; no depende de FastAPI ni devuelve modelos ORM."""
import time

from domain.cuenta import Cuenta, CredencialesInvalidasError, InvalidAccessTokenError


class AuthService:
    def __init__(self, repository, password_hasher, token_manager, dummy_password_hash: str):
        self.repository = repository
        self.password_hasher = password_hasher
        self.token_manager = token_manager
        self.dummy_password_hash = dummy_password_hash

    def registrar(self, *, nombre: str, carrera: str, correo: str, password: str) -> Cuenta:
        return self.repository.registrar_estudiante(
            correo.lower(), self.password_hasher.hash_password(password), nombre, carrera,
        )

    def login(self, correo: str, password: str, client_ip: str) -> str:
        correo = correo.lower()
        self.repository.consumir_intento(correo, client_ip, int(time.time()))
        account = self.repository.por_correo(correo)
        stored_hash = account.password_hash if account is not None else self.dummy_password_hash
        valid = self.password_hasher.verify_password(password, stored_hash)
        if not valid or account is None or not account.activo or not self.repository.perfil_activo(account):
            raise CredencialesInvalidasError("Credenciales inválidas")
        return self.token_manager.create_token(account.id, credential_version=account.credential_version)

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
