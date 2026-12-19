"""Build-time docs consistency check: current docs pass; a known drift is caught."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "validate-wf-docs.py"


def _load():
    spec = importlib.util.spec_from_file_location("wf_docs_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WfDocsConsistencyTest(unittest.TestCase):
    def test_current_docs_are_consistent(self):
        result = _load().run()
        self.assertTrue(result["ok"], result["problems"])

    def test_mechanism_body_keeps_debug_ruling_historical_only(self):
        """R2：正文只留失败计数/诊断提醒；旧裁定 schema 只在 §13.2。"""
        text = (REPO / "docs" / "workflows" / "wf-framework-mechanism.md").read_text(
            encoding="utf-8")
        body, _sep, history = text.partition("## 13. 历史机制")
        offenders = [line for line in body.splitlines()
                     if "debug-ruling" in line and "退役" not in line]
        self.assertEqual(offenders, [])
        self.assertIn("### 13.2 debug-ruling 裁定与倍数", history)

    def test_states_next_cannot_name_a_retired_subcommand(self):
        """状态表 next 点名的 definition 子命令必须存在（R14：prepare 退役后不得再指它）。"""
        module = _load()
        with tempfile.TemporaryDirectory() as root:
            payload = Path(root) / "docs/workflows/wf/payload"
            (payload / "protocol").mkdir(parents=True)
            (payload / "protocol" / "states.json").write_text(
                '{"next_by_position": {"session": "用 `definition prepare` 开实例"}}',
                encoding="utf-8")
            old_payload = module.PAYLOAD
            try:
                module.PAYLOAD = payload
                problems: list[dict] = []
                module._check_states(problems, module._cli())
            finally:
                module.PAYLOAD = old_payload
        self.assertTrue(any(item.get("reason") == "states next names an unknown definition subcommand"
                            for item in problems), problems)

    def test_retired_release_wording_is_detected(self):
        """发行面/运行时文案里的退役命令与退役确认物必须被抓到（2026-12-11 实测两处漏网）。"""
        module = _load()
        with tempfile.TemporaryDirectory() as root:
            payload = Path(root) / "payload"
            (payload / "protocol").mkdir(parents=True)
            (payload / "protocol" / "codes.json").write_text(
                '{"WF_PREVIEW_STALE": {"prohibited_repairs": "不复用旧令牌"}}', encoding="utf-8")
            empty = Path(root) / "empty"
            empty.mkdir()
            old = (module.PAYLOAD, module.WORKFLOWS, module.SKILLS)
            try:
                module.PAYLOAD = payload
                module.WORKFLOWS = empty
                module.SKILLS = empty
                problems: list[dict] = []
                module._check_retired_release_terms(problems)
            finally:
                module.PAYLOAD, module.WORKFLOWS, module.SKILLS = old
        self.assertTrue(any(item.get("token") == "旧令牌" for item in problems), problems)

    def test_known_drift_is_detected(self):
        module = _load()
        with tempfile.TemporaryDirectory() as root:
            docs = Path(root)
            (docs / "bad.md").write_text("# bad\n默认要两份\n", encoding="utf-8")
            old_workflows, old_skills, old_design = (
                module.WORKFLOWS, module.SKILLS, module.DESIGN)
            try:
                module.WORKFLOWS = docs
                module.SKILLS = docs
                module.DESIGN = docs / "bad.md"
                result = module.run()
            finally:
                module.WORKFLOWS, module.SKILLS, module.DESIGN = (
                    old_workflows, old_skills, old_design)
        self.assertFalse(result["ok"])
        self.assertTrue(any(item["reason"] == "review default two"
                            for item in result["problems"]), result["problems"])

    def test_current_usage_invariants_catch_condition_flag_version_and_binding_drift(self):
        module = _load()
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            readme = base / "docs/workflows/wf/README.md"
            readme.parent.mkdir(parents=True)
            readme.write_text("| 目标版本 | `9.9.9` |\n当前 0.0.59 仍属预正式发行\n",
                              encoding="utf-8")
            manifest = base / "docs/workflows/wf-release/wf-release.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text('{"version": "0.0.87"}', encoding="utf-8")
            workflows = base / "docs/workflows/wf/payload/workflows"
            workflows.mkdir(parents=True)
            (workflows / "a.md").write_text("短视图：四条件\n使用 `--full`\n",
                                            encoding="utf-8")
            skills = base / "docs/workflows/wf/skills"
            (skills / "x").mkdir(parents=True)
            (skills / "x/SKILL.md").write_text("session is not bound\n", encoding="utf-8")
            payload = base / "docs/workflows/wf/payload"
            (payload / "lib" / "wflib").mkdir(parents=True)
            (payload / "lib/wflib/x.py").write_text('"session is not bound"\n',
                                                    encoding="utf-8")
            (payload / "bin").mkdir(parents=True)
            old = (module.ROOT, module.PAYLOAD, module.WORKFLOWS, module.SKILLS)
            try:
                module.ROOT = base
                module.PAYLOAD = payload
                module.WORKFLOWS = workflows
                module.SKILLS = skills
                problems: list[dict] = []
                module._check_current_usage_invariants(problems)
            finally:
                module.ROOT, module.PAYLOAD, module.WORKFLOWS, module.SKILLS = old
            reasons = {item["reason"] for item in problems}
            self.assertIn("condition count drifted: repair_scope is three conditions", reasons)
            self.assertIn("retired flag still presented as current usage", reasons)
            self.assertIn("README target version differs from release manifest", reasons)
            self.assertIn("README keeps the retired current version 0.0.59", reasons)
            self.assertIn("retired session-binding wording still presented as current", reasons)


if __name__ == "__main__":
    unittest.main()
