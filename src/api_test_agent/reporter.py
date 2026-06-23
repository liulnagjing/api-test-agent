from __future__ import annotations

import json
import os
from typing import Any, Dict, List

from .context import mask_headers, mask_sensitive
from .models import CaseResult, Endpoint, TestCase, VariableNeed


def print_inspection(endpoints: List[Endpoint], needs: Dict[str, VariableNeed], context_path: str) -> None:
    print(f"已解析 {len(endpoints)} 个接口")
    auth_count = sum(1 for item in endpoints if item.auth in {"jwt", "admin"})
    admin_count = sum(1 for item in endpoints if item.risk == "admin")
    print(f"需要登录态的接口：{auth_count} 个")
    if admin_count:
        print(f"Admin / 高风险接口：{admin_count} 个")
    print("\n需要补充的上下文：")
    for name, need in sorted(needs.items()):
        print(f"- {name}: {need.reason}")
    print(f"\n已生成上下文模板：{context_path}")


def print_skipped_endpoints(skipped: List[Endpoint]) -> None:
    if not skipped:
        return
    print(f"已跳过 Admin / 高风险接口：{len(skipped)} 个")
    for endpoint in skipped:
        print(f"- {endpoint.method} {endpoint.path}")
    print("如需测试这些接口，可将 safety.skip_admin_operations 改为 false。")


def print_plan(cases: List[TestCase]) -> None:
    endpoint_count = len({f"{case.endpoint.method} {case.endpoint.path}" for case in cases})
    write_count = sum(1 for case in cases if case.endpoint.is_write_operation)
    print(f"计划覆盖接口：{endpoint_count} 个")
    print(f"测试用例数量：{len(cases)} 个")
    print(f"写操作相关用例：{write_count} 个")
    for case in cases:
        print(f"- {case.id} [{case.category}] {case.endpoint.method} {case.endpoint.path} :: {case.name}")


def write_reports(results: List[CaseResult], report_dir: str, mask: bool = True) -> tuple[str, str]:
    os.makedirs(report_dir, exist_ok=True)
    md_path = os.path.join(report_dir, "report.md")
    json_path = os.path.join(report_dir, "report.json")
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(render_markdown_report(results, mask))
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(render_json_report(results, mask), handle, ensure_ascii=False, indent=2)
    return md_path, json_path


