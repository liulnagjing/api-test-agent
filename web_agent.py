from __future__ import annotations

import html
import io
import os
import sys
import traceback
import urllib.parse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, List, Tuple


ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from api_test_agent.auth import AuthError, prepare_auth  # noqa: E402
from api_test_agent.case_generator import generate_cases  # noqa: E402
from api_test_agent.context import analyze_context_needs, load_context, missing_required_context  # noqa: E402
from api_test_agent.endpoint_filter import filter_endpoints  # noqa: E402
from api_test_agent.markdown_parser import parse_markdown_file  # noqa: E402
from api_test_agent.reporter import print_plan, print_skipped_endpoints, write_reports  # noqa: E402
from api_test_agent.runner import run_cases  # noqa: E402
from api_test_agent.simple_yaml import dump_simple_yaml  # noqa: E402


DEFAULT_DOC = os.environ.get("API_AGENT_DOC", os.path.join(ROOT, "docs", "sample-api.md"))
DEFAULT_CONTEXT = os.path.join(ROOT, "configs", "context.generated.yaml")
DEFAULT_REPORT_DIR = os.path.join(ROOT, "reports")


class WebAgentHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._send_html(render_page(load_form_state(), "", ""))

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        form = {key: values[-1] for key, values in urllib.parse.parse_qs(raw).items()}
        action = form.get("action", "")
        state = form_state_from_post(form)
        try:
            output, report = handle_action(action, state)
            self._send_html(render_page(state, output, report))
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}"
            self._send_html(render_page(state, detail, ""))

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_html(self, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def handle_action(action: str, state: Dict[str, str]) -> Tuple[str, str]:
    if action == "save":
        save_context(state)
        return "配置已保存。验证码不会写入配置文件。", read_report(state)
    if action == "plan":
        return plan_output(state), read_report(state)
    if action == "dry_run":
        return dry_run_output(state), read_report(state)
    if action == "run":
        return run_output(state), read_report(state)
    return "", read_report(state)


def plan_output(state: Dict[str, str]) -> str:
    context = context_from_state(state, include_code=False)
    endpoints, skipped = filter_endpoints(parse_markdown_file(state["doc_path"]), context)
    needs = analyze_context_needs(endpoints)
    missing = missing_required_context(context, needs)
    if missing:
        return "上下文缺失：\n" + "\n".join(f"- {item}" for item in missing)
    cases = generate_cases(endpoints, context)
    with io.StringIO() as buffer, redirect_stdout(buffer):
        print_skipped_endpoints(skipped)
        print_plan(cases)
        return buffer.getvalue()


def dry_run_output(state: Dict[str, str]) -> str:
    context = context_from_state(state, include_code=False)
    endpoints, skipped = filter_endpoints(parse_markdown_file(state["doc_path"]), context)
    needs = analyze_context_needs(endpoints)
    missing = missing_required_context(context, needs)
    if missing:
        return "上下文缺失：\n" + "\n".join(f"- {item}" for item in missing)
    cases = generate_cases(endpoints, context)
    with io.StringIO() as buffer, redirect_stdout(buffer):
        print_skipped_endpoints(skipped)
        print_plan(cases)
        print("\ndry-run 模式：只生成计划，不发送请求。")
        return buffer.getvalue()


def run_output(state: Dict[str, str]) -> str:
    if not state.get("email") or not state.get("code"):
        return "正式执行前请填写邮箱和验证码。"
    context = context_from_state(state, include_code=True)
    endpoints, skipped = filter_endpoints(parse_markdown_file(state["doc_path"]), context)
    needs = analyze_context_needs(endpoints)
    missing = missing_required_context(context, needs)
    if missing:
        return "上下文缺失：\n" + "\n".join(f"- {item}" for item in missing)
    cases = generate_cases(endpoints, context)
    with io.StringIO() as buffer, redirect_stdout(buffer):
        print_skipped_endpoints(skipped)
        print_plan(cases)
        try:
            prepare_auth(context)
        except AuthError as exc:
            print(f"\n认证失败：{exc}")
            return buffer.getvalue()
        results = run_cases(cases, context)
        mask = bool(context.get("safety", {}).get("mask_sensitive_data", True))
        md_path, json_path = write_reports(results, state["report_dir"], mask)
        print(f"\n执行完成：{sum(1 for item in results if item.passed)}/{len(results)} 通过")
        print(f"Markdown 报告：{md_path}")
        print(f"JSON 报告：{json_path}")
        return buffer.getvalue()


def load_form_state() -> Dict[str, str]:
    context = load_context(DEFAULT_CONTEXT) if os.path.exists(DEFAULT_CONTEXT) else {}
    return state_from_context(context)


def form_state_from_post(form: Dict[str, str]) -> Dict[str, str]:
    state = load_form_state()
    for key in [
        "doc_path",
        "context_path",
        "report_dir",
        "base_url",
        "login_path",
        "token_json_path",
        "email",
        "code",
        "character_id",
        "conversation_id",
    ]:
        if key in form:
            state[key] = form.get(key, "").strip()
    state["skip_admin_operations"] = "true" if form.get("skip_admin_operations") == "on" else "false"
    return state


def state_from_context(context: Dict[str, Any]) -> Dict[str, str]:
    auth = context.get("auth", {}) if isinstance(context.get("auth"), dict) else {}
    body = auth.get("body", {}) if isinstance(auth.get("body"), dict) else {}
    variables = context.get("variables", {}) if isinstance(context.get("variables"), dict) else {}
    safety = context.get("safety", {}) if isinstance(context.get("safety"), dict) else {}
    return {
        "doc_path": DEFAULT_DOC,
        "context_path": DEFAULT_CONTEXT,
        "report_dir": DEFAULT_REPORT_DIR,
        "base_url": str(context.get("base_url", "https://test.example.com")),
        "login_path": str(auth.get("login_path", "/api/v1/login/email")),
        "token_json_path": str(auth.get("token_json_path", "data.token")),
        "email": "" if body.get("email") == "__ASK__" else str(body.get("email", "")),
        "code": "",
        "character_id": str(variables.get("character_id", "")),
        "conversation_id": str(variables.get("conversation_id", "")),
        "skip_admin_operations": "true" if safety.get("skip_admin_operations", True) else "false",
    }


def context_from_state(state: Dict[str, str], include_code: bool) -> Dict[str, Any]:
    context = load_context(state["context_path"]) if os.path.exists(state["context_path"]) else {}
    context["base_url"] = state["base_url"]
    context["auth"] = {
        "type": "login",
        "login_path": state["login_path"],
        "method": "POST",
        "token_json_path": state["token_json_path"],
        "token_header": "Authorization",
        "token_prefix": "Bearer",
        "body": {
            "email": state.get("email") or "__ASK__",
            "code": state.get("code") if include_code else "__ASK__",
            "avatar": "user/avatar/default/avatar10.png",
            "lang_code": "en",
        },
    }
    variables = context.setdefault("variables", {})
    variables["character_id"] = state.get("character_id", "")
    variables["conversation_id"] = state.get("conversation_id", "")
    variables.setdefault("idempotency_key", "uuid-auto")
    safety = context.setdefault("safety", {})
    safety["confirm_write_operations"] = True
    safety["mask_sensitive_data"] = True
    safety["skip_admin_operations"] = state.get("skip_admin_operations") == "true"
    runner = context.setdefault("runner", {})
    runner.setdefault("timeout_seconds", 60)
    return context


def save_context(state: Dict[str, str]) -> None:
    context = context_from_state(state, include_code=False)
    context["auth"]["body"]["code"] = "__ASK__"
    os.makedirs(os.path.dirname(state["context_path"]) or ".", exist_ok=True)
    with open(state["context_path"], "w", encoding="utf-8") as handle:
        handle.write(dump_simple_yaml(context))


def read_report(state: Dict[str, str]) -> str:
    path = os.path.join(state["report_dir"], "report.md")
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def render_page(state: Dict[str, str], output: str, report: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>API Test Agent</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f6f7f9;
      --panel: #ffffff;
      --text: #1f2933;
      --muted: #667085;
      --line: #d7dce2;
      --primary: #1769e0;
      --primary-dark: #1257bc;
      --danger: #b42318;
      --ok: #087443;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }}
    header {{
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      padding: 18px 28px;
    }}
    h1 {{ margin: 0; font-size: 22px; }}
    main {{
      display: grid;
      grid-template-columns: minmax(340px, 460px) 1fr;
      gap: 18px;
      padding: 18px;
      max-width: 1440px;
      margin: 0 auto;
    }}
    section {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
    }}
    h2 {{ margin: 0 0 14px; font-size: 16px; }}
    label {{ display: block; font-size: 13px; color: var(--muted); margin: 12px 0 6px; }}
    input[type="text"], input[type="password"] {{
      width: 100%;
      height: 38px;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 8px 10px;
      font-size: 14px;
      background: #fff;
    }}
    input:focus {{ outline: 2px solid rgba(23, 105, 224, .18); border-color: var(--primary); }}
    .row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    .check {{ display: flex; align-items: center; gap: 8px; margin: 14px 0; color: var(--text); font-size: 14px; }}
    .actions {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 16px; }}
    button {{
      min-height: 38px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
      color: var(--text);
      font-weight: 600;
      cursor: pointer;
    }}
    button.primary {{ background: var(--primary); border-color: var(--primary); color: white; }}
    button.primary:hover {{ background: var(--primary-dark); }}
    button:hover {{ border-color: var(--primary); }}
    .hint {{ color: var(--muted); font-size: 13px; margin: 10px 0 0; }}
    pre {{
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      background: #0f172a;
      color: #e5e7eb;
      border-radius: 8px;
      padding: 14px;
      min-height: 220px;
      overflow: auto;
      font-size: 13px;
    }}
    .report {{
      margin-top: 18px;
      background: #fff;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
      max-height: 520px;
      overflow: auto;
      font-size: 14px;
    }}
    @media (max-width: 900px) {{
      main {{ grid-template-columns: 1fr; padding: 12px; }}
      .row, .actions {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>API Test Agent</h1>
  </header>
  <main>
    <section>
      <h2>运行配置</h2>
      <form method="post">
        {input_field("doc_path", "接口文档路径", state)}
        {input_field("context_path", "配置文件路径", state)}
        {input_field("report_dir", "报告目录", state)}
        {input_field("base_url", "测试环境域名", state)}
        <div class="row">
          {input_field("login_path", "登录接口", state)}
          {input_field("token_json_path", "Token 字段路径", state)}
        </div>
        <div class="row">
          {input_field("character_id", "角色 CID", state)}
          {input_field("conversation_id", "会话 ID（可空）", state)}
        </div>
        <div class="row">
          {input_field("email", "邮箱", state)}
          {input_field("code", "验证码（只用于本次执行）", state, password=False)}
        </div>
        <label class="check">
          <input type="checkbox" name="skip_admin_operations" {"checked" if state.get("skip_admin_operations") == "true" else ""}>
          跳过 Admin / 高风险接口
        </label>
        <div class="actions">
          <button name="action" value="save">保存配置</button>
          <button name="action" value="plan">预览计划</button>
          <button name="action" value="dry_run">Dry Run</button>
          <button class="primary" name="action" value="run">正式执行</button>
        </div>
        <p class="hint">正式执行会使用当前填写的邮箱和验证码登录拿 token；验证码不会保存到配置文件。</p>
      </form>
    </section>
    <section>
      <h2>输出</h2>
      <pre>{html.escape(output or "等待操作...")}</pre>
      <div class="report">
        <h2>最新报告</h2>
        <pre>{html.escape(report or "还没有报告。正式执行后会显示 reports/report.md 的内容。")}</pre>
      </div>
    </section>
  </main>
</body>
</html>"""


def input_field(name: str, label: str, state: Dict[str, str], password: bool = False) -> str:
    field_type = "password" if password else "text"
    return (
        f'<label for="{name}">{html.escape(label)}</label>'
        f'<input id="{name}" name="{name}" type="{field_type}" value="{html.escape(state.get(name, ""))}">'
    )


def main() -> None:
    host = "127.0.0.1"
    port = int(os.environ.get("API_AGENT_PORT", "8787"))
    server = HTTPServer((host, port), WebAgentHandler)
    print(f"API Test Agent 小程序已启动：http://{host}:{port}")
    print("按 Ctrl+C 停止。")
    server.serve_forever()


if __name__ == "__main__":
    main()
