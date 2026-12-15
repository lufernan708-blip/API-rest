# Microserviço de cadastro de segurados

API Python/FastAPI com SQLAlchemy 2.x, PostgreSQL, Alembic, Redis e autenticação JWT. As rotas HTTP ficam em `app/api`, schemas Pydantic validam entrada/saída, services concentram regras de negócio e repositories cuidam do acesso a dados, cache, paginação e criptografia. `app/db` configura a base e as sessões; `app/core` reúne configuração e segurança. `migrations` contém o histórico Alembic.

## Executar com Docker Compose

```bash
cp .env.example .env
# Gere JWT_SECRET com `openssl rand -hex 32` e ENCRYPTION_KEY com
# `openssl rand -base64 32`; defina também uma senha forte para o PostgreSQL.
docker compose up --build
```

O container aplica `alembic upgrade head` antes de iniciar a API. O microfrontend HTML/CSS/JavaScript abre em http://localhost:3000; Nginx encaminha as chamadas `/api/` para a API. Documentação interativa: http://localhost:8000/docs. A API fica saudável em `/health`.

`ENCRYPTION_KEY` deve decodificar para exatamente 32 bytes. A migração protege CPFs já armazenados, portanto configure a chave antes da primeira inicialização e mantenha-a segura; perder ou trocar essa chave sem recriptografar os dados impede a leitura dos valores protegidos.

Para executar localmente, instale `requirements.txt`, configure `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET` e `ENCRYPTION_KEY` no ambiente (ou `.env`), rode `alembic upgrade head` e inicie com `uvicorn app.main:app --reload`.

Os testes unitários podem ser executados com `python -m unittest discover -v`.

### Testes de integração PostgreSQL + Redis

Instale as dependências de teste e configure a URL do banco isolado antes de executar:

```bash
python -m pip install -r requirements-test.txt
export DATABASE_URL_TEST='postgresql+psycopg://api_test_user:api_test_password@127.0.0.1:55432/api_test'
export REDIS_URL_TEST='redis://127.0.0.1:56379/0'
make test-db
```

`make test-db` inicia somente `postgres_test` e `redis_test` em `docker-compose.test.yml`, aplica todas as migrations do zero e encerra os containers ao final. A suíte rejeita URLs fora do banco/portas reservados para teste e falha claramente se `DATABASE_URL_TEST` estiver ausente. Usa dados fictícios e limpa as tabelas/cache antes e depois de cada caso. Os relatórios mascarados são gerados em `reports/db/`; o HTML com a aba “Banco de Dados” fica em `reports/report.html`.

Para carregar os oito registros fictícios enviados, depois que os serviços estiverem ativos:

```bash
docker compose exec api python -m app.seed_demo_data
```

O comando é idempotente, preserva os IDs da lista e invalida o cache. Ele se recusa a sobrescrever segurados não demonstrativos com os mesmos CPFs/IDs. Use somente em ambientes de desenvolvimento/demonstração; a idade e o endereço vêm da fixture, e os CPFs dessa lista não passam pelos dígitos verificadores. A rota pública de cadastro continua exigindo CPF válido.

## Endpoints

Todos os caminhos, exceto `/health`, usam o prefixo `/api/v1`.

- `POST /auth/register`: cadastro de operador; senha deve ter ao menos 12 caracteres.
- `POST /auth/login`: recebe e-mail/senha e retorna access e refresh tokens.
- `POST /auth/refresh`: rotaciona o refresh token; cada token antigo só pode ser usado uma vez.
- `POST /segurados`: cadastra segurado (requer `Authorization: Bearer <access_token>`).
- `GET /segurados`: lista segurados paginados e com cache Redis (requer autenticação).
- `GET /segurados/{id}`: consulta um segurado por ID, usando cache Redis (requer autenticação).
- `GET /recenseados`: alias paginado da listagem, com filtro opcional `status=pendente|ativo`.
- `PATCH /recenseados/{id}/status`: define o status como `pendente` ou `ativo` (requer autenticação).

