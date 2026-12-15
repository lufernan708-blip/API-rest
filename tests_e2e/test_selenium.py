import os

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as conditions
from selenium.webdriver.support.ui import WebDriverWait

from tests_e2e.evidence import make_record
from tests_e2e.selenium_helpers import capture_cdp_network, take_masked_screenshot

E2E_BASE_URL = os.getenv("E2E_BASE_URL", "http://127.0.0.1:53000").rstrip("/")


def _wait(driver):
    return WebDriverWait(driver, 10)


def _fill(form, name: str, value: str) -> None:
    field = form.find_element(By.NAME, name)
    field.clear()
    field.send_keys(value)


def _has_request(evidence, method: str, path: str, status: int) -> bool:
    return any(
        request["method"] == method
        and path in request["url"]
        and request["status"] == status
        for request in evidence.requests
    )


def test_selenium_register_login_create_and_filter(
    selenium_driver, evidence, test_email, test_password, test_record
):
    evidence.step("Register and log in using Selenium with explicit waits.")
    driver = selenium_driver
    wait = _wait(driver)
    driver.get(E2E_BASE_URL)
    wait.until(conditions.element_to_be_clickable((By.ID, "register-tab"))).click()
    register_form = driver.find_element(By.ID, "register-panel")
    _fill(register_form, "email", test_email)
    _fill(register_form, "password", test_password)
    register_form.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
    wait.until(
        lambda page: "Operador criado"
        in page.find_element(By.ID, "notice").text
    )
    take_masked_screenshot(driver, evidence, "cadastro")

    evidence.step("Create a record and filter it by exact name.")
    wait.until(conditions.element_to_be_clickable((By.ID, "login-tab"))).click()
    login_form = driver.find_element(By.ID, "login-panel")
    _fill(login_form, "email", test_email)
    _fill(login_form, "password", test_password)
    wait.until(
        lambda page: login_form.find_element(
            By.CSS_SELECTOR, "button[type='submit']"
        ).is_enabled()
    )
    login_form.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
    wait.until(conditions.visibility_of_element_located((By.ID, "dashboard-view")))
    take_masked_screenshot(driver, evidence, "login")

    driver.find_element(By.ID, "show-create-button").click()
    form = driver.find_element(By.ID, "insured-form")
    for name, value in {
        "nome": test_record["nome"],
        "cpf": test_record["cpf"],
        "telefone": test_record["telefone"],
        "idade": str(test_record["idade"]),
        "logradouro": test_record["endereco"]["logradouro"],
        "bairro": test_record["endereco"]["bairro"],
        "cidade": test_record["endereco"]["cidade"],
        "uf": test_record["endereco"]["uf"],
        "cep": test_record["endereco"]["cep"],
    }.items():
        _fill(form, name, value)
    form.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
    wait.until(
        lambda page: test_record["nome"]
        in page.find_element(By.ID, "insured-list").text
    )
    take_masked_screenshot(driver, evidence, "cadastro-segurado")

    search = driver.find_element(By.CSS_SELECTOR, "#filter-form input[name='search']")
    search.send_keys(test_record["nome"])
    driver.find_element(
        By.CSS_SELECTOR, "#filter-form button[type='submit']"
    ).click()
    wait.until(
        lambda page: test_record["nome"]
        in page.find_element(By.ID, "insured-list").text
    )
    capture_cdp_network(driver, evidence)
    assert _has_request(evidence, "POST", "/auth/register", 201)
    assert _has_request(evidence, "POST", "/auth/login", 200)
    assert _has_request(evidence, "POST", "/segurados", 201)
    assert _has_request(evidence, "GET", "/segurados?", 200)
    take_masked_screenshot(driver, evidence, "filtro")
