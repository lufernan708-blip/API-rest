import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

REPORTS = Path(__file__).resolve().parents[1] / "reports"
SENSITIVE_KEYS = (
    "cpf",
    "telefone",
    "phone",
    "password",
    "token",
    "authorization",
    "cookie",
    "matricula",
    "nome",
    "email",
    "endereco",
    "logradouro",
    "bairro",
    "cidade",
    "cep",
)
API_ENDPOINTS = [
    "GET /health",
    "POST /api/v1/auth/register",
    "POST /api/v1/auth/login",
    "POST /api/v1/auth/refresh",
    "POST /api/v1/segurados",
    "GET /api/v1/segurados",
    "GET /api/v1/segurados/{segurado_id}",
    "GET /api/v1/recenseados",
    "PATCH /api/v1/recenseados/{id}/status",
]


class MaskedValue(str):
    def __repr__(self) -> str:
        return "'[MASCARADO]'"


def _is_sensitive(key: str) -> bool:
    return any(part in key.casefold() for part in SENSITIVE_KEYS)


def _collect_sensitive(value, key: str, values: set[str]) -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            _collect_sensitive(item, name, values)
    elif isinstance(value, list):
        for item in value:
            _collect_sensitive(item, key, values)
    elif _is_sensitive(key) and isinstance(value, str) and value:
        values.add(value)


def _mask_value(value, key: str = ""):
    if _is_sensitive(key):
        return "[MASCARADO]"
    if isinstance(value, dict):
        return {name: _mask_value(item, name) for name, item in value.items()}
    if isinstance(value, list):
        return [_mask_value(item, key) for item in value]
    return value


