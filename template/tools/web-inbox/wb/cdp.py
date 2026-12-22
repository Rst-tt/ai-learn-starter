"""Thin stdlib client for the local web-access CDP proxy."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


BASE = os.environ.get("WEB_INBOX_CDP", "http://localhost:3456").rstrip("/")


class CdpError(RuntimeError):
    pass


def request(method: str, path: str, body: Any = None, *, timeout: float = 60.0) -> Any:
    data: bytes | None = None
    headers = {"Accept": "application/json"}
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif isinstance(body, bytes):
            data = body
            headers["Content-Type"] = "text/plain; charset=utf-8"
        else:
            data = str(body).encode("utf-8")
            headers["Content-Type"] = "text/plain; charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise CdpError(f"{method} {path}: HTTP {exc.code}: {detail[:1000]}") from exc
    except urllib.error.URLError as exc:
        raise CdpError(f"CDP proxy unavailable at {BASE}: {exc}") from exc
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw


def health() -> dict[str, Any]:
    return request("GET", "/health", timeout=10)


def targets() -> list[dict[str, Any]]:
    return request("GET", "/targets", timeout=20)


def new_tab(url: str, *, timeout: float = 60.0) -> str:
    result = request("POST", "/new", url, timeout=timeout)
    if not isinstance(result, dict) or "targetId" not in result:
        raise CdpError(f"unexpected /new response: {result!r}")
    return str(result["targetId"])


def close_tab(target_id: str) -> Any:
    return request("GET", "/close?" + urllib.parse.urlencode({"target": target_id}), timeout=20)


def eval_js(target_id: str, expression: str, *, timeout: float = 60.0) -> Any:
    result = request("POST", "/eval?" + urllib.parse.urlencode({"target": target_id}), expression, timeout=timeout)
    if isinstance(result, dict) and "error" in result:
        raise CdpError(f"page eval error: {result['error']}")
    if isinstance(result, dict) and "value" in result:
        return result["value"]
    return result


def info(target_id: str) -> dict[str, Any]:
    return request("GET", "/info?" + urllib.parse.urlencode({"target": target_id}), timeout=20)


def navigate(target_id: str, url: str, *, timeout: float = 60.0) -> Any:
    return request("POST", "/navigate?" + urllib.parse.urlencode({"target": target_id}), url, timeout=timeout)


def scroll(target_id: str, *, y: int | None = None, direction: str | None = None) -> Any:
    params: dict[str, Any] = {"target": target_id}
    if y is not None:
        params["y"] = y
    if direction is not None:
        params["direction"] = direction
    return request("GET", "/scroll?" + urllib.parse.urlencode(params), timeout=30)


def screenshot(target_id: str, file_path: str | None = None, *, fmt: str | None = None) -> bytes | Any:
    params: dict[str, Any] = {"target": target_id}
    if file_path:
        params["file"] = file_path
    if fmt:
        params["format"] = fmt
    return request("GET", "/screenshot?" + urllib.parse.urlencode(params), timeout=60)


def wait_for(target_id: str, expression: str, *, timeout: float = 30.0, interval: float = 0.7) -> Any:
    """Poll a JS expression until it is truthy; return its last value."""
    deadline = time.time() + timeout
    last: Any = None
    while time.time() < deadline:
        last = eval_js(target_id, expression)
        if last:
            return last
        time.sleep(interval)
    return last
