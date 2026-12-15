import re
from datetime import date
from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class StatusValidacao(StrEnum):
    PENDENTE = "pendente"
    VALIDADO = "validado"
    INCONSISTENTE = "inconsistente"


class StatusRecenseado(StrEnum):
    PENDENTE = "pendente"
    ATIVO = "ativo"


class StatusRecenseadoUpdate(BaseModel):
    status: StatusRecenseado = Field(
        description="Novo status do recenseado.",
        examples=["pendente"],
    )


class EnderecoCreate(BaseModel):
    logradouro: str = Field(
        min_length=1,
        max_length=200,
        description="Logradouro do endereço.",
        examples=["Rua das Flores, 142"],
    )
    bairro: str = Field(
        min_length=1,
        max_length=100,
        description="Bairro do endereço.",
        examples=["Centro"],
    )
    cidade: str = Field(
        min_length=1,
        max_length=100,
        description="Cidade do endereço.",
        examples=["Recife"],
    )
    uf: str = Field(
        pattern=r"^[A-Za-z]{2}$",
        description="Sigla do estado com duas letras.",
        examples=["PE"],
    )
    cep: str = Field(
        pattern=r"^\d{5}-?\d{3}$",
        description="CEP com oito dígitos.",
        examples=["50010-000"],
    )

    @field_validator("uf")
    @classmethod
    def normalize_state(cls, value: str) -> str:
        return value.upper()


class EnderecoRead(BaseModel):
    logradouro: str
    bairro: str
    cidade: str
    uf: str
    cep: str


def _cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or len(set(cpf)) == 1:
        return False
    digits = [int(char) for char in cpf]
    # Cada dígito verificador é calculado com pesos decrescentes.
    for position in (9, 10):
        weight = position + 1
        digit = (
            sum(value * (weight - index) for index, value in enumerate(digits[:position]))
            * 10
        ) % 11
        if digit == 10:
            digit = 0
        if digits[position] != digit:
            return False
    return True


class SeguradoCreate(BaseModel):
    nome: str = Field(
        min_length=2,
        max_length=160,
        description="Nome completo do segurado.",
        examples=["Maria da Silva"],
    )
    cpf: str = Field(
        description="CPF com 11 dígitos; pode ser enviado formatado.",
        examples=["529.982.247-25"],
    )
    telefone: str | None = Field(
        default=None,
        min_length=7,
        max_length=32,
        description="Telefone opcional do segurado.",
        examples=["+55 11 90000-0000"],
    )
    matricula: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
        description="Matrícula opcional.",
        examples=["MAT-123"],
    )
    data_nascimento: date | None = Field(
        default=None,
        description="Data de nascimento; informe idade ou data_nascimento.",
        examples=["1990-04-15"],
    )
    idade: int | None = Field(
        default=None,
        ge=0,
        le=130,
        description="Idade; informe idade ou data_nascimento.",
        examples=[36],
    )
    endereco: EnderecoCreate | None = Field(
        default=None,
        description="Endereço opcional.",
        examples=[
            {
                "logradouro": "Rua das Flores, 142",
                "bairro": "Centro",
                "cidade": "Recife",
                "uf": "PE",
                "cep": "50010-000",
            }
        ],
    )

    @field_validator("nome", mode="before")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("Nome deve ser texto")
        return " ".join(value.split())

    @field_validator("matricula", mode="before")
    @classmethod
    def normalize_matricula(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Matrícula deve ser texto")
        return value.strip()

    @field_validator("telefone", mode="before")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Telefone deve ser texto")
        return value.strip()

    @field_validator("cpf", mode="before")
    @classmethod
    def normalize_and_validate_cpf(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("CPF deve ser informado como texto")
        if re.fullmatch(r"[\d.\-\s]+", value) is None:
            raise ValueError("CPF contém caracteres inválidos")
        cpf = re.sub(r"\D", "", value)
        if not _cpf_valido(cpf):
            raise ValueError("CPF inválido")
        return cpf

    @field_validator("data_nascimento")
    @classmethod
    def reject_future_birth_date(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("A data de nascimento não pode estar no futuro")
        return value

    @model_validator(mode="after")
    def require_age_or_birth_date(self) -> "SeguradoCreate":
        if self.idade is None and self.data_nascimento is None:
            raise ValueError("Informe idade ou data_nascimento")
        if self.idade is not None and self.data_nascimento is not None:
            today = date.today()
            calculated_age = (
                today.year
                - self.data_nascimento.year
                - (
                    (today.month, today.day)
                    < (self.data_nascimento.month, self.data_nascimento.day)
                )
            )
            if self.idade != calculated_age:
                raise ValueError("Idade não corresponde à data_nascimento")
        return self


class SeguradoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    cpf: str
    telefone: str | None
    matricula: str | None
    data_nascimento: date | None
    idade: int | None
    endereco: EnderecoRead | None
    is_demo: bool
    status_validacao: StatusValidacao
    status: StatusRecenseado
