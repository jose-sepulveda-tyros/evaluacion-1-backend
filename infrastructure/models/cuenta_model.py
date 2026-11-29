"""Persistencia mínima necesaria para cuentas y límites compartidos de login."""
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database import Base


class CuentaModel(Base):
    __tablename__ = "cuentas"
    __table_args__ = (
        CheckConstraint("rol IN ('estudiante', 'admin')", name="ck_cuentas_rol"),
        CheckConstraint("rol = 'admin' OR estudiante_id IS NOT NULL", name="ck_cuentas_perfil"),
        CheckConstraint("credential_version >= 0", name="ck_cuentas_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    correo: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    rol: Mapped[str] = mapped_column(String(10))
    estudiante_id: Mapped[int | None] = mapped_column(ForeignKey("estudiantes.id"), unique=True)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    credential_version: Mapped[int] = mapped_column(Integer, default=0)


class IntentoLoginModel(Base):
    __tablename__ = "intentos_login"

    clave: Mapped[str] = mapped_column(String(64), primary_key=True)
    inicio: Mapped[int] = mapped_column(Integer)
    cantidad: Mapped[int] = mapped_column(Integer)
