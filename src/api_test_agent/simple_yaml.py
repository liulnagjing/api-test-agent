from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def _parse_scalar(value: str) -> Any:
    value = value.strip()
    if value == "":
        return ""
    if value in {"true", "True"}:
        return True
    if value in {"false", "False"}:
        return False
    if value in {"null", "None", "~"}:
        return None
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def load_simple_yaml(path: str) -> Dict[str, Any]:
    root: Dict[str, Any] = {}
    stack: List[Tuple[int, Dict[str, Any]]] = [(-1, root)]

    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            if not raw_line.strip() or raw_line.lstrip().startswith("#"):
                continue
            indent = len(raw_line) - len(raw_line.lstrip(" "))
            line = raw_line.strip()
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            key = key.strip()
            value = value.strip()

            while stack and indent <= stack[-1][0]:
                stack.pop()
            parent = stack[-1][1]

            if value == "":
                child: Dict[str, Any] = {}
                parent[key] = child
                stack.append((indent, child))
            else:
                parent[key] = _parse_scalar(value)
    return root


def _quote(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return '""'
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def dump_simple_yaml(data: Dict[str, Any], comments: Optional[Dict[str, str]] = None) -> str:
    comments = comments or {}
    lines: List[str] = []

    def write_dict(node: Dict[str, Any], indent: int, prefix: str = "") -> None:
        for key, value in node.items():
            full_key = f"{prefix}.{key}" if prefix else key
            comment = comments.get(full_key)
            if comment:
                lines.append(" " * indent + f"# {comment}")
            if isinstance(value, dict):
                lines.append(" " * indent + f"{key}:")
                write_dict(value, indent + 2, full_key)
            else:
                lines.append(" " * indent + f"{key}: {_quote(value)}")

    write_dict(data, 0)
    return "\n".join(lines) + "\n"
