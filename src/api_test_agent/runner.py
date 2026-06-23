from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List
from urllib.parse import urljoin

from .assertions import assert_case
from .auth import auth_headers
from .models import CaseResult, TestCase


def run_cases(cases: Iterable[TestCase], context: Dict[str, Any]) -> List[CaseResult]:
    return [run_case(case, context) for case in cases]


def run_case(case: TestCase, context: Dict[str, Any]) -> CaseResult:
    base_url = str(context.get("base_url", "")).rstrip("/") + "/"
    path = case.endpoint.path.lstrip("/")
    url = urljoin(base_url, path)
    timeout = int(context.get("runner", {}).get("timeout_seconds", 60))
    headers = _headers(context, case)
    body_bytes = None
    if case.request_body is not None:
        body_bytes = json.dumps(case.request_body, ensure_ascii=False).encode("utf-8")

    request = urllib.request.Request(
        url=url,
        data=body_bytes,
        headers=headers,
        method=case.endpoint.method,
    )

    started = time.time()
    status_code = None
    response_text = ""
    response_body: Any = None
    error = ""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status_code = response.status
            response_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status_code = exc.code
        response_text = exc.read().decode("utf-8", errors="replace")
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    elapsed_ms = int((time.time() - started) * 1000)
    if response_text:
        try:
            response_body = json.loads(response_text)
        except json.JSONDecodeError:
            response_body = None

    assertions = assert_case(case, status_code, response_body, error)
    return CaseResult(
        case=case,
        url=url,
        status_code=status_code,
        request_headers=headers,
        request_body=case.request_body,
        response_body=response_body,
        response_text=response_text,
        elapsed_ms=elapsed_ms,
        assertions=assertions,
        error=error,
    )


def _headers(context: Dict[str, Any], case: TestCase) -> Dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    headers.update(auth_headers(context, case.endpoint.auth))
    return headers
