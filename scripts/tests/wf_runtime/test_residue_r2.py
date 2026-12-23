"""2026-12-11 收敛回归：残留清理、字面路径、内容域与审查/收工判据。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, cli, config, gates, paths, review, scope, tasks, trellis  # noqa: E402


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True)


class ProjectKeyAndConfigTest(unittest.TestCase):
    def test_project_id_is_an_unknown_key_warning(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, ".wf").mkdir()
            Path(root, ".wf", "project-config.json").write_text(json.dumps({
                "schema_version": 1, "project_id": "not-a-uuid", "tdd_default": True,
            }), encoding="utf-8")
            record, problems = config.load_project_config(root)
            self.assertTrue(any(item.get("key") == "project_id"
                                and item.get("level") == "warning" for item in problems))
            self.assertTrue(record["tdd_default"])

    def test_project_key_is_stable_and_root_specific(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(paths.project_key(a), paths.project_key(a))
            self.assertNotEqual(paths.project_key(a), paths.project_key(b))

    def test_review_staging_uses_project_key(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = SimpleNamespace(root=root)
            self.assertIn(paths.project_key(root), review.staging_root(ctx, "t1"))

    def test_repair_rebuild_flag_is_gone(self):
        source = (REPO / "docs/workflows/wf/payload/bin/repair.py").read_text(encoding="utf-8")
        self.assertNotIn("--rebuild-project-id", source)


class LiteralPathSemanticsTest(unittest.TestCase):
    def test_match_declared_is_literal_for_real_paths(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root, "app", "items", "[id]", "page.tsx")
            target.parent.mkdir(parents=True)
            target.write_text("x", encoding="utf-8")
            self.assertTrue(paths.match_declared(root, "app/items/[id]/page.tsx",
                                                 "app/items/[id]/page.tsx"))
            self.assertFalse(paths.match_declared(root, "app/items/[id]/page.tsx",
                                                  "app/items/i/page.tsx"))
            # 尚不存在的删除路径由 candidates 提供字面身份
            self.assertFalse(paths.match_declared(root, "gone/[id]/x", "gone/i/x",
                                                  candidates=["gone/[id]/x"]))

    def test_grant_coverage_does_not_expand_a_real_literal_path(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root, "app", "items", "[id]", "page.tsx")
            target.parent.mkdir(parents=True)
            target.write_text("x", encoding="utf-8")
            self.assertFalse(tasks._covered_by_grants("app/items/i/page.tsx",
                                                      ["app/items/[id]/page.tsx"], root))
            self.assertTrue(tasks._covered_by_grants("app/items/[id]/page.tsx",
                                                     ["app/items/[id]/page.tsx"], root))

    def test_review_material_diff_is_literal(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            _git(root, "init", "-q")
            _git(root, "config", "user.email", "t@example.com")
            _git(root, "config", "user.name", "t")
            for rel in ("app/items/[id]/page.tsx", "app/items/i/page.tsx"):
                Path(root, rel).parent.mkdir(parents=True, exist_ok=True)
                Path(root, rel).write_text("base\n", encoding="utf-8")
            _git(root, "add", "-A")
            _git(root, "commit", "-qm", "base")
            base = _git(root, "rev-parse", "HEAD").stdout.strip()
            Path(root, "app/items/[id]/page.tsx").write_text("literal-change\n", encoding="utf-8")
            Path(root, "app/items/i/page.tsx").write_text("other-change\n", encoding="utf-8")
            text, problem = review._git_capture(root, ["diff", "--no-color", base, "--",
                                                       paths.git_literal("app/items/[id]/page.tsx")])
            self.assertIsNone(problem)
            self.assertIn("literal-change", text)
            self.assertNotIn("other-change", text)


class ContentDomainTest(unittest.TestCase):
    def test_other_task_commit_paths_enter_content_domain(self):
        task = {"id": "t1", "plan": {"touch_paths": ["pkg/**"]}}
        external = {"controlled": [{"commit": "a" * 40, "task_trailer": "t2",
                                    "paths": ["pkg/shared.py"]}]}
        with mock.patch.object(scope, "external_changes", return_value=(external, [])), \
                mock.patch.object(check, "object_paths", return_value=[]), \
                mock.patch.object(tasks, "rework_lineage_paths", return_value=[]), \
                mock.patch("wflib.runs.task_step_artifact_paths", return_value=[]):
            domain = check.content_paths(SimpleNamespace(root="/tmp"), task)
        self.assertIn("pkg/shared.py", domain)

    def test_unowned_external_commit_paths_enter_content_domain(self):
        """未归属外部提交不进交付面，但同路径再变必须让旧 Check 失效。"""
        task = {"id": "t1", "plan": {"touch_paths": ["pkg/**"]}}
        external = {"controlled": []}
        findings = [{"commit": "b" * 40, "paths": ["pkg/config.py"]}]
        with mock.patch.object(scope, "external_changes", return_value=(external, findings)), \
                mock.patch.object(check, "object_paths", return_value=[]), \
                mock.patch.object(tasks, "rework_lineage_paths", return_value=[]), \
                mock.patch("wflib.runs.task_step_artifact_paths", return_value=[]):
            domain = check.content_paths(SimpleNamespace(root="/tmp"), task)
        self.assertIn("pkg/config.py", domain)

    def test_work_satisfied_marks_other_task_paths_in_content_domain(self):
        source = Path(tasks.__file__).read_text(encoding="utf-8")
        self.assertIn('"in_check_content_domain": True', source)


class StartupDiagnosticsTest(unittest.TestCase):
    def _ctx(self, root):
        ctx = mock.Mock(root=root)
        ctx.key = lambda required=True: None
        ctx.writer = lambda: {"schema_version": 1, "id": "writer", "revision": 0,
                              "maintenance_results": []}
        return ctx

    def test_startup_without_object_or_writer_is_not_blocked(self):
        """无显式对象时不核 writer/绑定：records 与 object 都是 skipped。"""
        with tempfile.TemporaryDirectory() as root:
            Path(root, ".wf").mkdir()
            findings = tasks.startup_check(self._ctx(root))
        by_step = {item["step"]: item for item in findings}
        self.assertEqual(by_step["records"]["status"], "skipped")
        self.assertNotIn("binding", by_step)
        self.assertNotIn("writer", by_step)
        self.assertEqual(by_step["object"]["status"], "skipped")

    def test_status_source_has_no_retired_projections(self):
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/cli.py").read_text(encoding="utf-8")
        for token in ('"object_owners"', '"binding_history"', '"binding_taken_over"'):
            self.assertNotIn(token, source)


class TrellisLightScanTest(unittest.TestCase):
    def test_host_hook_config_blocks_without_trellis_dir(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, ".claude").mkdir()
            Path(root, ".claude", "settings.json").write_text(json.dumps({
                "hooks": {"SessionStart": [{"hooks": [
                    {"command": "python3 .claude/hooks/inject-spec-context.py"}]}]}
            }), encoding="utf-8")
            state = trellis.detect(root)
        self.assertTrue(state["present"])

    def test_history_mention_only_is_not_a_blocker(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, ".claude").mkdir()
            Path(root, ".claude", "settings.json").write_text(json.dumps({
                "permissions": {"allow": ["Read(.trellis/spec/**)"]}
            }), encoding="utf-8")
            state = trellis.detect(root)
        self.assertFalse(state["present"])


class GovernanceHintTest(unittest.TestCase):
    def _root(self, patterns):
        root = tempfile.mkdtemp(prefix="wf-gov-hint-")
        Path(root, ".wf").mkdir()
        block = {"paths": patterns, "reason": "用例", "decided_by": "human:test",
                 "decided_at": "2026-12-10T00:00:00Z"}
        Path(root, ".wf", "baseline.md").write_text(
            "<!-- wf-governance:v1 -->\n```json\n" + json.dumps(block) + "\n```\n",
            encoding="utf-8")
        return root

    def test_wide_glob_without_witness_is_only_a_hint(self):
        root = self._root(["src/api/**"])
        value, fact = scope.governance_condition(root, ["src/**"])
        self.assertEqual(value, "hint")
        self.assertEqual(fact.get("fact"), "prefix-unexcluded")

    def test_touched_governance_file_is_witnessed(self):
        root = self._root(["src/api/**"])
        Path(root, "src", "api").mkdir(parents=True)
        Path(root, "src", "api", "x.py").write_text("x\n", encoding="utf-8")
        value, fact = scope.governance_condition(root, ["src/api/x.py"])
        self.assertEqual(value, "hint")


class MixedStopTest(unittest.TestCase):
    TASK = "2026-" + "b" * 32

    def test_help_registers_keep_group(self):
        text = cli.COMMAND_HELP["stop"]["inputs"]["decision[]"]
        self.assertIn("保留子集", text)
        self.assertIn("提交子集", text)

    def test_stop_draft_prefills_commit_and_keep_shapes(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, ".wf").mkdir()
            task = {"schema_version": 2, "id": self.TASK, "status": "in_progress", "phase": "execute",
                    "plan": {"touch_paths": ["pkg/**"]}}
            ctx = mock.Mock(root=root)
            ctx.key = lambda required=True: "s-k"
            with mock.patch.object(tasks.session_mod, "object_ref",
                                   return_value={"kind": "task", "id": self.TASK}), \
                    mock.patch.object(tasks, "load_task", return_value=task), \
                    mock.patch.object(tasks.scope, "uncommitted_paths", return_value=["pkg/a.py"]), \
                    mock.patch.object(tasks, "task_receipts", return_value=[]), \
                    mock.patch.object(tasks.scope, "classify_candidates",
                                      return_value={"buckets": {"e": ["pkg/a.py"], "a": []}}):
                result = cli.cmd_stop(ctx=ctx, args=cli.Args(
                    ["--draft", "--task", self.TASK]))
        draft = result["facts"]["draft"]
        choices = [item.get("choice") for item in draft]
        self.assertIn("keep", choices)
        keep = next(item for item in draft if item.get("choice") == "keep")
        self.assertEqual(keep.get("subject"), [])
        self.assertIn("保留哪些路径", keep.get("reason"))
        commit = next(item for item in draft if item.get("choice") == "commit")
        self.assertEqual(commit["subject"], ["pkg/a.py"])
        self.assertTrue(commit["object_digest"].startswith("sha256:"))

    def _run(self, decisions, *, pending=None, touch=None):
        pending = list(pending or ["pkg/a.py", "pkg/b.py", "pkg/c.py"])
        touch = list(touch or ["pkg/**"])
        root = tempfile.mkdtemp()
        Path(root, ".wf").mkdir()
        for entry in decisions:
            if entry["choice"] == "commit":
                entry["object_digest"] = tasks._delivery_grant_digest(
                    "session.stop", self.TASK, tasks.delivery_blob_ids(root, entry["subject"]))
        task = {"schema_version": 2, "id": self.TASK, "status": "in_progress", "phase": "execute",
                "handoff": {}, "execution": {"actions": []}, "plan": {}}
        ctx = mock.Mock(root=root)
        ctx.key = lambda required=True: "s-k"
        ctx.session = lambda required=True: {"provider": "wf", "source": "auto",
                                             "instance_id": "i1"}
        ctx.platforms = lambda: []
        classified = {"buckets": {"a": [], "b": [], "c": [], "d": [],
                                  "e": list(pending), "f": []},
                      "candidates": list(pending)}
        recorded = {}

        def start(_ctx, _dir, current, _kind, _holder, _inputs, _steps):
            current["action"] = {"id": "a1", "state": "doing"}
            return current, {"id": "a1"}

        def finish(_ctx, _dir, current, _kind, _holder, _inputs, _action, **_kw):
            current["action"] = {"id": "a1", "state": "done"}
            recorded.update(current)
            return current

        class Lock:
            def release(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with mock.patch.object(tasks.session_mod, "object_ref",
                               return_value={"object": {"kind": "task", "id": self.TASK},
                                             "instance_id": "i1"}), \
                mock.patch("wflib.lock.acquire", return_value=Lock()), \
                mock.patch.object(tasks, "action_holder", return_value=({}, {})), \
                mock.patch.object(tasks, "task_dir", return_value=root), \
                mock.patch.object(tasks.records, "load_json", return_value=task), \
                mock.patch.object(tasks, "approved_touch_paths", return_value=touch), \
                mock.patch.object(tasks, "task_receipts", return_value=[]), \
                mock.patch.object(tasks.scope, "classify_candidates", return_value=classified), \
                mock.patch.object(tasks.scope, "uncommitted_paths",
                                  side_effect=[list(pending), []]), \
                mock.patch.object(tasks.scope, "git", return_value=(0, "", "")), \
                mock.patch.object(tasks, "_commit_paths", return_value={"committed": True}), \
                mock.patch.object(tasks, "_start_task_action", side_effect=start), \
                mock.patch.object(tasks, "_finish_task_action", side_effect=finish), \
                mock.patch.object(tasks.fingerprint, "item",
                                  side_effect=lambda _root, path: {"path": path,
                                                                   "digest": "sha256:x",
                                                                   "exists": True, "kind": "file"}):
            result = tasks.stop_work(ctx, decisions, decisions[0]["choice"], task_id=self.TASK)
        return result, recorded

    def _grant(self, paths):
        return {"source": "human:t", "at": "t", "choice": "commit", "subject": paths,
                "object_digest": "", "reason": "grant"}

    def test_commit_subset_and_keep_subset_in_one_stop(self):
        decisions = [
            {"source": "human:t", "at": "t", "choice": "commit", "subject": ["pkg/a.py"],
             "object_digest": "", "reason": "commit one"},
            {"source": "human:t", "at": "t", "choice": "keep", "subject": ["pkg/b.py", "pkg/c.py"],
             "object_digest": "", "reason": "keep rest"},
            self._grant(["pkg/a.py"]),
        ]
        result, recorded = self._run(decisions)
        self.assertEqual(result.get("code", "WF_OK"), "WF_OK")
        wip = recorded["handoff"]["wip"]
        self.assertEqual(sorted(item["path"] for item in wip["paths"]), ["pkg/b.py", "pkg/c.py"])
        self.assertIsNone(wip["resolved"])
        self.assertTrue(result["facts"]["commit"]["committed"])

    def test_keep_before_commit_still_commits(self):
        """条目顺序不影响执行：keep 在前时 commit 条目仍要真正提交。"""
        decisions = [
            {"source": "human:t", "at": "t", "choice": "keep", "subject": ["pkg/b.py", "pkg/c.py"],
             "object_digest": "", "reason": "keep rest"},
            {"source": "human:t", "at": "t", "choice": "commit", "subject": ["pkg/a.py"],
             "object_digest": "", "reason": "commit one"},
            self._grant(["pkg/a.py"]),
        ]
        result, recorded = self._run(decisions)
        self.assertEqual(result.get("code", "WF_OK"), "WF_OK")
        self.assertTrue(result["facts"]["commit"]["committed"])
        wip = recorded["handoff"]["wip"]
        self.assertEqual(sorted(item["path"] for item in wip["paths"]), ["pkg/b.py", "pkg/c.py"])

    def test_empty_keep_skeleton_does_not_change_resolution(self):
        """草稿里的空 keep 条目随 commit 一起提交时，不应把解除结论记成 keep。"""
        decisions = [
            {"source": "human:t", "at": "t", "choice": "commit",
             "subject": ["pkg/a.py", "pkg/b.py", "pkg/c.py"],
             "object_digest": "", "reason": "commit all"},
            {"source": "human:t", "at": "t", "choice": "keep", "subject": [],
             "object_digest": "", "reason": "未使用"},
            self._grant(["pkg/a.py", "pkg/b.py", "pkg/c.py"]),
        ]
        result, recorded = self._run(decisions)
        self.assertEqual(result.get("code", "WF_OK"), "WF_OK")
        wip = recorded["handoff"]["wip"]
        self.assertEqual(wip["decision"]["choice"], "commit")
        self.assertEqual(wip["resolved"]["choice"], "commit")

    def test_dynamic_route_path_is_a_literal_subject(self):
        """真实文件名含 `[` 时按字面接受；只有真正的通配声明才拒绝。"""
        path = "app/items/[id]/page.tsx"
        decisions = [
            {"source": "human:t", "at": "t", "choice": "commit", "subject": [path],
             "object_digest": "", "reason": "commit"},
            self._grant([path]),
        ]
        result, recorded = self._run(decisions, pending=[path], touch=["app/**"])
        self.assertEqual(result.get("code", "WF_OK"), "WF_OK")
        self.assertEqual(recorded["handoff"]["wip"]["resolved"]["choice"], "commit")

    def test_glob_subject_is_still_refused(self):
        decisions = [
            {"source": "human:t", "at": "t", "choice": "commit", "subject": ["pkg/*.py"],
             "object_digest": "", "reason": "commit"},
            self._grant(["pkg/*.py"]),
        ]
        with self.assertRaises(tasks.TaskError) as caught:
            self._run(decisions, pending=["pkg/a.py"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_overlap_between_groups_is_refused(self):
        decisions = [
            {"source": "human:t", "at": "t", "choice": "commit", "subject": ["pkg/a.py"],
             "object_digest": "", "reason": "commit"},
            {"source": "human:t", "at": "t", "choice": "keep", "subject": ["pkg/a.py"],
             "object_digest": "", "reason": "keep"},
            self._grant(["pkg/a.py"]),
        ]
        with self.assertRaises(tasks.TaskError) as caught:
            self._run(decisions)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_missing_path_in_both_groups_is_refused(self):
        decisions = [
            {"source": "human:t", "at": "t", "choice": "commit", "subject": ["pkg/a.py"],
             "object_digest": "", "reason": "commit"},
            {"source": "human:t", "at": "t", "choice": "keep", "subject": ["pkg/b.py"],
             "object_digest": "", "reason": "keep"},
            self._grant(["pkg/a.py"]),
        ]
        with self.assertRaises(tasks.TaskError) as caught:
            self._run(decisions)
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")
        self.assertEqual(caught.exception.facts["unlisted"], ["pkg/c.py"])


if __name__ == "__main__":
    unittest.main()
