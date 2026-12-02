"""跨步骤产物的**事实**核验：解出路径 ≠ 产物存在，缺产物不建下游任务（六轮审查 b-2）。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import runs  # noqa: E402


def _doc(*steps):
    return {"inputs": {}, "steps": list(steps)}


class StepOutputsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-step-art-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_literal_path_records_existence(self):
        doc = _doc({"id": "a", "type": "task", "outputs": [{"id": "out", "kind": "delivery",
                                                            "path": "art/a.txt"}]})
        (self.root / "art").mkdir()
        (self.root / "art" / "a.txt").write_text("x\n", encoding="utf-8")
        found = runs._step_outputs(doc, "a", {}, root=self.root)
        self.assertEqual(found[0]["resolved"], True)
        self.assertEqual(found[0]["exists"], True)

    def test_declared_but_missing_artifact_is_not_claimed_as_present(self):
        doc = _doc({"id": "a", "type": "task", "outputs": [{"id": "out", "kind": "delivery",
                                                            "path": "art/missing.txt"}]})
        found = runs._step_outputs(doc, "a", {}, root=self.root)
        self.assertEqual(found[0]["resolved"], True)
        self.assertFalse(found[0]["exists"], "路径解出但文件不在，不能记成存在")
        self.assertTrue(found[0]["required"], "output.required 缺省按 true")

    def test_required_output_missing_is_reported(self):
        step = {"id": "a", "type": "task",
                "outputs": [{"id": "out", "kind": "delivery", "path": "art/missing.txt",
                             "required": True}]}
        doc = _doc(step)
        found = runs._step_outputs(doc, "a", {}, root=self.root)
        missing = runs._missing_required_outputs(step, found)
        self.assertEqual(missing[0]["output"], "out")
        self.assertEqual(missing[0]["path"], "art/missing.txt")

    def test_optional_output_missing_is_not_reported(self):
        step = {"id": "a", "type": "task",
                "outputs": [{"id": "out", "kind": "delivery", "path": "art/missing.txt",
                             "required": False}]}
        found = runs._step_outputs(_doc(step), "a", {}, root=self.root)
        self.assertEqual(runs._missing_required_outputs(step, found), [])

    def test_resolved_path_without_file_is_reported(self):
        step = {"id": "a", "type": "task",
                "outputs": [{"id": "out", "kind": "delivery", "path": "art/a.txt"}]}
        doc = _doc(step)
        found = runs._step_outputs(doc, "a", {}, root=self.root)
        self.assertFalse(found[0]["exists"])
        self.assertEqual(runs._missing_required_outputs(step, found)[0]["reason"],
                         "required artifact is not on disk")


class PriorStepVerificationBlockTest(unittest.TestCase):
    """prior_step 的验证协议在上游产物文件里：只核文件存在会让任意同名文件冒充（b.2）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-prior-step-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "art").mkdir()

    def _doc(self):
        return {"inputs": {}, "steps": [
            {"id": "a", "type": "task", "outputs": [{"id": "out", "kind": "delivery",
                                                     "path": "art/a.md"}]},
            {"id": "b", "type": "task",
             "verifications": [{"id": "v1", "source": "prior_step",
                                "established_by": {"kind": "step", "step_id": "a"},
                                "stored_in": {"kind": "step_output", "step_id": "a",
                                              "output_id": "out", "verification_id": "v1"},
                                "consume_at": "check"}]}]}

    def _results(self):
        return {"a": {"kind": "satisfied", "outputs": [
            {"id": "out", "path": "art/a.md", "resolved": True, "exists": True}]}}

    def test_missing_block_blocks_the_downstream_step(self):
        (self.root / "art" / "a.md").write_text("# plain\n", encoding="utf-8")
        ctx = type("C", (), {"root": str(self.root)})()
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._require_upstream_outputs(ctx, self._doc(), self._doc()["steps"][1],
                                           self._results())
        self.assertEqual(caught.exception.code, "WF_DEPENDENCY_UNMET")
        self.assertIn("wf-verifications:v1", str(caught.exception.facts))

    def test_declared_block_passes(self):
        block = {"schema_version": 1, "verifications": [
            {"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
             "consume_at": "check"}]}
        (self.root / "art" / "a.md").write_text(
            "<!-- wf-verifications:v1 -->\n```json\n"
            + json.dumps(block) + "\n```\n", encoding="utf-8")
        ctx = type("C", (), {"root": str(self.root)})()
        runs._require_upstream_outputs(ctx, self._doc(), self._doc()["steps"][1],
                                       self._results())


