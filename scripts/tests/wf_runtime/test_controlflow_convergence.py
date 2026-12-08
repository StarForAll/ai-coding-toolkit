"""Control-flow convergence: creation identity isolation, spec receipt key, dead-step cleanup."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, review, runs, session, spec, tasks  # noqa: E402


class CreationIsolationTest(unittest.TestCase):
    def test_creation_steps_have_no_bind(self):
        self.assertEqual(tasks.CREATION_STEPS, ("create_dir", "write_record"))
        self.assertFalse(hasattr(tasks, "_new_binding"))

    def test_run_create_steps_have_no_bind(self):
        self.assertEqual(runs.RUN_STEPS, ("write_snapshot", "write_run"))
        self.assertFalse(runs._run_step_done(SimpleNamespace(root="/tmp"), {"run": "r1"}, "bind"))

    def test_task_creation_field_is_owned(self):
        self.assertIn("creation", tasks.TASK_OWNED_FIELDS)

    def test_pending_create_intent_is_key_isolated(self):
        with tempfile.TemporaryDirectory() as root:
            action_a = {"kind": "task.create", "state": "applying", "id": "a"}
            action_b = {"kind": "task.create", "state": "applying", "id": "b"}
            session.update_runtime(root, "task-create:aaa", pending_action=action_a)
            session.update_runtime(root, "task-create:bbb", pending_action=action_b)
            ctx = SimpleNamespace(root=root)
            self.assertEqual(tasks._pending_create_intent(ctx, "task-create:aaa")["id"], "a")
            self.assertEqual(tasks._pending_create_intent(ctx, "task-create:bbb")["id"], "b")
            self.assertIsNone(tasks._pending_create_intent(ctx, "task-create:ccc"))
            self.assertFalse((Path(root) / ".wf" / ".runtime" / "sessions" / "project.json").exists())


class SpecReceiptTest(unittest.TestCase):
    def test_record_read_without_key_does_not_write_none_file(self):
        with tempfile.TemporaryDirectory() as root:
            result = spec.record_read(root, None, ".wf/spec/x.md", complete=True,
                                      deliver_codepoints=1, budget=10,
                                      digest="sha256:" + "0" * 64)
            self.assertFalse(result["written"])
            self.assertEqual(result["reason"], "no task key")
            self.assertFalse((Path(root) / ".wf" / ".runtime" / "spec-reads").exists())


class ArchiveSummaryTest(unittest.TestCase):
    def test_summary_renders_existing_facts(self):
        task = {"check": {"id": "c1", "result": "pass",
                          "anchor": {"check_anchor": "sha256:" + "1" * 64}},
                "plan": {"complexity": "light", "tdd": False},
                "reviews": {"result": {"verdict": "pass", "round": 2}},
                "knowledge": {"decision": "no-update"}}
        facts = {"draft": [{}, {}], "preexisting_in_scope": ["a.py"],
                 "verification_inputs": {"missing": ["fixture.json"]},
                 "irreversible": {"missing_authorizations": [{"action": "delete"}],
                                  "review_advisory": {"items": [{"kind": "single_reviewer"}],
                                                      "note": "n"}},
                 "missing_gates": [{"id": "task.knowledge-disposed"}]}
        facts["draft"] = [
            {"choice": "finish", "subject": "已了解结果"},
            {"choice": "commit", "subject": ["src/a.py", "tests/test_a.py"]},
        ]
        lines = tasks.archive_draft_summary(task, facts)
        text = "\n".join(lines)
        self.assertIn("Check: c1 pass", text)
        self.assertIn("待签决定: 2 条（提交 2 条路径）", text)
        self.assertIn("提交: src/a.py", text)
        self.assertIn("K6 缺确认: delete", text)
        self.assertIn("归档前缺项: task.knowledge-disposed", text)
        self.assertIn("审查独立性提示: single_reviewer", text)

    def test_declared_inputs_are_checked_at_execution(self):
        import tempfile
        from types import SimpleNamespace as _NS
        from wflib import check
        with tempfile.TemporaryDirectory() as root:
            ctx = _NS(root=root)
            v = {"id": "v1", "input_refs": [{"from": "project", "path": "fixtures/missing.json"}]}
            problems = check.declared_input_problems(ctx, v)
            self.assertTrue(any("missing" in item["reason"] for item in problems))
            Path(root, "fixtures").mkdir()
            Path(root, "fixtures", "ok.json").write_text("{}", encoding="utf-8")
            v["input_refs"] = [{"from": "project", "path": "fixtures/ok.json"}]
            self.assertEqual(check.declared_input_problems(ctx, v), [])

    def test_commit_grant_covers_repo_rule(self):
        import tempfile
        from wflib import authorize
        with tempfile.TemporaryDirectory() as root:
            ctx = SimpleNamespace(root=root)
            task = {"commit_grants": [{"choice": "commit_grant",
                                       "subject": ["pyproject.toml"]}]}
            self.assertEqual(authorize.repo_rule_paths(ctx, ["pyproject.toml"],
                                                       granted=["pyproject.toml"]), [])
            self.assertEqual(authorize.repo_rule_paths(ctx, ["pyproject.toml"]),
                             ["pyproject.toml"])
            self.assertEqual(authorize.repo_rule_paths(ctx, ["uv.lock"],
                                                       granted=["pyproject.toml"]), ["uv.lock"])

    def test_k6_delete_covers_only_record_paths(self):
        import tempfile, subprocess
        with tempfile.TemporaryDirectory() as root:
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            Path(root, "src.py").write_text("x", encoding="utf-8")
            Path(root, ".wf").mkdir()
            Path(root, ".wf", "record.md").write_text("x", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                            "commit", "-qm", "init"], cwd=root, check=True)
            Path(root, "src.py").unlink()
            Path(root, ".wf", "record.md").unlink()
            self.assertEqual(tasks._deleted_paths_in_scope(root, ["src.py", ".wf/record.md"]),
                             [".wf/record.md"])

    def test_corrupt_archived_record_does_not_break_iteration(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            base = Path(root) / ".wf" / "tasks"
            good = base / ("2026-" + "a" * 32 + "-ok")
            good.mkdir(parents=True)
            records.write_json(good / "task.json", {"id": "2026-" + "a" * 32, "status": "not_started"})
            bad = Path(root) / ".wf" / "tasks" / "archive" / "2026-11" / ("2026-" + "b" * 32 + "-bad")
            bad.mkdir(parents=True)
            (bad / "task.json").write_text("{not json", encoding="utf-8")
            all_ids = [item.get("id") for _p, item in tasks.iter_tasks(root)]
            self.assertIn("2026-" + "a" * 32, all_ids)
            active_ids = [item.get("id") for _p, item in tasks.iter_tasks(root, include_archived=False)]
            self.assertEqual(active_ids, ["2026-" + "a" * 32])

    def test_creation_intent_carries_request_digest(self):
        import inspect
        source = inspect.getsource(tasks.cmd_task_new)
        self.assertIn('"request_digest": request_digest', source)
        step = inspect.getsource(tasks._ensure_creation_step)
        self.assertIn('"request_digest": inputs.get("request_digest")', step)

    def test_task_new_requires_explicit_request_for_dedupe(self):
        import inspect
        source = inspect.getsource(tasks.cmd_task_new)
        self.assertIn("CREATE_SESSION_KEY", source)
        self.assertIn("same_title_in_flight", inspect.getsource(tasks._task_new_result))


class ReviewDraftTest(unittest.TestCase):
    def test_accept_unknown_draft_prefills_digest(self):
        task = {"id": "t1"}
        entry = {"round": 3, "slot": "s1", "report_digest": "sha256:" + "2" * 64,
                 "released": False, "consumed": False, "release_allowed": True}
        with mock.patch.object(review, "unverifiable_evidence", return_value=[entry]):
            draft = review.accept_unknown_draft(None, task)
        self.assertEqual(len(draft["acceptances"]), 1)
        item = draft["acceptances"][0]
        self.assertEqual(item["round"], 3)
        self.assertEqual(item["slot"], "s1")
        self.assertEqual(item["report_digest"], entry["report_digest"])

    def test_implementation_cli_reuses_previous_launch(self):
        task = {"reviews": {"launches": [{"implementation_cli": "codex"}]}}
        self.assertEqual(review.resolve_implementation_cli(task, None, []), ("codex", "reused"))
        self.assertEqual(review.resolve_implementation_cli(task, "dsh", []), ("dsh", "declared"))


if __name__ == "__main__":
    unittest.main()
