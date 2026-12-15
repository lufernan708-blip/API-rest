import json
from pathlib import Path

from tests_e2e.evidence import REPORTS


def _mask_visible_data(driver) -> None:
    driver.execute_script(
        """window.__e2eOriginals = [];
        document.querySelectorAll('input').forEach(element => {
          window.__e2eOriginals.push([element, 'value', element.value]);
          element.value = '[MASCARADO]';
        });
        document.querySelectorAll('#insured-list td, #user-email').forEach(element => {
          window.__e2eOriginals.push([element, 'textContent', element.textContent]);
          element.textContent = '[MASCARADO]';
        });"""
    )


def _restore_visible_data(driver) -> None:
    driver.execute_script(
        """for (const [element, property, value] of window.__e2eOriginals || []) {
          if (element.isConnected) element[property] = value;
        }
        delete window.__e2eOriginals;"""
    )


def take_masked_screenshot(driver, evidence, label: str) -> Path:
    directory = REPORTS / "screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    safe_label = "".join(char if char.isalnum() or char in "-_" else "_" for char in label)
    path = directory / f"{evidence.stem}_{safe_label}.png"
    _mask_visible_data(driver)
    try:
        driver.save_screenshot(str(path))
    finally:
        _restore_visible_data(driver)
    evidence.screenshot_paths.append(path)
    return path


def capture_cdp_network(driver, evidence) -> None:
    entries = {}
    for item in driver.get_log("performance"):
        event = json.loads(item["message"])["message"]
        method = event["method"]
        params = event["params"]
        request_id = params.get("requestId")
        if method == "Network.requestWillBeSent":
            request = params["request"]
            if "/api/" not in request.get("url", ""):
                continue
            body = request.get("postData")
            try:
                body = json.loads(body) if body else None
            except json.JSONDecodeError:
                pass
            entries[request_id] = {
                "method": request["method"],
                "url": request["url"],
                "request_body": body,
                "request_headers": request.get("headers", {}),
            }
        elif method == "Network.responseReceived" and request_id in entries:
            response = params["response"]
            entries[request_id].update(
                status=int(response["status"]),
                response_headers=response.get("headers", {}),
            )

    for entry in entries.values():
        if "status" in entry:
            evidence.record(
                entry["method"],
                entry["url"],
                entry["status"],
                entry["request_body"],
                None,
                entry["request_headers"],
                entry["response_headers"],
            )


def save_final_screenshot(driver, evidence) -> None:
    directory = REPORTS / "screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{evidence.stem}.png"
    _mask_visible_data(driver)
    try:
        driver.save_screenshot(str(path))
    finally:
        _restore_visible_data(driver)

