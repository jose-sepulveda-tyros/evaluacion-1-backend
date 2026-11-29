from sqlalchemy import BigInteger, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from infrastructure.database import Base


class RefreshSessionModel(Base):
    __tablename__ = "sesiones_refresh"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    cuenta_id: Mapped[int] = mapped_column(ForeignKey("cuentas.id", ondelete="CASCADE"), index=True)
    family_id: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    used_at: Mapped[int | None] = mapped_column(BigInteger)
    revoked_at: Mapped[int | None] = mapped_column(BigInteger)
    credential_version: Mapped[int] = mapped_column(Integer)


class RecuperacionModel(Base):
    __tablename__ = "recuperaciones"

    jti: Mapped[str] = mapped_column(String(32), primary_key=True)
    cuenta_id: Mapped[int] = mapped_column(ForeignKey("cuentas.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    credential_version: Mapped[int] = mapped_column(Integer)
    consumed_at: Mapped[int | None] = mapped_column(BigInteger)
