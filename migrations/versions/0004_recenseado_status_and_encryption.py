"""Add recenseado status and encrypt name and registration number.

Revision ID: 0004_recenseado_status
Revises: 0003_protect_sensitive_data
"""

import sqlalchemy as sa
from alembic import op

from app.core.crypto import decrypt_text, encrypt_text, hash_matricula, hash_nome

revision = "0004_recenseado_status"
down_revision = "0003_protect_sensitive_data"
branch_labels = None
depends_on = None


def _encrypt_existing_names_and_registrations() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, nome, matricula FROM segurados")
    ).mappings().all()
    for row in rows:
        registration = row["matricula"]
        connection.execute(
            sa.text(
                "UPDATE segurados SET nome = :name, nome_hash = :name_hash, "
                "matricula = :registration, matricula_hash = :registration_hash "
                "WHERE id = :id"
            ),
            {
                "name": encrypt_text(row["nome"]),
                "name_hash": hash_nome(row["nome"]),
                "registration": encrypt_text(registration) if registration else None,
                "registration_hash": (
                    hash_matricula(registration) if registration else None
                ),
                "id": row["id"],
            },
        )


def upgrade() -> None:
    op.drop_index("ix_segurados_nome", table_name="segurados")
    op.drop_index("ix_segurados_matricula", table_name="segurados")
    op.alter_column(
        "segurados",
        "nome",
        existing_type=sa.String(length=160),
        type_=sa.Text(),
        existing_nullable=False,
    )
    op.alter_column(
        "segurados",
        "matricula",
        existing_type=sa.String(length=40),
        type_=sa.String(length=255),
        existing_nullable=True,
    )
    op.add_column("segurados", sa.Column("nome_hash", sa.String(64), nullable=True))
    op.add_column(
        "segurados", sa.Column("matricula_hash", sa.String(64), nullable=True)
    )
    op.add_column(
        "segurados",
        sa.Column(
            "status",
            sa.String(20),
            server_default="pendente",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_segurados_status",
        "segurados",
        "status IN ('pendente', 'ativo')",
    )
    _encrypt_existing_names_and_registrations()
    op.alter_column("segurados", "nome_hash", nullable=False)
    op.create_index("ix_segurados_nome_hash", "segurados", ["nome_hash"])
    op.create_index(
        "ix_segurados_matricula_hash",
        "segurados",
        ["matricula_hash"],
        unique=True,
    )
    op.create_index("ix_segurados_status", "segurados", ["status"])


def downgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, nome, matricula FROM segurados")
    ).mappings().all()
    for row in rows:
        connection.execute(
            sa.text(
                "UPDATE segurados SET nome = :name, matricula = :registration "
                "WHERE id = :id"
            ),
            {
                "name": decrypt_text(row["nome"]),
                "registration": (
                    decrypt_text(row["matricula"]) if row["matricula"] else None
                ),
                "id": row["id"],
            },
        )
    op.drop_constraint("ck_segurados_status", "segurados", type_="check")
    op.drop_index("ix_segurados_status", table_name="segurados")
    op.drop_index("ix_segurados_matricula_hash", table_name="segurados")
    op.drop_index("ix_segurados_nome_hash", table_name="segurados")
    op.drop_column("segurados", "status")
    op.drop_column("segurados", "matricula_hash")
    op.drop_column("segurados", "nome_hash")
    op.alter_column(
        "segurados",
        "matricula",
        existing_type=sa.String(length=255),
        type_=sa.String(length=40),
        existing_nullable=True,
    )
    op.alter_column(
        "segurados",
        "nome",
        existing_type=sa.Text(),
        type_=sa.String(length=160),
        existing_nullable=False,
    )
    op.create_index("ix_segurados_nome", "segurados", ["nome"])
    op.create_index("ix_segurados_matricula", "segurados", ["matricula"], unique=True)
