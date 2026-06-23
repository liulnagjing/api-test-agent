from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .models import Endpoint, FieldSpec


ENDPOINT_RE = re.compile(r"`(?P<method>GET|POST|PUT|PATCH|DELETE)\s+(?P<path>/[^`\s]+)`")
HEADING_RE = re.compile(r"^(#{2,6})\s+(.+?)\s*$", re.MULTILINE)
CODE_BLOCK_RE = re.compile(r"```(?P<lang>[a-zA-Z0-9_-]*)\n(?P<body>.*?)```", re.DOTALL)
FIELD_COMMENT_RE = re.compile(r'"(?P<key>[^"]+)"\s*:\s*(?P<value>[^,\n]+),?\s*//\s*(?P<comment>.+)')


def parse_markdown_file(path: str) -> List[Endpoint]:
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    return parse_markdown(text)


def parse_markdown(text: str) -> List[Endpoint]:
    matches = list(ENDPOINT_RE.finditer(text))
    endpoints: List[Endpoint] = []
    global_auth = _detect_global_auth(text)

    for index, match in enumerate(matches):
        start = match.start()
        next_endpoint = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        next_heading = _next_heading_start(text, match.end())
        end = min(next_endpoint, next_heading if next_heading is not None else len(text))
        section = text[start:end]
        prelude = text[:start]
        title = _nearest_heading(prelude)
        method = match.group("method").upper()
        path = match.group("path")

        request_raw = _extract_labeled_code(section, ["Request", "请求"], stop_labels=["Response.data", "Response", "响应"])
        response_raw = _extract_labeled_code(section, ["Response.data", "Response", "响应"])
        request_sample = _parse_jsonish(request_raw) if request_raw else None
        response_sample = _parse_jsonish(response_raw) if response_raw else None
        comment_map = _extract_field_comments(request_raw)
        fields = list(_extract_fields(request_sample, comment_map))
        auth = _detect_section_auth(section, global_auth)
        risk = "admin" if "Admin" in section or "/admin/" in path else "normal"
        if risk == "admin":
            auth = "admin"

        endpoints.append(
            Endpoint(
                method=method,
                path=path,
                title=title,
                section=section.strip(),
                request_sample=request_sample,
                request_raw=request_raw,
                response_sample=response_sample,
                response_raw=response_raw,
                fields=fields,
                auth=auth,
                risk=risk,
                notes=_extract_notes(section),
            )
        )
    return endpoints


def _detect_global_auth(text: str) -> str:
    if "请求需带 JWT" in text or "Authorization: Bearer" in text:
        return "jwt"
    return "unknown"


def _detect_section_auth(section: str, default: str) -> str:
    if "免登录" in section or "无需登录" in section:
        return "none"
    if "Admin" in section or "middleware.Admin" in section:
        return "admin"
    if "JWT" in section or "middleware.Auth" in section:
        return "jwt"
    return default


def _nearest_heading(prelude: str) -> str:
    headings = [m.group(2).strip() for m in HEADING_RE.finditer(prelude)]
    if not headings:
        return "Untitled endpoint"
    title = headings[-1]
    title = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", title).strip()
    return title


def _next_heading_start(text: str, offset: int) -> Optional[int]:
    match = HEADING_RE.search(text, offset)
    return match.start() if match else None


def _extract_labeled_code(section: str, labels: List[str], stop_labels: Optional[List[str]] = None) -> str:
    positions = []
    for label in labels:
        marker = re.search(rf"\*\*{re.escape(label)}\*\*|{re.escape(label)}", section, re.I)
        if marker:
            positions.append(marker.end())
    if not positions:
        return ""
    start = min(positions)
    end = len(section)
    for label in stop_labels or []:
        marker = re.search(rf"\*\*{re.escape(label)}\*\*|{re.escape(label)}", section[start:], re.I)
        if marker:
            end = min(end, start + marker.start())
    code_match = CODE_BLOCK_RE.search(section, start, end)
    if not code_match:
        return ""
    return code_match.group("body").strip()


def _strip_json_comments(text: str) -> str:
    output = []
    in_string = False
    escaped = False
    i = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if ch == '"' and not escaped:
            in_string = not in_string
        if not in_string and ch == "/" and nxt == "/":
            while i < len(text) and text[i] != "\n":
                i += 1
            output.append("\n")
            continue
        output.append(ch)
        escaped = ch == "\\" and not escaped
        if ch != "\\":
            escaped = False
        i += 1
    return "".join(output)


def _parse_jsonish(raw: str) -> Optional[Any]:
    if not raw:
        return None
    cleaned = _strip_json_comments(raw)
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    cleaned = "\n".join(line for line in cleaned.splitlines() if line.strip() not in {"// ...", "..."})
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return None


def _extract_field_comments(raw: str) -> Dict[str, str]:
    comments: Dict[str, str] = {}
    for match in FIELD_COMMENT_RE.finditer(raw or ""):
        comments[match.group("key")] = match.group("comment").strip()
    return comments


def _json_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int) and not isinstance(value, bool):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return "unknown"


def _extract_fields(sample: Any, comments: Dict[str, str], location: str = "body") -> Iterable[FieldSpec]:
    if not isinstance(sample, dict):
        return
    for key, value in sample.items():
        comment = comments.get(key, "")
        optional = any(word in comment for word in ["可选", "不传", "默认"])
        required = ("必填" in comment or "required" in comment.lower()) or not optional
        yield FieldSpec(
            name=key,
            location=location,
            required=required,
            example=value,
            value_type=_json_type(value),
            comment=comment,
        )
        if isinstance(value, dict):
            yield from _extract_fields(value, comments, f"{location}.{key}")


def _extract_notes(section: str) -> List[str]:
    notes: List[str] = []
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("- ") and any(keyword in stripped for keyword in ["返回", "必须", "不传", "为空", "不足", "不合法"]):
            notes.append(stripped[2:])
    return notes[:8]
