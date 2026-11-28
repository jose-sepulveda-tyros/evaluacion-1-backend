"""Canal SMTP independiente. En desarrollo se conecta al buzón local Mailpit."""
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, model_validator

logger = logging.getLogger(__name__)


class SMTPSettings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    host: str = Field(min_length=1)
    port: int = Field(gt=0, le=65535)
    sender: EmailStr
    starttls: bool
    username: str = ""
    password: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def validar_credenciales(self):
        if bool(self.username) != bool(self.password.get_secret_value()):
            raise ValueError("Configura usuario y contraseña SMTP juntos")
        return self


def load_smtp_settings() -> SMTPSettings:
    development = os.environ.get("APP_ENV", "production") == "development"
    settings = SMTPSettings(
        host=os.environ.get("SMTP_HOST", "localhost" if development else ""),
        port=os.environ.get("SMTP_PORT", "1025" if development else "587"),
        sender=os.environ.get("SMTP_FROM", "reservas@example.com"),
        starttls=os.environ.get("SMTP_STARTTLS", "false" if development else "true"),
        username=os.environ.get("SMTP_USERNAME", ""), password=SecretStr(os.environ.get("SMTP_PASSWORD", "")),
    )
    if not development and not settings.starttls:
        raise ValueError("SMTP de producción requiere STARTTLS")
    return settings


class SMTPMailer:
    def __init__(self, settings: SMTPSettings):
        self.settings = settings

    def send_password_reset(self, correo: str, token: str) -> None:
        message = EmailMessage()
        message["From"] = str(self.settings.sender)
        message["To"] = correo
        message["Subject"] = "Recuperación de contraseña - Reservas de salas"
        message.set_content(
            "Se solicitó recuperar tu contraseña. El permiso vence en 10 minutos y solo admite un uso.\n"
            "Copia este token en POST /auth/recuperacion/confirmar junto con tu nueva contraseña:\n\n"
            + token + "\n\nSi no solicitaste este cambio, ignora este correo.\n"
        )
        with smtplib.SMTP(self.settings.host, self.settings.port, timeout=5) as server:
            if self.settings.starttls:
                server.starttls(context=ssl.create_default_context())
            if self.settings.username:
                server.login(self.settings.username, self.settings.password.get_secret_value())
            server.send_message(message)


def enviar_recuperacion_seguro(mailer, correo: str, token: str) -> None:
    """El envío ocurre tras responder; un fallo no revela si existe la cuenta."""
    try:
        mailer.send_password_reset(correo, token)
    except (smtplib.SMTPException, OSError, ValueError):
        # No incluir destinatario, token, credenciales ni la excepción SMTP.
        logger.error("No se pudo entregar un correo de recuperación; revisar el servicio SMTP")
