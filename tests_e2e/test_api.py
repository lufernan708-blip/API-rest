from urllib.parse import quote

from tests_e2e.evidence import make_record


def _assert_status(response, expected: int, reason: str) -> None:
    assert response.status == expected, reason


def _assert_openapi_shape(spec: dict, path: str, method: str, status: int, payload: dict) -> None:
    response = spec["paths"][path][method.lower()]["responses"][str(status)]
    schema = response["content"]["application/json"]["schema"]
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec["components"]["schemas"][name]
    required = set(schema.get("required", []))
    properties = set(schema.get("properties", {}))
    assert required.issubset(payload), "Response is missing OpenAPI-required fields."
    assert set(payload).issubset(properties), "Response contains fields outside its OpenAPI schema."


def _register(api, email: str, password: str) -> dict:
    response, payload = api.call(
        "POST",
        "/api/v1/auth/register",
        {"email": email, "password": password},
    )
    _assert_status(response, 201, "Operator registration did not return 201.")
    return payload


def test_health_openapi_and_route_coverage(api, evidence):
    evidence.step("Check health and all mapped API route/method pairs.")
    health, health_body = api.call("GET", "/health")
    _assert_status(health, 200, "Health endpoint did not return 200.")
    assert health_body == {"status": "ok"}, "Health response contract changed."

    response, spec = api.call("GET", "/openapi.json")
    _assert_status(response, 200, "OpenAPI document did not return 200.")
    routes = {
        "/health": {"get"},
        "/api/v1/auth/register": {"post"},
        "/api/v1/auth/login": {"post"},
        "/api/v1/auth/refresh": {"post"},
        "/api/v1/segurados": {"get", "post"},
        "/api/v1/segurados/{segurado_id}": {"get"},
        "/api/v1/recenseados": {"get"},
        "/api/v1/recenseados/{id}/status": {"patch"},
    }
    for path, methods in routes.items():
        assert methods.issubset(spec["paths"].get(path, {})), "Mapped API route is missing."


def test_registration_login_refresh_and_auth_errors(api, test_email, test_password, evidence):
    evidence.step("Register a fictitious operator and validate public auth responses.")
    user = _register(api, test_email, test_password)
    _assert_openapi_shape(
        api.call("GET", "/openapi.json")[1],
        "/api/v1/auth/register",
        "post",
        201,
        user,
    )
    assert "password_hash" not in user, "User response exposed a password hash."

    duplicate, _ = api.call(
        "POST",
        "/api/v1/auth/register",
        {"email": test_email, "password": test_password},
    )
    _assert_status(duplicate, 409, "Duplicate operator did not return 409.")

    wrong_login, _ = api.call(
        "POST",
        "/api/v1/auth/login",
        {"email": test_email, "password": test_password + "wrong"},
    )
    _assert_status(wrong_login, 401, "Invalid login did not return 401.")

    login, tokens = api.call(
        "POST",
        "/api/v1/auth/login",
        {"email": test_email, "password": test_password},
    )
    _assert_status(login, 200, "Valid login did not return 200.")
    _assert_openapi_shape(
        api.call("GET", "/openapi.json")[1],
        "/api/v1/auth/login",
        "post",
        200,
        tokens,
    )
    assert set(tokens) == {"access_token", "refresh_token", "token_type"}
    assert tokens["token_type"] == "bearer", "Token type changed."

    refreshed, new_tokens = api.call(
        "POST",
        "/api/v1/auth/refresh",
        {"refresh_token": tokens["refresh_token"]},
    )
    _assert_status(refreshed, 200, "Refresh did not rotate the token pair.")
    assert new_tokens["refresh_token"] != tokens["refresh_token"], "Refresh token was reused."
    old_refresh, _ = api.call(
        "POST",
        "/api/v1/auth/refresh",
        {"refresh_token": tokens["refresh_token"]},
    )
    _assert_status(old_refresh, 401, "Reused refresh token was not rejected.")

    anonymous, _ = api.call("GET", "/api/v1/segurados")
    _assert_status(anonymous, 401, "Protected list accepted an anonymous request.")