class StepArtifactRootTest(unittest.TestCase):
    """`step_artifact` 必须解析到实例/步骤专属根，不能被上一轮留下的同名文件冒充（a.3）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-art-root-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _doc(self, path):
        return _doc({"id": "a", "type": "task",
                     "outputs": [{"id": "out", "kind": "step_artifact", "path": path}]})

    def test_path_resolves_under_instance_step_root(self):
        doc = self._doc("report.md")
        found = runs._step_outputs(doc, "a", {}, root=self.root, run_id="run-1")
        self.assertEqual(found[0]["path"], ".wf/workflow-runs/run-1/artifacts/a/report.md")
        self.assertTrue(found[0]["resolved"])

    def test_two_instances_do_not_share_the_same_path(self):
        doc = self._doc("report.md")
        first = runs._step_outputs(doc, "a", {}, root=self.root, run_id="run-1")[0]["path"]
        second = runs._step_outputs(doc, "a", {}, root=self.root, run_id="run-2")[0]["path"]
        self.assertNotEqual(first, second)

    def test_leftover_file_from_another_run_does_not_satisfy_this_run(self):
        doc = self._doc("report.md")
        stale = self.root / ".wf/workflow-runs/run-1/artifacts/a/report.md"
        stale.parent.mkdir(parents=True)
        stale.write_text("old\n", encoding="utf-8")
        found = runs._step_outputs(doc, "a", {}, root=self.root, run_id="run-2")
        self.assertFalse(found[0]["exists"])

    def test_missing_run_id_is_not_resolved_to_project_root(self):
        doc = self._doc("report.md")
        found = runs._step_outputs(doc, "a", {}, root=self.root)
        self.assertFalse(found[0]["resolved"], "没有实例上下文时不能退回项目根")

    def test_step_placeholder_is_expanded(self):
        doc = self._doc("reports/{step}.md")
        found = runs._step_outputs(doc, "a", {}, root=self.root, run_id="run-1")
        self.assertEqual(found[0]["path"],
                         ".wf/workflow-runs/run-1/artifacts/a/reports/a.md")


class UpstreamArtifactGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-step-guard-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "art").mkdir()
        self.step = {"id": "b", "type": "task",
                     "inputs": [{"id": "in", "from": "step", "step": "a", "output": "out"}]}
        self.doc = _doc({"id": "a", "type": "task", "outputs": [{"id": "out", "kind": "delivery",
                                                                 "path": "art/a.txt"}]},
                        self.step)

    def _results(self, exists):
        return {"a": {"kind": "satisfied",
                      "outputs": [{"id": "out", "path": "art/a.txt", "resolved": True,
                                   "exists": exists}]}}

    def test_ready_artifact_passes(self):
        (self.root / "art" / "a.txt").write_text("x\n", encoding="utf-8")
        ctx = type("C", (), {"root": str(self.root)})()
        runs._require_upstream_outputs(ctx, self.doc, self.step, self._results(True))

    def test_missing_artifact_blocks(self):
        ctx = type("C", (), {"root": str(self.root)})()
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._require_upstream_outputs(ctx, self.doc, self.step, self._results(False))
        self.assertEqual(caught.exception.code, "WF_DEPENDENCY_UNMET")
        self.assertEqual((caught.exception.facts or {})["missing"][0]["output"], "out")

    def test_skipped_upstream_without_alternative_blocks(self):
        """上游被略过、但没有为该消费方声明替代 → 视为缺产物。"""
        ctx = type("C", (), {"root": str(self.root)})()
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._require_upstream_outputs(ctx, self.doc, self.step,
                                           {"a": {"kind": "skipped", "outputs": []}})
        self.assertEqual(caught.exception.code, "WF_DEPENDENCY_UNMET")
        missing = (caught.exception.facts or {})["missing"][0]
        self.assertIn("skipped", missing["reason"])

    def test_skipped_upstream_with_unused_alternative_passes(self):
        """`skip.downstream` 声明 mode=unused → 该消费方不需要这份产物，允许推进。"""
        ctx = type("C", (), {"root": str(self.root)})()
        doc = {"inputs": {}, "steps": [
            {"id": "a", "type": "task", "required": False,
             "skip": {"condition": "本次不需要", "decision_point": "confirm",
                      "downstream": [{"consumer": "b", "mode": "unused"}]}},
            {"id": "b", "type": "task",
             "inputs": [{"id": "in", "from": "step", "step": "a", "output": "out"}]}]}
        runs._require_upstream_outputs(ctx, doc, doc["steps"][1],
                                       {"a": {"kind": "skipped", "outputs": []}})

    def test_skipped_upstream_with_replacement_must_exist(self):
        ctx = type("C", (), {"root": str(self.root)})()
        doc = {"inputs": {}, "steps": [
            {"id": "a", "type": "task", "required": False,
             "skip": {"condition": "本次不需要", "decision_point": "confirm",
                      "downstream": [{"consumer": "b", "mode": "replacement",
                                      "replacement": {"from": "project",
                                                      "path": "art/substitute.txt"}}]}},
            {"id": "b", "type": "task",
             "inputs": [{"id": "in", "from": "step", "step": "a", "output": "out"}]}]}
        with self.assertRaises(runs.DefinitionError):
            runs._require_upstream_outputs(ctx, doc, doc["steps"][1],
                                           {"a": {"kind": "skipped", "outputs": []}})
        (self.root / "art" / "substitute.txt").write_text("x\n", encoding="utf-8")
        runs._require_upstream_outputs(ctx, doc, doc["steps"][1],
                                       {"a": {"kind": "skipped", "outputs": []}})

    def test_stale_exists_flag_is_not_trusted(self):
        """记录里写着 exists=true，但文件此后被删：按**当下**磁盘事实拒绝。"""
        ctx = type("C", (), {"root": str(self.root)})()
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._require_upstream_outputs(ctx, self.doc, self.step, self._results(True))
        self.assertEqual(caught.exception.code, "WF_DEPENDENCY_UNMET")


if __name__ == "__main__":
    unittest.main()
