"""实例步骤任务预填：机制能算的字段由机制填（设计稿 §5.8、§1.1 判据句）。

步骤定义里的结构化验收（`{id, statement, verification_ids}`）与验证 id/`consume_at` 是
可机械推导的；机制在创建步骤任务时把它们写进 PRD 机读块，AI 只补验收语义、执行细节与
需要判断的映射。`invocation` 留模板占位 `__WF_REQUIRED__`，批准入口仍会拒绝未填。

区分力：删掉 `apply_step_plan_prefill` 调用（回到"AI 手抄一份马上被机器比对的字段"），
`test_block_is_prefilled` 即红。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402

PRD = """# 步骤任务

## 目标

{{WF_REQUIRED:goal}}

## 机读块

<!-- wf-plan:v1 -->
```json
{
  "schema_version": 1,
  "touch_paths": [],
  "acceptance": [
    {"id": "a1", "statement": "__WF_REQUIRED__", "verification_ids": ["v1"]}
  ],
  "verifications": [
    {"id": "v1", "invocation": {"kind": "argv", "argv": ["__WF_REQUIRED__"]},
     "cwd": ".", "input_refs": [], "required": true, "consume_at": "check"}
  ]
}
```
"""

EXECUTION = {
    "step": {"id": "s1", "acceptance": [
        {"id": "acc-1", "statement": "接口返回 200", "verification_ids": ["v1"]},
    ]},
    "verifications": [
        {"id": "v1", "consume_at": "check",
         "stored_in": {"kind": "task_plan", "verification_id": "pv1"}},
    ],
}


class StepPlanPrefillTest(unittest.TestCase):
    def test_prefill_maps_ids_and_landing(self):
        acceptance, verifications = tasks.step_plan_prefill(None, None, EXECUTION)
        self.assertEqual(acceptance, [{"id": "acc-1", "statement": "接口返回 200",
                                       "verification_ids": ["pv1"]}])
        self.assertEqual([item["id"] for item in verifications], ["pv1"])
        self.assertEqual(verifications[0]["consume_at"], "check")
        self.assertEqual(verifications[0]["invocation"]["argv"], ["__WF_REQUIRED__"],
                         "执行方式不猜：留模板占位，批准仍会要求补真实命令/判据")

    def test_plain_text_acceptance_is_not_prefilled(self):
        execution = {"step": {"id": "s1", "acceptance": ["人工核对结果"]},
                     "verifications": []}
        self.assertEqual(tasks.step_plan_prefill(None, None, execution), ([], []))

    def test_resolvable_source_prefills_the_real_invocation(self):
        """existing_project 已声明调用：机制直接预填，不让 AI 抄一遍再被入口比对。"""
        import json as _json

        with tempfile.TemporaryDirectory() as root:
            declaration = ("<!-- wf-verifications:v1 -->\n```json\n"
                           + _json.dumps({"verifications": [{
                               "id": "pv1", "invocation": {"kind": "argv",
                                                           "argv": ["python3", "-m", "pytest"]},
                               "cwd": "tests", "input_refs": [{"from": "project", "path": "tests/a.py"}],
                               "consume_at": "check"}]}) + "\n```\n")
            (Path(root) / "checks.md").write_text(declaration, encoding="utf-8")
            ctx = type("C", (), {"root": str(root)})()
            execution = {"step": {"id": "s1", "acceptance": []},
                         "verifications": [{"id": "v1", "source": "existing_project",
                                            "consume_at": "check",
                                            "stored_in": {"kind": "project_file", "path": "checks.md",
                                                          "verification_id": "pv1"}}]}
            _acceptance, verifications = tasks.step_plan_prefill(ctx, {"id": "t"}, execution)
            entry = verifications[0]
            self.assertEqual(entry["invocation"]["argv"], ["python3", "-m", "pytest"])
            self.assertEqual(entry["cwd"], "tests")
            self.assertEqual(entry["input_refs"][0]["path"], "tests/a.py")

    def test_unresolvable_source_keeps_the_placeholder(self):
        execution = {"step": {"id": "s1", "acceptance": []},
                     "verifications": [{"id": "v1", "source": "existing_project",
                                        "consume_at": "check",
                                        "stored_in": {"kind": "project_file", "path": "missing.md",
                                                      "verification_id": "pv1"}}]}
        with tempfile.TemporaryDirectory() as root:
            ctx = type("C", (), {"root": root})()
            _acceptance, verifications = tasks.step_plan_prefill(ctx, {"id": "t"}, execution)
        self.assertEqual(verifications[0]["invocation"]["argv"], ["__WF_REQUIRED__"])

    def test_block_is_prefilled_and_prose_markers_remain(self):
        with tempfile.TemporaryDirectory() as root:
            task_dir = Path(root) / ".wf/tasks/t"
            task_dir.mkdir(parents=True)
            (task_dir / "prd.md").write_text(PRD, encoding="utf-8")
            facts = tasks.apply_step_plan_prefill(Path(root), str(task_dir),
                                                  {"execution": EXECUTION})
            self.assertEqual(facts["acceptance"], ["acc-1"])
            text = (task_dir / "prd.md").read_text(encoding="utf-8")
            self.assertIn("{{WF_REQUIRED:goal}}", text)
            block = tasks.parse_plan_block(text)[0]
            self.assertEqual(block["acceptance"][0]["id"], "acc-1")
            self.assertEqual(block["verifications"][0]["id"], "pv1")
            self.assertEqual(block["touch_paths"], [], "交付面不做预填（本任务判断）")

    def test_unparsable_block_is_left_alone(self):
        with tempfile.TemporaryDirectory() as root:
            task_dir = Path(root) / ".wf/tasks/t"
            task_dir.mkdir(parents=True)
            broken = "<!-- wf-plan:v1 -->\n```json\n{not json\n```\n"
            (task_dir / "prd.md").write_text(broken, encoding="utf-8")
            facts = tasks.apply_step_plan_prefill(Path(root), str(task_dir),
                                                  {"execution": EXECUTION})
            self.assertTrue(facts.get("problem"))
            self.assertEqual((task_dir / "prd.md").read_text(encoding="utf-8"), broken)


if __name__ == "__main__":
    unittest.main()
