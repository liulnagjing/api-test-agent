from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from .case_generator import generate_cases
from .context import analyze_context_needs, load_context, missing_required_context, write_context_template
from .endpoint_filter import filter_endpoints
from .markdown_parser import parse_markdown_file
from .models import TestCase
from .reporter import print_inspection, print_plan, print_skipped_endpoints, write_reports
from .runner import run_cases
from .auth import AuthError, prepare_auth


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="api-agent", description="Markdown-driven API test agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Parse a Markdown API doc and generate context YAML")
    inspect_parser.add_argument("--doc", required=True, help="Path to Markdown API document")
    inspect_parser.add_argument("--output", default="configs/context.generated.yaml", help="Output context YAML")

    plan_parser = subparsers.add_parser("plan", help="Generate and print test plan")
    plan_parser.add_argument("--doc", required=True)
    plan_parser.add_argument("--context", required=True)

    run_parser = subparsers.add_parser("run", help="Generate test cases and execute them")
    run_parser.add_argument("--doc", required=True)
    run_parser.add_argument("--context", required=True)
    run_parser.add_argument("--report-dir", default="reports")
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument("--yes", action="store_true", help="Skip write-operation confirmation")

    args = parser.parse_args(argv)
    if args.command == "inspect":
        command_inspect(args.doc, args.output)
    elif args.command == "plan":
        command_plan(args.doc, args.context)
    elif args.command == "run":
        command_run(args.doc, args.context, args.report_dir, args.dry_run, args.yes)


def command_inspect(doc_path: str, output_path: str) -> None:
    all_endpoints = parse_markdown_file(doc_path)
    template_context = {"safety": {"skip_admin_operations": True}}
    endpoints, skipped = filter_endpoints(all_endpoints, template_context)
    needs = analyze_context_needs(endpoints)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    write_context_template(output_path, needs)
    print_inspection(all_endpoints, needs, output_path)
    print_skipped_endpoints(skipped)


def command_plan(doc_path: str, context_path: str) -> None:
    context = load_context(context_path)
    endpoints, skipped = filter_endpoints(parse_markdown_file(doc_path), context)
    print_skipped_endpoints(skipped)
    needs = analyze_context_needs(endpoints)
    missing = missing_required_context(context, needs)
    if missing:
        print("上下文缺失，先补充 YAML 后再生成可执行计划：")
        for item in missing:
            print(f"- {item}")
        sys.exit(2)
    cases = generate_cases(endpoints, context)
    print_plan(cases)


def command_run(doc_path: str, context_path: str, report_dir: str, dry_run: bool, yes: bool) -> None:
    context = load_context(context_path)
    endpoints, skipped = filter_endpoints(parse_markdown_file(doc_path), context)
    print_skipped_endpoints(skipped)
    needs = analyze_context_needs(endpoints)
    missing = missing_required_context(context, needs)
    if missing:
        print("上下文缺失，无法执行：")
        for item in missing:
            print(f"- {item}")
        sys.exit(2)

    cases = generate_cases(endpoints, context)
    print_plan(cases)
    if dry_run:
        print("\ndry-run 模式：只生成计划，不发送请求。")
        return

    if _needs_write_confirmation(cases, context) and not yes:
        print("\n检测到 POST/PUT/PATCH/DELETE 用例，执行前需要确认。")
        print("将要执行的写操作接口：")
        seen = set()
        for case in cases:
            key = f"{case.endpoint.method} {case.endpoint.path}"
            if case.endpoint.is_write_operation and key not in seen:
                seen.add(key)
                risk = " [ADMIN]" if case.endpoint.risk == "admin" else ""
                print(f"- {key}{risk}")
        answer = input("确认发送这些请求？输入 yes 继续：").strip()
        if answer != "yes":
            print("已取消执行。")
            return

    try:
        prepare_auth(context)
    except AuthError as exc:
        print(f"认证失败：{exc}")
        sys.exit(3)

    results = run_cases(cases, context)
    mask = bool(context.get("safety", {}).get("mask_sensitive_data", True))
    md_path, json_path = write_reports(results, report_dir, mask)
    print(f"\n执行完成：{sum(1 for item in results if item.passed)}/{len(results)} 通过")
    print(f"Markdown 报告：{md_path}")
    print(f"JSON 报告：{json_path}")


def _needs_write_confirmation(cases: List[TestCase], context: dict) -> bool:
    if not context.get("safety", {}).get("confirm_write_operations", True):
        return False
    return any(case.endpoint.is_write_operation for case in cases)


if __name__ == "__main__":
    main()