def render_markdown_report(results: List[CaseResult], mask: bool = True) -> str:
    passed = sum(1 for item in results if item.passed)
    failed = len(results) - passed
    blocked = sum(1 for item in results if _classify_result(item)[0] == "环境/请求未完成")
    suspicious = [item for item in results if not item.passed and _classify_result(item)[0] != "环境/请求未完成"]
    lines = [
        "# 接口自动化测试报告",
        "",
        "## 1. 总览",
        "",
        f"- 总用例数：{len(results)}",
        f"- 通过：{passed}",
        f"- 未通过：{failed}",
        f"- 疑似接口问题：{len(suspicious)}",
        f"- 环境/网络/鉴权导致未完成：{blocked}",
        "",
        "阅读建议：优先看“疑似接口问题”。如果大部分都是“环境/请求未完成”，先检查 `base_url`、token、网络权限或测试环境是否可访问。",
        "",
        "## 2. 结论清单",
        "",
        "| 结果 | 用例 | 接口 | 类型 | 结论 |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        status = "通过" if result.passed else "未通过"
        kind, summary, _suggestion = _classify_result(result)
        lines.append(
            f"| {status} | `{result.case.id}` | `{result.case.endpoint.method} {result.case.endpoint.path}` | {kind} | {summary} |"
        )

    lines.extend(["", "## 3. 疑似问题详情", ""])
    failed_results = [item for item in results if not item.passed]
    if not failed_results:
        lines.append("本次没有发现疑似问题。")
        lines.append("")
    for result in failed_results:
        lines.extend(_case_markdown(result, mask))

    lines.extend(["## 4. 全部用例", ""])
    for result in results:
        mark = "PASS" if result.passed else "FAIL"
        lines.append(f"- `{mark}` `{result.case.id}` {result.case.name}")
    lines.append("")
    return "\n".join(lines)


def _case_markdown(result: CaseResult, mask: bool) -> List[str]:
    headers = mask_headers(result.request_headers) if mask else result.request_headers
    request_body = mask_sensitive(result.request_body) if mask else result.request_body
    response_body = mask_sensitive(result.response_body) if mask else result.response_body
    kind, summary, suggestion = _classify_result(result)
    lines = [
        f"### {result.case.id} {result.case.name}",
        "",
        f"- 结论：{summary}",
        f"- 类型：{kind}",
        f"- 建议：{suggestion}",
        f"- 接口：`{result.case.endpoint.method} {result.case.endpoint.path}`",
        f"- URL：`{result.url}`",
        f"- HTTP 状态码：`{result.status_code}`",
        f"- 耗时：`{result.elapsed_ms}ms`",
        "",
        "断言结果：",
    ]
    for assertion in result.assertions:
        mark = "PASS" if assertion.passed else "FAIL"
        lines.append(f"- `{mark}` {assertion.name}: {assertion.detail}")
    lines.extend(
        [
            "",
            "请求头：",
            "```json",
            json.dumps(headers, ensure_ascii=False, indent=2),
            "```",
            "",
            "请求体：",
            "```json",
            json.dumps(request_body, ensure_ascii=False, indent=2),
            "```",
            "",
            "响应体：",
            "```json",
            json.dumps(response_body, ensure_ascii=False, indent=2),
            "```",
            "",
            "规则分析：",
            _analysis_sentence(result),
            "",
        ]
    )
    return lines


def _analysis_sentence(result: CaseResult) -> str:
    failed = [item for item in result.assertions if not item.passed]
    if result.error:
        return f"请求未完成，优先检查 base_url、网络、鉴权或接口超时：{result.error}"
    if not failed:
        return "规则断言通过，暂未发现接口层异常。"
    names = ", ".join(item.name for item in failed)
    return f"该用例触发了断言失败：{names}。建议结合请求体和响应确认是否为接口实现、文档契约或测试数据问题。"


def _classify_result(result: CaseResult) -> tuple[str, str, str]:
    if result.passed:
        return ("通过", "规则断言通过", "无需处理。")
    if result.error:
        return (
            "环境/请求未完成",
            "请求没有成功发到接口或没有拿到响应",
            "先检查 base_url、token、网络权限、测试环境是否可访问，以及接口是否超时。",
        )

    failed_names = {item.name for item in result.assertions if not item.passed}
    if "business code" in failed_names:
        code = _response_value(result.response_body, "code")
        msg = _response_value(result.response_body, "msg") or _response_value(result.response_body, "message")
        return (
            "疑似接口业务错误",
            f"正常用例返回了非成功业务码 code={code}, msg={msg}",
            "先确认 YAML 里的 token、cid、uid 等测试数据是否正确；如果数据正确，再提给后端看业务处理逻辑。",
        )
    if "response shape" in failed_names:
        return (
            "疑似接口契约不一致",
            "响应字段和接口文档中的 Response.data 不一致",
            "对比报告里的响应体和文档：可能是接口漏字段、字段改名，或者文档没有同步更新。",
        )
    if "business error" in failed_names:
        return (
            "疑似参数校验缺失",
            "异常用例没有返回失败业务码",
            "这是标准负向测试：缺必填、类型错误或边界值不合法时，接口应该明确失败。",
        )
    if "json response" in failed_names:
        return (
            "疑似响应格式错误",
            "接口没有返回合法 JSON",
            "检查接口是否返回了 HTML、空响应、网关错误页，或者 Content-Type/响应体是否异常。",
        )
    if "http status" in failed_names:
        return (
            "HTTP 状态异常",
            f"HTTP 状态码为 {result.status_code}",
            "检查路由、请求方法、网关鉴权、服务状态和接口是否存在。",
        )
    return (
        "未分类失败",
        "存在断言未通过",
        "查看断言结果、请求体和响应体，判断是测试数据问题、文档问题还是接口问题。",
    )


def _response_value(response_body: Any, key: str) -> Any:
    if isinstance(response_body, dict):
        return response_body.get(key)
    return None


def render_json_report(results: List[CaseResult], mask: bool = True) -> Dict[str, Any]:
    return {
        "summary": {
            "total": len(results),
            "passed": sum(1 for item in results if item.passed),
            "failed": sum(1 for item in results if not item.passed),
        },
        "results": [_result_json(item, mask) for item in results],
    }


def _result_json(result: CaseResult, mask: bool) -> Dict[str, Any]:
    return {
        "case_id": result.case.id,
        "name": result.case.name,
        "category": result.case.category,
        "endpoint": {
            "method": result.case.endpoint.method,
            "path": result.case.endpoint.path,
            "title": result.case.endpoint.title,
            "auth": result.case.endpoint.auth,
            "risk": result.case.endpoint.risk,
        },
        "url": result.url,
        "status_code": result.status_code,
        "elapsed_ms": result.elapsed_ms,
        "passed": result.passed,
        "error": result.error,
        "request": {
            "headers": mask_headers(result.request_headers) if mask else result.request_headers,
            "body": mask_sensitive(result.request_body) if mask else result.request_body,
        },
        "response": {
            "body": mask_sensitive(result.response_body) if mask else result.response_body,
            "text": result.response_text if not mask else "",
        },
        "assertions": [
            {"name": item.name, "passed": item.passed, "detail": item.detail}
            for item in result.assertions
        ],
    }
