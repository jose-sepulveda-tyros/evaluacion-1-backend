"""Sesiones refresh rotativas y recuperación de contraseña de uso único."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("sesiones_refresh",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("cuenta_id", sa.Integer(), sa.ForeignKey("cuentas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("family_id", sa.String(32), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("csrf_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("used_at", sa.BigInteger()),
        sa.Column("revoked_at", sa.BigInteger()),
        sa.Column("credential_version", sa.Integer(), nullable=False))
    op.create_index("ix_sesiones_refresh_cuenta_id", "sesiones_refresh", ["cuenta_id"])
    op.create_index("ix_sesiones_refresh_family_id", "sesiones_refresh", ["family_id"])
    op.create_table("recuperaciones",
        sa.Column("jti", sa.String(32), primary_key=True),
        sa.Column("cuenta_id", sa.Integer(), sa.ForeignKey("cuentas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("credential_version", sa.Integer(), nullable=False),
        sa.Column("consumed_at", sa.BigInteger()))
    op.create_index("ix_recuperaciones_cuenta_id", "recuperaciones", ["cuenta_id"])


def downgrade():
    op.drop_table("recuperaciones")
    op.drop_table("sesiones_refresh")
