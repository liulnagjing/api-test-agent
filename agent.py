from __future__ import annotations

import os
import sys


ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from api_test_agent.cli import main as cli_main  # noqa: E402


DEFAULT_DOC = os.environ.get("API_AGENT_DOC", os.path.join(ROOT, "docs", "sample-api.md"))
DEFAULT_CONTEXT = os.path.join(ROOT, "configs", "context.generated.yaml")
DEFAULT_REPORT_DIR = os.path.join(ROOT, "reports")


def main() -> None:
    print("接口自动化 Agent")
    print("")
    print("1. 分析接口文档，生成需要填写的 YAML")
    print("2. 预览测试计划")
    print("3. 只预览执行，不真正请求接口")
    print("4. 正式执行接口测试")
    print("5. 退出")
    print("")

    choice = input("请选择 1-5：").strip()
    if choice == "5":
        print("已退出。")
        return

    doc = _ask_path("接口文档路径", DEFAULT_DOC)
    context = _ask_path("上下文 YAML 路径", DEFAULT_CONTEXT)

    if choice == "1":
        cli_main(["inspect", "--doc", doc, "--output", context])
        print("")
        print("如果不想手动抓包填 token，可以把 YAML 里的 auth.type 改成 login。")
        print("邮箱验证码登录推荐先用手动输入验证码：示例见 configs/manual-login.example.context.yaml。")
        print("如果以后想自动读邮箱验证码，再看 configs/login.example.context.yaml。")
    elif choice == "2":
        cli_main(["plan", "--doc", doc, "--context", context])
    elif choice == "3":
        cli_main(["run", "--doc", doc, "--context", context, "--dry-run"])
    elif choice == "4":
        report_dir = _ask_path("报告输出目录", DEFAULT_REPORT_DIR)
        cli_main(["run", "--doc", doc, "--context", context, "--report-dir", report_dir])
    else:
        print("没有这个选项，请重新运行。")


def _ask_path(label: str, default: str) -> str:
    value = input(f"{label}（直接回车使用默认：{default}）：").strip()
    return value or default


if __name__ == "__main__":
    main()
