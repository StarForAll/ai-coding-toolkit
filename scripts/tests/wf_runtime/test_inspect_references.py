"""巡检的归档引用与策展引用统计（机制稿 §8.5、§8.4）。

历史状态：`_dangling_archive_refs` 把 `run_id`/`independent_resume`（以及并不存在于
任务记录里的 `instance_id`）一律归为 unknown，固定输出「第二轮才有实例表」——运行时
早就能加载实例记录，于是**有效引用和悬空引用得到同一结论**，`archive_references` 永远
不能 passed（审计 F13）。`spec.curation_stats` 有实现但没有巡检消费点（审计 F6）。

现在的形状：
- 同一次遍历建立 task/run/binding 视图（`_reference_view`）；任务的 `run_id` 与
  `independent_resume.termination_action`、历史绑定的 `object` 都按已落盘记录核对；
- 「读不出」进 unknown，只有视图完整且确实找不到才判 dangling；
- 策展引用统计按任务去重、历史已解除仍计入，读不出的记录让统计如实标为不完整。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, spec as spec_mod, tasks as tasks_mod  # noqa: E402

TASK_ID = "2026-" + "a" * 32
OTHER_TASK_ID = "2026-" + "b" * 32
RUN_ID = "run-aaaa"
ACTION_ID = "act-terminate-1"


def _write(root, rel, payload):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    records.write_json(path, payload)
    return path


def _task_record(task_id, **extra):
    base = {"schema_version": 1, "id": task_id, "status": "in_progress",
            "phase": "execute", "title": "t", "curation": []}
    base.update(extra)
    return base


def _run_record(run_id=RUN_ID, *, terminal="abnormal", action_id=ACTION_ID, **extra):
    base = {"schema_version": 1, "id": run_id, "terminal": terminal,
            "action": {"id": action_id, "state": "done"},
            "task_map": {}, "step_results": {}, "definition": {}}
    base.update(extra)
    return base


class ReferenceViewCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-refs-")

    def view(self):
        return tasks_mod._reference_view(self.root)

    def summary(self):
        view = self.view()
        return tasks_mod._archive_reference_summary(self.root, view["tasks"], view), view


class InstanceMappingTest(ReferenceViewCase):
    """实例映射是双向的：任务的 run_id 与实例的 task_map/sequence_changes 都要核。"""

    def test_task_map_to_missing_task_is_dangling(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json", _task_record(TASK_ID))
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               _run_record(task_map={"s1": {"task_id": OTHER_TASK_ID,
                                            "predecessors": [], "superseded_ids": []}}))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual([(item["field"], item["ref"]) for item in report["dangling"]],
                         [("task_map.task_id", OTHER_TASK_ID)])

    def test_task_map_to_existing_task_passes(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json", _task_record(TASK_ID))
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               _run_record(task_map={"s1": {"task_id": TASK_ID, "predecessors": [],
                                            "superseded_ids": []}}))
        report, _view = self.summary()
        self.assertEqual(report["status"], "passed")

    def test_sequence_change_to_missing_task_is_dangling(self):
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               _run_record(sequence_changes=[{"kind": "rework", "step_id": "s1",
                                              "source_task": TASK_ID,
                                              "task_id": OTHER_TASK_ID,
                                              "resume_task": None}]))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual([(item["field"], item["ref"]) for item in report["dangling"]],
                         [("sequence_changes.source_task", TASK_ID),
                          ("sequence_changes.task_id", OTHER_TASK_ID)])

    def test_cursor_to_missing_task_is_dangling(self):
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               _run_record(cursor={"step_id": "s1", "task_id": OTHER_TASK_ID}))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual([(item["field"], item["ref"]) for item in report["dangling"]],
                         [("cursor.task_id", OTHER_TASK_ID)])

    def test_unparsable_mapping_is_unknown_not_passed(self):
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               _run_record(task_map=["not", "a", "map"]))
        report, _view = self.summary()
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any(item.get("field") == "task_map" for item in report["unknown"]))


class InstanceReferenceTest(ReferenceViewCase):
    def test_verifiable_run_reference_is_not_unknown(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, run_id=RUN_ID))
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json", _run_record())
        report, _view = self.summary()
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["dangling"], [])
        self.assertEqual(report["unknown"], [], "有效引用不应再被报成不可核实")

    def test_dangling_run_reference_is_named(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, run_id="run-missing"))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual([(item["field"], item["ref"]) for item in report["dangling"]],
                         [("run_id", "run-missing")])

    def test_independent_resume_checks_the_termination_action(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, run_id=RUN_ID,
                            independent_resume={"decision": {"choice": "保留"},
                                                "termination_action": ACTION_ID}))
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json", _run_record())
        report, _view = self.summary()
        self.assertEqual(report["status"], "passed")

    def test_independent_resume_with_unknown_action_is_dangling(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID,
                            independent_resume={"decision": {"choice": "保留"},
                                                "termination_action": "act-other"}))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual([(item["field"], item["ref"]) for item in report["dangling"]],
                         [("independent_resume", "act-other")])

    def test_independent_resume_requires_decision_and_action(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, independent_resume={"decision": None,
                                                         "termination_action": None}))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertIn("lacks decision/termination_action",
                      report["dangling"][0]["reason"])

    def test_termination_action_on_a_live_run_is_a_conflict(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, run_id=RUN_ID,
                            independent_resume={"decision": {"choice": "保留"},
                                                "termination_action": ACTION_ID}))
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               _run_record(terminal=None))
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertIn("without terminal", report["dangling"][0]["reason"])

    def test_run_record_without_id_is_unknown_but_still_locatable(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, run_id="run-file"))
        _write(self.root, ".wf/workflow-runs/run-file.json", {"terminal": "abnormal"})
        report, _view = self.summary()
        self.assertEqual(report["dangling"], [], "文件名仍是定位事实")
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any(item.get("area") == "runs" for item in report["unknown"]))

    def test_run_id_filename_mismatch_is_unknown_but_locatable(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, run_id="run-file"))
        _write(self.root, ".wf/workflow-runs/run-file.json",
               {"id": "run-other", "terminal": None, "action": {"id": "act-1"},
                "task_map": {}})
        report, _view = self.summary()
        self.assertEqual(report["dangling"], [], "按文件名仍可定位到实例记录")
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any("does not match its filename" in item["reason"]
                            for item in report["unknown"]))

    def test_broken_task_directory_makes_the_view_incomplete(self):
        broken = os.path.join(self.root, ".wf", "tasks", "2026-" + "d" * 32, "left")
        os.makedirs(broken)
        with open(os.path.join(broken, "x"), "w", encoding="utf-8") as handle:
            handle.write("x")
        report, _view = self.summary()
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any(item.get("area") == "tasks" for item in report["unknown"]))

    def test_unreadable_run_record_is_unknown_not_dangling(self):
        task = f".wf/tasks/{TASK_ID}-t/task.json"
        _write(self.root, task, _task_record(TASK_ID, run_id="run-broken"))
        broken = os.path.join(self.root, ".wf/workflow-runs", "run-broken.json")
        os.makedirs(os.path.dirname(broken), exist_ok=True)
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        report, _view = self.summary()
        self.assertEqual(report["dangling"], [], "读不出的记录不能当成「不存在」")
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any(item.get("field") == "run_id" for item in report["unknown"]))
        self.assertTrue(any(item.get("area") == "runs" for item in report["unknown"]))


class BindingReferenceTest(ReferenceViewCase):
    def test_binding_to_existing_task_passes(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json", _task_record(TASK_ID))
        _write(self.root, ".wf/session-bindings/sess-a.json",
               {"schema_version": 1, "instance_id": "session-local",
                "object": {"kind": "task", "id": TASK_ID}})
        report, _view = self.summary()
        self.assertEqual(report["status"], "passed",
                         "instance_id 是会话本地标识，不是被引用对象")

    def test_binding_to_missing_run_is_dangling(self):
        _write(self.root, ".wf/session-bindings/sess-a.json",
               {"schema_version": 1, "object": {"kind": "run", "id": "run-gone"}})
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["dangling"][0]["path"], ".wf/session-bindings/sess-a.json")

    def test_unreadable_binding_is_unknown(self):
        directory = os.path.join(self.root, ".wf/session-bindings")
        os.makedirs(directory)
        with open(os.path.join(directory, "sess-broken.json"), "w", encoding="utf-8") as handle:
            handle.write("[]")
        report, _view = self.summary()
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any(item.get("area") == "bindings" for item in report["unknown"]))

    def test_history_binding_is_scanned(self):
        _write(self.root, ".wf/session-bindings/history/sess-a-2026.json",
               {"schema_version": 1, "object": {"kind": "run", "id": "run-gone"}})
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["dangling"][0]["path"],
                         ".wf/session-bindings/history/sess-a-2026.json")

    def test_binding_object_that_is_not_an_object_is_reported(self):
        _write(self.root, ".wf/session-bindings/sess-a.json",
               {"schema_version": 1, "object": ["run", "x"]})
        report, _view = self.summary()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["dangling"][0]["reason"],
                         "binding object is not an object")


class BadRecordTest(ReferenceViewCase):
    """损坏记录按 unknown 报告，不抛内部错误、也不折成零引用。"""

    def test_null_task_record_is_unreadable(self):
        path = os.path.join(self.root, ".wf", "tasks", f"{TASK_ID}-null", "task.json")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("null")
        view = self.view()
        self.assertEqual(view["tasks"], [])
        self.assertTrue(any("not an object" in item["reason"]
                            for item in view["unreadable"]["tasks"]))
        report, _view = self.summary()
        self.assertEqual(report["status"], "unknown")
        _active, archived = tasks_mod._task_dirs(self.root)
        summary = tasks_mod._governance_summary(self.root, view["tasks"], archived, view=view)
        self.assertFalse(summary["curation_references"]["statistic_complete"],
                         "读不出的记录不能被当成零引用")

    def test_non_string_reference_is_unknown_not_a_crash(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, prerequisites=[{"bad": "ref"}]))
        report, _view = self.summary()
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any("not a non-empty string" in item["reason"]
                            for item in report["unknown"]))

    def test_run_action_that_is_not_an_object_is_unknown(self):
        _write(self.root, f".wf/workflow-runs/{RUN_ID}.json",
               {"id": RUN_ID, "terminal": None, "action": ["bad"], "task_map": {}})
        report, _view = self.summary()
        self.assertEqual(report["status"], "unknown")
        self.assertTrue(any(item.get("field") == "action" for item in report["unknown"]))


class CurationReferenceStatsTest(ReferenceViewCase):
    def test_counts_active_and_archived_and_keeps_released_entries(self):
        released_entry = {"path": ".wf/spec/rules/a.md", "digest": "sha256:" + "1" * 64,
                          "purpose": "x",
                          "released": {"decision": {"choice": "解除"}, "old_path": "a"}}
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, curation=[{"path": ".wf/spec/rules/a.md"},
                                               released_entry]))
        archived = os.path.join(self.root, ".wf/tasks/archive/2026-12", f"{OTHER_TASK_ID}-old")
        os.makedirs(archived)
        records.write_json(os.path.join(archived, "task.json"),
                           _task_record(OTHER_TASK_ID, status="archived", terminal="normal",
                                        archived_at="2026-12-01T00:00:00.000000Z",
                                        curation=[released_entry]))
        stats = spec_mod.curation_stats(self.root)
        self.assertEqual(stats["counts"], {".wf/spec/rules/a.md": 2},
                         "按任务去重，已解除的选用仍计入该次任务")
        self.assertEqual(stats["tasks"], 2)
        self.assertEqual(stats["problems"], [])

    def test_unparsable_curation_is_reported_not_counted(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, curation=[{"purpose": "no path"}]))
        stats = spec_mod.curation_stats(self.root)
        self.assertEqual(stats["counts"], {})
        self.assertTrue(stats["problems"], "未知不当零")

    def test_governance_emits_the_named_statistic(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, curation=[{"path": ".wf/spec/rules/a.md"}]))
        view = self.view()
        _active, archived = tasks_mod._task_dirs(self.root)
        summary = tasks_mod._governance_summary(self.root, view["tasks"], archived, view=view)
        self.assertIn("curation_references", summary)
        self.assertEqual(summary["curation_references"]["counts"],
                         {".wf/spec/rules/a.md": 1})
        self.assertTrue(summary["curation_references"]["statistic_complete"])

    def test_governance_builds_the_view_when_the_caller_omits_it(self):
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json",
               _task_record(TASK_ID, curation=[{"path": ".wf/spec/rules/a.md"}]))
        _active, archived = tasks_mod._task_dirs(self.root)
        summary = tasks_mod._governance_summary(
            self.root, list(tasks_mod.iter_tasks(self.root)), archived)
        self.assertEqual(summary["curation_references"]["counts"],
                         {".wf/spec/rules/a.md": 1})
        self.assertEqual(summary["archive_references"]["status"], "passed")

    def test_missing_curation_field_is_unknown_not_zero(self):
        record = _task_record(TASK_ID)
        record.pop("curation")
        _write(self.root, f".wf/tasks/{TASK_ID}-t/task.json", record)
        stats = spec_mod.curation_stats(self.root)
        self.assertEqual(stats["counts"], {})
        self.assertEqual([item["reason"] for item in stats["problems"]],
                         ["curation list missing or unparsable"])

    def test_unreadable_task_record_marks_the_statistic_incomplete(self):
        directory = os.path.join(self.root, ".wf", "tasks", f"{TASK_ID}-broken")
        os.makedirs(directory)
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            handle.write("{broken")
        view = self.view()
        _active, archived = tasks_mod._task_dirs(self.root)
        summary = tasks_mod._governance_summary(self.root, view["tasks"], archived, view=view)
        statistic = summary["curation_references"]
        self.assertFalse(statistic["statistic_complete"])
        self.assertTrue(any(item.get("path", "").endswith(f"{TASK_ID}-broken")
                            for item in statistic["unknown"]))


if __name__ == "__main__":
    unittest.main()
