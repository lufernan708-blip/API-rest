from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Segurado(Base):
    __tablename__ = "segurados"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pendente', 'ativo')",
            name="ck_segurados_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome_encrypted: Mapped[str] = mapped_column("nome", Text)
    nome_hash: Mapped[str] = mapped_column(String(64), index=True)
    cpf_encrypted: Mapped[str] = mapped_column(String(255))
    cpf_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    telefone_encrypted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    endereco_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    matricula_encrypted: Mapped[str | None] = mapped_column(
        "matricula", String(255), nullable=True
    )
    matricula_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    data_nascimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    idade: Mapped[int | None] = mapped_column(nullable=True)
    is_demo: Mapped[bool] = mapped_column(default=False, server_default="false")
    status_validacao: Mapped[str] = mapped_column(
        String(20), default="pendente", server_default="pendente"
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pendente", server_default="pendente", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
