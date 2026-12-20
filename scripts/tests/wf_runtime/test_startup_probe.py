"""启动面的三项断言（2026-11-28）：

- §23：startup ⑩ 用 `exclude_scope`（不是旧 `exclude_id`）问 `wip_blockers`；
- §37：挂起复评事实作为**固定顺序之后**的投影项输出（`step=reassess`），且不占序位；
- §41：run 绑定的会话在无 task 时得到 `instances` 三探针项。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402


class StartupProbeTest(unittest.TestCase):
    def _ctx(self):
        root = tempfile.mkdtemp()
        (Path(root) / ".wf").mkdir(exist_ok=True)
        ctx = mock.Mock(root=root)
        ctx.key = lambda required=True: "s-k"
        return ctx

    def test_workspace_step_uses_exclude_scope_and_reassess_is_appended(self):
        ctx = self._ctx()
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute"}
        seen = {}

        def _blockers(root, **kwargs):
            seen.update(kwargs)
            return []

        with mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set",
                                  return_value={"waiting_tasks": [{"id": task["id"]}],
                                                "waiting": True, "unknown": [],
                                                "conditions": {}, "suspended_tasks": [],
                                                "reassessed": []}), \
                mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "approved_touch_paths", return_value=[]), \
                mock.patch("wflib.cli.wip_blockers", side_effect=_blockers):
            findings = tasks.startup_check(ctx, task)
        self.assertEqual(seen.get("exclude_scope"), {"kind": "task", "id": task["id"]},
                         "⑩ 必须按 exclude_scope 排除本任务")
        self.assertEqual(findings[-1].get("step"), "reassess", "复评投影必须在固定顺序之后")
        self.assertEqual(findings[-1].get("status"), "waiting")

    def test_run_binding_gets_instance_probe(self):
        ctx = self._ctx()
        run_id = "2026-" + "f" * 32
        with mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch("wflib.session.object_ref",
                           return_value={"object": {"kind": "run", "id": run_id}}), \
                mock.patch("wflib.runs.load_run",
                           return_value={"id": run_id, "terminal": None,
                                         "definition": {"digest": "sha256:x"},
                                         "cursor": {"task_id": None}}):
            findings = tasks.startup_check(ctx)
        steps = [item.get("step") for item in findings]
        self.assertIn("instances", steps)
        # ⑧⑨ 是无条件项（R27 F3 / R28 F2）：未绑定/ run 绑定会话也必须出现；
        # tempdir 没有 .wf/bin → assets 必须是 blocked（锚事实而不是锚措辞）。
        # ⑧ 现名 `lock`（锁标记 + 维护事实），不再读已退役的 writer state。
        self.assertIn("lock", steps)
        assets = [item for item in findings if item.get("step") == "assets"][0]
        self.assertEqual(assets.get("status"), "blocked")
        self.assertIn(".wf/bin/wf.py", assets.get("missing") or [])
        self.assertEqual([item for item in findings if item.get("step") == "instances"][0].get("status"),
                         "ok")

    def test_single_active_task_is_not_a_candidate_conflict(self):
        ctx = self._ctx()
        active = [("p1", {"id": "t1", "status": "in_progress"})]
        with mock.patch.object(tasks, "iter_tasks", return_value=active), \
                mock.patch.object(tasks.session_mod, "object_ref", return_value=None), \
                mock.patch.object(tasks, "_instance_startup_probe",
                                  return_value={"step": "instances", "status": "unknown"}), \
                mock.patch.object(ctx, "writer", return_value={"generation": 1, "state": "idle"}):
            findings = tasks.startup_check(ctx, None)
        cand = next(item for item in findings if item.get("step") == "candidates")
        self.assertEqual(cand["status"], "ok")
        self.assertEqual(cand.get("active"), ["t1"])

    def test_parallel_active_tasks_are_reported_not_blocked(self):
        """2026-12-04 人裁：多会话并行合法——多个在途任务只作事实投影，不再判非法组合。"""
        ctx = self._ctx()
        active = [("p1", {"id": "t1", "status": "in_progress"}),
                  ("p2", {"id": "t2", "status": "in_progress"})]
        with mock.patch.object(tasks, "iter_tasks", return_value=active), \
                mock.patch.object(tasks.session_mod, "object_ref", return_value=None), \
                mock.patch.object(tasks, "_instance_startup_probe",
                                  return_value={"step": "instances", "status": "unknown"}), \
                mock.patch.object(ctx, "writer", return_value={"generation": 1, "state": "idle"}):
            findings = tasks.startup_check(ctx, None)
        cand = next(item for item in findings if item.get("step") == "candidates")
        self.assertEqual(cand["status"], "ok")
        self.assertEqual(sorted(cand.get("active") or []), ["t1", "t2"])

    def test_bound_task_with_another_active_task_is_not_blocked(self):
        ctx = self._ctx()
        current = {"id": "2026-" + "b" * 32, "status": "in_progress", "phase": "execute"}
        other = ("p1", {"id": "t1", "status": "in_progress"})
        with mock.patch.object(tasks, "iter_tasks", return_value=[other]), \
                mock.patch.object(tasks.session_mod, "object_ref", return_value=None), \
                mock.patch.object(tasks, "_reassess_empty_set",
                                  return_value={"waiting_tasks": [], "waiting": False, "unknown": []}), \
                mock.patch.object(tasks.dependency_blockers, "__call__", return_value=[]), \
                mock.patch.object(ctx, "writer", return_value={"generation": 1, "state": "idle"}):
            findings = tasks.startup_check(ctx, current)
        cand = next(item for item in findings if item.get("step") == "candidates")
        self.assertEqual(cand["status"], "ok")

    def test_archived_bound_task_with_one_active_is_not_a_conflict(self):
        ctx = self._ctx()
        archived = {"id": "2026-" + "c" * 32, "status": "archived", "phase": "finish",
                    "terminal": "normal"}
        active = ("p1", {"id": "t1", "status": "in_progress"})
        with mock.patch.object(tasks, "iter_tasks", return_value=[active]), \
                mock.patch.object(tasks.session_mod, "object_ref", return_value=None), \
                mock.patch.object(tasks.dependency_blockers, "__call__", return_value=[]), \
                mock.patch.object(ctx, "writer", return_value={"generation": 1, "state": "idle"}):
            findings = tasks.startup_check(ctx, archived)
        cand = next(item for item in findings if item.get("step") == "candidates")
        self.assertEqual(cand["status"], "ok")

    def test_unrelated_retained_wip_is_peer_fact_not_workspace_blocked(self):
        """旁系保留 WIP 与当前任务触碰面不相交 → peer_wip，不得报 workspace=blocked。"""
        ctx = self._ctx()
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute",
                "plan": {"touch_paths": ["docs/**"]},
                "entry_snapshot": {"touch_paths": ["docs/**"]}}
        foreign = [{"task": "2026-" + "b" * 32, "paths": ["src/calc.py"],
                    "pending": [], "registered": True}]
        with mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set", return_value={}), \
                mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch("wflib.cli.wip_blockers", return_value=foreign):
            findings = tasks.startup_check(ctx, task)
        workspace = next(item for item in findings if item.get("step") == "workspace")
        self.assertEqual(workspace["status"], "ok")
        self.assertEqual(workspace["blocking"], [])
        self.assertEqual([item["paths"] for item in workspace.get("peer_wip") or []],
                         [["src/calc.py"]])
        self.assertTrue(workspace["peer_wip"][0].get("peer_wip"))

    def test_intersecting_retained_wip_stays_blocked(self):
        """与当前任务触碰面相交的保留 WIP 保持明确 blocked 语义。"""
        ctx = self._ctx()
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute",
                "plan": {"touch_paths": ["src/**"]},
                "entry_snapshot": {"touch_paths": ["src/**"]}}
        foreign = [{"task": "2026-" + "b" * 32, "paths": ["src/calc.py"],
                    "pending": [], "registered": True}]
        with mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set", return_value={}), \
                mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch("wflib.cli.wip_blockers", return_value=foreign):
            findings = tasks.startup_check(ctx, task)
        workspace = next(item for item in findings if item.get("step") == "workspace")
        self.assertEqual(workspace["status"], "blocked")
        self.assertEqual([item["paths"] for item in workspace["blocking"]],
                         [["src/calc.py"]])
        self.assertIn("next", workspace)

    def test_unregistered_peer_wip_intersecting_is_still_peer_fact(self):
        """未登记的同伴在途交付保持既有语义：即使相交也只作 peer_wip，不阻断本任务。"""
        ctx = self._ctx()
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute",
                "plan": {"touch_paths": ["src/**"]},
                "entry_snapshot": {"touch_paths": ["src/**"]}}
        foreign = [{"task": "2026-" + "b" * 32, "paths": ["src/calc.py"],
                    "pending": [], "registered": False}]
        with mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set", return_value={}), \
                mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch("wflib.cli.wip_blockers", return_value=foreign):
            findings = tasks.startup_check(ctx, task)
        workspace = next(item for item in findings if item.get("step") == "workspace")
        self.assertEqual(workspace["status"], "ok")
        self.assertEqual(workspace["blocking"], [])
        self.assertEqual([item["paths"] for item in workspace.get("peer_wip") or []],
                         [["src/calc.py"]])

    def test_literal_touch_path_with_brackets_does_not_match_peer_wip(self):
        """触碰面是真实字面路径（含 `[id]`）时按 match_repo 判定，不把同形路径算相交。"""
        ctx = self._ctx()
        literal = "app/items/[id]/page.tsx"
        target = Path(ctx.root, literal)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x\n", encoding="utf-8")
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute",
                "plan": {"touch_paths": [literal]},
                "entry_snapshot": {"touch_paths": [literal]}}
        foreign = [{"task": "2026-" + "b" * 32, "paths": ["app/items/i/page.tsx"],
                    "pending": [], "registered": True}]
        with mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set", return_value={}), \
                mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch("wflib.cli.wip_blockers", return_value=foreign):
            findings = tasks.startup_check(ctx, task)
        workspace = next(item for item in findings if item.get("step") == "workspace")
        self.assertEqual(workspace["status"], "ok")
        self.assertEqual(workspace["blocking"], [])
        self.assertEqual([item["paths"] for item in workspace.get("peer_wip") or []],
                         [["app/items/i/page.tsx"]])

    def test_scope_error_fails_closed_for_registered_wip(self):
        """当前触碰面读不出时，登记保留 WIP 保守按相交处理并给出 scope_error 事实。"""
        ctx = self._ctx()
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute"}
        foreign = [{"task": "2026-" + "b" * 32, "paths": ["src/calc.py"],
                    "pending": [], "registered": True}]
        with mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set", return_value={}), \
                mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch.object(tasks, "approved_touch_paths",
                                  side_effect=tasks.TaskError("WF_RECORD_INVALID",
                                                              {"reason": "bad snapshot"})), \
                mock.patch("wflib.cli.wip_blockers", return_value=foreign):
            findings = tasks.startup_check(ctx, task)
        workspace = next(item for item in findings if item.get("step") == "workspace")
        self.assertEqual(workspace["status"], "blocked")
        self.assertIn("scope_error", workspace)
        self.assertEqual([item["paths"] for item in workspace["blocking"]],
                         [["src/calc.py"]])

    def test_registered_pending_without_paths_remains_blocking(self):
        """登记项只有 disposition.pending、没有可过滤路径时仍保守进入 blocking。"""
        ctx = self._ctx()
        task = {"id": "2026-" + "a" * 32, "status": "in_progress", "phase": "execute",
                "plan": {"touch_paths": ["docs/**"]},
                "entry_snapshot": {"touch_paths": ["docs/**"]}}
        foreign = [{"task": "2026-" + "b" * 32, "paths": [],
                    "pending": [{"reason": "去向未落实"}], "registered": True}]
        with mock.patch.object(tasks, "dependency_blockers", return_value=[]), \
                mock.patch.object(tasks, "_reassess_empty_set", return_value={}), \
                mock.patch.object(tasks, "iter_tasks", return_value=[]), \
                mock.patch("wflib.cli.wip_blockers", return_value=foreign):
            findings = tasks.startup_check(ctx, task)
        workspace = next(item for item in findings if item.get("step") == "workspace")
        self.assertEqual(workspace["status"], "blocked")
        self.assertEqual(workspace["blocking"][0].get("pending"),
                         [{"reason": "去向未落实"}])


if __name__ == "__main__":
    unittest.main()
