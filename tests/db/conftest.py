import html
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

TEST_DATABASE_URL = os.getenv("DATABASE_URL_TEST")
if not TEST_DATABASE_URL:
    raise pytest.UsageError(
        "DATABASE_URL_TEST não definida; configure a URL do banco isolado de teste."
    )

database_url = make_url(TEST_DATABASE_URL)
allowed_database_targets = {
    ("127.0.0.1", 55432),
    ("localhost", 55432),
    ("postgres_test", 5432),
}
if (
    database_url.drivername != "postgresql+psycopg"
    or database_url.database != "api_test"
    or (database_url.host, database_url.port) not in allowed_database_targets
):
    raise pytest.UsageError(
        "DATABASE_URL_TEST deve apontar somente para api_test em localhost:55432 "
        "ou postgres_test:5432."
    )

TEST_REDIS_URL = os.getenv("REDIS_URL_TEST", "redis://127.0.0.1:56379/0")
redis_url = urlsplit(TEST_REDIS_URL)
allowed_redis_targets = {
    ("127.0.0.1", 56379),
    ("localhost", 56379),
    ("redis_test", 6379),
}
if redis_url.scheme != "redis" or (redis_url.hostname, redis_url.port) not in allowed_redis_targets:
    raise pytest.UsageError(
        "REDIS_URL_TEST deve apontar somente para localhost:56379 ou redis_test:6379."
    )

os.environ.update(
    DATABASE_URL=TEST_DATABASE_URL,
    REDIS_URL=TEST_REDIS_URL,
    JWT_SECRET="integration-test-only-secret-0123456789",
    ENCRYPTION_KEY="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
)

from app.api.deps import get_cache, get_current_user, get_db
from app.db.base import Base
from app.main import app
from app.models.user import User

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"
DB_REPORTS = REPORTS / "db"


@dataclass
class DbEvidence:
    statements: list[str] = field(default_factory=list)
    observations: list[dict[str, object]] = field(default_factory=list)

    def record(self, check: str, **details: object) -> None:
        self.observations.append({"check": check, "details": _mask(details)})


def _mask(value, key: str = ""):
    sensitive = (
        "cpf",
        "telefone",
        "phone",
        "password",
        "token",
        "matricula",
        "nome",
        "email",
        "endereco",
    )
    if any(field in key.casefold() for field in sensitive):
        return "[MASCARADO]"
    if isinstance(value, dict):
        return {name: _mask(item, name) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mask(item) for item in value]
    return value


def _migration_config(connection) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def _reset_schema(engine) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA IF EXISTS public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
        connection.exec_driver_sql("GRANT ALL ON SCHEMA public TO api_test_user")
    with engine.connect() as connection:
        command.upgrade(_migration_config(connection), "head")


def _write_schema(engine) -> None:
    inspector = inspect(engine)
    lines = ["# Schema PostgreSQL de teste", ""]
    for table in sorted(inspector.get_table_names()):
        lines.extend([f"## `{table}`", "", "| Coluna | Tipo | NOT NULL | Default |", "|---|---|---:|---|"])
        for column in inspector.get_columns(table):
            default = str(column["default"] or "").replace("|", "\\|")
            lines.append(
                f"| `{column['name']}` | `{column['type']}` | "
                f"{'sim' if not column['nullable'] else 'não'} | `{default}` |"
            )
        lines.extend(["", "Índices:"])
        for index in inspector.get_indexes(table):
            unique = " UNIQUE" if index["unique"] else ""
            columns = ", ".join(index["column_names"])
            lines.append(f"- `{index['name']}`{unique}: `{columns}`")
        for constraint in inspector.get_unique_constraints(table):
            lines.append(
                f"- UNIQUE `{constraint['name']}`: "
                f"`{', '.join(constraint['column_names'])}`"
            )
        for foreign_key in inspector.get_foreign_keys(table):
            lines.append(
                f"- FK `{foreign_key['name']}`: "
                f"`{table}.{', '.join(foreign_key['constrained_columns'])}` → "
                f"`{foreign_key['referred_table']}.{', '.join(foreign_key['referred_columns'])}`"
            )
        for check in inspector.get_check_constraints(table):
            lines.append(f"- CHECK `{check['name']}`: `{check['sqltext']}`")
        lines.append("")
    DB_REPORTS.mkdir(parents=True, exist_ok=True)
    (DB_REPORTS / "schema.md").write_text("\n".join(lines), encoding="utf-8")


