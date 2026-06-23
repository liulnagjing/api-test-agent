from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext
from typing import Any, Dict


ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from web_agent import context_from_state, dry_run_output, load_form_state, plan_output, run_output, save_context  # noqa: E402


class DesktopAgent:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("API Test Agent")
        self.state = load_form_state()
        self.vars: Dict[str, tk.StringVar] = {}
        self.skip_admin = tk.BooleanVar(value=self.state.get("skip_admin_operations") == "true")
        self._build()

    def _build(self) -> None:
        frame = tk.Frame(self.root, padx=14, pady=14)
        frame.pack(fill=tk.BOTH, expand=True)

        fields = [
            ("doc_path", "接口文档路径"),
            ("context_path", "配置文件路径"),
            ("report_dir", "报告目录"),
            ("base_url", "测试环境域名"),
            ("login_path", "登录接口"),
            ("token_json_path", "Token 字段路径"),
            ("character_id", "角色 CID"),
            ("conversation_id", "会话 ID（可空）"),
            ("email", "邮箱"),
            ("code", "验证码（只用于本次执行）"),
        ]
        for row, (key, label) in enumerate(fields):
            tk.Label(frame, text=label, anchor="w").grid(row=row, column=0, sticky="ew", pady=3)
            var = tk.StringVar(value=self.state.get(key, ""))
            self.vars[key] = var
            entry = tk.Entry(frame, textvariable=var, width=72, show="*" if key == "code" else "")
            entry.grid(row=row, column=1, sticky="ew", pady=3)

        tk.Checkbutton(frame, text="跳过 Admin / 高风险接口", variable=self.skip_admin).grid(
            row=len(fields), column=1, sticky="w", pady=8
        )

        buttons = tk.Frame(frame)
        buttons.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="ew", pady=8)
        tk.Button(buttons, text="保存配置", command=lambda: self._run_action("save")).pack(side=tk.LEFT, padx=4)
        tk.Button(buttons, text="预览计划", command=lambda: self._run_action("plan")).pack(side=tk.LEFT, padx=4)
        tk.Button(buttons, text="Dry Run", command=lambda: self._run_action("dry_run")).pack(side=tk.LEFT, padx=4)
        tk.Button(buttons, text="正式执行", command=lambda: self._run_action("run")).pack(side=tk.LEFT, padx=4)

        self.output = scrolledtext.ScrolledText(frame, height=22, width=100)
        self.output.grid(row=len(fields) + 2, column=0, columnspan=2, sticky="nsew")
        self.output.insert(tk.END, "等待操作...\n")

        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(len(fields) + 2, weight=1)

    def _state(self) -> Dict[str, str]:
        state = {key: var.get().strip() for key, var in self.vars.items()}
        state["skip_admin_operations"] = "true" if self.skip_admin.get() else "false"
        return state

    def _run_action(self, action: str) -> None:
        state = self._state()
        self._write("运行中...\n")
        thread = threading.Thread(target=self._worker, args=(action, state), daemon=True)
        thread.start()

    def _worker(self, action: str, state: Dict[str, str]) -> None:
        try:
            if action == "save":
                save_context(state)
                text = "配置已保存。验证码不会写入配置文件。"
            elif action == "plan":
                text = plan_output(state)
            elif action == "dry_run":
                text = dry_run_output(state)
            elif action == "run":
                text = run_output(state)
            else:
                text = "未知操作。"
        except Exception as exc:
            text = f"{type(exc).__name__}: {exc}"
        self.root.after(0, lambda: self._write(text))

    def _write(self, text: str) -> None:
        self.output.delete("1.0", tk.END)
        self.output.insert(tk.END, text)


def main() -> None:
    root = tk.Tk()
    root.geometry("980x720")
    DesktopAgent(root)
    root.mainloop()


if __name__ == "__main__":
    main()
