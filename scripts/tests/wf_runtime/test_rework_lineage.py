"""返工谱系交付（2026-12-01 人裁 ①）：R 全部归档且交付覆盖 T 的批准触碰面时，T 正常归档。

覆盖场景：全覆盖 → `work_satisfied_fact` 返回 `rework-lineage`；部分覆盖 → 拒绝并给
剩余面与恢复出口；R 未全部归档 → 拒绝并说明；T 有自身交付 → 走既有对象分支。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, cli, fingerprint, records, tasks  # noqa: E402

TASK = "T"
REWORK = "R"


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()


class ReworkLineageTest(unittest.TestCase):
    def _root(self):
        root = Path(tempfile.mkdtemp(prefix="wf-lineage-"))
        _git(root, "init", "-q", ".")
        _git(root, "config", "user.email", "t@example.com")
        _git(root, "config", "user.name", "t")
        (root / "README.md").write_text("# x\n", encoding="utf-8")
        (root / ".wf").mkdir()
        (root / ".wf/baseline.md").write_text("base\n", encoding="utf-8")
        records.write_json(root / ".wf/project-config.json", {"schema_version": 1})
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "init")
        return root, _git(root, "rev-parse", "HEAD")

    def _task(self, root, touch=("src/**",), own=False):
        task_dir = root / ".wf/tasks" / TASK
        task_dir.mkdir(parents=True)
        acceptance = [{"id": "a1", "statement": "x", "verification_ids": []}]
        task = {"id": TASK, "title": "导出", "status": "in_progress", "phase": "execute",
                "baseline_head": _git(root, "rev-parse", "HEAD"),
                "entry_snapshot": {"touch_paths": list(touch)},
                "plan": {"version": "sha256:" + "a" * 64, "touch_paths": list(touch),
                         "acceptance": acceptance,
                         "acceptance_digest": fingerprint.acceptance_digest(acceptance)},
                "execution": {"actions": []}}
        (task_dir / "task.json").write_text(json.dumps(task), encoding="utf-8")
        return task

    def _rework(self, root, start, status="archived"):
        rework_dir = root / ".wf/tasks" / ("archive/2026-12" if status == "archived" else "") / REWORK
        rework_dir.mkdir(parents=True)
        record = {"id": REWORK, "title": "返工", "rework_of": TASK, "status": status,
                  "terminal": "normal" if status == "archived" else None,
                  "baseline_head": start, "entry_snapshot": {"head_at_entry": start}}
        (rework_dir / "task.json").write_text(json.dumps(record), encoding="utf-8")

    def _deliver(self, root, path):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", f"deliver {path}\n\nWf-Task: {REWORK}")

    def test_full_coverage_passes_with_lineage(self):
        root, start = self._root()
        self._task(root)
        self._rework(root, start)
        self._deliver(root, "src/a.py")
        ok, code, facts = tasks.work_satisfied_fact(SimpleNamespace(root=str(root)),
                                                    {"id": TASK, "status": "in_progress",
                                                     "phase": "execute",
                                                     "baseline_head": start,
                                                     "entry_snapshot": {"touch_paths": ["src/**"]},
                                                     "plan": {"touch_paths": ["src/**"]},
                                                     "execution": {"actions": []}})
        self.assertTrue(ok, (code, facts))
        self.assertEqual(facts["mode"], "rework-lineage")
        self.assertEqual(facts["covering_reworks"], [REWORK])

    def test_partial_coverage_is_blocked_with_exits(self):
        root, start = self._root()
        self._task(root)
        self._rework(root, start)
        self._deliver(root, "docs/x.md")
        ok, code, facts = tasks.work_satisfied_fact(SimpleNamespace(root=str(root)),
                                                    {"id": TASK, "status": "in_progress",
                                                     "phase": "execute",
                                                     "baseline_head": start,
                                                     "entry_snapshot": {"touch_paths": ["src/**"]},
                                                     "plan": {"touch_paths": ["src/**"]},
                                                     "execution": {"actions": []}})
        self.assertFalse(ok)
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertIn("src/**", facts["lineage"]["uncovered"])
        self.assertTrue(facts["exits"])

    def test_content_domain_includes_lineage_paths(self):
        # r9 #30：谱系受验路径进入内容指纹与锚点，交付后再变文件必须让旧 Check 失效。
        root, start = self._root()
        task = self._task(root)
        self._rework(root, start)
        self._deliver(root, "src/a.py")
        ctx = SimpleNamespace(root=str(root), rule_version=lambda: "v")
        self.assertIn("src/a.py", check.content_paths(ctx, task))
        before = check.current_anchor(ctx, task)[0]
        (root / "src/a.py").write_text("regressed\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "later\n\nWf-Task: S")
        self.assertNotEqual(before, check.current_anchor(ctx, task)[0])

    def test_out_of_scope_rework_path_is_not_verified_content(self):
        # r10 #33：R 合法同时交付范围外文件，其变更不应让 T 的 Check 失效。
        root, start = self._root()
        task = self._task(root)
        self._rework(root, start)
        self._deliver(root, "src/a.py")
        self._deliver(root, "docs/unrelated.md")
        ctx = SimpleNamespace(root=str(root), rule_version=lambda: "v")
        paths = check.content_paths(ctx, task)
        self.assertIn("src/a.py", paths)
        self.assertNotIn("docs/unrelated.md", paths)
        before = check.current_anchor(ctx, task)[0]
        (root / "docs/unrelated.md").write_text("changed\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "later\n\nWf-Task: S")
        self.assertEqual(before, check.current_anchor(ctx, task)[0])

    def test_status_digest_uses_content_domain(self):
        # r10 #32：status 的全任务摘要与分项摘要必须与 Check/草稿同一内容域。
        root, start = self._root()
        task = self._task(root)
        task["plan"]["acceptance"].append({"id": "a2", "statement": "只验 CSV",
                                           "verification_ids": [],
                                           "content_paths": ["src/a.py"]})
        self._rework(root, start)
        self._deliver(root, "src/a.py")
        ctx = SimpleNamespace(root=str(root), rule_version=lambda: "v")
        facts = cli._delivery_facts(ctx, task, check, fingerprint)
        self.assertEqual(facts["content_digest"], check.object_content_digest(ctx, task))
        self.assertNotIn("a2", facts.get("item_content_digest_scopes") or {})

    def test_unarchived_rework_does_not_pass(self):
        root, start = self._root()
        self._task(root)
        self._rework(root, start, status="in_progress")
        self._deliver(root, "src/a.py")
        ok, code, facts = tasks.work_satisfied_fact(SimpleNamespace(root=str(root)),
                                                    {"id": TASK, "status": "in_progress",
                                                     "phase": "execute",
                                                     "baseline_head": start,
                                                     "entry_snapshot": {"touch_paths": ["src/**"]},
                                                     "plan": {"touch_paths": ["src/**"]},
                                                     "execution": {"actions": []}})
        self.assertFalse(ok)
        self.assertEqual(facts["lineage"]["reason"], "rework set not all archived")


if __name__ == "__main__":
    unittest.main()
