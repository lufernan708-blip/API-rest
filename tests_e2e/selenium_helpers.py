import json
from pathlib import Path

from tests_e2e.evidence import REPORTS


def take_masked_screenshot(driver, evidence, label: str) -> Path:
    directory = REPORTS / "screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    safe_label = "".join(char if char.isalnum() or char in "-_" else "_" for char in label)
    path = directory / f"{evidence.stem}_{safe_label}.png"
    driver.execute_script(
        """() => {
          const style = document.createElement('style');
          style.id = 'e2e-evidence-mask';
          style.textContent = `
            input { color: transparent !important; text-shadow: none !important; }
            #insured-list td, #user-email { color: transparent !important; }
          `;
          document.head.append(style);
        }"""
    )
    try:
        driver.save_screenshot(str(path))
    finally:
        driver.execute_script(
            "document.querySelector('#e2e-evidence-mask')?.remove()"
        )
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
    driver.execute_script(
        """() => {
          const style = document.createElement('style');
          style.id = 'e2e-evidence-mask';
          style.textContent = `
            input { color: transparent !important; text-shadow: none !important; }
            #insured-list td, #user-email { color: transparent !important; }
          `;
          document.head.append(style);
        }"""
    )
    try:
        driver.save_screenshot(str(path))
    finally:
        driver.execute_script(
            "document.querySelector('#e2e-evidence-mask')?.remove()"
        )

