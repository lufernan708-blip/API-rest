# Mapa da API

Base local padrão: `http://localhost:8000`; todas as rotas abaixo, exceto
`/health`, usam o prefixo `/api/v1`. No Codespaces, use a URL encaminhada
correspondente. O OpenAPI está em `/openapi.json` e a interface em `/docs`.

| Método | Rota | Autenticação | Parâmetros | Corpo | Respostas possíveis | Cache / paginação |
|---|---|---|---|---|---|---|
| GET | `/health` | Não | — | — | `200` `{ "status": "ok" }` | Não |
| POST | `/api/v1/auth/register` | Não | — | `UserCreate`: `email`, `password` (12–128 caracteres) | `201 UserRead`; `409` e-mail duplicado; `422` inválido; `500` falha de banco | Não |
| POST | `/api/v1/auth/login` | Não | — | `LoginRequest`: `email`, `password` (até 128 caracteres) | `200 TokenPair`; `401` credenciais inválidas; `422` inválido; `500` falha de banco | Não |
| POST | `/api/v1/auth/refresh` | Não; exige refresh token no corpo | — | `RefreshRequest`: `refresh_token` | `200 TokenPair`; `401` token inválido/expirado/revogado; `422` inválido; `500` falha de banco | Não |
| POST | `/api/v1/segurados` | Bearer access token | — | `SeguradoCreate`: nome, CPF, telefone/matrícula opcionais, idade ou data de nascimento, endereço opcional | `201 SeguradoRead`; `401`; `409` CPF/matrícula duplicados; `422`; `500` falha de banco | Invalida cache do item e das listas |
| GET | `/api/v1/segurados` | Bearer access token | `page` (≥1, padrão 1), `limit` (1–100, padrão 10), `nome` (1–160, correspondência exata), `cpf` (11 caracteres), `status_validacao`, `status` | — | `200 Page[SeguradoRead]`; `401`; `422`; `500` falha de banco | Cache de lista; paginação estável |
| GET | `/api/v1/segurados/{segurado_id}` | Bearer access token | `segurado_id` inteiro | — | `200 SeguradoRead`; `401`; `404`; `422`; `500` falha de banco | Cache por ID |
| GET | `/api/v1/recenseados` | Bearer access token | Mesmos filtros/paginação de `/segurados`; inclui `status=pendente\|ativo` | — | `200 Page[SeguradoRead]`; `401`; `422`; `500` falha de banco | Alias da listagem; cache e paginação |
| PATCH | `/api/v1/recenseados/{id}/status` | Bearer access token | `id` inteiro | `StatusRecenseadoUpdate`: `{ "status": "pendente" \| "ativo" }` | `200 SeguradoRead`; `401`; `404`; `422`; `500` falha de banco | Invalida cache do item e das listas |

`UserRead` devolve `id`, `email` e `is_active`, sem `password_hash`. `TokenPair`
contém `access_token`, `refresh_token` e `token_type`. `SeguradoRead` devolve
dados já descriptografados, junto com `status_validacao` e `status`; não expõe
as colunas cifradas nem os hashes.

## Validações relevantes

- `SeguradoCreate` normaliza o nome, telefone e matrícula; valida CPF pelos
  dígitos verificadores e valida os campos estruturados do endereço.
- É obrigatório informar `idade` ou `data_nascimento`. Se ambos forem
  enviados, a idade precisa corresponder à data; datas futuras são rejeitadas.
- `status_validacao` aceita `pendente`, `validado` ou `inconsistente`.
  `status` aceita `pendente` ou `ativo`.
- Listagens ordenam por `created_at DESC, id DESC`. A busca por nome é exata
  porque o nome é cifrado; não há busca parcial.
- Erros de validação de parâmetros/corpos são `422`. O handler global converte
  erros SQLAlchemy em `500` com mensagem genérica; erros de negócio usam
  respostas HTTP explícitas.

## Fluxos de negócio observados

1. Criar operador com `POST /auth/register`, entrar com `POST /auth/login` e
   renovar a sessão com `POST /auth/refresh`.
2. Com access token, cadastrar segurado em `POST /segurados`; a interface
   mostra o registro na listagem.
3. Consultar e filtrar a lista por nome/CPF e `status_validacao`, navegando
   entre páginas.
4. Alterar a situação do recenseado entre `pendente` e `ativo` pelo PATCH.
   Esse fluxo existe na API, mas não há controle correspondente na interface.
5. Sair remove os tokens guardados em `sessionStorage`.

## Lacunas observadas no código

- As rotas de autenticação e as rotas antigas de segurados não têm `summary`,
  `description` e documentação explícita de respostas de erro; o OpenAPI usa
  descrições padrão. A listagem `/recenseados` e o PATCH de status têm
  documentação explícita.
- O parâmetro `cpf` da listagem valida comprimento, mas não restringe os
  caracteres a dígitos. A busca é feita pelo HMAC do valor enviado.
- O filtro da interface continua chamando `/segurados` e usa
  `status_validacao`; não apresenta o novo filtro `status` nem a troca
  pendente/ativo.
- Não existem endpoints gerais de atualização nem exclusão, nem uma rota
  `GET /recenseados/{id}`. A leitura individual disponível é
  `GET /segurados/{segurado_id}`.
- `/health` responde com estado estático e não verifica conectividade com
  PostgreSQL ou Redis.
- O cadastro público de operador não exige convite ou autorização; proteja-o
  com uma política de provisionamento antes de disponibilizar em produção.
