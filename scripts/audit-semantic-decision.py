#!/usr/bin/env python3
"""只读审计：列出 WF_SEMANTIC_DECISION 的 raise 点与原因，按机械/状态/语义粗分。

用途：C 类重分类的清单来源；不写仓库、不改代码。分类是启发式，最终由人判。
"""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "docs" / "workflows" / "wf" / "payload" / "lib" / "wflib"
MECH = re.compile(r"(missing|empty|must be|invalid|unknown|requires|not an object|not a dict|"
                  r"not found|unreadable|shape|no choice|has no choice|does not (match|cover|bind)|mismatch)")
STATE = re.compile(r"(not (in|ready|allowed)|only in|phase|launched|preparation|archived|pending|"
                   r"no .* record|not satisfied|unfinished|no round)")
SUB = (
    ("authority", re.compile(r"(source|human|prefs|approval|authoriz|consent|sign)")),
    ("stale", re.compile(r"(mismatch|changed|drift|outdated|stale|different|after .*approval)")),
    ("evidence", re.compile(r"(evidence|basis|unverifi|proof|refs)")),
    ("judgment", re.compile(r"(review|accept|merge|choice|decision|arbitrat|ruling|classif)")),
)


def reason_of(call):
    if len(call.args) < 2 or not isinstance(call.args[1], ast.Dict):
        return ""
    for key, value in zip(call.args[1].keys, call.args[1].values):
        if isinstance(key, ast.Constant) and key.value == "reason" and isinstance(value, ast.Constant):
            return str(value.value)
    return ""


def main():
    rows = []
    for path in sorted(ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            first = node.args[0]
            if not (isinstance(first, ast.Constant) and first.value == "WF_SEMANTIC_DECISION"):
                continue
            reason = reason_of(node)
            kind = "mechanical" if MECH.search(reason) else ("state" if STATE.search(reason) else "semantic")
            if kind == "semantic":
                for name, pattern in SUB:
                    if pattern.search(reason.lower()):
                        kind = name
                        break
            rows.append((kind, path.name, node.lineno, reason))
    for kind in ("mechanical", "state", "authority", "stale", "evidence", "judgment", "semantic"):
        subset = [row for row in rows if row[0] == kind]
        print(f"## {kind}: {len(subset)}")
        for _kind, name, line, reason in subset:
            print(f"{name}:{line}: {reason}")
    print(f"## total: {len(rows)}")


if __name__ == "__main__":
    sys.exit(main())
