#!/usr/bin/env python3
"""wf 控制流可达性审计的静态扫描（只读）。

用途：为 `docs/workflows/wf/analysis/controlflow-unreachable-audit.md` 提供可重跑的机器事实。
不写入产品树；输出到同目录 scan/。

判据：
- 「零消费者」= 在 payload / scripts / wf-cli 的 AST 里，既没有 Call（Name/Attribute），
  也没有作为值被引用（Name/Attribute Load），也没有以字符串字面量出现在固定分派表中。
- `wf-release/`（生成物）与 `tmp/` 不计入消费者；tests 单独计数，用于区分「仅测试可达」。

运行：python3 scripts/../../.trellis/tasks/<task>/research/audit/deadscan.py
（从仓库根运行；脚本按自身位置定位仓库根。）
"""

from __future__ import annotations

import ast
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, *[".."] * 5))
OUT = os.path.join(HERE, "scan")
PAYLOAD = os.path.join(ROOT, "docs/workflows/wf/payload")


def rel(path: str) -> str:
    return os.path.relpath(path, PAYLOAD)


def scan(paths):
    calls = collections.Counter()
    loads = collections.Counter()
    strings = collections.Counter()
    for path in paths:
        try:
            tree = ast.parse(open(path, encoding="utf-8", errors="ignore").read())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    calls[func.id] += 1
                elif isinstance(func, ast.Attribute):
                    calls[func.attr] += 1
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                loads[node.id] += 1
            elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                loads[node.attr] += 1
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                strings[node.value] += 1
    return calls, loads, strings


def main() -> int:
    payload_files = sorted(glob.glob(os.path.join(PAYLOAD, "**", "*.py"), recursive=True))
    script_files = sorted(glob.glob(os.path.join(ROOT, "scripts", "*.py")))
    cli_files = sorted(glob.glob(os.path.join(ROOT, "docs/workflows/wf-cli", "**", "*.py"), recursive=True))
    test_files = sorted(glob.glob(os.path.join(ROOT, "scripts/tests", "**", "*.py"), recursive=True))
    release_files = sorted(glob.glob(os.path.join(ROOT, "docs/workflows/wf-release", "**", "*.py"), recursive=True))

    prod_calls, prod_loads, prod_strings = scan(payload_files + script_files + cli_files)
    test_calls, _, _ = scan(test_files)
    rel_calls, rel_loads, _ = scan(release_files)

    defs = []
    for path in payload_files:
        try:
            tree = ast.parse(open(path, encoding="utf-8", errors="ignore").read())
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.append((rel(path), node.name, node.lineno))

    dead, test_only = [], []
    for module, name, line in defs:
        if prod_calls[name] or prod_loads[name] > 0 or prod_strings[name]:
            continue
        row = {"module": module, "line": line, "name": name,
               "test_calls": test_calls[name],
               "release_calls": rel_calls[name], "release_refs": rel_loads[name]}
        (test_only if test_calls[name] else dead).append(row)

    os.makedirs(OUT, exist_ok=True)
    payload = {
        "definition_count": len(defs),
        "zero_consumer": sorted(dead, key=lambda r: (r["module"], r["line"])),
        "test_only": sorted(test_only, key=lambda r: (r["module"], r["line"])),
    }
    with open(os.path.join(OUT, "dead-functions.json"), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)

    print(f"顶层函数: {len(defs)}；零消费者: {len(dead)}；仅测试可达: {len(test_only)}")
    print(f"其中 0.0.37 发行树里也无生产者: {sum(1 for r in dead if not r['release_calls'] and not r['release_refs'])}")
    for row in payload["zero_consumer"]:
        print(f"  D {row['module']}:{row['line']} {row['name']} (release_calls={row['release_calls']})")
    for row in payload["test_only"]:
        print(f"  C {row['module']}:{row['line']} {row['name']} (test_calls={row['test_calls']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