O microfrontend em `frontend/` oferece cadastro/login de operador, criação de segurado, busca por nome/CPF e status, além de paginação. Access e refresh tokens ficam em `sessionStorage` (limitados à aba/sessão do navegador); refresh tokens são rotacionados quando necessário.

### Exemplos

Cadastro de operador:

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"operador@example.com","password":"uma-senha-forte-de-12"}'
```

Login e renovação:

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"operador@example.com","password":"uma-senha-forte-de-12"}'

curl -X POST http://localhost:8000/api/v1/auth/refresh \
  -H 'Content-Type: application/json' \
  -d '{"refresh_token":"<refresh_token_recebido_no_login>"}'
```

Cadastro de segurado e consulta paginada:

```bash
curl -X POST http://localhost:8000/api/v1/segurados \
  -H 'Authorization: Bearer <access_token>' \
  -H 'Content-Type: application/json' \
  -d '{"nome":"Maria da Silva","cpf":"529.982.247-25","idade":36,"endereco":{"logradouro":"Rua das Flores, 142","bairro":"Centro","cidade":"Recife","uf":"PE","cep":"50010-000"}}'

curl 'http://localhost:8000/api/v1/recenseados?page=1&limit=10&nome=Maria%20da%20Silva&status=pendente' \
  -H 'Authorization: Bearer <access_token>'

curl -X PATCH http://localhost:8000/api/v1/recenseados/1/status \
  -H 'Authorization: Bearer <access_token>' \
  -H 'Content-Type: application/json' \
  -d '{"status":"ativo"}'
```

Resposta da listagem:

```json
{
  "data": [],
  "meta": { "page": 1, "limit": 10, "total": 0, "totalPages": 0 }
}
```

O limite padrão é 10 e o máximo é 100; a ordenação é por `created_at` e `id` decrescentes. O cache usa o escopo do usuário, filtros, página e limite nas chaves. Falhas do Redis resultam em leitura direta do PostgreSQL; `REDIS_CACHE_TTL_SECONDS` limita a validade das entradas.

## Observações

- CPF é normalizado para dígitos e validado pelos dígitos verificadores na API. O PostgreSQL armazena nome, CPF, telefone, endereço e matrícula cifrados com AES-256-GCM; hashes HMAC-SHA256 sustentam busca exata por nome e unicidade de CPF/matrícula. A busca parcial por nome deixa de estar disponível. Data de nascimento e idade continuam em claro.
- `status_validacao` continua representando a validação do cadastro. O novo campo `status` representa a situação do recenseado (`pendente` ou `ativo`) e é alterado por `PATCH /recenseados/{id}/status`. Repetir o status atual é válido e também invalida o cache.
- Segurados começam como `pendente`; a API aceita idade ou data de nascimento (e rejeita datas futuras). Endereço é opcional e estruturado.
- A migração `0002` adiciona idade/endereço e marcação de demonstração. Os itens importados pelo comando de seed aparecem no frontend com o rótulo `DEMO`.
- Senhas novas usam Argon2id; logins de hashes bcrypt existentes continuam funcionando e atualizam o hash para Argon2id.
- `User.id` agora é UUID; a migração preserva usuários e refresh tokens armazenados e atualiza suas referências. Sessões JWT anteriores são invalidadas, então os operadores precisam entrar novamente.
- O refresh token em claro só é devolvido ao cliente; o banco guarda seu SHA-256, expiração e revogação. Use HTTPS e segredos aleatórios por ambiente.
- A criação de operador está aberta para facilitar o bootstrap. Em produção, proteja o cadastro com convite, administração ou outra política de provisionamento.
- A lista é visível a qualquer usuário autenticado. `scope_id` isola as chaves de cache por usuário; ajuste a consulta também se a regra de negócio exigir segregação de dados.
