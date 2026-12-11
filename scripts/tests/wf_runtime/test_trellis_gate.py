"""Trellis 一次性迁移验收 + 活跃集成硬门（2026-12-09 收敛）。

覆盖：
- 检测面：`.trellis/`、托管块、平台 `trellis-*`/hook 文件、host hook 条目、DSH 指令文档；
- 线索面：`.gitattributes`/`.gitignore`、`.codex/config.toml` 注释、JSON 解析异常不阻断；
- 反例：普通 Codex 配置/项目资产名/`.github/workflows` 同名文件不误报；
- 迁移记录：源资料仍在时校验 sources/去向/target 可读；源资料删除后不再重验；
- 吸收来源：共享/归档/`status=completed` 未归档任务的 research `.md`、workspace `.md`、
  `tasks/**` jsonl 计数；未完成任务（含 status 缺失/不可解析）忽略；
- 门禁：业务写阻断，只读/诊断/`--draft`/`--preview`/repair/uninstall 放行。
"""

import json
import shutil
import sys
import tempfile
import unittest
import unittest.mock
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
        (self.root / ".claude" / "hooks" / "inject-spec-context.py").write_text(
            "print('.trellis/config.yaml')\n", encoding="utf-8")
        (self.root / ".claude" / "settings.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [{"command": "python3 .claude/hooks/inject-spec-context.py"}]}]}
        }), encoding="utf-8")
        (self.root / ".gitattributes").write_text(".trellis/workspace/*/journal-*.md merge=union\n",
                                                  encoding="utf-8")
        state = trellis.detect(self.root, deep=True)
        items = {item["path"]: item for item in state["artifacts"]}
        clues = {item["path"]: item for item in state["clues"]}
        self.assertIn(".claude/commands/trellis", items)
        self.assertIn(".claude/hooks/inject-spec-context.py", items)
        self.assertIn(".claude/settings.json", items)
        self.assertNotIn(".gitattributes", items)
        self.assertIn(".gitattributes", clues)
        self.assertEqual(items[".claude/commands/trellis"]["cleanup"], "delete")
        self.assertEqual(items[".claude/hooks/inject-spec-context.py"]["cleanup"], "delete")
        self.assertEqual(items[".claude/settings.json"]["cleanup"], "strip")
        self.assertEqual(clues[".gitattributes"]["cleanup"], "strip")

    def test_generic_hook_basename_without_trellis_content_is_ignored(self):
        (self.root / ".claude" / "hooks").mkdir(parents=True)
        (self.root / ".claude" / "hooks" / "session-start.py").write_text(
            "print('user hook')\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertEqual(state["clues"], [])

    def test_shared_platform_doc_with_history_mention_is_a_clue(self):
        (self.root / ".dsh").mkdir()
        (self.root / ".dsh" / "DSH.md").write_text("# We migrated from Trellis\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        item = next(item for item in state["clues"] if item["path"] == ".dsh/DSH.md")
        self.assertEqual(item["cleanup"], "review")

    def test_shared_platform_doc_with_history_command_example_is_a_clue(self):
        (self.root / ".dsh").mkdir()
        (self.root / ".dsh" / "DSH.md").write_text(
            "# 历史说明\n\n以前用 trellis init --dsh，现已移除。\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        item = next(item for item in state["clues"] if item["path"] == ".dsh/DSH.md")
        self.assertEqual(item["cleanup"], "review")

    def test_shared_platform_doc_with_managed_block_is_present(self):
        (self.root / ".dsh").mkdir()
        (self.root / ".dsh" / "DSH.md").write_text(
            "<!-- TRELLIS:START -->\ntrellis init --dsh\n<!-- TRELLIS:END -->\n",
            encoding="utf-8")
        state = trellis.detect(self.root)
        item = next(item for item in state["artifacts"] if item["path"] == ".dsh/DSH.md")
        self.assertEqual(item["cleanup"], "review")

    def test_settings_local_hook_is_visible_in_light_scan(self):
        """2026-12-11：删掉 `.trellis/` 但宿主 hook 仍在加载时，轻量面也必须阻断。"""
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "settings.local.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [
                {"command": "python3 .claude/hooks/inject-spec-context.py"}]}]}
        }), encoding="utf-8")
        fast = trellis.detect(self.root)
        self.assertTrue(fast["present"])
        self.assertEqual(fast["artifacts"][0]["path"], ".claude/settings.local.json")
        deep = trellis.status_facts(self.root, deep=True)
        self.assertTrue(deep["trellis"]["present"])
        self.assertEqual(deep["trellis"]["artifacts"][0]["path"], ".claude/settings.local.json")

    def test_known_hook_file_with_trellis_reference_blocks_light_scan(self):
        (self.root / ".codex" / "hooks").mkdir(parents=True)
        (self.root / ".codex" / "hooks" / "inject-spec-context.py").write_text(
            "print('.trellis/config.yaml')\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertTrue(state["present"])
        self.assertEqual(state["artifacts"][0]["path"], ".codex/hooks/inject-spec-context.py")

    def test_history_mention_is_not_a_managed_block(self):
        (self.root / "AGENTS.md").write_text(
            "# AGENTS\n\nWe removed the old `TRELLIS:START` block.\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertEqual(state["artifacts"], [])

    def test_closed_window_does_not_scan_platform_roots(self):
        with unittest.mock.patch.object(trellis, "_scan_platform_root") as scan:
            state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        scan.assert_not_called()

    def test_leftover_platform_skill_needs_deep_scan_after_window_closed(self):
        (self.root / ".claude" / "skills" / "trellis-x").mkdir(parents=True)
        fast = trellis.detect(self.root)
        self.assertFalse(fast["present"])
        deep = trellis.detect(self.root, deep=True)
        self.assertTrue(deep["present"])
        self.assertEqual(deep["artifacts"][0]["path"], ".claude/skills/trellis-x")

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

    def test_plain_codex_fallback_is_not_trellis(self):
        (self.root / ".codex").mkdir()
        (self.root / ".codex" / "config.toml").write_text(
            'project_doc_fallback_filenames = ["TEAM.md"]\n[agents]\nmax_depth = 1\n',
            encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertEqual(state["clues"], [])

    def test_json_top_level_null_is_not_a_scan_error(self):
        (self.root / ".cursor").mkdir()
        (self.root / ".cursor" / "mcp.json").write_text("null", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertEqual(state["clues"], [])

    def test_github_workflow_name_collision_is_ignored(self):
        (self.root / ".github" / "workflows").mkdir(parents=True)
        (self.root / ".github" / "workflows" / "trellis-library-ci.yml").write_text(
            "name: ci\n", encoding="utf-8")
        state = trellis.detect(self.root)
        self.assertFalse(state["present"])
        self.assertEqual(state["artifacts"], [])

    def test_inert_gitignore_line_is_a_clue_only(self):
        (self.root / ".gitignore").write_text("/.trellis\n", encoding="utf-8")
        state = trellis.detect(self.root, deep=True)
        self.assertFalse(state["present"])
        self.assertEqual([item["path"] for item in state["clues"]], [".gitignore"])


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
        self.assertTrue(state["acceptance_evidence"])

    def test_missing_stale_fields_block(self):
        self._record(stale_removed="", evidence="")
        state = trellis.migration_state(self.root)
        self.assertFalse(state["ok"])
        self.assertFalse(state["acceptance_evidence"])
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

    def test_obsolete_source_entry_does_not_block(self):
        record = self._record()
        record["sources"].append({"path": ".trellis/spec/gone.md", "digest": None})
        record["entries"].append({"source": ".trellis/spec/gone.md", "disposition": "dropped",
                                  "reason": "已被并入 rule.md",
                                  "reviewed_at": "2026-12-08T12:00:00Z", "by": "ai:test"})
        (self.root / ".wf" / "install" / "trellis-migration.json").write_text(
            json.dumps(record, ensure_ascii=False), encoding="utf-8")
        state = trellis.migration_state(self.root)
        self.assertTrue(state["ok"], state["problems"])
        self.assertEqual(state["obsolete_sources"], [".trellis/spec/gone.md"])

    def test_disabled_target_is_still_readable(self):
        (self.root / ".wf" / "spec" / "rule.md").write_text(
            RULE.replace('status: "active"', 'status: "disabled"')
                .replace('verified_at: "2026-12-08"\n', "")
                .replace('counterexample: "把同一个校验函数复制到第二个脚本。"\n', ""),
            encoding="utf-8")
        self._record()
        state = trellis.migration_state(self.root)
        self.assertTrue(state["ok"], state["problems"])

    def test_source_gone_closes_migration_without_revalidation(self):
        self._record()
        (self.root / ".wf" / "spec" / "rule.md").unlink()
        shutil.rmtree(self.root / ".trellis")
        state = trellis.migration_state(self.root)
        self.assertEqual(state["phase"], "closed")
        self.assertTrue(state["ok"], state["problems"])
        self.assertEqual(state["problems"], [])
        self.assertFalse(state["acceptance_evidence"])

    def test_unfinished_task_research_is_not_a_migration_source(self):
        active = self.root / ".trellis" / "tasks" / "12-09-active" / "research"
        active.mkdir(parents=True)
        (active / "note.md").write_text("# note\n", encoding="utf-8")
        self._record()
        state = trellis.migration_state(self.root)
        self.assertTrue(state["ok"], state["problems"])
        self.assertEqual(state["missing"], [])


class AbsorptionFactsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".trellis" / "spec").mkdir(parents=True)
        (self.root / ".trellis" / "spec" / "rule.md").write_text("# old\n", encoding="utf-8")
        (self.root / ".trellis" / "tasks" / "research").mkdir(parents=True)
        (self.root / ".trellis" / "tasks" / "research" / "shared.md").write_text(
            "# shared\n", encoding="utf-8")
        archived = self.root / ".trellis" / "tasks" / "archive" / "2026-12" / "done" / "research"
        archived.mkdir(parents=True)
        (archived / "finished.md").write_text("# finished\n", encoding="utf-8")
        (self.root / ".trellis" / "tasks" / "archive" / "2026-12" / "done" / "check.jsonl").write_text(
            "{}\n", encoding="utf-8")
        completed = self.root / ".trellis" / "tasks" / "12-09-done"
        (completed / "research").mkdir(parents=True)
        (completed / "research" / "completed.md").write_text("# completed\n", encoding="utf-8")
        (completed / "task.json").write_text('{"status": "completed"}', encoding="utf-8")
        (completed / "implement.jsonl").write_text("{}\n", encoding="utf-8")
        active = self.root / ".trellis" / "tasks" / "12-09-active" / "research"
        active.mkdir(parents=True)
        (active / "unfinished.md").write_text("# unfinished\n", encoding="utf-8")
        (self.root / ".trellis" / "tasks" / "12-09-active" / "task.json").write_text(
            '{"status": "in_progress"}', encoding="utf-8")
        (self.root / ".trellis" / "tasks" / "12-09-active" / "debug.jsonl").write_text(
            "{}\n", encoding="utf-8")
        workspace = self.root / ".trellis" / "workspace" / "dev"
        workspace.mkdir(parents=True)
        (workspace / "journal-1.md").write_text("a\nb\nc\n", encoding="utf-8")

    def test_inventory_separates_finished_and_unfinished(self):
        facts = trellis.absorption_facts(self.root)
        self.assertEqual(facts["research"]["files"], 3)
        self.assertIn(".trellis/tasks/research/shared.md", facts["research"]["sample"])
        self.assertIn(".trellis/tasks/archive/2026-12/done/research/finished.md",
                      facts["research"]["sample"])
        self.assertIn(".trellis/tasks/12-09-done/research/completed.md",
                      facts["research"]["sample"])
        self.assertNotIn(".trellis/tasks/12-09-active/research/unfinished.md",
                         facts["research"]["sample"])
        self.assertEqual(facts["context_lists"]["files"], 3)
        self.assertFalse(facts["context_lists"]["absorb"])
        self.assertEqual(facts["unfinished_tasks"]["count"], 1)
        self.assertEqual(facts["unfinished_tasks"]["names"],
                         [".trellis/tasks/12-09-active"])
        self.assertEqual(facts["unfinished_tasks"]["research_files"], 1)
        self.assertTrue(facts["unfinished_tasks"]["ignored"])
        self.assertEqual(facts["workspace"]["files"], 1)
        self.assertEqual(facts["workspace"]["sample"][0]["lines"], 3)

    def test_missing_task_status_is_treated_as_unfinished(self):
        unknown = self.root / ".trellis" / "tasks" / "12-09-unknown" / "research"
        unknown.mkdir(parents=True)
        (unknown / "note.md").write_text("# note\n", encoding="utf-8")
        facts = trellis.absorption_facts(self.root)
        self.assertIn(".trellis/tasks/12-09-unknown",
                      facts["unfinished_tasks"]["names"])
        self.assertNotIn(".trellis/tasks/12-09-unknown/research/note.md",
                         facts["research"]["sample"])
        self.assertEqual(facts["unfinished_tasks"]["research_files"], 2)

    def test_samples_are_capped_and_truncation_is_reported(self):
        research = self.root / ".trellis" / "tasks" / "research"
        for index in range(13):
            (research / f"note-{index}.md").write_text("# note\n", encoding="utf-8")
        workspace = self.root / ".trellis" / "workspace" / "dev"
        for index in range(21):
            (workspace / f"journal-{index}.md").write_text("a\n", encoding="utf-8")
        facts = trellis.absorption_facts(self.root)
        self.assertEqual(facts["research"]["files"], 3 + 13)
        self.assertEqual(len(facts["research"]["sample"]), 12)
        self.assertTrue(facts["research"]["truncated"])
        self.assertEqual(facts["workspace"]["files"], 21)
        self.assertEqual(len(facts["workspace"]["sample"]), 20)
        self.assertTrue(facts["workspace"]["truncated"])

    def test_status_facts_adds_absorption_only_while_window_open(self):
        state = trellis.status_facts(self.root)
        self.assertIn("absorption", state)
        self.assertIn("checklist", state)
        shutil.rmtree(self.root / ".trellis")
        state = trellis.status_facts(self.root)
        self.assertNotIn("absorption", state)
        self.assertNotIn("checklist", state)

    def test_short_status_can_skip_absorption(self):
        state = trellis.status_facts(self.root, absorption=False)
        self.assertNotIn("absorption", state)
        self.assertIn("checklist", state)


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

    def test_draft_and_preview_are_read_only(self):
        self.assertTrue(cli._declared_read_only("archive", ["archive", "--task", "t", "--draft"]))
        self.assertTrue(cli._declared_read_only("stop", ["stop", "--task", "t", "--preview"]))
        self.assertFalse(cli._declared_read_only("archive", ["archive", "--task", "t"]))
        # 取值旗标吃掉同名 token 时不算只读，避免用参数值绕过门禁
        self.assertFalse(cli._declared_read_only(
            "archive", ["archive", "--task", "t", "--quote", "--draft"]))
        # 草稿旗标与正式分支同给时按正式动作处理
        self.assertFalse(cli._declared_read_only(
            "archive", ["archive", "--task", "t", "--draft", "--from-draft", "f"]))
        self.assertFalse(cli._declared_read_only(
            "archive", ["archive", "--task", "t", "--draft", "--commit-delivery"]))
        self.assertFalse(cli._declared_read_only(
            "task-approve", ["task-approve", "--task", "t", "--draft", "--approve"]))
        self.assertIsNone(trellis.gate(self.ctx, "archive", read_only=True))
        self.assertIsNotNone(trellis.gate(self.ctx, "archive"))

    def test_status_deep_is_a_declared_read_only_flag(self):
        self.assertIn("--deep", cli.COMMAND_FLAGS["status"])
        self.assertIn("--deep", cli.COMMAND_BOOL_FLAGS["status"])
        cli.validate_usage("status", ["--deep"])

    def test_dsh_history_command_example_does_not_block_gate(self):
        shutil.rmtree(self.root / ".trellis")
        (self.root / ".dsh").mkdir()
        (self.root / ".dsh" / "DSH.md").write_text(
            "# 历史说明\n\n以前用 trellis init --dsh，现已移除。\n", encoding="utf-8")
        self.assertIsNone(trellis.gate(self.ctx, "task-new"))

    def test_definition_validate_and_draft_entries_are_read_only(self):
        self.assertTrue(cli._declared_read_only("definition", ["definition", "validate", "--id", "x"]))
        self.assertFalse(cli._declared_read_only("definition", ["definition", "prepare", "--id", "x"]))
        self.assertTrue(cli._declared_read_only(
            "review-decide", ["review-decide", "--task", "t", "--main-review-draft", "out"]))
        self.assertTrue(cli._declared_read_only("run", ["run", "locate", "--run", "r"]))
        self.assertTrue(cli._declared_read_only(
            "run", ["run", "terminate", "--run", "r", "--preview", "--plan", "f"]))
        self.assertFalse(cli._declared_read_only(
            "run", ["run", "finish", "--run", "r", "--draft", "--decision", "f"]))
        self.assertFalse(cli._declared_read_only(
            "review-decide", ["review-decide", "--task", "t", "--main-review-draft", "out",
                              "--main-review", "f"]))

    def test_history_mention_does_not_block_but_exact_block_does(self):
        shutil.rmtree(self.root / ".trellis")
        (self.root / "AGENTS.md").write_text(
            "# AGENTS\n\nWe removed the old `TRELLIS:START` block.\n", encoding="utf-8")
        self.assertIsNone(trellis.gate(self.ctx, "task-new"))
        (self.root / "AGENTS.md").write_text(
            "# AGENTS\n<!-- TRELLIS:START -->\nx\n<!-- TRELLIS:END -->\n", encoding="utf-8")
        self.assertIsNotNone(trellis.gate(self.ctx, "task-new"))

    def test_closed_migration_does_not_block(self):
        (self.root / ".wf" / "install").mkdir(parents=True)
        (self.root / ".wf" / "install" / "trellis-migration.json").write_text(
            json.dumps({"schema_version": 1, "sources": "broken", "entries": []}),
            encoding="utf-8")
        shutil.rmtree(self.root / ".trellis")
        self.assertIsNone(trellis.gate(self.ctx, "task-new"))

    def test_closed_window_leftover_platform_skill_is_not_a_daily_gate(self):
        # 平台残留属于迁移期盘点（deep=True / install 预览）；窗口关闭后的日常
        # 检查不再遍历平台目录，避免把一次性清理拖成永久扫描。
        shutil.rmtree(self.root / ".trellis")
        (self.root / ".claude" / "skills" / "trellis-x").mkdir(parents=True)
        self.assertIsNone(trellis.gate(self.ctx, "task-new"))
        self.assertTrue(trellis.detect(self.root, deep=True)["present"])

    def test_inert_clues_do_not_block(self):
        shutil.rmtree(self.root / ".trellis")
        (self.root / ".gitignore").write_text("/.trellis\n", encoding="utf-8")
        (self.root / ".codex").mkdir()
        (self.root / ".codex" / "config.toml").write_text(
            "# Trellis notes\nproject_doc_fallback_filenames = [\"AGENTS.md\"]\n",
            encoding="utf-8")
        self.assertIsNone(trellis.gate(self.ctx, "task-new"))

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
        (self.root / ".claude" / "hooks" / "inject-spec-context.py").write_text(
            "print('.trellis/config.yaml')\n", encoding="utf-8")
        (self.root / ".claude" / "settings.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [{"command": "python3 .claude/hooks/inject-spec-context.py"}]}]}
        }), encoding="utf-8")
        clues = install.trellis_clues(str(self.root))
        items = {item["path"]: item for item in clues}
        self.assertIn(".trellis/", items)
        self.assertIn(".claude/hooks/inject-spec-context.py", items)
        self.assertIn(".claude/settings.json", items)
        self.assertEqual(items[".trellis/"]["cleanup"], "review")
        self.assertEqual(items[".claude/hooks/inject-spec-context.py"]["cleanup"], "delete")
        self.assertEqual(items[".claude/settings.json"]["cleanup"], "strip")
        runtime_steps = "\n".join(trellis.checklist())
        install_steps = "\n".join(install.trellis_checklist())
        for token in (".wf/install/trellis-migration.json", "cleanup", ".trellis/spec",
                      "research", "workspace", "journal", "jsonl", "未做完",
                      "不新建 Trellis 任务", "不要求逐文件登记",
                      "facts.trellis.migration", "不吸收", "不整册搬运",
                      "未做完的 Trellis 任务直接忽略"):
            self.assertIn(token, runtime_steps)
            self.assertIn(token, install_steps)

    def test_install_clues_ignore_trellis_library(self):
        (self.root / "trellis-library").mkdir()
        (self.root / "trellis-library" / "note.md").write_text("普通项目资产\n", encoding="utf-8")
        (self.root / "README.md").write_text("说明 trellis-library\n", encoding="utf-8")
        self.assertEqual(install.trellis_clues(str(self.root)), [])

    def test_install_clues_detect_claude_settings_local(self):
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "settings.local.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [
                {"command": "python3 .claude/hooks/inject-spec-context.py"}]}]}
        }), encoding="utf-8")
        clues = install.trellis_clues(str(self.root))
        self.assertEqual([item["path"] for item in clues], [".claude/settings.local.json"])

    def test_install_clues_use_exact_managed_blocks(self):
        (self.root / "AGENTS.md").write_text(
            "# AGENTS\n\nWe removed the old `TRELLIS:START` block.\n", encoding="utf-8")
        self.assertEqual(install.trellis_clues(str(self.root)), [])
        (self.root / "AGENTS.md").write_text(
            "# AGENTS\n<!-- TRELLIS:START -->\nx\n<!-- TRELLIS:END -->\n", encoding="utf-8")
        clues = install.trellis_clues(str(self.root))
        self.assertEqual([item["path"] for item in clues], ["AGENTS.md"])

    def test_install_clues_ignore_plain_codex_and_github_workflow(self):
        (self.root / ".codex").mkdir()
        (self.root / ".codex" / "config.toml").write_text(
            'project_doc_fallback_filenames = ["TEAM.md"]\n', encoding="utf-8")
        (self.root / ".github" / "workflows").mkdir(parents=True)
        (self.root / ".github" / "workflows" / "trellis-library-ci.yml").write_text(
            "name: ci\n", encoding="utf-8")
        self.assertEqual(install.trellis_clues(str(self.root)), [])


if __name__ == "__main__":
    unittest.main()
