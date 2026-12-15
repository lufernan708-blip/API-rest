# Testes E2E e evidências

A suíte cobre a API com requisições HTTP, a interface com Playwright e os
fluxos principais com Selenium 4/CDP. Os testes usam uma stack Docker Compose
separada, com PostgreSQL em `tmpfs`; cada comando encerra a stack ao terminar,
sem escrever no banco de desenvolvimento.

## Preparação

```bash
cp .env.example .env
# Configure JWT_SECRET, ENCRYPTION_KEY, E2E_TEST_EMAIL e E2E_TEST_PASSWORD
python -m pip install -r requirements-test.txt
python -m playwright install --with-deps chromium
```

`E2E_DATABASE_URL` e `E2E_REDIS_URL` devem manter os endereços isolados de teste
do `.env.example`; a suíte rejeita URLs fora dessas portas. `E2E_TEST_EMAIL` e
`E2E_TEST_PASSWORD` devem ser credenciais fictícias de teste.
Os testes acrescentam um sufixo único ao e-mail. Não use credenciais reais.
`E2E_BASE_URL` e `API_BASE_URL` podem ser alteradas no `.env`; os padrões da
stack isolada são `http://127.0.0.1:53000` e `http://127.0.0.1:58000`.

## Executar

```bash
make test-api
make test-playwright
make test-selenium
make report
```

Cada alvo sobe a stack isolada, espera os healthchecks e a encerra ao final.
`make report` roda todas as suítes E2E em conjunto. O alvo existente
`make test-db` continua independente e exige `DATABASE_URL_TEST`.

## Evidências

- `reports/html/relatorio.html`: relatório autocontido do pytest-html.
- `reports/resumo.md`: totais, endpoints cobertos e bugs confirmados.
- `reports/network/`: JSON de tráfego e HAR mascarados por teste.
- `reports/videos/`: vídeos Playwright.
- `reports/screenshots/`: capturas Playwright em falhas e capturas por etapa do
  Selenium.
- `reports/traces/`: traces Playwright mascarados, somente em falhas.

Os relatórios e evidências são ignorados pelo Git. CPF, telefone, endereço,
e-mail, senha e tokens são mascarados nos logs de rede, HAR e screenshots.
Todos os registros de teste são fictícios. O Selenium não grava vídeo nesta
configuração headless; as capturas por etapa são a evidência visual alternativa.

## Cobertura e limite conhecido

Os testes diretos exercitam todos os endpoints mapeados em
[`../docs/mapa_api.md`](../docs/mapa_api.md), incluindo autenticação, paginação,
filtros, troca de status e respostas negativas. Playwright e Selenium cobrem
cadastro/login, criação, consulta e busca na interface. A troca de status é
testada apenas diretamente na API, pois a interface atual não possui um
controle para essa ação e a aplicação não será alterada.
