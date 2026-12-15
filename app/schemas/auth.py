from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr = Field(
        description="E-mail do operador.",
        examples=["operador@example.com"],
    )
    password: str = Field(
        min_length=12,
        max_length=128,
        description="Senha do operador, com pelo menos 12 caracteres.",
        examples=["SenhaFicticia-2026"],
    )


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    is_active: bool


class LoginRequest(BaseModel):
    email: EmailStr = Field(
        description="E-mail cadastrado do operador.",
        examples=["operador@example.com"],
    )
    password: str = Field(
        max_length=128,
        description="Senha do operador.",
        examples=["SenhaFicticia-2026"],
    )


class RefreshRequest(BaseModel):
    refresh_token: str = Field(
        description="Refresh token emitido pelo login.",
        examples=["refresh-token-ficticio"],
    )


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
