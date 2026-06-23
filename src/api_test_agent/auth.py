from __future__ import annotations

import getpass
import json
import urllib.error
import urllib.request
from typing import Any, Dict
from urllib.parse import urljoin

from .email_code import EmailCodeError, fetch_email_code



class AuthError(RuntimeError):
    pass


def prepare_auth(context: Dict[str, Any]) -> None:
    auth = context.get("auth", {})
    auth_type = auth.get("type", "bearer_token")
    if auth_type == "bearer_token":
        return
    if auth_type == "login":
        token = _login_and_get_token(context)
        auth["_runtime_token"] = token
        context["auth"] = auth
        print("已自动登录并获取 token。")
        return
    if auth_type in {"none", "no_auth"}:
        return
    raise AuthError(f"不支持的 auth.type：{auth_type}")


def auth_headers(context: Dict[str, Any], endpoint_auth: str) -> Dict[str, str]:
    if endpoint_auth not in {"jwt", "admin"}:
        return {}
    auth = context.get("auth", {})
    token = auth.get("_runtime_token") or auth.get("token")
    if not token:
        return {}
    header_name = auth.get("token_header", "Authorization")
    token_prefix = auth.get("token_prefix", "Bearer")
    if token_prefix:
        return {header_name: f"{token_prefix} {token}"}
    return {header_name: str(token)}


def auth_is_configured(context: Dict[str, Any]) -> bool:
    auth = context.get("auth", {})
    auth_type = auth.get("type", "bearer_token")
    if auth_type == "bearer_token":
        return bool(auth.get("token"))
    if auth_type == "login":
        return bool(auth.get("login_path") and auth.get("token_json_path"))
    if auth_type in {"none", "no_auth"}:
        return True
    return False


def _login_and_get_token(context: Dict[str, Any]) -> str:
    auth = context.get("auth", {})
    _request_email_code_if_needed(context)
    base_url = str(context.get("base_url", "")).rstrip("/") + "/"
    login_path = str(auth.get("login_path", "")).lstrip("/")
    if not base_url.strip("/") or not login_path:
        raise AuthError("auth.type=login 时必须配置 base_url 和 auth.login_path")

    method = str(auth.get("method", "POST")).upper()
    timeout = int(context.get("runner", {}).get("timeout_seconds", 60))
    url = urljoin(base_url, login_path)
    body = _prompt_missing_values(auth.get("body", {}), context)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    headers.update(auth.get("headers", {}) if isinstance(auth.get("headers"), dict) else {})

    request = urllib.request.Request(
        url=url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        response_text = exc.read().decode("utf-8", errors="replace")
        raise AuthError(f"登录接口返回 HTTP {exc.code}：{response_text[:300]}") from exc
    except Exception as exc:
        raise AuthError(f"登录请求失败：{type(exc).__name__}: {exc}") from exc

    try:
        response_body = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise AuthError(f"登录接口没有返回合法 JSON：{response_text[:300]}") from exc

    token = _get_by_path(response_body, str(auth.get("token_json_path", "")))
    if not token:
        raise AuthError(f"登录成功但没有在 `{auth.get('token_json_path')}` 找到 token")
    return str(token)


def _request_email_code_if_needed(context: Dict[str, Any]) -> None:
    email_code = context.get("email_code")
    if not isinstance(email_code, dict) or not email_code.get("request_path"):
        return

    base_url = str(context.get("base_url", "")).rstrip("/") + "/"
    request_path = str(email_code.get("request_path", "")).lstrip("/")
    url = urljoin(base_url, request_path)
    method = str(email_code.get("request_method", "POST")).upper()
    timeout = int(context.get("runner", {}).get("timeout_seconds", 60))
    body = _prompt_missing_values(email_code.get("request_body", {}), context)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    request = urllib.request.Request(
        url=url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read()
        print("已调用发送邮箱验证码接口。")
    except urllib.error.HTTPError as exc:
        response_text = exc.read().decode("utf-8", errors="replace")
        raise AuthError(f"发送邮箱验证码接口返回 HTTP {exc.code}：{response_text[:300]}") from exc
    except Exception as exc:
        raise AuthError(f"发送邮箱验证码请求失败：{type(exc).__name__}: {exc}") from exc


def _prompt_missing_values(body: Any, context: Dict[str, Any]) -> Any:
    if isinstance(body, dict):
        filled: Dict[str, Any] = {}
        for key, value in body.items():
            if value == "__EMAIL_CODE__":
                filled[key] = _email_code(context)
            elif value == "__ASK__":
                if any(word in key.lower() for word in ["password", "passwd", "secret"]):
                    filled[key] = getpass.getpass(f"请输入 {key}：")
                else:
                    filled[key] = input(f"请输入 {key}：").strip()
            else:
                filled[key] = _prompt_missing_values(value, context)
        return filled
    if isinstance(body, list):
        return [_prompt_missing_values(item, context) for item in body]
    return body


def _email_code(context: Dict[str, Any]) -> str:
    email_code = context.get("email_code")
    if not isinstance(email_code, dict):
        return input("请输入邮箱验证码：").strip()
    password = email_code.get("password")
    if password == "__ASK__" or not password:
        password = getpass.getpass("请输入邮箱 IMAP 密码/授权码：")
    try:
        print("正在等待邮箱验证码...")
        code = fetch_email_code(email_code, str(password))
        print("已读取邮箱验证码。")
        return code
    except EmailCodeError as exc:
        raise AuthError(str(exc)) from exc


def _get_by_path(data: Any, path: str) -> Any:
    current = data
    for part in path.split("."):
        if not part:
            continue
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if 0 <= index < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current
