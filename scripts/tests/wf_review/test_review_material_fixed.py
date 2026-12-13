"""P1-1/P1-2（2026-11-24；2026-12-12 阶段 B R4 重写）：review-context 的授权范围与材料物化。

防的失败（dogfood 首次实测 + 独立审查 N1/N2/N3）：
- 续写分支 facts 缺 submitted_scope/readable_scope/exclusions/anchor——上下文压缩后
  reviewer 恰在需要重读授权边界时拿不到它；
- facts.materials.request 指向从未写入的位置（round_dir 根，实际写在 slot_dir）；
- 旧轮的调用文本（人可能还在用）在旧轮被取代后仍能取材料/建草稿。

2026-12-12（R4）：材料身份子系统整体退役——不再有 `materials-manifest.json`、五态身份、
`--restore` 的材料身份语义。材料是**纯派生数据**：首次按当前 Check 物化（staging 原子发布），
同一锚点的续写复用已有材料；锚点是唯一新鲜度门禁。因此本文件只保留"授权事实 + 物化行为 + 旧轮拦截"，
身份/漂移/采纳类用例随机制一并删除。
"""

import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, review  # noqa: E402

ANCHOR = "sha256:" + "c" * 64
COVERED = ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"]


def _complete_materials(diff_text):
    """staging 写出一套完整材料（与 `write_materials` 的真实产物同形）。"""
    def _write(*args, **kwargs):
        staging = Path(args[4])
        records.atomic_write(staging / "diff.patch", diff_text)
        records.atomic_write(staging / "prd.md", "# prd\n")
        records.write_json(staging / "check.json", {"check": {"id": "c1"}})
        records.write_json(staging / "status.json", {"problems": []})
        records.write_json(staging / "tests.json", {"commands": []})
        return {}
    return _write


class MaterialFixedTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_id = "t1-" + uuid.uuid4().hex[:8]
        self.task_dir = self.root / ".wf" / "tasks" / self.task_id
        self.task_dir.mkdir(parents=True)
        self.task = {"id": self.task_id, "title": "t", "status": "in_progress", "phase": "check",
                     "revision": 1, "check": {"id": "c1", "result": "pass",
                                              "anchor": {"check_anchor": ANCHOR}},
                     "reviews": {"launches": [{"round": 1, "implementation_cli": "dsh",
                                               "slots": [{"slot": "s1"}, {"slot": "s2"}],
                                               "anchor": {"check_id": "c1", "check_anchor": ANCHOR},
                                               "submitted_scope": {"diff": {"paths": ["pkg/a.py"]}},
                                               "readable_scope": {"business_code": ["**"]},
                                               "exclusions": list(COVERED),
                                               "temp_paths": []}],
                                 "imported": []}}
        records.write_json(self.task_dir / "task.json", self.task)

    def tearDown(self):
        self._tmp.cleanup()

    def _ctx(self):
        return SimpleNamespace(root=str(self.root))

    def _delivery(self):
        return {"paths": ["pkg/a.py"],
                "buckets": {"e": ["pkg/a.py"], "f": [], "covered_f": [], "uncovered_f": []}}

    def _materials_dir(self):
        return Path(review.round_dir(self._ctx(), self.task_id, 1)) / "materials"

    def _stage_request_files(self):
        """R12（2026-12-12）：不声明槽位时 request.json 只写本轮公共目录——夹具同型。"""
        path = Path(review.round_dir(self._ctx(), self.task_id, 1)) / "request.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        records.write_json(path, {"task-id": self.task_id, "round": 1})

    def test_resume_reuses_materials_for_the_same_check(self):
        """材料是纯派生数据：同一锚点的续写复用已有材料，锚点变化才重出。"""
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials",
                                  side_effect=_complete_materials("first\n")) as wm:
            review.context(self._ctx(), self.task, 1, as_value="pi")
        self.assertEqual(wm.call_count, 1)
        self.assertEqual((self._materials_dir() / "diff.patch").read_text(encoding="utf-8"),
                         "first\n")
        # 不再写材料身份/manifest。
        self.assertFalse((self._materials_dir() / "materials-manifest.json").exists())
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials",
                                  side_effect=_complete_materials("second\n")) as wm:
            second = review.context(self._ctx(), self.task, 1, as_value="pi")
        self.assertEqual(wm.call_count, 0, "同一锚点续写不重出材料")
        self.assertEqual((self._materials_dir() / "diff.patch").read_text(encoding="utf-8"),
                         "first\n")
        self.assertNotIn("materials_check", second["facts"])

    def test_failed_material_build_is_retried(self):
        calls = {"n": 0}

        def _flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("write failed")
            return _complete_materials("ok\n")(*args, **kwargs)

        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials", side_effect=_flaky):
            with self.assertRaises(OSError):
                review.context(self._ctx(), self.task, 1, as_value="pi")
            self.assertFalse(self._materials_dir().exists())
            review.context(self._ctx(), self.task, 1, as_value="pi")
        self.assertEqual(calls["n"], 2)
        self.assertEqual((self._materials_dir() / "diff.patch").read_text(encoding="utf-8"), "ok\n")

    def test_second_reviewer_reuses_round_materials(self):
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials",
                                  side_effect=_complete_materials("first\n")) as wm:
            first = review.context(self._ctx(), self.task, 1, as_value="pi")
            second = review.context(self._ctx(), self.task, 1, as_value="zcode")
        self.assertEqual(wm.call_count, 1)
        self.assertNotEqual(first["facts"]["report_path"], second["facts"]["report_path"])
        self.assertEqual((self._materials_dir() / "diff.patch").read_text(encoding="utf-8"),
                         "first\n")

    def test_reset_clears_an_in_progress_report_before_resume(self):
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials",
                                  side_effect=_complete_materials("first\n")):
            first = review.context(self._ctx(), self.task, 1, as_value="pi")
            target = first["facts"]["report_path"]
            self.assertTrue(os.path.isfile(target))
            cleared = review.context(self._ctx(), self.task, 1, as_value="pi", reset=True)
        self.assertTrue(cleared["facts"]["cleared"])
        self.assertFalse(os.path.exists(target))

    def test_resume_facts_carry_launch_scope_and_real_request_path(self):
        self._stage_request_files()
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials", return_value={}):
            first = review.context(self._ctx(), self.task, 1, as_value="pi")
            second = review.context(self._ctx(), self.task, 1, as_value="pi")
        for facts in (first["facts"], second["facts"]):
            # 首次与续写共用同一授权事实来源（launch 记录）——N2。
            self.assertEqual(facts["submitted_scope"], {"diff": {"paths": ["pkg/a.py"]}})
            self.assertEqual(facts["readable_scope"], {"business_code": ["**"]})
            self.assertIn(".env", facts["exclusions"])
            self.assertEqual(facts["anchor"], {"check_id": "c1", "check_anchor": ANCHOR})
            # request 路径指向本轮公共目录且文件存在——N1（R12：不再有逐槽位副本）。
            self.assertTrue(os.path.isfile(facts["materials"]["request"]),
                            facts["materials"]["request"])
            self.assertIn(os.sep + "round-1" + os.sep, facts["materials"]["request"])
            self.assertNotIn("request_slots", facts["materials"])

    def test_request_path_is_the_round_level_file(self):
        """R12（2026-12-12）：槽位声明退役后，授权请求原件只有本轮公共目录这一份。"""
        self._stage_request_files()
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review.scope_mod, "delivery_set",
                                  return_value=self._delivery()), \
                mock.patch.object(review, "write_materials", return_value={}):
            result = review.context(self._ctx(), self.task, 1, as_value="pi")
        expected = Path(review.round_dir(self._ctx(), self.task_id, 1)) / "request.json"
        self.assertEqual(Path(result["facts"]["materials"]["request"]), expected)

    def test_superseded_round_cannot_take_materials(self):
        """2026-12-08：旧轮的调用文本（人可能还在用）不能再取材料/建草稿——报告判不了。

        显式导入已完成报告仍可留档，但"继续写报告"要在物化材料与建占位**之前**拦下。
        """
        self.task["reviews"]["launches"].append(
            {"round": 2, "implementation_cli": "dsh", "slots": [{"slot": "s1"}],
             "anchor": {"check_id": "c1", "check_anchor": ANCHOR}, "temp_paths": []})
        self.task["reviews"]["last_round"] = 2
        records.write_json(self.task_dir / "task.json", self.task)
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review, "write_materials",
                                  return_value={"material_paths": 1}) as wm:
            with self.assertRaises(review.ReviewError) as caught:
                review.context(self._ctx(), self.task, 1, as_value="pi")
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        facts = caught.exception.facts
        self.assertEqual(facts["round"], 1)
        self.assertEqual(facts["latest_round"], 2)
        self.assertTrue(any("review-import" in text for text in facts["exits"]))
        self.assertEqual(wm.call_count, 0)          # 没有物化材料
        self.assertFalse(self._materials_dir().exists())


if __name__ == "__main__":
    unittest.main()
