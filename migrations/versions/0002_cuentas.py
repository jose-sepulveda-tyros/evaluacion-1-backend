"""Agrega cuentas y control de intentos sin modificar los datos del negocio."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cuentas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("correo", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("rol", sa.String(10), nullable=False),
        sa.Column("estudiante_id", sa.Integer(), sa.ForeignKey("estudiantes.id"), unique=True),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("credential_version", sa.Integer(), nullable=False),
        sa.CheckConstraint("rol IN ('estudiante', 'admin')", name="ck_cuentas_rol"),
        sa.CheckConstraint("rol = 'admin' OR estudiante_id IS NOT NULL", name="ck_cuentas_perfil"),
        sa.CheckConstraint("credential_version >= 0", name="ck_cuentas_version"),
    )
    op.create_table(
        "intentos_login",
        sa.Column("clave", sa.String(64), primary_key=True),
        sa.Column("inicio", sa.Integer(), nullable=False),
        sa.Column("cantidad", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("intentos_login")
    op.drop_table("cuentas")
