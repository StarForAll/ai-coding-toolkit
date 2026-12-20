"""R2：归档草稿的逐路径归属证据（2026-12-11）。

人签"提交这些路径"时必须看得出**这条路径是谁的**：本任务触碰面内？开工前就脏？
另一个在途任务也在交付它？机制只提供事实与摘要（`diff_digest`/`shared_path`/
`preexisting`/`other_task_pending`），不新增单写者锁、不把路径相交升级成门禁。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks as tasks_mod  # noqa: E402


def _git(root, *args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=str(root),
                          capture_output=True, text=True, check=False)


class _DraftCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        (self.root / "shared.py").write_text("v1\n", encoding="utf-8")
        (self.root / "mine.py").write_text("v1\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")

    def ctx(self):
        import types

        return types.SimpleNamespace(root=str(self.root), debug_threshold=lambda: 3)

    def write_task(self, task_id, *, touch, preexisting=(), status="in_progress",
                   phase="finish", started=True):
        directory = self.root / ".wf" / "tasks" / task_id
        directory.mkdir(parents=True, exist_ok=True)
        task = {"id": task_id, "title": task_id, "status": status, "phase": phase,
                "plan": {"version": "v1", "complexity": "light",
                         "touch_paths": list(touch)},
                "execution": {"required_steps": [], "actions": [],
                              "human_decisions": [], "debug_declarations": []}}
        if started:
            task["baseline_head"] = None
            task["entry_snapshot"] = {"touch_paths": list(touch),
                                      "preexisting_uncommitted": list(preexisting)}
        (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")
        return task

    def evidence(self, draft, path):
        for item in draft["delivery_evidence"]:
            if item["path"] == path:
                return item
        raise AssertionError(f"delivery_evidence 缺少 {path}: {draft['delivery_evidence']}")


class SharedPathEvidenceTest(_DraftCase):
    def setUp(self):
        super().setUp()
        self.write_task("t-a", touch=["shared.py", "mine.py"])
        self.write_task("t-b", touch=["shared.py"], phase="execute")
        (self.root / "shared.py").write_text("v2 both\n", encoding="utf-8")
        (self.root / "mine.py").write_text("v2 mine\n", encoding="utf-8")

    def test_other_task_pending_is_visible_per_path(self):
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        shared = self.evidence(draft, "shared.py")
        self.assertTrue(shared["shared_path"])
        self.assertEqual(shared["other_task_pending"], ["t-b"])
        self.assertTrue(shared["other_task_approved"])
        self.assertTrue(shared["in_scope"])
        mine = self.evidence(draft, "mine.py")
        self.assertFalse(mine["shared_path"])
        self.assertEqual(mine["other_task_pending"], [])
        # 只给事实：两条路径仍都在默认提交面里，没有新增阻断
        subjects = [item.get("subject") for item in draft["entries"]
                    if item.get("choice") == "commit"]
        self.assertEqual(subjects, [["mine.py", "shared.py"]])
        detail = draft["shared_paths_detail"]
        self.assertEqual(len(detail), 1)
        self.assertEqual(detail[0]["path"], "shared.py")
        self.assertEqual(detail[0]["other_task_pending"], ["t-b"])
        self.assertTrue(detail[0]["other_task_approved"])
        self.assertTrue(detail[0]["included_in_commit"])
        self.assertTrue(str(detail[0]["diff_digest"]).startswith("sha256:"))
        self.assertIn("整文件", detail[0]["note"])

    def test_each_path_carries_a_diff_digest(self):
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        for path in ("shared.py", "mine.py"):
            digest = self.evidence(draft, path)["diff_digest"]
            self.assertTrue(str(digest).startswith("sha256:"), digest)

    def test_summary_marks_the_shared_path(self):
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        facts = {"draft": draft["entries"],
                 "delivery_evidence": draft["delivery_evidence"],
                 "shared_paths": draft["shared_paths"],
                 "shared_paths_detail": draft["shared_paths_detail"]}
        text = "\n".join(tasks_mod.archive_draft_summary({"plan": {}, "knowledge": {},
                                                          "reviews": {}}, facts))
        self.assertIn("逐路径归属", text)
        self.assertIn("shared: t-b", text)
        self.assertIn("shared.py", text)
        self.assertIn("整文件影响", text)

    def test_excluded_path_leaves_the_commit_set(self):
        """人签排除对方路径后，提交集合不含它（排除是人的动作，机制只按提交面执行）。"""
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        entries = [item for item in draft["entries"] if item.get("choice") != "commit"]
        entries.append({"choice": "commit", "subject": ["mine.py"], "object_digest": "",
                        "source": "human:test", "at": "2026-12-11T00:00:00Z",
                        "reason": "只提交本任务路径"})
        self.assertEqual(tasks_mod._commit_subject_union(entries), {"mine.py"})


class NoOverlapEvidenceTest(_DraftCase):
    def test_evidence_still_reports_diff_and_preexisting(self):
        self.write_task("t-a", touch=["shared.py", "mine.py"], preexisting=["mine.py"])
        (self.root / "mine.py").write_text("pre-existing work\n", encoding="utf-8")
        (self.root / "shared.py").write_text("v2\n", encoding="utf-8")
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        self.assertEqual(draft["shared_paths"], [])
        shared = self.evidence(draft, "shared.py")
        self.assertTrue(str(shared["diff_digest"]).startswith("sha256:"))
        self.assertFalse(shared["preexisting"])
        self.assertFalse(shared["shared_path"])
        mine = self.evidence(draft, "mine.py")
        self.assertTrue(mine["preexisting"])
        self.assertFalse(mine["other_task_approved"])
        # 开工前已存在且内容未变的路径默认不进 commits（既有口径不变）
        self.assertEqual([item.get("subject") for item in draft["entries"]
                          if item.get("choice") == "commit"], [["shared.py"]])


class ApprovedButNotPendingTest(_DraftCase):
    def test_other_task_approved_without_pending_is_marked(self):
        """对方批准面覆盖、但对方没改过它：`other_task_approved` 真、`shared_path` 假。"""
        self.write_task("t-a", touch=["mine.py"])
        self.write_task("t-b", touch=["mine.py"], preexisting=["mine.py"], phase="execute")
        (self.root / "mine.py").write_text("v2 mine\n", encoding="utf-8")
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        item = self.evidence(draft, "mine.py")
        self.assertFalse(item["shared_path"])
        self.assertTrue(item["other_task_approved"])
        self.assertEqual(item["other_task_pending"], [])
        facts = {"draft": draft["entries"], "delivery_evidence": draft["delivery_evidence"]}
        text = "\n".join(tasks_mod.archive_draft_summary(
            {"plan": {}, "knowledge": {}, "reviews": {}}, facts))
        self.assertIn("对方触碰面覆盖（尚未改动）", text)


class OutOfSurfaceEvidenceTest(_DraftCase):
    def test_expanded_path_is_marked_out_of_scope(self):
        """扩面授权进来的路径在证据里标 `in_scope=false`（人看得出它不在原触碰面内）。"""
        from wflib import authorize

        self.write_task("t-a", touch=["mine.py"])
        task_dir = str(self.root / ".wf" / "tasks" / "t-a")
        authorize.record_authorization(task_dir, "expand",
                                      {"choice": "expand", "paths": ["shared.py"],
                                       "quote": "同意扩面", "by": "human:t",
                                       "at": "2026-12-11T00:00:00Z",
                                       "source": "user-declared"},
                                      root=str(self.root))
        (self.root / "shared.py").write_text("v2\n", encoding="utf-8")
        draft = tasks_mod._archive_draft(self.ctx(), "t-a")
        expanded = self.evidence(draft, "shared.py")
        self.assertFalse(expanded["in_scope"])
        self.assertTrue(str(expanded["diff_digest"]).startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
