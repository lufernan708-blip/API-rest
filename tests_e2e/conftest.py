import html
import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from playwright.sync_api import Error as PlaywrightError
from redis import Redis
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from tests_e2e.evidence import (
    API_ENDPOINTS,
    Evidence,
    MaskedValue,
    REPORTS,
    make_record,
    redact_text,
)


def _load_dotenv() -> None:
    env_file = Path(".env")
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() and not name.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


_load_dotenv()
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:58000").rstrip("/")
E2E_BASE_URL = os.getenv("E2E_BASE_URL", "http://127.0.0.1:53000").rstrip("/")
for _name, _url in (("API_BASE_URL", API_BASE_URL), ("E2E_BASE_URL", E2E_BASE_URL)):
    if urlsplit(_url).scheme not in {"http", "https"} or not urlsplit(_url).netloc:
        raise pytest.UsageError(f"{_name} deve ser uma URL HTTP(S) válida.")
RUN_EVIDENCE: list[Evidence] = []


class ApiClient:
    def __init__(self, context, evidence: Evidence):
        self.context = context
        self.evidence = evidence

    def call(self, method: str, path: str, body=None, token: str | None = None):
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = self.context.fetch(
            f"{API_BASE_URL}{path}",
            method=method,
            headers=headers,
            data=json.dumps(body, ensure_ascii=False) if body is not None else None,
        )
        try:
            payload = response.json()
        except PlaywrightError:
            payload = None
        self.evidence.record(
            method,
            f"{API_BASE_URL}{path}",
            response.status,
            body,
            payload,
            headers,
            response.headers,
        )
        return response, payload


class Operator:
    def __init__(self, email: str, password: str, tokens: dict):
        self.email = email
        self.password = password
        self.tokens = tokens

    def __repr__(self) -> str:
        return "Operator(credentials='[MASCARADO]')"


def _record_url(path: Path) -> str:
    relative = Path(os.path.relpath(path, REPORTS / "html")).as_posix()
    return html.escape(relative)


def _report_links(evidence: Evidence, failed: bool) -> str:
    paths = [
        REPORTS / "network" / f"{evidence.stem}.json",
        REPORTS / "network" / f"{evidence.stem}.har",
        *evidence.screenshot_paths,
    ]
    if evidence.video_path:
        paths.append(evidence.video_path)
    if failed and evidence.trace_path:
        paths.append(evidence.trace_path)
    links = [
        f'<a href="{_record_url(path)}">{html.escape(path.parent.name + "/" + path.name)}</a>'
        for path in paths
    ]
    return "<br>".join(links)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call":
        return
    item.rep_call = report
    evidence = item.funcargs.get("evidence")
    if evidence is None:
        return
    if report.failed:
        report.longrepr = redact_text(report.longreprtext, evidence.sensitive_values)
        report.sections = [
            (title, redact_text(content, evidence.sensitive_values))
            for title, content in report.sections
        ]
    from pytest_html import extras

    report.extras = getattr(report, "extras", [])
    report.extras.append(extras.html(_report_links(evidence, report.failed)))


def pytest_sessionfinish(session, exitstatus):
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    stats = reporter.stats if reporter is not None else {}
    passed = len(stats.get("passed", []))
    failed = len(stats.get("failed", []))
    skipped = len(stats.get("skipped", []))
    bugs = "Nenhum bug confirmado pelos testes." if failed == 0 else (
        f"{failed} teste(s) falharam; revisar o relatório antes de classificar como bug."
    )
    covered = set().union(*(item.covered_endpoints for item in RUN_EVIDENCE))
    uncovered = sorted(set(API_ENDPOINTS) - covered)
    endpoint_lines = "\n".join(f"- `{endpoint}`" for endpoint in sorted(covered))
    uncovered_lines = "\n".join(f"- `{endpoint}`" for endpoint in uncovered)
    summary = (
        "# Resumo dos testes E2E\n\n"
        f"- Total: {session.testscollected}\n"
        f"- Passou: {passed}\n- Falhou: {failed}\n- Ignorado: {skipped}\n\n"
        "## Endpoints cobertos\n\n"
        f"{endpoint_lines or 'Nenhum.'}\n\n"
        "## Endpoints não cobertos\n\n"
        f"{uncovered_lines or 'Nenhum.'}\n\n"
        "## Bugs encontrados\n\n"
        f"{bugs}\n\n"
        "A interface não possui controle para alternar o status do recenseado; "
        "esse fluxo é exercitado pela API."
    )
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "resumo.md").write_text(summary, encoding="utf-8")


@pytest.fixture
def evidence(request):
    REPORTS.mkdir(parents=True, exist_ok=True)
    item = Evidence(request.node.nodeid)
    RUN_EVIDENCE.append(item)
    return item


@pytest.fixture(scope="session")
def e2e_state():
    database_url = os.getenv("E2E_DATABASE_URL", "")
    redis_url = os.getenv("E2E_REDIS_URL", "")
    parsed_database = make_url(database_url) if database_url else None
    parsed_redis = urlsplit(redis_url) if redis_url else None
    if (
        parsed_database is None
        or parsed_database.drivername != "postgresql+psycopg"
        or parsed_database.database != "api_test"
        or (parsed_database.host, parsed_database.port) not in {
            ("127.0.0.1", 56432),
            ("localhost", 56432),
        }
    ):
        raise pytest.UsageError(
            "E2E_DATABASE_URL deve apontar somente para api_test em localhost:56432."
        )
    if (
        parsed_redis is None
        or parsed_redis.scheme != "redis"
        or (parsed_redis.hostname, parsed_redis.port) not in {
            ("127.0.0.1", 57379),
            ("localhost", 57379),
        }
    ):
        raise pytest.UsageError(
            "E2E_REDIS_URL deve apontar somente para localhost:57379."
        )
    engine = create_engine(database_url, pool_pre_ping=True)
    redis = Redis.from_url(redis_url, decode_responses=True)
    yield engine, redis
    redis.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_e2e_state(e2e_state):
    engine, redis = e2e_state

    def clear():
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "TRUNCATE TABLE refresh_tokens, users, segurados "
                "RESTART IDENTITY CASCADE"
            )
        redis.flushdb()

    clear()
    yield
    clear()