def _masked_url(url: str) -> str:
    parsed = urlsplit(url)
    query = [
        (key, "[MASCARADO]" if _is_sensitive(key) else value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    return urlunsplit(parsed._replace(query=urlencode(query)))


def _endpoint_key(method: str, url: str) -> str | None:
    path = urlsplit(url).path
    if re.fullmatch(r"/api/v1/segurados/\d+", path):
        path = "/api/v1/segurados/{segurado_id}"
    if re.fullmatch(r"/api/v1/recenseados/\d+/status", path):
        path = "/api/v1/recenseados/{id}/status"
    endpoint = f"{method.upper()} {path}"
    return endpoint if endpoint in API_ENDPOINTS else None


def _masked_headers(headers: list[dict] | dict) -> list[dict]:
    items = headers.items() if isinstance(headers, dict) else (
        (item.get("name", ""), item.get("value", "")) for item in headers
    )
    return [
        {"name": name, "value": "[MASCARADO]" if _is_sensitive(name) else value}
        for name, value in items
    ]


def _masked_text(value: str, sensitive_values: set[str]) -> str:
    for secret in sorted(sensitive_values, key=len, reverse=True):
        value = value.replace(secret, "[MASCARADO]")
    value = re.sub(r"\b\d{3}[.\s]?\d{3}[.\s]?\d{3}[-\s]?\d{2}\b", "[CPF]", value)
    return value


def redact_text(value: str, sensitive_values: set[str]) -> str:
    return _masked_text(value, sensitive_values)


def _masked_har_body(data: dict, key: str, sensitive_values: set[str]) -> dict:
    body = data.get(key)
    if not isinstance(body, dict) or not isinstance(body.get("text"), str):
        return data
    try:
        parsed = json.loads(body["text"])
    except json.JSONDecodeError:
        body["text"] = _masked_text(body["text"], sensitive_values)
    else:
        body["text"] = json.dumps(_mask_value(parsed), ensure_ascii=False)
    return data


def _sanitize_har(path: Path, sensitive_values: set[str]) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    for entry in document.get("log", {}).get("entries", []):
        request = entry.get("request", {})
        response = entry.get("response", {})
        request["url"] = _masked_url(request.get("url", ""))
        request["headers"] = _masked_headers(request.get("headers", []))
        request["cookies"] = []
        request["queryString"] = [
            {
                **item,
                "value": (
                    "[MASCARADO]"
                    if _is_sensitive(item.get("name", ""))
                    else item.get("value", "")
                ),
            }
            for item in request.get("queryString", [])
        ]
        _masked_har_body(request, "postData", sensitive_values)
        response["headers"] = _masked_headers(response.get("headers", []))
        response["cookies"] = []
        content = response.get("content", {})
        if isinstance(content.get("text"), str):
            try:
                body = json.loads(content["text"])
            except json.JSONDecodeError:
                content["text"] = _masked_text(content["text"], sensitive_values)
            else:
                content["text"] = json.dumps(_mask_value(body), ensure_ascii=False)
    return document


def _har_from_records(records: list[dict]) -> dict:
    entries = []
    for record in records:
        entries.append(
            {
                "startedDateTime": record["timestamp"],
                "time": 0,
                "request": {
                    "method": record["method"],
                    "url": record["url"],
                    "httpVersion": "HTTP/1.1",
                    "headers": record["request_headers"],
                    "queryString": [],
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "response": {
                    "status": record["status"],
                    "statusText": "",
                    "httpVersion": "HTTP/1.1",
                    "headers": record["response_headers"],
                    "content": {
                        "size": -1,
                        "mimeType": "application/json",
                        "text": json.dumps(record["response_body"], ensure_ascii=False),
                    },
                    "redirectURL": "",
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "cache": {},
                "timings": {"send": 0, "wait": 0, "receive": 0},
            }
        )
    return {"log": {"version": "1.2", "creator": {"name": "tests_e2e", "version": "1"}, "entries": entries}}


def make_record() -> dict:
    suffix = uuid4().hex[:8]
    digits = [int(value) for value in f"{uuid4().int % 1_000_000_000:09d}"]
    for length in (9, 10):
        total = sum(value * (length + 1 - index) for index, value in enumerate(digits[:length]))
        check_digit = (total * 10) % 11
        digits.append(0 if check_digit == 10 else check_digit)
    return {
        "nome": MaskedValue(f"Pessoa Teste {suffix}"),
        "cpf": MaskedValue("".join(map(str, digits))),
        "telefone": MaskedValue(f"+55 11 90000-{suffix[:4]}"),
        "idade": 34,
        "endereco": {
            "logradouro": MaskedValue(f"Rua Ficticia {suffix}"),
            "bairro": MaskedValue("Bairro de Teste"),
            "cidade": MaskedValue("Cidade Ficticia"),
            "uf": MaskedValue("PE"),
            "cep": MaskedValue("50000-000"),
        },
    }


@dataclass
class Evidence:
    nodeid: str
    stamp: str = field(default_factory=lambda: datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    requests: list[dict] = field(default_factory=list)
    covered_endpoints: set[str] = field(default_factory=set)
    steps: list[str] = field(default_factory=list)
    sensitive_values: set[str] = field(default_factory=set)
    screenshot_paths: list[Path] = field(default_factory=list)
    video_path: Path | None = None
    trace_path: Path | None = None

    def __repr__(self) -> str:
        return f"Evidence(test={self.nodeid!r}, sensitive_data='[MASCARADO]')"

    @property
    def stem(self) -> str:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", self.nodeid).strip("_")
        return f"{safe_name}_{self.stamp}"

    def step(self, description: str) -> None:
        self.steps.append(description)

    def record(
        self,
        method: str,
        url: str,
        status: int,
        request_body=None,
        response_body=None,
        request_headers: dict | None = None,
        response_headers: dict | None = None,
    ) -> None:
        endpoint = _endpoint_key(method, url)
        if endpoint:
            self.covered_endpoints.add(endpoint)
        _collect_sensitive(request_body, "", self.sensitive_values)
        _collect_sensitive(response_body, "", self.sensitive_values)
        self.requests.append(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "method": method,
                "url": _masked_url(url),
                "status": status,
                "request_headers": _masked_headers(request_headers or {}),
                "response_headers": _masked_headers(response_headers or {}),
                "request_body": _mask_value(request_body),
                "response_body": _mask_value(response_body),
            }
        )

    def write_network(self, raw_har: Path | None = None) -> None:
        network_dir = REPORTS / "network"
        network_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "test": self.nodeid,
            "steps": self.steps,
            "requests": self.requests,
        }
        (network_dir / f"{self.stem}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        har = (
            _sanitize_har(raw_har, self.sensitive_values)
            if raw_har is not None and raw_har.exists()
            else _har_from_records(self.requests)
        )
        (network_dir / f"{self.stem}.har").write_text(
            json.dumps(har, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def mask_trace(raw_path: Path, target_path: Path, sensitive_values: set[str]) -> None:
    import zipfile

    with zipfile.ZipFile(raw_path) as source, zipfile.ZipFile(
        target_path, "w", zipfile.ZIP_DEFLATED
    ) as target:
        for entry in source.infolist():
            content = source.read(entry.filename)
            if entry.filename.endswith((".trace", ".json", ".html")):
                text = content.decode("utf-8", errors="replace")
                text = _masked_text(text, sensitive_values)
                try:
                    value = json.loads(text)
                except json.JSONDecodeError:
                    content = text.encode("utf-8")
                else:
                    content = json.dumps(_mask_value(value), ensure_ascii=False).encode("utf-8")
            target.writestr(entry, content)
