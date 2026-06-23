from __future__ import annotations

from typing import Any, List, Optional

from .models import AssertionResult, Endpoint, TestCase


def assert_case(case: TestCase, status_code: Optional[int], response_body: Any, error: str = "") -> List[AssertionResult]:
    if error:
        return [AssertionResult("request completed", False, error)]

    results = [
        AssertionResult(
            "http status",
            status_code is not None and 200 <= status_code < 500,
            f"status={status_code}",
        )
    ]

    if response_body is None:
        results.append(AssertionResult("json response", False, "response is not valid JSON"))
        return results

    results.append(AssertionResult("json response", True, "response is valid JSON"))

    if case.expected.get("kind") == "success":
        results.extend(_assert_success_response(case.endpoint, response_body))
    else:
        results.append(_assert_business_error(response_body))
    return results


def _assert_success_response(endpoint: Endpoint, response_body: Any) -> List[AssertionResult]:
    results: List[AssertionResult] = []
    if isinstance(response_body, dict) and "code" in response_body:
        results.append(
            AssertionResult(
                "business code",
                response_body.get("code") == 0,
                f"code={response_body.get('code')}, msg={response_body.get('msg') or response_body.get('message')}",
            )
        )

    expected = endpoint.response_sample
    if expected is None:
        return results

    actual_data = response_body.get("data") if isinstance(response_body, dict) and "data" in response_body else response_body
    missing = _missing_keys(expected, actual_data)
    results.append(
        AssertionResult(
            "response shape",
            not missing,
            "matched documented keys" if not missing else "missing keys: " + ", ".join(missing[:12]),
        )
    )
    return results


def _assert_business_error(response_body: Any) -> AssertionResult:
    if not isinstance(response_body, dict):
        return AssertionResult("business error", False, "error case returned non-object JSON")
    if "code" in response_body:
        code = response_body.get("code")
        return AssertionResult("business error", code != 0, f"code={code}")
    if "success" in response_body:
        return AssertionResult("business error", response_body.get("success") is False, f"success={response_body.get('success')}")
    return AssertionResult("business error", True, "no common success marker found; treated as non-standard response")


def _missing_keys(expected: Any, actual: Any, prefix: str = "") -> List[str]:
    if not isinstance(expected, dict):
        return []
    if actual is None:
        return [prefix or "data"]
    if not isinstance(actual, dict):
        return [prefix or "data"]
    missing: List[str] = []
    for key, value in expected.items():
        path = f"{prefix}.{key}" if prefix else key
        if key not in actual:
            missing.append(path)
        elif isinstance(value, dict):
            missing.extend(_missing_keys(value, actual.get(key), path))
    return missing
