from typing import Annotated, Literal

from fastapi import Depends, Query, Request


class ParametrosComuns:
    def __init__(
        self,
        detalhado: bool = Query(
            False,
            description="Solicita informações extras quando disponíveis.",
            openapi_examples={
                "desativado": {"summary": "Padrão", "value": False},
                "ativado": {"summary": "Detalhado", "value": True},
            },
        ),
        formato: str = Query(
            "json",
            description="Formato da resposta.",
            openapi_examples={"json": {"summary": "JSON", "value": "json"}},
        ),
    ) -> None:
        self.detalhado = detalhado
        self.formato = formato


class ParametrosPaginacao:
    def __init__(
        self,
        pagina: int = Query(
            1,
            ge=1,
            description="Número da página, começando em 1.",
            openapi_examples={"padrao": {"summary": "Primeira página", "value": 1}},
        ),
        limite: int = Query(
            10,
            ge=1,
            le=100,
            description="Quantidade máxima de itens por página.",
            openapi_examples={"padrao": {"summary": "Dez itens", "value": 10}},
        ),
        ordenar_por: str | None = Query(
            None,
            description="Campo de ordenação opcional.",
            openapi_examples={"nome": {"summary": "Ordenar por nome", "value": "nome"}},
        ),
        ordem: Literal["asc", "desc"] = Query(
            "asc",
            description="Direção da ordenação.",
            openapi_examples={
                "ascendente": {"summary": "Crescente", "value": "asc"},
                "descendente": {"summary": "Decrescente", "value": "desc"},
            },
        ),
        page: int | None = Query(
            None,
            ge=1,
            description="Alias legado de pagina.",
            openapi_examples={"legado": {"summary": "Segunda página", "value": 2}},
        ),
        limit: int | None = Query(
            None,
            ge=1,
            le=100,
            description="Alias legado de limite.",
            openapi_examples={"legado": {"summary": "Cinco itens", "value": 5}},
        ),
    ) -> None:
        self.pagina = page if page is not None else pagina
        self.limite = limit if limit is not None else limite
        self.ordenar_por = ordenar_por
        self.ordem = ordem


class ParametrosBusca:
    def __init__(
        self,
        request: Request,
        busca: str | None = Query(
            None,
            min_length=1,
            max_length=160,
            description="Busca exata por nome ou CPF.",
            openapi_examples={
                "nome": {"summary": "Buscar por nome", "value": "Maria"},
                "cpf": {"summary": "Buscar por CPF", "value": "52998224725"},
            },
        ),
    ) -> None:
        self.busca = busca
        request.state.busca = busca


class ParametrosCampos:
    def __init__(
        self,
        campos: str | None = Query(
            None,
            description="Campos desejados separados por vírgula.",
            openapi_examples={
                "basicos": {
                    "summary": "Campos básicos",
                    "value": "id,nome,status",
                }
            },
        ),
    ) -> None:
        self.campos = campos


class ParametrosSaude:
    def __init__(
        self,
        verificar_banco: bool = Query(
            False,
            description="Testa a conexão com o banco de dados.",
            openapi_examples={
                "desativado": {"summary": "Padrão", "value": False},
                "ativado": {"summary": "Verificar banco", "value": True},
            },
        ),
    ) -> None:
        self.verificar_banco = verificar_banco


ParametrosComunsDep = Annotated[ParametrosComuns, Depends()]
ParametrosPaginacaoDep = Annotated[ParametrosPaginacao, Depends()]
ParametrosCamposDep = Annotated[ParametrosCampos, Depends()]
ParametrosSaudeDep = Annotated[ParametrosSaude, Depends()]
