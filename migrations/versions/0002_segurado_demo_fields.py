"""Adiciona idade, endereço e marcação de dados de demonstração.

Revision ID: 0002_segurado_demo_fields
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_segurado_demo_fields"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("segurados") as batch_op:
        batch_op.alter_column(
            "matricula",
            existing_type=sa.String(length=40),
            nullable=True,
        )
        batch_op.alter_column(
            "data_nascimento",
            existing_type=sa.Date(),
            nullable=True,
        )
        batch_op.add_column(sa.Column("idade", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("endereco", sa.JSON(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "is_demo",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )


def downgrade() -> None:
    op.execute("DELETE FROM segurados WHERE is_demo = TRUE")
    with op.batch_alter_table("segurados") as batch_op:
        batch_op.alter_column(
            "matricula",
            existing_type=sa.String(length=40),
            nullable=False,
        )
        batch_op.alter_column(
            "data_nascimento",
            existing_type=sa.Date(),
            nullable=False,
        )
        batch_op.drop_column("is_demo")
        batch_op.drop_column("endereco")
        batch_op.drop_column("idade")
