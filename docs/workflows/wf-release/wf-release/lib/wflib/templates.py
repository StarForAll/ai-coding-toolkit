"""templates.py — 模板占位标记集（机制稿 §2.3、§10.2）。

只检查模板声明的待填位置；讨论这些标记的普通正文不是使用位点。
"""

from __future__ import annotations

import json
import re

MARKER_PATTERN = re.compile(r"\{\{WF_REQUIRED:([A-Za-z0-9_-]+)\}\}")
VALUE_MARKER = "__WF_REQUIRED__"

FORMATS = [
    {"id": "required-field", "pattern": "{{WF_REQUIRED:<field>}}"},
    {"id": "required-value", "pattern": "__WF_REQUIRED__"},
]


class TemplateError(Exception):
    pass


def find_markers(text: str) -> list:
    """返回 [(field, offset)]；同一 field 多次出现按多次登记。

    行内代码（`...`）与围栏代码块（```...```）内的标记**不是使用位点**——那里是
    讨论占位语法的正文（如"文件不得残留 `{{WF_REQUIRED:...}}`"的反例说明），
    把它们当未填占位会把合规内容拦成 WF_TEMPLATE_INCOMPLETE（交接盲走 P1）。
    围栏判定与 plan-q 提取同型：行首 ``` 翻转。行内代码按每行的反引号配对段跳过。
    """
    results = []
    offset = 0
    in_fence = False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            offset += len(line)
            continue
        if not in_fence:
            # 本行的行内代码段（反引号配对）：标记起点落在其中即跳过
            inline = []
            base = 0
            while True:
                left = line.find("`", base)
                if left < 0:
                    break
                right = line.find("`", left + 1)
                if right < 0:
                    break
                inline.append((left, right))
                base = right + 1
            for match in MARKER_PATTERN.finditer(line):
                if any(left <= match.start() <= right for left, right in inline):
                    continue
                results.append((match.group(1), offset + match.start()))
        offset += len(line)
    return results


def find_value_markers(value, pointer="") -> list:
    """JSON 值中已知必填字段的字符串 `__WF_REQUIRED__`。"""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            found.extend(find_value_markers(item, f"{pointer}/{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(find_value_markers(item, f"{pointer}/{index}"))
    elif isinstance(value, str) and value.strip() == VALUE_MARKER:
        # 只认整值占位；验证脚本里合法引用该字面量不应被当成未填（2026-11-30 盲审 16）。
        found.append(pointer or "/")
    return found


def marker_uses(path: str, text: str, *, json_targets=()) -> list:
    """生成该模板实际使用的占位位点（供清单 template_markers.uses 双向核对）。"""
    uses = []
    for field, _offset in find_markers(text):
        uses.append(
            {
                "template_path": path,
                "selector": {"kind": "markdown_marker", "value": f"{{{{WF_REQUIRED:{field}}}}}"},
                "format_id": "required-field",
                "required": True,
            }
        )
    return uses


def json_value_marker_violations(path, value) -> list:
    return [{"template": path, "pointer": pointer, "kind": "required-value"} for pointer in find_value_markers(value)]


def load_template_json(path):
    import pathlib

    data = pathlib.Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(data), data
    except ValueError as exc:
        raise TemplateError(f"template is not valid JSON: {path}: {exc}") from exc


def double_check(template_text: str, uses) -> list:
    """自检：uses 与模板实际占位标记双向核对，漏登记/悬空即拒。"""
    actual = {f"{{{{WF_REQUIRED:{field}}}}}" for field, _ in find_markers(template_text)}
    declared = {
        use["selector"]["value"]
        for use in uses
        if isinstance(use.get("selector"), dict) and use["selector"].get("kind") == "markdown_marker"
    }
    problems = []
    for marker in sorted(actual - declared):
        problems.append(f"unregistered marker: {marker}")
    for marker in sorted(declared - actual):
        problems.append(f"dangling use: {marker}")
    return problems
