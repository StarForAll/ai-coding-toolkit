"""Trellis 只读线索/可选迁移清单（不再硬阻断普通任务）。"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import trellis  # noqa: E402

_INSTALL = REPO / "docs" / "workflows" / "wf" / "payload" / "install.py"
_spec = importlib.util.spec_from_file_location("wf_install_probe", _INSTALL)
install = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(install)


class TrellisDetectTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_empty_project_is_clean(self):
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertFalse(state["deep"])

    def test_trellis_dir_is_present_hint(self):
        (self.root / ".trellis").mkdir()
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        item = next(item for item in state["artifacts"] if item["path"] == ".trellis/")
        self.assertEqual(item["cleanup"], "review")

    def test_instruction_block_is_present(self):
        (self.root / "AGENTS.md").write_text(
            "<!-- TRELLIS:START -->\nx\n<!-- TRELLIS:END -->\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        item = next(item for item in state["artifacts"] if item["path"] == "AGENTS.md")
        self.assertEqual(item["cleanup"], "strip")

    def test_host_config_and_hook_are_light_hints(self):
        (self.root / ".claude" / "hooks").mkdir(parents=True)
        (self.root / ".claude" / "hooks" / "inject-spec-context.py").write_text(
            "print('.trellis/config.yaml')\n", encoding="utf-8")
        (self.root / ".claude" / "settings.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [
                {"command": "python3 .claude/hooks/inject-spec-context.py"}]}]}
        }), encoding="utf-8")
        state = trellis.detect(self.root)
        items = {item["path"]: item for item in state["artifacts"]}
        self.assertIn(".claude/hooks/inject-spec-context.py", items)
        self.assertIn(".claude/settings.json", items)

    def test_generic_hook_without_trellis_content_is_ignored(self):
        (self.root / ".claude" / "hooks").mkdir(parents=True)
        (self.root / ".claude" / "hooks" / "session-start.py").write_text(
            "print('user hook')\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertEqual(state["clues"], [])

    def test_shared_doc_mention_is_clue_only(self):
        (self.root / ".dsh").mkdir()
        (self.root / ".dsh" / "DSH.md").write_text(
            "历史说明：以前用 trellis-check；现在不用了。\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertIn(".dsh/DSH.md", [item["path"] for item in state["clues"]])

    def test_deep_scan_is_gone(self):
        (self.root / ".claude" / "commands" / "trellis").mkdir(parents=True)
        state = trellis.detect(self.root, deep=True)
        self.assertFalse(state["present"])
        self.assertFalse(state["deep"])

    def test_no_hard_gate_functions(self):
        self.assertFalse(hasattr(trellis, "initial_migration_gate"))
        self.assertFalse(hasattr(install, "trellis_clues"))
        self.assertFalse(hasattr(install, "trellis_checklist"))

    def test_status_facts_are_read_only_hints(self):
        (self.root / ".trellis" / "spec").mkdir(parents=True)
        (self.root / ".trellis" / "spec" / "a.md").write_text("# rule\n", encoding="utf-8")
        facts = trellis.status_facts(self.root)
        self.assertTrue(facts["trellis"]["present"])
        self.assertTrue(facts["checklist"])
        self.assertIn("absorption", facts)

    def test_absorption_lists_research_and_workspace(self):
        (self.root / ".trellis" / "tasks" / "research").mkdir(parents=True)
        (self.root / ".trellis" / "tasks" / "research" / "note.md").write_text(
            "finding\n", encoding="utf-8")
        (self.root / ".trellis" / "workspace").mkdir(parents=True)
        (self.root / ".trellis" / "workspace" / "journal.md").write_text(
            "line\n", encoding="utf-8")
        facts = trellis.absorption_facts(self.root)
        self.assertEqual(facts["research"]["files"], 1)
        self.assertEqual(facts["workspace"]["files"], 1)


if __name__ == "__main__":
    unittest.main()