def _truncate(engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE refresh_tokens, users, segurados "
                "RESTART IDENTITY CASCADE"
            )
        )


@pytest.fixture(scope="session")
def db_engine():
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    _reset_schema(engine)
    try:
        yield engine
    finally:
        _write_schema(engine)
        engine.dispose()


@pytest.fixture
def db_session(db_engine):
    with Session(db_engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture(scope="session")
def redis_client():
    client = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    client.ping()
    yield client
    client.close()


@pytest.fixture(autouse=True)
def clean_state(db_engine, redis_client):
    _truncate(db_engine)
    redis_client.flushdb()
    yield
    _truncate(db_engine)
    redis_client.flushdb()


@pytest.fixture
def db_evidence(db_engine):
    evidence = DbEvidence()

    def capture(_conn, _cursor, statement, _parameters, _context, _many):
        evidence.statements.append(" ".join(statement.split()))

    event.listen(db_engine, "before_cursor_execute", capture)
    try:
        yield evidence
    finally:
        event.remove(db_engine, "before_cursor_execute", capture)


@pytest.fixture
def api_client(db_engine, redis_client):
    def override_db():
        with Session(db_engine, expire_on_commit=False) as session:
            yield session

    test_user = User(
        id=uuid4(),
        email="test-operator@example.invalid",
        password_hash="test-only",
        is_active=True,
    )
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_cache] = lambda: redis_client
    app.dependency_overrides[get_current_user] = lambda: test_user
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _report_name(nodeid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", nodeid).strip("_")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call":
        return
    evidence = item.funcargs.get("db_evidence")
    if evidence is None:
        return
    DB_REPORTS.mkdir(parents=True, exist_ok=True)
    payload = {
        "test": item.nodeid,
        "verdict": report.outcome,
        "sql": evidence.statements,
        "sql_parameters": "omitidos para não registrar dados sensíveis",
        "evidence": evidence.observations,
    }
    (DB_REPORTS / f"{_report_name(item.nodeid)}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def pytest_sessionfinish(session, exitstatus):
    entries = []
    for item in session.items:
        report_path = DB_REPORTS / f"{_report_name(item.nodeid)}.json"
        if report_path.exists():
            entries.append(json.loads(report_path.read_text(encoding="utf-8")))
    rows = []
    for entry in entries:
        evidence = html.escape(json.dumps(entry["evidence"], ensure_ascii=False, indent=2))
        rows.append(
            f"<tr><td>{html.escape(entry['test'])}</td>"
            f"<td class='{html.escape(entry['verdict'])}'>{html.escape(entry['verdict'])}</td>"
            f"<td><details><summary>SQL e evidências</summary><pre>{evidence}</pre>"
            f"<pre>{html.escape(json.dumps(entry['sql'], ensure_ascii=False, indent=2))}</pre>"
            "</details></td></tr>"
        )
    REPORTS.mkdir(parents=True, exist_ok=True)
    html_report = (
        "<!doctype html><html lang='pt-BR'><meta charset='utf-8'>"
        "<title>Relatório de testes</title><style>"
        "body{font:15px sans-serif;margin:2rem}button{padding:.7rem}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;"
        "padding:.5rem;text-align:left}.passed{color:green}.failed{color:#b00}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>"
        "<h1>Relatório de testes</h1><nav role='tablist'>"
        "<button role='tab' id='tab-db' aria-selected='true' "
        "aria-controls='banco-de-dados'>Banco de Dados</button></nav>"
        "<section id='banco-de-dados' role='tabpanel' aria-labelledby='tab-db'>"
        "<h2>Banco de Dados</h2>"
        "<table><thead><tr><th>Teste</th><th>Veredito</th><th>Evidência</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        f"<p>Exit status: {exitstatus}</p></section></html>"
    )
    (REPORTS / "report.html").write_text(html_report, encoding="utf-8")
