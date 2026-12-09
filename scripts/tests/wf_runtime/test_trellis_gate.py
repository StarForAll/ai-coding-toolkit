"""Trellis 存在性硬门 + spec 迁移记录校验（2026-12-08 人裁）。

覆盖：
- 检测面：`.trellis/`、托管块、平台 `trellis-*`/hook 文件、host hook 条目、`.gitattributes`；
- 反例：普通文档/项目资产名 `trellis-library/` 不误报；
- 迁移记录：sources 覆盖、migrated 目标可用、stale review 字段、dropped reason；
- 门禁：业务写阻断、只读/诊断/repair/uninstall 放行。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, trellis  # noqa: E402

import importlib.util  # noqa: E402

_INSTALL = REPO / "docs" / "workflows" / "wf" / "payload" / "install.py"
_spec = importlib.util.spec_from_file_location("wf_install_probe", _INSTALL)
install = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(install)


RULE = """---
schema_version: 1
paths: ["src/**"]
status: "active"
verified_at: "2026-12-08"
author: "ai"
counterexample: "把同一个校验函数复制到第二个脚本。"
---

# 规则

## 约定

- 先搜索已有实现。

## 为什么

重复会让修复不传播。

## 正例

抽取共享模块。

## 反例

复制粘贴校验函数。
"""


class TrellisDetectTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_empty_project_is_clean(self):
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])

    def test_trellis_dir_is_present(self):
        (self.root / ".trellis").mkdir()
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        item = next(item for item in state["artifacts"] if item["path"] == ".trellis/")
        self.assertEqual(item["cleanup"], "review")

    def test_instruction_block_is_present(self):
        (self.root / "AGENTS.md").write_text("<!-- TRELLIS:START -->\nx\n<!-- TRELLIS:END -->\n",
                                             encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        item = next(item for item in state["artifacts"] if item["path"] == "AGENTS.md")
        self.assertEqual(item["cleanup"], "strip")

    def test_platform_and_hook_entries_are_present(self):
        (self.root / ".claude" / "commands" / "trellis").mkdir(parents=True)
        (self.root / ".claude" / "hooks").mkdir(parents=True)
        (self.root / ".claude" / "hooks" / "session-start.py").write_text("print('x')\n",
                                                                          encoding="utf-8")
        (self.root / ".claude" / "settings.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [{"command": "python3 .claude/hooks/session-start.py"}]}]}
        }), encoding="utf-8")
        (self.root / ".gitattributes").write_text(".trellis/workspace/*/journal-*.md merge=union\n",
                                                  encoding="utf-8")
        state = trellis.detect(self.root)
        items = {item["path"]: item for item in state["artifacts"]}
        self.assertIn(".claude/commands/trellis", items)
        self.assertIn(".claude/hooks/session-start.py", items)
        self.assertIn(".claude/settings.json", items)
        self.assertIn(".gitattributes", items)
        self.assertEqual(items[".claude/commands/trellis"]["cleanup"], "delete")
        self.assertEqual(items[".claude/hooks/session-start.py"]["cleanup"], "delete")
        self.assertEqual(items[".claude/settings.json"]["cleanup"], "strip")
        self.assertEqual(items[".gitattributes"]["cleanup"], "strip")

    def test_shared_platform_doc_is_review(self):
        (self.root / ".dsh").mkdir()
        (self.root / ".dsh" / "DSH.md").write_text("# Trellis on DSH\n", encoding="utf-8")
        state = trellis.detect(self.root)
        item = next(item for item in state["artifacts"] if item["path"] == ".dsh/DSH.md")
        self.assertEqual(item["cleanup"], "review")

    def test_trellis_library_is_not_a_false_positive(self):
        (self.root / "trellis-library").mkdir()
        (self.root / "trellis-library" / "note.md").write_text("普通项目资产\n", encoding="utf-8")
        (self.root / "README.md").write_text("这里说明 trellis-library 的用途\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])

    def test_user_permissions_are_not_a_false_positive(self):
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "settings.local.json").write_text(json.dumps({
            "permissions": {"allow": ["Bash(trellis init:*)", "Read(.trellis/spec/**)"]}
        }), encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])


class MigrationStateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".trellis" / "spec").mkdir(parents=True)
        (self.root / ".trellis" / "spec" / "rule.md").write_text("# old\n", encoding="utf-8")
        (self.root / ".wf" / "spec").mkdir(parents=True)
        (self.root / ".wf" / "install").mkdir(parents=True)
        (self.root / ".wf" / "spec" / "rule.md").write_text(RULE, encoding="utf-8")

    def _record(self, **overrides):
        entry = {
            "source": ".trellis/spec/rule.md",
            "disposition": "migrated",
            "target": ".wf/spec/rule.md",
            "reason": "通用规则",
            "reviewed_at": "2026-12-08T12:00:00Z",
            "by": "ai:test",
            "stale_removed": "删除了 Trellis 专属引用",
            "evidence": "对照 src/ 当前目录",
        }
        entry.update(overrides)
        record = {
            "schema_version": 1,
            "source_root": ".trellis/spec",
            "sources": [{"path": ".trellis/spec/rule.md",
                         "digest": records.file_digest(self.root / ".trellis" / "spec" / "rule.md")}],
            "entries": [entry],
        }
        (self.root / ".wf" / "install" / "trellis-migration.json").write_text(
            json.dumps(record, ensure_ascii=False), encoding="utf-8")
        return record

    def test_complete_record_passes(self):
        self._record()
        state = trellis.migration_state(self.root)
        self.assertTrue(state["ok"], state["problems"])
        self.assertEqual(state["sources"], 1)
        self.assertEqual(state["migrated"], 1)

    def test_missing_stale_fields_block(self):
        self._record(stale_removed="", evidence="")
        state = trellis.migration_state(self.root)
        self.assertFalse(state["ok"])
        self.assertTrue(any("stale_removed" in item for item in state["problems"]))
        self.assertTrue(any("evidence" in item for item in state["problems"]))

    def test_target_with_trellis_marker_blocks(self):
        (self.root / ".wf" / "spec" / "rule.md").write_text(
            RULE + "\n见 .trellis/spec/old.md\n", encoding="utf-8")
        self._record()
        state = trellis.migration_state(self.root)
        self.assertFalse(state["ok"])
        self.assertTrue(any("Trellis/outdated markers" in item for item in state["problems"]))

    def test_trellis_library_reference_is_allowed(self):
        (self.root / ".wf" / "spec" / "rule.md").write_text(
            RULE + "\n项目资产 `trellis-library/` 不受影响。\n", encoding="utf-8")
        self._record()
        state = trellis.migration_state(self.root)
        self.assertTrue(state["ok"], state["problems"])

    def test_missing_source_disposition_blocks(self):
        (self.root / ".trellis" / "spec" / "other.md").write_text("# other\n", encoding="utf-8")
        self._record()
        state = trellis.migration_state(self.root)
        self.assertFalse(state["ok"])
        self.assertIn(".trellis/spec/other.md", state["missing"])

    def test_dropped_requires_reason(self):
        (self.root / ".trellis" / "spec" / "other.md").write_text("# other\n", encoding="utf-8")
        record = self._record()
        record["sources"].append({"path": ".trellis/spec/other.md",
                                  "digest": records.file_digest(self.root / ".trellis" / "spec" / "other.md")})
        record["entries"].append({"source": ".trellis/spec/other.md", "disposition": "dropped",
                                  "reviewed_at": "2026-12-08T12:00:00Z", "by": "ai:test"})
        (self.root / ".wf" / "install" / "trellis-migration.json").write_text(
            json.dumps(record, ensure_ascii=False), encoding="utf-8")
        state = trellis.migration_state(self.root)
        self.assertFalse(state["ok"])
        self.assertTrue(any("dropped requires" in item for item in state["problems"]))


class GateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".trellis").mkdir()
        self.ctx = SimpleNamespace(root=str(self.root))

    def test_business_write_blocks(self):
        result = trellis.gate(self.ctx, "task-new")
        self.assertIsNotNone(result)
        self.assertEqual(result["code"], "WF_FLOW_CONFLICT")
        self.assertTrue(result["facts"]["trellis"]["present"])

    def test_read_only_and_recovery_allowed(self):
        for command in ("status", "spec", "enable", "repair", "uninstall"):
            self.assertIsNone(trellis.gate(self.ctx, command), command)

    def test_first_command_parser(self):
        self.assertEqual(cli._first_command(["--json", "status"]), "status")
        self.assertEqual(cli._first_command(["--envelope", "{}", "task-start"]), "task-start")
        self.assertEqual(cli._first_command(["task-start", "--help"]), "help")
        self.assertEqual(cli._first_command(["--version"]), "version")


class InstallCluesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_install_clues_detect_hook_and_residual(self):
        (self.root / ".trellis").mkdir()
        (self.root / ".claude" / "hooks").mkdir(parents=True)
        (self.root / ".claude" / "hooks" / "session-start.py").write_text("print('x')\n",
                                                                          encoding="utf-8")
        (self.root / ".claude" / "settings.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [{"command": "python3 .claude/hooks/session-start.py"}]}]}
        }), encoding="utf-8")
        clues = install.trellis_clues(str(self.root))
        items = {item["path"]: item for item in clues}
        self.assertIn(".trellis/", items)
        self.assertIn(".claude/hooks/session-start.py", items)
        self.assertIn(".claude/settings.json", items)
        self.assertEqual(items[".trellis/"]["cleanup"], "review")
        self.assertEqual(items[".claude/hooks/session-start.py"]["cleanup"], "delete")
        self.assertEqual(items[".claude/settings.json"]["cleanup"], "strip")
        self.assertTrue(install.trellis_checklist())

    def test_install_clues_ignore_trellis_library(self):
        (self.root / "trellis-library").mkdir()
        (self.root / "trellis-library" / "note.md").write_text("普通项目资产\n", encoding="utf-8")
        (self.root / "README.md").write_text("说明 trellis-library\n", encoding="utf-8")
        self.assertEqual(install.trellis_clues(str(self.root)), [])


if __name__ == "__main__":
    unittest.main()
