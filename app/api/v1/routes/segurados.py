import re
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status
from redis import Redis
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_cache, get_current_user, get_db
from app.api.dependencias import (
    ParametrosBusca,
    ParametrosCamposDep,
    ParametrosComuns,
    ParametrosPaginacaoDep,
)
from app.schemas.pagination import Page
from app.schemas.segurado import (
    SeguradoCreate,
    SeguradoRead,
    StatusRecenseado,
    StatusRecenseadoUpdate,
    StatusValidacao,
)
from app.services.segurado_service import (
    create_segurado,
    get_segurado,
    list_segurados,
    update_recenseado_status,
)

router = APIRouter(
    prefix="/segurados",
    tags=["segurados"],
    dependencies=[Depends(ParametrosComuns)],
)
recenseados_router = APIRouter(
    prefix="/recenseados",
    tags=["recenseados"],
    dependencies=[Depends(ParametrosComuns)],
)
DbSession = Annotated[Session, Depends(get_db)]
RedisClient = Annotated[Redis, Depends(get_cache)]


@router.post(
    "",
    response_model=SeguradoRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_user)],
)
def cadastrar_segurado(
    payload: SeguradoCreate,
    db: DbSession,
    cache: RedisClient,
) -> SeguradoRead:
    return create_segurado(db, cache, payload)


@router.get(
    "",
    response_model=Page[SeguradoRead],
    dependencies=[Depends(ParametrosBusca)],
)
def consultar_segurados(
    current_user: CurrentUser,
    db: DbSession,
    cache: RedisClient,
    paginacao: ParametrosPaginacaoDep,
    request: Request,
    nome: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=160,
            description="Busca exata por nome; a busca parcial não está disponível.",
        ),
    ] = None,
    cpf: Annotated[str | None, Query(min_length=11, max_length=11)] = None,
    status_validacao: StatusValidacao | None = None,
    status: StatusRecenseado | None = None,
) -> Page[SeguradoRead]:
    busca = getattr(request.state, "busca", None)
    if busca and nome is None and cpf is None:
        digits = re.sub(r"\D", "", busca)
        if re.fullmatch(r"[\d.\-\s]+", busca) and len(digits) == 11:
            cpf = digits
        else:
            nome = busca

    return list_segurados(
        db,
        cache,
        str(current_user.id),
        paginacao.pagina,
        paginacao.limite,
        nome,
        cpf,
        status_validacao.value if status_validacao else None,
        status.value if status else None,
    )


@router.get(
    "/{segurado_id}",
    response_model=SeguradoRead,
    dependencies=[Depends(get_current_user)],
)
def consultar_segurado(
    segurado_id: Annotated[
        int,
        Path(
            description="Identificador numérico do segurado.",
            openapi_examples={
                "exemplo": {"summary": "ID de exemplo", "value": 1}
            },
        ),
    ],
    db: DbSession,
    cache: RedisClient,
    campos: ParametrosCamposDep,
) -> SeguradoRead:
    return get_segurado(db, cache, segurado_id)


recenseados_router.add_api_route(
    "",
    consultar_segurados,
    methods=["GET"],
    response_model=Page[SeguradoRead],
    dependencies=[Depends(ParametrosBusca)],
    operation_id="consultar_recenseados",
    summary="Listar recenseados",
    description="Lista recenseados com paginação e filtro opcional de status.",
)


@recenseados_router.patch(
    "/{id}/status",
    response_model=SeguradoRead,
    summary="Alterar status do recenseado",
    description="Define o status como ativo ou pendente; repetir o status atual é válido.",
    responses={
        200: {"description": "Status atualizado."},
        404: {"description": "Recenseado não encontrado."},
        422: {"description": "O status informado é inválido."},
    },
    dependencies=[Depends(get_current_user)],
)
def alterar_status_recenseado(
    id: Annotated[
        int,
        Path(
            description="Identificador numérico do recenseado.",
            openapi_examples={
                "exemplo": {"summary": "ID de exemplo", "value": 1}
            },
        ),
    ],
    payload: StatusRecenseadoUpdate,
    db: DbSession,
    cache: RedisClient,
) -> SeguradoRead:
    return update_recenseado_status(db, cache, id, payload.status)
