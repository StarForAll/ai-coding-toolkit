#!/usr/bin/env python3
"""F1 夹具：普通任务闭环（新会话 B）。"""
import hashlib, json, os, sys


import wfdrive
F = wfdrive.FIX
SID = "sess-B"


def wf(args, inputs=None):
    return wfdrive.run(args, inputs=inputs, sid=SID, show=False)


def step(label, rc, payload):
    print(f"[{label}] exit={rc} code={(payload or {}).get('code')}")
    if rc != 0:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:2500])
        raise SystemExit(f"stopped at {label}")
    return payload


rc, payload, _ = wf(["enable", "--json"])
step("enable", rc, payload)
rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "新增 multiply 函数",
                     "--template", f"{F}/.wf/templates/task", "--json"])
payload = step("task-new", rc, payload)
task_id = payload["facts"]["task_id"]
task_dir = os.path.join(F, payload["facts"]["directory"])
generation = payload["facts"]["generation"]

prd = '''# 新增 multiply 函数

## 目标

在示例项目中新增 `multiply(a, b)` 并配一条单元测试。

## 范围与触碰面

- `src/calc.py`
- `tests/test_calc.py`

## 方案说明

沿用既有函数风格，新增纯函数并补断言；验证命令直接调用该函数。

## 不做项

不改 README，不改依赖，不动 `add`。

## 机读块

<!-- wf-plan:v1 -->
```json
{
  "schema_version": 1,
  "touch_paths": ["src/calc.py", "tests/test_calc.py"],
  "acceptance": [
    {"id": "a1", "statement": "multiply 在正数与负数用例上返回正确结果", "verification_ids": ["v1"]}
  ],
  "verifications": [
    {"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "from src.calc import multiply; assert multiply(3,4)==12 and multiply(-2,5)==-10; print('multiply ok')"]},
     "cwd": ".", "input_refs": [], "required": true, "consume_at": "check"}
  ]
}
```

## 待决问题

plan-q-1：是否按轻量处理（仅一个纯函数与一条测试，验收由本任务自行定义）？推荐答案：是。
'''
open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)

# 复杂任务要求 design/implement 填完（模板占位符不得残留）：本夹具照实写两份，保持"复杂场景"
open(os.path.join(task_dir, "design.md"), "w", encoding="utf-8").write("""# 设计：新增 multiply

## 契约

`multiply(a, b)` 返回两数乘积；不改既有 `add` 的签名与语义。

## 数据流

调用方 → `multiply` → 返回结果；不引入状态、无副作用。

## 取舍

直接实现为纯函数而非扩展 `add`：两个函数的取值域不同，合并会让 `add` 承担两种语义。
""")
open(os.path.join(task_dir, "implement.md"), "w", encoding="utf-8").write("""# 实施：新增 multiply

## 步骤

1. 在 `src/calc.py` 增加 `multiply`
2. 在 `tests/test_calc.py` 增加正数与负数两组断言

## 验证

`/usr/bin/python3 -c "from src.calc import multiply; assert multiply(3,4)==12 and multiply(-2,5)==-10"`
""")
prd_digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
at = "2026-11-03T02:00:00.000000Z"
json.dump([
    {"source": "human terminal (session B)", "at": at, "subject": f"approve {task_id}",
     "object_digest": prd_digest,
     "artifacts": wfdrive.plan_artifacts(f"approve {task_id}", complexity="light"),
     "choice": "approve", "reason": "范围两个文件，验收机械可核"},
    {"source": "human terminal (session B)", "at": at, "subject": "plan-q-1：是否按轻量处理",
     "object_digest": prd_digest, "choice": "是", "reason": "接受推荐项"},
], open(wfdrive.temp("decision_approve_multiply.json"), "w"), ensure_ascii=False, indent=2)

inputs = {"generation": generation}
rc, payload, _ = wf(["task-approve", "--task", task_id,
                     "--decision", wfdrive.temp("decision_approve_multiply.json"), "--json"], inputs)
step("task-approve", rc, payload)
rc, payload, _ = wf(["task-start", "--task", task_id, "--json"], inputs)
step("task-start", rc, payload)

# 实施（AI 在批准范围内起草）
calc = open(os.path.join(F, "src/calc.py"), encoding="utf-8").read()
if "multiply" not in calc:
    calc += "\n\ndef multiply(a, b):\n    return a * b\n"
open(os.path.join(F, "src/calc.py"), "w", encoding="utf-8").write(calc)
tests = open(os.path.join(F, "tests/test_calc.py"), encoding="utf-8").read()
if "multiply" not in tests:
    tests += "\n\ndef test_multiply():\n    from src.calc import multiply\n    assert multiply(3, 4) == 12\n    assert multiply(-2, 5) == -10\n"
open(os.path.join(F, "tests/test_calc.py"), "w", encoding="utf-8").write(tests)

notes = {"standard": {"conclusion": "pass", "basis": "新增纯函数，未改既有 add；命名与风格一致"},
         "requirement": {"conclusion": "pass", "basis": "验收 a1 由 v1 覆盖正负用例"}}
# 结论绑定本次交付摘要（2026-12-02 盲审 #4）：与 Check 紧邻处按当前摘要写盘
wfdrive.write_notes(wfdrive.temp("review_notes_multiply.json"), notes, sid=SID)

rc, payload, _ = wf(["task-check", "--task", task_id,
                     "--review-notes", wfdrive.temp("review_notes_multiply.json"), "--json"], inputs)
payload = step("task-check", rc, payload)
print("   anchor:", payload["facts"]["anchor"]["check_anchor"])

rc, payload, _ = wf(["task-knowledge", "--task", task_id, "--decision", "no-update", "--json"], inputs)
step("task-knowledge", rc, payload)

# 归档前置（v42 §0.2）：试点期抽样必须在收工前冻结并落盘，否则 task.sampled 门禁会阻断
rc, payload, _ = wf(["sampling", "pick", "--task", task_id, "--freeze", "--json"], inputs)
payload = step("sampling pick", rc, payload)
print("   sampling:", json.dumps((payload.get("facts") or {}).get("selection") or {}, ensure_ascii=False)[:300])

json.dump([
    {"source": "human terminal (session B)", "at": "2026-11-03T02:10:00.000000Z",
     "subject": f"finish {task_id}: 人已了解检查结果与未核实项", "object_digest": prd_digest,
     "choice": "finish", "reason": "轻量任务，验收 a1 通过，双轴审查完成"},
    {"source": "human terminal (session B)", "at": "2026-11-03T02:10:00.000000Z",
     "subject": "src/calc.py,tests/test_calc.py", "object_digest": prd_digest,
     "choice": "commit", "reason": "授权提交本任务两个交付路径"},
], open(wfdrive.temp("decision_archive_multiply.json"), "w"), ensure_ascii=False, indent=2)
rc, payload, _ = wf(["archive", "--task", task_id,
                     "--decision", wfdrive.temp("decision_archive_multiply.json"), "--json"], inputs)
payload = step("archive", rc, payload)
print("   archived:", payload["facts"]["terminal"], payload["facts"]["moved_to"])
rc, payload, _ = wf(["writer", "release", "--json"], inputs)
step("writer-release", rc, payload)
print("TASK_ID", task_id)
