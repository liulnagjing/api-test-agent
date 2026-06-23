from __future__ import annotations

import re
import uuid
from typing import Any, Dict, Iterable, List

from .auth import auth_is_configured
from .models import Endpoint, VariableNeed
from .simple_yaml import dump_simple_yaml, load_simple_yaml


CONTEXT_FIELD_RE = re.compile(
    r"(^|_)(uid|user_id|userId|cid|character_id|characterId|conversation_id|conversationId|session_id|sessionId|message_id|messageId|idempotency_key)$"
)
SENSITIVE_KEYS = {"authorization", "token", "password", "passwd", "secret", "cookie"}


def analyze_context_needs(endpoints: Iterable[Endpoint]) -> Dict[str, VariableNeed]:
    needs: Dict[str, VariableNeed] = {}
    auth_required = False

    for endpoint in endpoints:
        endpoint_ref = f"{endpoint.method} {endpoint.path}"
        if endpoint.auth in {"jwt", "admin"}:
            auth_required = True
        for field in endpoint.fields:
            if _is_context_field(field.name):
                need = needs.setdefault(
                    field.name,
                    VariableNeed(
                        name=field.name,
                        reason=f"请求字段 `{field.name}` 需要稳定测试数据",
                        endpoints=[],
                        example=field.example,
                        required=field.required,
                    ),
                )
                if endpoint_ref not in need.endpoints:
                    need.endpoints.append(endpoint_ref)
                need.required = need.required or field.required

    if auth_required:
        needs.setdefault(
            "token",
            VariableNeed(
                name="token",
                reason="文档中存在需要登录态的接口",
                endpoints=[
                    f"{item.method} {item.path}" for item in endpoints if item.auth in {"jwt", "admin"}
                ],
            ),
        )
    return needs


def build_context_template(needs: Dict[str, VariableNeed]) -> Dict[str, Any]:
    variables = {
        name: _suggest_value(name, need.example)
        for name, need in sorted(needs.items())
        if name != "token"
    }
    return {
        "base_url": "",
        "auth": {
            "type": "bearer_token",
            "token": "",
            "login_path": "",
            "method": "POST",
            "token_json_path": "data.token",
            "token_header": "Authorization",
            "token_prefix": "Bearer",
            "body": {
                "email": "",
                "code": "__EMAIL_CODE__",
            },
        },
        "email_code": {
            "type": "imap",
            "request_path": "",
            "request_method": "POST",
            "request_body": {
                "email": "",
            },
            "host": "",
            "port": 993,
            "username": "",
            "password": "__ASK__",
            "mailbox": "INBOX",
            "subject_keyword": "验证码",
            "sender_keyword": "",
            "code_regex": "\\d{6}",
            "wait_seconds": 60,
            "poll_interval_seconds": 5,
            "max_messages": 10,
        },
        "variables": variables,
        "safety": {
            "confirm_write_operations": True,
            "mask_sensitive_data": True,
            "skip_admin_operations": True,
        },
        "runner": {
            "timeout_seconds": 60,
        },
    }


def context_comments(needs: Dict[str, VariableNeed]) -> Dict[str, str]:
    comments: Dict[str, str] = {
        "base_url": "测试环境域名，例如 https://test.example.com，不需要包含文档中已有的 /api/v1",
        "auth.token": "登录后的 JWT token；运行时会自动加 Authorization: Bearer <token>",
        "auth.type": "bearer_token = 手动填 token；login = 运行前自动调用登录接口获取 token",
        "auth.login_path": "登录接口路径，例如 /api/v1/login；auth.type=login 时必填",
        "auth.token_json_path": "从登录响应里取 token 的路径，例如 data.token 或 data.access_token",
        "auth.body.password": "填 __ASK__ 时运行时会让你输入，不会写进 YAML",
        "auth.body.code": "__EMAIL_CODE__ 表示自动从邮箱读取验证码；__ASK__ 表示运行时手动输入",
        "email_code.request_path": "发送邮箱验证码的接口路径；留空则不主动发送验证码",
        "email_code.host": "IMAP 服务器地址，例如 imap.gmail.com",
        "email_code.password": "邮箱 IMAP 密码/授权码；建议保持 __ASK__，运行时输入",
        "safety.skip_admin_operations": "默认跳过 Admin / 高风险接口；如需测试 Admin 接口可改为 false",
    }
    for name, need in needs.items():
        if name == "token":
            continue
        used_by = ", ".join(need.endpoints[:3])
        if len(need.endpoints) > 3:
            used_by += " ..."
        comments[f"variables.{name}"] = f"{need.reason}；用于 {used_by}"
    return comments


def write_context_template(path: str, needs: Dict[str, VariableNeed]) -> None:
    template = build_context_template(needs)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(dump_simple_yaml(template, context_comments(needs)))


def load_context(path: str) -> Dict[str, Any]:
    return load_simple_yaml(path)


def resolve_variables(value: Any, context: Dict[str, Any]) -> Any:
    variables = context.get("variables", {})
    if isinstance(value, dict):
        resolved: Dict[str, Any] = {}
        for key, item in value.items():
            if key == "idempotency_key" and variables.get(key) in {"", "uuid-auto", None}:
                resolved[key] = str(uuid.uuid4())
            elif key in variables and variables.get(key) not in {"", None}:
                resolved[key] = variables[key]
            else:
                resolved[key] = resolve_variables(item, context)
        return resolved
    if isinstance(value, list):
        return [resolve_variables(item, context) for item in value]
    if isinstance(value, str):
        if value.startswith("uuid-") or value == "{{idempotency_key}}":
            return variables.get("idempotency_key") or str(uuid.uuid4())
        return variables.get(value, value)
    return value


def missing_required_context(context: Dict[str, Any], needs: Dict[str, VariableNeed]) -> List[str]:
    missing = []
    if "token" in needs and not auth_is_configured(context):
        missing.append("auth.token 或 auth.type=login 的登录配置")
    variables = context.get("variables", {})
    for name, need in needs.items():
        if name == "token":
            continue
        if need.required and not variables.get(name):
            missing.append(f"variables.{name}")
    return missing


def mask_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        masked: Dict[str, Any] = {}
        for key, item in value.items():
            if any(secret in key.lower() for secret in SENSITIVE_KEYS):
                masked[key] = "***"
            else:
                masked[key] = mask_sensitive(item)
        return masked
    if isinstance(value, list):
        return [mask_sensitive(item) for item in value]
    return value


def mask_headers(headers: Dict[str, str]) -> Dict[str, str]:
    return {
        key: "***" if any(secret in key.lower() for secret in SENSITIVE_KEYS) else val
        for key, val in headers.items()
    }


def _is_context_field(name: str) -> bool:
    normalized = name.strip()
    return bool(CONTEXT_FIELD_RE.search(normalized)) or normalized.endswith("_id")


def _suggest_value(name: str, example: Any) -> Any:
    if name == "idempotency_key":
        return "uuid-auto"
    return ""