def test_recenseado_crud_listing_status_cache_and_validation(api, operator, evidence):
    evidence.step("Create a fictitious record and verify list, detail, status and validation.")
    token = operator["tokens"]["access_token"]
    record = make_record()
    created, item = api.call("POST", "/api/v1/segurados", record, token)
    _assert_status(created, 201, "Insured record creation did not return 201.")
    assert item["cpf"] == record["cpf"], "API did not return the readable CPF."
    assert item["telefone"] == record["telefone"], "API did not return the readable phone."
    assert item["status"] == "pendente", "New record did not start as pending."
    assert not any(key.endswith(("_encrypted", "_hash")) for key in item)
    assert "password_hash" not in item

    record_id = item["id"]
    detail, detail_body = api.call(
        "GET", f"/api/v1/segurados/{record_id}", token=token
    )
    _assert_status(detail, 200, "Individual record lookup did not return 200.")
    assert detail_body["cpf"] == record["cpf"], "Detail response was not decrypted."

    pending_path = f"/api/v1/recenseados?page=1&limit=10&status=pendente&cpf={record['cpf']}"
    pending, pending_body = api.call("GET", pending_path, token=token)
    _assert_status(pending, 200, "Pending list did not return 200.")
    assert pending_body["meta"] == {
        "page": 1,
        "limit": 10,
        "total": 1,
        "totalPages": 1,
    }, "Pagination metadata does not match the response."
    assert len(pending_body["data"]) == 1, "Status/CPF filters returned the wrong rows."
    _assert_openapi_shape(
        api.call("GET", "/openapi.json")[1],
        "/api/v1/recenseados",
        "get",
        200,
        pending_body,
    )

    active_path = f"/api/v1/recenseados?status=ativo&cpf={quote(record['cpf'])}"
    active_before, active_body = api.call("GET", active_path, token=token)
    _assert_status(active_before, 200, "Active list query failed.")
    assert active_body["meta"]["total"] == 0, "New record appeared in active list."

    changed, active_record = api.call(
        "PATCH",
        f"/api/v1/recenseados/{record_id}/status",
        {"status": "ativo"},
        token,
    )
    _assert_status(changed, 200, "Status change to active failed.")
    assert active_record["status"] == "ativo", "Status was not changed to active."

    refreshed_active, active_body = api.call("GET", active_path, token=token)
    _assert_status(refreshed_active, 200, "Active list after status change failed.")
    assert active_body["meta"]["total"] == 1, "Status change did not invalidate list cache."
    refreshed_pending, pending_body = api.call("GET", pending_path, token=token)
    assert pending_body["meta"]["total"] == 0, "Pending list cache was not invalidated."

    back_to_pending, pending_record = api.call(
        "PATCH",
        f"/api/v1/recenseados/{record_id}/status",
        {"status": "pendente"},
        token,
    )
    _assert_status(back_to_pending, 200, "Status change back to pending failed.")
    assert pending_record["status"] == "pendente", "Status was not changed back."
    _, active_body = api.call("GET", active_path, token=token)
    assert active_body["meta"]["total"] == 0, "Active list cache was not invalidated."

    missing, _ = api.call("GET", "/api/v1/segurados/99999999", token=token)
    _assert_status(missing, 404, "Missing record lookup did not return 404.")
    missing_status, _ = api.call(
        "PATCH",
        "/api/v1/recenseados/99999999/status",
        {"status": "ativo"},
        token,
    )
    _assert_status(missing_status, 404, "Missing status target did not return 404.")
    invalid_status, _ = api.call(
        "PATCH",
        f"/api/v1/recenseados/{record_id}/status",
        {"status": "invalido"},
        token,
    )
    _assert_status(invalid_status, 422, "Invalid status did not return 422.")
    invalid_page, _ = api.call(
        "GET", "/api/v1/segurados?page=0&limit=101", token=token
    )
    _assert_status(invalid_page, 422, "Invalid pagination values were accepted.")


def test_create_requires_authentication(api, test_record, evidence):
    evidence.step("Verify that record creation rejects anonymous requests.")
    response, _ = api.call("POST", "/api/v1/segurados", test_record)
    _assert_status(response, 401, "Anonymous record creation was not rejected.")
