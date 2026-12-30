"""Trellis 只读线索（不迁移/不清理/不阻断普通任务）。"""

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

    def test_trellis_dir_is_present_hint(self):
        (self.root / ".trellis").mkdir()
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        item = next(item for item in state["artifacts"] if item["path"] == ".trellis/")
        self.assertEqual(item["kind"], "data")
        self.assertNotIn("cleanup", item)

    def test_instruction_block_is_present(self):
        (self.root / "AGENTS.md").write_text(
            "<!-- TRELLIS:START -->\nx\n<!-- TRELLIS:END -->\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        item = next(item for item in state["artifacts"] if item["path"] == "AGENTS.md")
        self.assertEqual(item["kind"], "managed-block")
        self.assertNotIn("cleanup", item)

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

    def test_deep_scan_parameter_is_gone(self):
        with self.assertRaises(TypeError):
            trellis.detect(self.root, deep=True)

    def test_no_hard_gate_functions(self):
        self.assertFalse(hasattr(trellis, "initial_migration_gate"))
        self.assertFalse(hasattr(install, "trellis_clues"))
        self.assertFalse(hasattr(install, "trellis_checklist"))

    def test_migration_helpers_are_gone(self):
        for name in ("status_facts", "absorption_facts", "migration_state", "checklist"):
            self.assertFalse(hasattr(trellis, name), name)


if __name__ == "__main__":
    unittest.main()
