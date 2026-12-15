"""Protect insured data and use UUID user IDs.

Revision ID: 0003_protect_sensitive_data
Revises: 0002_segurado_demo_fields
"""

import json
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

from app.core.crypto import decrypt_text, encrypt_text, hash_cpf

revision = "0003_protect_sensitive_data"
down_revision = "0002_segurado_demo_fields"
branch_labels = None
depends_on = None


def _upgrade_user_ids() -> None:
    op.add_column("users", sa.Column("uuid_id", sa.Uuid(as_uuid=True)))
    op.add_column("refresh_tokens", sa.Column("uuid_user_id", sa.Uuid(as_uuid=True)))
    connection = op.get_bind()
    user_ids = {}
    for (old_id,) in connection.execute(sa.text("SELECT id FROM users")).all():
        new_id = uuid4()
        user_ids[old_id] = new_id
        connection.execute(
            sa.text("UPDATE users SET uuid_id = :new_id WHERE id = :old_id"),
            {"new_id": new_id, "old_id": old_id},
        )
    for token_id, old_user_id in connection.execute(
        sa.text("SELECT id, user_id FROM refresh_tokens")
    ).all():
        connection.execute(
            sa.text(
                "UPDATE refresh_tokens SET uuid_user_id = :new_id WHERE id = :token_id"
            ),
            {"new_id": user_ids[old_user_id], "token_id": token_id},
        )

    op.drop_constraint("refresh_tokens_user_id_fkey", "refresh_tokens", type_="foreignkey")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_constraint("users_pkey", "users", type_="primary")
    op.drop_column("refresh_tokens", "user_id")
    op.alter_column(
        "refresh_tokens", "uuid_user_id", new_column_name="user_id", nullable=False
    )
    op.drop_column("users", "id")
    op.alter_column("users", "uuid_id", new_column_name="id", nullable=False)
    op.create_primary_key("users_pkey", "users", ["id"])
    op.create_foreign_key(
        "refresh_tokens_user_id_fkey",
        "refresh_tokens",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])


def _encrypt_existing_cpfs() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, cpf, endereco FROM segurados")
    ).mappings().all()
    for row in rows:
        address = row["endereco"]
        connection.execute(
            sa.text(
                "UPDATE segurados SET cpf_encrypted = :encrypted, cpf_hash = :digest, "
                "endereco_encrypted = :address WHERE id = :id"
            ),
            {
                "encrypted": encrypt_text(row["cpf"]),
                "digest": hash_cpf(row["cpf"]),
                "address": (
                    encrypt_text(
                        json.dumps(
                            address,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    )
                    if address is not None
                    else None
                ),
                "id": row["id"],
            },
        )


def upgrade() -> None:
    _upgrade_user_ids()
    op.add_column(
        "users",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_users_created_at", "users", ["created_at"])

    op.add_column("segurados", sa.Column("cpf_encrypted", sa.String(255)))
    op.add_column("segurados", sa.Column("cpf_hash", sa.String(64)))
    op.add_column(
        "segurados", sa.Column("telefone_encrypted", sa.String(255), nullable=True)
    )
    op.add_column(
        "segurados", sa.Column("endereco_encrypted", sa.Text(), nullable=True)
    )
    op.add_column(
        "segurados",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    _encrypt_existing_cpfs()
    op.alter_column("segurados", "cpf_encrypted", nullable=False)
    op.alter_column("segurados", "cpf_hash", nullable=False)
    op.drop_index("ix_segurados_cpf", table_name="segurados")
    op.drop_column("segurados", "cpf")
    op.drop_column("segurados", "endereco")
    op.create_index("ix_segurados_cpf_hash", "segurados", ["cpf_hash"], unique=True)
    op.create_index("ix_segurados_created_at", "segurados", ["created_at"])


def _downgrade_user_ids() -> None:
    op.add_column("users", sa.Column("legacy_id", sa.Integer()))
    op.add_column("refresh_tokens", sa.Column("legacy_user_id", sa.Integer()))
    connection = op.get_bind()
    user_ids = {}
    for new_id, (old_id,) in enumerate(
        connection.execute(sa.text("SELECT id FROM users ORDER BY id")).all(), start=1
    ):
        user_ids[old_id] = new_id
        connection.execute(
            sa.text("UPDATE users SET legacy_id = :new_id WHERE id = :old_id"),
            {"new_id": new_id, "old_id": old_id},
        )
    for token_id, user_id in connection.execute(
        sa.text("SELECT id, user_id FROM refresh_tokens")
    ).all():
        connection.execute(
            sa.text(
                "UPDATE refresh_tokens SET legacy_user_id = :new_id WHERE id = :token_id"
            ),
            {"new_id": user_ids[user_id], "token_id": token_id},
        )

    op.drop_constraint("refresh_tokens_user_id_fkey", "refresh_tokens", type_="foreignkey")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_constraint("users_pkey", "users", type_="primary")
    op.drop_column("refresh_tokens", "user_id")
    op.alter_column(
        "refresh_tokens", "legacy_user_id", new_column_name="user_id", nullable=False
    )
    op.drop_column("users", "id")
    op.alter_column("users", "legacy_id", new_column_name="id", nullable=False)
    op.create_primary_key("users_pkey", "users", ["id"])
    op.create_foreign_key(
        "refresh_tokens_user_id_fkey",
        "refresh_tokens",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.execute("CREATE SEQUENCE users_id_seq")
    op.execute(
        "ALTER TABLE users ALTER COLUMN id SET DEFAULT nextval('users_id_seq')"
    )
    op.execute("ALTER SEQUENCE users_id_seq OWNED BY users.id")
    op.execute(
        "SELECT setval('users_id_seq', COALESCE((SELECT MAX(id) FROM users), 1), "
        "EXISTS (SELECT 1 FROM users))"
    )


def downgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, cpf_encrypted, endereco_encrypted FROM segurados")
    ).mappings().all()
    op.add_column("segurados", sa.Column("cpf", sa.String(11)))
    op.add_column("segurados", sa.Column("endereco", sa.JSON(), nullable=True))
    for row in rows:
        address = row["endereco_encrypted"]
        connection.execute(
            sa.text(
                "UPDATE segurados SET cpf = :cpf, endereco = CAST(:address AS JSON) "
                "WHERE id = :id"
            ),
            {
                "cpf": decrypt_text(row["cpf_encrypted"]),
                "address": (
                    json.dumps(json.loads(decrypt_text(address))) if address else None
                ),
                "id": row["id"],
            },
        )
    op.alter_column("segurados", "cpf", nullable=False)
    op.drop_index("ix_segurados_cpf_hash", table_name="segurados")
    op.drop_index("ix_segurados_created_at", table_name="segurados")
    op.drop_column("segurados", "updated_at")
    op.drop_column("segurados", "endereco_encrypted")
    op.drop_column("segurados", "telefone_encrypted")
    op.drop_column("segurados", "cpf_hash")
    op.drop_column("segurados", "cpf_encrypted")
    op.create_index("ix_segurados_cpf", "segurados", ["cpf"], unique=True)

    op.drop_index("ix_users_created_at", table_name="users")
    op.drop_column("users", "updated_at")
    _downgrade_user_ids()
