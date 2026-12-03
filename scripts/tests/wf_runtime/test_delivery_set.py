"""R1：交付集合唯一实现（`scope.delivery_set`）与它的消费者。

覆盖三处此前的分叉：
- `check.object_paths` 只取 e 桶；
- 审查材料取 e ∪ f；
- Check 里把已批准扩面的 f 并进 e 只用于展示。

断言锚在行为上：已获 `expand` 确认的越界路径必须同时进入 `delivery_set().paths`、
`object_paths()` 与 `pending_delivery_paths()`；未获确认时仍是 `uncovered_f`。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, scope, tasks  # noqa: E402

TASK_ID = "2026-01-01-0123456789abcdef"


def _run(root, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


def _repo():
    root = tempfile.mkdtemp(prefix="wf-delivery-")
    _run(root, "init", "-q")
    os.makedirs(os.path.join(root, "src"), exist_ok=True)
    with open(os.path.join(root, "src", "a.py"), "w", encoding="utf-8") as handle:
        handle.write("a = 1\n")
    with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
        handle.write("# demo\n")
    _run(root, "add", ".")
    _run(root, "commit", "-qm", "base")
    return root


def _task(**overrides):
    task = {
        "id": TASK_ID,
        "phase": "execute",
        "entry_snapshot": {"touch_paths": ["src/**"]},
        "baseline_head": None,
        "plan": {"touch_paths": ["src/**"]},
    }
    task.update(overrides)
    return task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _authorize(root, action, payload):
    directory = os.path.join(root, ".wf", "tasks", f"{TASK_ID}-demo")
    os.makedirs(directory, exist_ok=True)
    _write(os.path.join(directory, "task.json"), json.dumps({"id": TASK_ID}, ensure_ascii=False))
    _write(os.path.join(directory, f"authorization-{action}.json"),
           json.dumps(dict(payload, action=action), ensure_ascii=False))


class DeliverySetTest(unittest.TestCase):
    def test_in_scope_changes_are_in_the_delivery_set(self):
        root = _repo()
        _write(os.path.join(root, "src", "a.py"), "a = 2\n")
        _write(os.path.join(root, "src", "new.py"), "b = 1\n")
        delivery = scope.delivery_set(root, _task())
        self.assertEqual(delivery["buckets"]["uncovered_f"], [])
        self.assertEqual(delivery["paths"], ["src/a.py", "src/new.py"])
        self.assertEqual(check.object_paths(SimpleNamespace(root=root), _task()), delivery["paths"])

    def test_unapproved_out_of_scope_path_is_uncovered(self):
        root = _repo()
        _write(os.path.join(root, "other", "extra.py"), "x = 1\n")
        task = _task(attribution={"inherited": [{"paths": ["other/extra.py"]}]})
        delivery = scope.delivery_set(root, task)
        self.assertEqual(delivery["buckets"]["f"], ["other/extra.py"])
        self.assertEqual(delivery["buckets"]["covered_f"], [])
        self.assertEqual(delivery["buckets"]["uncovered_f"], ["other/extra.py"])
        self.assertNotIn("other/extra.py", delivery["paths"])

    def test_approved_expansion_enters_delivery_set_and_pending(self):
        root = _repo()
        _write(os.path.join(root, "other", "extra.py"), "x = 1\n")
        _authorize(root, "expand", {"paths": ["other/extra.py"]})
        task = _task(attribution={"inherited": [{"paths": ["other/extra.py"]}]})
        delivery = scope.delivery_set(root, task)
        # 2026-11-21 九轮 b-3：expand 已确认路径直接进交付（e 桶），不再绕 f→covered_f
        self.assertIn("other/extra.py", delivery["paths"])
        self.assertEqual(delivery["buckets"]["uncovered_f"], [])
        self.assertIn("other/extra.py", delivery["paths"])
        self.assertIn("other/extra.py", check.object_paths(SimpleNamespace(root=root), task))
        pending = tasks.pending_delivery_paths(SimpleNamespace(root=root), task)
        self.assertIn("other/extra.py", pending)

    def test_project_spec_paths_stay_in_the_delivery_set(self):
        """项目自己的 spec 是项目数据，不是框架自有资产：归了本任务就必须进交付集合。"""
        root = _repo()
        _write(os.path.join(root, ".wf", "spec", "rule.md"), "---\nschema_version: 1\n---\n# r\n")
        task = _task(plan={"touch_paths": ["src/**", ".wf/spec/rule.md"]},
                     entry_snapshot={"touch_paths": ["src/**", ".wf/spec/rule.md"]})
        delivery = scope.delivery_set(root, task)
        self.assertIn(".wf/spec/rule.md", delivery["paths"])
        self.assertIn(".wf/spec/rule.md", check.object_paths(SimpleNamespace(root=root), task))
        self.assertIn(".wf/spec/rule.md", tasks.pending_delivery_paths(
            SimpleNamespace(root=root), task))

    def test_anchor_inputs_are_not_unconditional_delivery(self):
        """baseline/config 是锚点输入；没有本任务改动时不得让空交付通过 work-satisfied。"""
        root = _repo()
        _write(os.path.join(root, ".wf", "baseline.md"), "# baseline\n")
        _write(os.path.join(root, ".wf", "project-config.json"), '{"schema_version": 1}\n')
        task = _task(plan={"touch_paths": ["src/never_changed.py"]},
                     entry_snapshot={"touch_paths": ["src/never_changed.py"]})
        delivery = scope.delivery_set(root, task)
        self.assertEqual(delivery["paths"], [])
        satisfied, code, _facts = tasks.work_satisfied_fact(SimpleNamespace(root=root), task)
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_CHECK_FAILED")

    def test_new_file_can_be_covered_by_expansion(self):
        """新增文件不在 `git ls-files` 里：扩面确认必须把未跟踪文件算作真实区域。"""
        root = _repo()
        _write(os.path.join(root, "docs", "new.md"), "# new\n")
        _authorize(root, "expand", {"paths": ["docs/new.md"]})
        task = _task(attribution={"inherited": [{"paths": ["docs/new.md"]}]})
        delivery = scope.delivery_set(root, task)
        # 2026-11-21 九轮 b-3：同上——未跟踪新文件经 expand 直接进交付
        self.assertEqual(delivery["buckets"]["uncovered_f"], [])
        self.assertIn("docs/new.md", delivery["paths"])


class WorkSatisfiedAttributionTest(unittest.TestCase):
    """2026-12-03 盲审：只读策展的 spec 不是"实际产物"，不能让 work-satisfied 通过。"""

    def _task(self, curation):
        return _task(plan={"touch_paths": ["src/app.py"]},
                     entry_snapshot={"touch_paths": ["src/app.py"]},
                     curation=curation)

    def test_readonly_curation_alone_does_not_satisfy(self):
        root = _repo()
        _write(os.path.join(root, ".wf", "spec", "rules", "noop.md"),
               "---\nschema_version: 1\npaths: ['src/**']\nstatus: active\n"
               "verified_at: 2026-01-01\nauthor: t\ncounterexample: x\n---\n\n# rule\n")
        task = self._task([{"path": ".wf/spec/rules/noop.md", "released": False, "purpose": "read"}])
        ok, code, facts = tasks.work_satisfied_fact(SimpleNamespace(root=root), task)
        self.assertFalse(ok)
        self.assertEqual(code, "WF_CHECK_FAILED")

    def test_attributed_delivery_still_satisfies(self):
        root = _repo()
        _write(os.path.join(root, "src", "app.py"), "print('x')\n")
        task = self._task([])
        ok, code, facts = tasks.work_satisfied_fact(SimpleNamespace(root=root), task)
        self.assertTrue(ok, (code, facts))


class SpecRuleFrontmatterPreviewTest(unittest.TestCase):
    """baseline-apply 的 preview 与 apply 用同一 frontmatter 判据（2026-12-03 盲走）。"""

    VALID = ('---\nschema_version: 1\npaths: ["README.md"]\nstatus: "active"\n'
             'verified_at: "2026-01-01"\nauthor: "ai"\ncounterexample: "x"\n---\n')

    def test_yaml_block_list_is_rejected(self):
        content = self.VALID.replace('paths: ["README.md"]', 'paths:\n  - "README.md"')
        self.assertTrue(tasks._spec_rule_frontmatter_problems(".wf/spec/rules/x.md", content))

    def test_valid_rule_passes(self):
        self.assertEqual(tasks._spec_rule_frontmatter_problems(".wf/spec/rules/x.md", self.VALID), [])

    def test_structure_files_are_skipped(self):
        self.assertEqual(
            tasks._spec_rule_frontmatter_problems(".wf/spec/index.md", "# 索引\n"), [])


    def test_check_own_logs_do_not_enter_candidates(self):
        import os
        import subprocess
        import tempfile
        from wflib import scope, tasks
        root = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
            handle.write("x")
        subprocess.run(["git", "add", "README.md"], cwd=root, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a",
                        "commit", "-qm", "init"], cwd=root, check=True)
        task_id = "2026-" + "d" * 32
        task_dir = os.path.join(root, ".wf", "tasks", f"{task_id}-s", "check-logs", "t")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "v1.log"), "w", encoding="utf-8") as handle:
            handle.write("log")
        os.makedirs(os.path.join(root, "src"))
        with open(os.path.join(root, "src", "a.py"), "w", encoding="utf-8") as handle:
            handle.write("x")
        task = {"id": task_id, "status": "in_progress", "plan": {
            "touch_paths": ["src/a.py"], "version": "v1", "approved_version": "v1"},
            "entry_snapshot": {"preexisting_uncommitted": []}}
        with mock.patch.object(tasks, "approved_touch_paths", return_value=["src/a.py"]):
            classified = scope.classify_candidates(root, task)
        self.assertFalse([p for p in classified["candidates"] if "check-logs" in p])
        self.assertFalse([p for p in classified["new_since_start"] if "check-logs" in p])
        self.assertIn("src/a.py", classified["buckets"]["e"])

    def test_quarantine_moves_transient_without_deleting(self):
        import os
        import subprocess
        import tempfile
        from wflib.tasks import quarantine_transient_paths
        root = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
            handle.write("x")
        subprocess.run(["git", "add", "README.md"], cwd=root, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a",
                        "commit", "-qm", "init"], cwd=root, check=True)
        with open(os.path.join(root, "scratch.txt"), "w", encoding="utf-8") as handle:
            handle.write("tmp")
        task = {"entry_snapshot": {"preexisting_digests": {}}, "plan": {"touch_paths": []}}
        moved, problems, destination = quarantine_transient_paths(root, task, ["scratch.txt"])
        self.assertEqual(moved, ["scratch.txt"])
        self.assertEqual(problems, [])
        self.assertFalse(os.path.exists(os.path.join(root, "scratch.txt")))
        self.assertTrue(os.path.exists(os.path.join(root, destination, "scratch.txt")))
        _moved, problems, _dest = quarantine_transient_paths(root, task, ["README.md"])
        self.assertTrue(problems)


if __name__ == "__main__":
    unittest.main()
