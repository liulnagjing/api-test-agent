from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


HTTP_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class FieldSpec:
    name: str
    location: str
    required: bool = False
    example: Any = None
    value_type: str = "unknown"
    comment: str = ""


@dataclass
class Endpoint:
    method: str
    path: str
    title: str
    section: str
    request_sample: Optional[Any] = None
    request_raw: str = ""
    response_sample: Optional[Any] = None
    response_raw: str = ""
    fields: List[FieldSpec] = field(default_factory=list)
    auth: str = "jwt"
    risk: str = "normal"
    notes: List[str] = field(default_factory=list)

    @property
    def is_write_operation(self) -> bool:
        return self.method.upper() in HTTP_WRITE_METHODS


@dataclass
class VariableNeed:
    name: str
    reason: str
    endpoints: List[str] = field(default_factory=list)
    example: Any = None
    required: bool = True


@dataclass
class TestCase:
    id: str
    endpoint: Endpoint
    name: str
    category: str
    request_body: Optional[Any] = None
    expected: Dict[str, Any] = field(default_factory=dict)
    should_run: bool = True


@dataclass
class AssertionResult:
    name: str
    passed: bool
    detail: str


@dataclass
class CaseResult:
    case: TestCase
    url: str
    status_code: Optional[int]
    request_headers: Dict[str, str]
    request_body: Optional[Any]
    response_body: Any
    response_text: str
    elapsed_ms: Optional[int]
    assertions: List[AssertionResult]
    error: str = ""

    @property
    def passed(self) -> bool:
        return not self.error and all(item.passed for item in self.assertions)