@pytest.fixture
def api(playwright, evidence):
    context = playwright.request.new_context()
    try:
        yield ApiClient(context, evidence)
    finally:
        context.dispose()
        evidence.write_network()


@pytest.fixture
def test_email():
    base = os.getenv("E2E_TEST_EMAIL", "")
    local, separator, domain = base.partition("@")
    if not separator or not local or not domain:
        raise pytest.UsageError("Defina E2E_TEST_EMAIL como um endereço fictício no .env.")
    return MaskedValue(f"{local}+{uuid4().hex[:10]}@{domain}")


@pytest.fixture
def test_password():
    password = os.getenv("E2E_TEST_PASSWORD", "")
    if not 12 <= len(password) <= 128:
        raise pytest.UsageError(
            "E2E_TEST_PASSWORD deve ter entre 12 e 128 caracteres e ser fictícia."
        )
    return MaskedValue(password)


@pytest.fixture
def test_record():
    return make_record()


@pytest.fixture
def operator(api, test_email, test_password):
    registration, _ = api.call(
        "POST",
        "/api/v1/auth/register",
        {"email": test_email, "password": test_password},
    )
    if registration.status != 201:
        pytest.fail("Não foi possível criar o operador fictício para o teste.")
    login, tokens = api.call(
        "POST",
        "/api/v1/auth/login",
        {"email": test_email, "password": test_password},
    )
    if login.status != 200 or not isinstance(tokens, dict):
        pytest.fail("Não foi possível autenticar o operador fictício.")
    return Operator(test_email, test_password, tokens)


def _mask_page(page) -> None:
    page.evaluate(
        """() => {
          document.querySelectorAll('input').forEach(element => element.value = '');
          document.querySelectorAll('#insured-list td, #user-email').forEach(
            element => element.textContent = '[MASCARADO]'
          );
        }"""
    )


@pytest.fixture
def browser_page(browser, evidence, request):
    import tempfile
    from pathlib import Path

    stem = evidence.stem
    report_dirs = {
        "screenshots": REPORTS / "screenshots",
        "videos": REPORTS / "videos",
        "traces": REPORTS / "traces",
    }
    for directory in report_dirs.values():
        directory.mkdir(parents=True, exist_ok=True)
    evidence.screenshot_paths.append(report_dirs["screenshots"] / f"{stem}.png")
    evidence.video_path = report_dirs["videos"] / f"{stem}.webm"
    evidence.trace_path = report_dirs["traces"] / f"{stem}.zip"

    temporary = Path(tempfile.mkdtemp(prefix="e2e-playwright-"))
    raw_har = temporary / "traffic.har"
    raw_trace = temporary / "trace.zip"
    raw_videos = temporary / "videos"
    raw_videos.mkdir()
    context = browser.new_context(
        base_url=E2E_BASE_URL,
        record_har_path=str(raw_har),
        record_har_content="embed",
        record_video_dir=str(raw_videos),
    )
    context.tracing.start(screenshots=True, snapshots=True, sources=False)
    page = context.new_page()

    def record_response(response):
        if "/api/" not in response.url:
            return
        request_data = response.request
        raw_body = request_data.post_data
        try:
            request_body = json.loads(raw_body) if raw_body else None
        except json.JSONDecodeError:
            request_body = raw_body
        try:
            response_body = response.json()
        except PlaywrightError:
            response_body = None
        evidence.record(
            request_data.method,
            response.url,
            response.status,
            request_body,
            response_body,
            request_data.headers,
            response.headers,
        )

    page.on("response", record_response)
    yield page

    failed = getattr(request.node, "rep_call", None)
    if failed is not None and failed.failed:
        _mask_page(page)
        page.screenshot(path=str(evidence.screenshot_paths[0]), full_page=True)
        context.tracing.stop(path=str(raw_trace))
    else:
        _mask_page(page)
        page.screenshot(path=str(evidence.screenshot_paths[0]), full_page=True)
        context.tracing.stop()
    video = page.video
    context.close()
    evidence.write_network(raw_har)
    if video is not None:
        video_path = Path(video.path())
        if video_path.is_file():
            shutil.copy2(video_path, evidence.video_path)
            video_path.unlink()
    if failed is not None and failed.failed and raw_trace.is_file():
        from tests_e2e.evidence import mask_trace

        mask_trace(raw_trace, evidence.trace_path, evidence.sensitive_values)
    shutil.rmtree(temporary)


@pytest.fixture
def selenium_driver(evidence, request):
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from tests_e2e.selenium_helpers import (
        capture_cdp_network,
        save_final_screenshot,
    )

    screenshot = REPORTS / "screenshots" / f"{evidence.stem}.png"
    evidence.screenshot_paths.append(screenshot)
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser_path = Path(playwright.chromium.executable_path)
    if browser_path.is_file():
        options.binary_location = str(browser_path)
    driver = None
    try:
        driver = webdriver.Chrome(options=options)
        driver.set_window_size(1365, 900)
        driver.execute_cdp_cmd("Network.enable", {})
        yield driver
    finally:
        if driver is not None:
            capture_cdp_network(driver, evidence)
            save_final_screenshot(driver, evidence)
            driver.quit()
        evidence.write_network()
