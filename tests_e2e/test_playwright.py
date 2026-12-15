import json
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

from tests_e2e.evidence import make_record


def _login(page, email: str, password: str) -> None:
    page.locator("#login-panel").get_by_label("E-mail").fill(email)
    page.locator("#login-panel").get_by_label("Senha").fill(password)
    page.get_by_role("button", name="Entrar no painel").click()
    expect(page.locator("#dashboard-view")).to_be_visible()


def _create_operator(api, email: str, password: str) -> None:
    response, _ = api.call(
        "POST",
        "/api/v1/auth/register",
        {"email": email, "password": password},
    )
    assert response.status == 201, "Could not prepare the fictitious test operator."


def test_operator_can_register_login_create_and_refresh(
    browser_page, test_email, test_password, test_record, evidence
):
    page = browser_page
    evidence.step("Register an operator through the UI.")
    page.goto("/")
    page.get_by_role("tab", name="Criar operador").click()
    register_form = page.locator("#register-panel")
    register_form.get_by_label("E-mail").fill(test_email)
    register_form.get_by_label("Senha").fill(test_password)
    with page.expect_response(
        lambda response: response.url.endswith("/api/v1/auth/register")
    ) as registration:
        page.get_by_role("button", name="Criar conta").click()
    assert registration.value.status == 201, "UI registration did not return 201."
    expect(page.locator("#notice")).to_contain_text("Operador criado")

    evidence.step("Log in and create a record with fictitious personal data.")
    _login(page, test_email, test_password)
    page.get_by_role("button", name="Novo segurado").click()
    form = page.locator("#insured-form")
    form.get_by_label("Nome completo").fill(test_record["nome"])
    form.get_by_label("CPF").fill(test_record["cpf"])
    form.get_by_label("Telefone").fill(test_record["telefone"])
    form.get_by_role("spinbutton", name="Idade").fill(str(test_record["idade"]))
    form.get_by_label("Logradouro").fill(test_record["endereco"]["logradouro"])
    form.get_by_label("Bairro").fill(test_record["endereco"]["bairro"])
    form.get_by_label("Cidade").fill(test_record["endereco"]["cidade"])
    form.get_by_label("UF").fill(test_record["endereco"]["uf"])
    form.get_by_label("CEP").fill(test_record["endereco"]["cep"])
    with page.expect_response(
        lambda response: response.url.endswith("/api/v1/segurados")
        and response.request.method == "POST"
    ) as creation:
        page.get_by_role("button", name="Salvar segurado").click()
    assert creation.value.status == 201, "UI record creation did not return 201."
    body = json.loads(creation.value.request.post_data or "{}")
    assert body.get("cpf") == test_record["cpf"], "Request did not include the entered CPF."
    assert (
        body.get("endereco", {}).get("logradouro")
        == test_record["endereco"]["logradouro"]
    ), "Request did not include the entered address."
    response_body = creation.value.json()
    assert response_body.get("cpf") == test_record["cpf"], "API response was not readable."
    assert not any(key.endswith(("_encrypted", "_hash")) for key in response_body)
    expect(page.locator("#insured-list")).to_contain_text(test_record["nome"])

    evidence.step("Expire the access token and verify refresh rotation before logout.")
    page.evaluate(
        "() => sessionStorage.setItem('segurados.access_token', 'invalid-test-token')"
    )
    page.locator("#filter-form").get_by_label("Buscar por nome ou CPF").fill(
        test_record["nome"]
    )
    with page.expect_response(
        lambda response: response.url.endswith("/api/v1/auth/refresh")
    ) as refresh:
        page.get_by_role("button", name="Filtrar").click()
    assert refresh.value.status == 200, "Expired UI session was not refreshed."
    expect(page.locator("#insured-list")).to_contain_text(test_record["nome"])
    page.get_by_role("button", name="Sair").click()
    expect(page.locator("#auth-view")).to_be_visible()
    assert page.evaluate("() => sessionStorage.length") == 0, "Logout retained session tokens."


def test_ui_filters_and_paginates_records(
    browser_page, api, operator, test_password, evidence
):
    page = browser_page
    token = operator["tokens"]["access_token"]
    records = [make_record() for _ in range(12)]
    evidence.step("Seed twelve fictitious records through the API.")
    for record in records:
        response, _ = api.call("POST", "/api/v1/segurados", record, token)
        assert response.status == 201, "Could not prepare paginated records."

    evidence.step("Log in and verify the first and final pages.")
    page.goto("/")
    _login(page, operator["email"], test_password)
    expect(page.locator("#page-summary")).to_contain_text("1–10 de 12")
    with page.expect_response(
        lambda response: "/api/v1/segurados?" in response.url
        and parse_qs(urlsplit(response.url).query).get("page") == ["2"]
    ) as next_page:
        page.get_by_role("button", name="Próxima").click()
    assert next_page.value.status == 200, "Second page request failed."
    expect(page.locator("#page-summary")).to_contain_text("11–12 de 12")

    evidence.step("Filter by exact name and validation status.")
    search = page.locator("#filter-form").get_by_label("Buscar por nome ou CPF")
    search.fill(records[0]["nome"])
    with page.expect_response(
        lambda response: "/api/v1/segurados?" in response.url
        and "nome=" in response.url
    ) as filtered:
        page.get_by_role("button", name="Filtrar").click()
    assert filtered.value.status == 200, "Name search failed."
    expect(page.locator("#insured-list tr")).to_have_count(1)
    query = parse_qs(urlsplit(filtered.value.url).query)
    assert query.get("nome") == [records[0]["nome"]], "UI sent the wrong exact-name filter."

    page.locator("#filter-form").get_by_label("Status").select_option("inconsistente")
    page.get_by_role("button", name="Filtrar").click()
    expect(page.locator("#insured-list")).to_contain_text("Nenhum segurado encontrado")


def test_ui_displays_auth_server_and_timeout_errors(
    browser_page, api, operator, test_password, evidence
):
    page = browser_page
    evidence.step("Verify the visible login error for an invalid password.")
    page.goto("/")
    login_form = page.locator("#login-panel")
    login_form.get_by_label("E-mail").fill(operator["email"])
    wrong_password = test_password[:-1] + ("X" if test_password[-1] != "X" else "Y")
    login_form.get_by_label("Senha").fill(wrong_password)
    with page.expect_response(
        lambda response: response.url.endswith("/api/v1/auth/login")
    ) as invalid_login:
        page.get_by_role("button", name="Entrar no painel").click()
    assert invalid_login.value.status == 401, "Invalid login did not return 401."
    expect(page.locator("#notice")).to_contain_text("E-mail ou senha inválidos")

    evidence.step("Simulate a server error and a timed-out list request.")
    responses = iter(("server-error", "timeout"))

    def fail_list(route):
        if next(responses) == "server-error":
            route.fulfill(
                status=500,
                content_type="application/json",
                body='{"error":"synthetic test failure"}',
            )
        else:
            route.abort("timedout")

    page.route("**/api/v1/segurados*", fail_list)
    _login(page, operator["email"], test_password)
    expect(page.locator("#notice")).to_contain_text("erro (500)")
    page.locator("#filter-form").get_by_label("Buscar por nome ou CPF").fill("Filtro teste")
    page.get_by_role("button", name="Filtrar").click()
    expect(page.locator("#notice")).to_contain_text("Não foi possível conectar à API")
