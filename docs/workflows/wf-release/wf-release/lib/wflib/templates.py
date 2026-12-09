"""templates.py — 模板占位标记集（机制稿 §2.3）。

只检查模板声明的待填位置；讨论这些标记的普通正文不是使用位点。
清单 `template_markers.uses` 与实际模板的双向核对在**发行校验**处（`payload/install.py::template_marker_problems`）：
它核的是发行字节与清单声明，运行时这里只提供「模板正文里实际有哪些位点」的枚举。
两处扫描语义由 `test_template_marker_manifest.py` 的 parity 断言钉住。
"""

from __future__ import annotations

import re

MARKER_PATTERN = re.compile(r"\{\{WF_REQUIRED:([A-Za-z0-9_-]+)\}\}")
VALUE_MARKER = "__WF_REQUIRED__"

FORMATS = [
    {"id": "required-field", "pattern": "{{WF_REQUIRED:<field>}}"},
    {"id": "required-value", "pattern": "__WF_REQUIRED__"},
]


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


# 清单 `uses` 的枚举与双向核对只保留一处权威实现：`payload/install.py::template_marker_problems`
# （它需要发行字节与资产归属，且随安装器单文件投放）。本模块不再保留未被消费的
# `marker_uses`/`double_check`/`json_value_marker_violations`/`load_template_json`——
# 同一判定两份实现是审计 F5 的根因之一（弱实现用集合比较，会漏「重复位置」与 JSON pointer）。
