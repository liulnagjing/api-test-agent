from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List

from .context import resolve_variables
from .models import Endpoint, FieldSpec, TestCase


def generate_cases(endpoints: Iterable[Endpoint], context: Dict[str, Any]) -> List[TestCase]:
    cases: List[TestCase] = []
    counter = 1
    for endpoint in endpoints:
        normal_body = _normal_body(endpoint, context)
        cases.append(
            TestCase(
                id=f"TC{counter:04d}",
                endpoint=endpoint,
                name=f"{endpoint.title} - normal",
                category="normal",
                request_body=normal_body,
                expected={"kind": "success"},
            )
        )
        counter += 1

        for field in endpoint.fields:
            if field.required:
                cases.append(
                    TestCase(
                        id=f"TC{counter:04d}",
                        endpoint=endpoint,
                        name=f"{endpoint.title} - missing {field.name}",
                        category="missing_required",
                        request_body=_without_field(normal_body, field.name),
                        expected={"kind": "business_error", "field": field.name},
                    )
                )
                counter += 1
                cases.append(
                    TestCase(
                        id=f"TC{counter:04d}",
                        endpoint=endpoint,
                        name=f"{endpoint.title} - invalid type {field.name}",
                        category="invalid_type",
                        request_body=_with_invalid_type(normal_body, field),
                        expected={"kind": "business_error", "field": field.name},
                    )
                )
                counter += 1

        for body, label in _boundary_cases(endpoint, normal_body):
            cases.append(
                TestCase(
                    id=f"TC{counter:04d}",
                    endpoint=endpoint,
                    name=f"{endpoint.title} - {label}",
                    category="boundary",
                    request_body=body,
                    expected={"kind": "business_error"},
                )
            )
            counter += 1
    return cases


def _normal_body(endpoint: Endpoint, context: Dict[str, Any]) -> Any:
    if endpoint.request_sample is None:
        return None
    return resolve_variables(copy.deepcopy(endpoint.request_sample), context)


def _without_field(body: Any, field_name: str) -> Any:
    cloned = copy.deepcopy(body)
    if isinstance(cloned, dict):
        cloned.pop(field_name, None)
    return cloned


def _with_invalid_type(body: Any, field: FieldSpec) -> Any:
    cloned = copy.deepcopy(body)
    if not isinstance(cloned, dict) or field.name not in cloned:
        return cloned
    if field.value_type in {"integer", "number"}:
        cloned[field.name] = "not-a-number"
    elif field.value_type == "boolean":
        cloned[field.name] = "not-a-boolean"
    elif field.value_type == "array":
        cloned[field.name] = "not-an-array"
    elif field.value_type == "object":
        cloned[field.name] = "not-an-object"
    else:
        cloned[field.name] = {"unexpected": "object"}
    return cloned


def _boundary_cases(endpoint: Endpoint, normal_body: Any) -> List[tuple[Any, str]]:
    if not isinstance(normal_body, dict):
        return []
    cases: List[tuple[Any, str]] = []
    if "gender" in normal_body:
        body = copy.deepcopy(normal_body)
        body["gender"] = "invalid"
        cases.append((body, "invalid gender"))
    if "quantity" in normal_body:
        body = copy.deepcopy(normal_body)
        body["quantity"] = 501
        cases.append((body, "quantity over 500"))
    if "count" in normal_body:
        body = copy.deepcopy(normal_body)
        body["count"] = 0
        cases.append((body, "count is zero"))
    return cases
