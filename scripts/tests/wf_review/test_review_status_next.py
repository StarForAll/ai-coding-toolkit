"""review-status 的轮级 next_ 与槽位提示必须指向同一处置（2026-11-25 独立审查 M-4/M-5）。

两处真实分叉：
- M-4：混合基线 + 另一槽位有 done 待导入报告时，槽位说"处置见轮级 next_"，轮级 next_
  却只报"先 review-import"，通篇不提混合基线（A-3 要消的"同一页两句话"在该分支重现）。
- M-5：材料目录整体消失（材料在系统临时目录下）而报告已导入时，status 回落成
  "材料未齐，等 reviewer 产出"——一个永远等不到的出口；decide 侧其实按
  "round has none" 拒绝。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, review  # noqa: E402

ANCHOR = "sha256:" + "a" * 64
RESTORED = "sha256:" + "d" * 64
LIVE = "sha256:" + "b" * 64


class ReviewStatusNextTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.stage = self.root / "staging"
        self.task_dir = self.root / ".wf/tasks/t1"
        for agent in ("pi", "zcode"):
            path = self.task_dir / "review" / "round-1" / f"review-{agent}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("<!-- wf-review-agent:v1 status=done -->\n", encoding="utf-8")
        staged = self.stage / "round-1" / "review-dsh.md"
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text("<!-- wf-review-agent:v1 status=done -->\n", encoding="utf-8")
        self._write_task()

    def tearDown(self):
        self._tmp.cleanup()

    def _write_task(self):
        imported = [
            {"round": 1, "slot": "s1", "agent": "pi",
             "report_path": ".wf/tasks/t1/review/round-1/review-pi.md",
             "report_digest": records.file_digest(self.task_dir / "review/round-1/review-pi.md"),
             "anchor": {"check_anchor": ANCHOR},
             "materials": {"identity": RESTORED, "restored": True}},
            {"round": 1, "slot": "s2", "agent": "zcode",
             "report_path": ".wf/tasks/t1/review/round-1/review-zcode.md",
             "report_digest": records.file_digest(self.task_dir / "review/round-1/review-zcode.md"),
             "anchor": {"check_anchor": ANCHOR},
             "materials": {"identity": LIVE}},
        ]
        records.write_json(self.task_dir / "task.json", {
            "schema_version": 2, "id": "t1", "title": "t", "status": "in_progress", "phase": "check",
            "check": {"id": "c1", "result": "pass", "anchor": {"check_anchor": ANCHOR}},
            "plan": {"complexity": "complex"},
            "reviews": {
                "launches": [{"round": 1, "implementation_cli": "dsh",
                              "slots": [{"slot": "s1"}, {"slot": "s2"}, {"slot": "s3"}],
                              "anchor": {"check_anchor": ANCHOR}, "temp_paths": []}],
                "imported": imported, "dispositions": []}})

    def _write_current_materials(self):
        materials = self.stage / "round-1" / "materials"
        materials.mkdir(parents=True, exist_ok=True)
        for name, content in (("diff.patch", "x\n"), ("prd.md", "# prd\n"),
                              ("check.json", "{}\n"), ("status.json", "{}\n"),
                              ("tests.json", "{}\n")):
            records.atomic_write(materials / name, content)

    def _status(self, round_no=None):
        ctx = SimpleNamespace(root=str(self.root))
        argv = ["--task", "t1"] + (["--round", str(round_no)] if round_no else [])
        args = cli.Args(argv)
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review, "staging_root", lambda _ctx, _task: str(self.stage)):
            return cli.cmd_review_status(ctx, args)

    def test_older_round_is_reported_as_read_only(self):
        """2026-12-08 评审点 2：查询旧轮时，next 不能劝人重判（旧轮重判会被拒）。"""
        task = records.load_json(self.task_dir / "task.json")
        task["reviews"]["launches"].append(
            {"round": 2, "implementation_cli": "codex", "slots": [{"slot": "s1"}],
             "anchor": {"check_anchor": ANCHOR}, "temp_paths": []})
        task["reviews"]["rounds"] = [
            {"round": 1, "verdict": "pass", "check_id": "c1", "slots": ["s1", "s2"],
             "image": {"s1": "sha256:" + "1" * 64, "s2": "sha256:" + "2" * 64},
             "decided_at": "2026-12-08T00:00:00Z"},
            {"round": 2, "verdict": "pass", "check_id": "c1", "slots": ["s1"],
             "image": {"s1": "sha256:" + "1" * 64},
             "decided_at": "2026-12-08T01:00:00Z"}]
        task["reviews"]["result"] = {"verdict": "pass", "round": 2, "check_id": "c1",
                                     "imported": [{"slot": "s1",
                                                   "report_digest": "sha256:" + "1" * 64}]}
        records.write_json(self.task_dir / "task.json", task)
        result = self._status(1)
        next_ = result["next"]
        self.assertIn("结论只读", next_)
        self.assertIn("当前记录结论属于第 2 轮", next_)
        self.assertNotIn("同轮重判", next_)

    def test_undecided_older_round_points_to_the_latest_round(self):
        """未判定的旧轮同样不能被劝去判定（结论只属于最新一轮）。"""
        task = records.load_json(self.task_dir / "task.json")
        task["reviews"]["launches"].append(
            {"round": 2, "implementation_cli": "codex", "slots": [{"slot": "s1"}],
             "anchor": {"check_anchor": ANCHOR}, "temp_paths": []})
        records.write_json(self.task_dir / "task.json", task)
        next_ = self._status(1)["next"]
        self.assertIn("尚未判定", next_)
        self.assertIn("第 2 轮", next_)

    def test_fail_round_with_late_report_points_to_new_round(self):
        """2026-12-08 评审点 2：最新轮 fail 后补导入报告，状态页不能再说"同轮重判"。"""
        task = records.load_json(self.task_dir / "task.json")
        task["reviews"]["rounds"] = [
            {"round": 1, "verdict": "fail", "check_id": "c1",
             "slots": ["s1"], "image": {"s1": "sha256:" + "1" * 64},
             "decided_at": "2026-12-08T00:00:00Z"}]
        task["reviews"]["result"] = {"verdict": "fail", "round": 1, "check_id": "c1",
                                     "imported": [{"slot": "s1",
                                                   "report_digest": "sha256:" + "1" * 64}]}
        records.write_json(self.task_dir / "task.json", task)
        next_ = self._status(1)["next"]
        self.assertIn("证据集合已固定", next_)
        self.assertIn("开新一轮", next_)
        self.assertIn("--register-only", next_)
        self.assertNotIn("可在本轮用 --plan + --main-review", next_)   # 不再劝同轮重判

    def test_no_launch_points_to_review_launch(self):
        """尚未发起任何轮次时，"等 reviewer 产出"永远等不到：先 review-launch。"""
        task = records.load_json(self.task_dir / "task.json")
        task["reviews"] = {"launches": [], "imported": [], "dispositions": []}
        records.write_json(self.task_dir / "task.json", task)
        result = self._status()
        self.assertIn("review-launch", result["next"])
        self.assertNotIn("等 reviewer 产出", result["next"])

    def test_launched_round_without_reports_is_not_reported_as_unlaunched(self):
        """已发起但没有报告：不能让 AI 重复 launch，也不说"尚未发起"。"""
        task = records.load_json(self.task_dir / "task.json")
        task["reviews"]["launches"][0].pop("slots")
        task["reviews"]["imported"] = []
        records.write_json(self.task_dir / "task.json", task)
        (self.stage / "round-1" / "review-dsh.md").unlink()
        result = self._status()
        self.assertIn("本轮已发起，还没有报告", result["next"])
        self.assertNotIn("尚未发起审查", result["next"])

    def test_materials_presence_no_longer_changes_the_next_step(self):
        """R4（2026-12-12）：材料身份退役——材料在不在都不改变下一步，只按槽位与判定走。"""
        with_materials = self._status()["next"]
        (self.stage / "round-1" / "materials").mkdir(parents=True, exist_ok=True)
        self._write_current_materials()
        without_materials = self._status()["next"]
        self.assertEqual(with_materials, without_materials)
        self.assertNotIn("材料身份", with_materials)

    def test_decided_round_reports_verdict_even_if_materials_gone(self):
        """已判定轮优先：材料不在也不能把 AI 劝去"重新出材料/开新一轮"而不提已有结论。"""
        task = records.load_json(self.task_dir / "task.json")
        task["reviews"]["result"] = {"round": 1, "verdict": "pass",
                                     "anchor": {"check_anchor": ANCHOR}}
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "pass",
                                      "anchor": {"check_anchor": ANCHOR},
                                      "slots": [], "image": {}}]
        records.write_json(self.task_dir / "task.json", task)
        result = self._status()
        self.assertIn("已产生判定", result["next"])


if __name__ == "__main__":
    unittest.main()
