"""具体命中由机制登记为策展事实（2026-12-07：去掉重复登记）。

机制已经按批准的具体路径算出"这条规则落在本任务范围"——策展登记只是把这个可推导事实
记下来；AI 仍要读全正文，读到后判断"不适用"可以经 `task-curate` 覆写 purpose。
通配触碰面不预登记（推迟到 Check 按实际交付路径判定）。

区分力：去掉 `matched_curation_entries`（回到"先策展才让开工"），
`test_concrete_match_is_registered_without_task_curate` 即红。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import (check as check_mod, cli, records, review as review_mod,
                   scope as scope_mod, spec as spec_mod, tasks)  # noqa: E402

RULE = """---
schema_version: 1
paths: ["src/a.py"]
status: "active"
verified_at: "2026-12-07"
author: "human"
counterexample: "不算违反：只读核对。"
check: "grep -n x"
---

# 规则正文
"""


class _Ctx:
    def __init__(self, root, key="sess-spec"):
        self.root = root
        self._key = key

    def key(self, required=True):
        return self._key


class MatchedCurationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        rules = self.root / ".wf/spec/rules"
        rules.mkdir(parents=True)
        (rules / "a.md").write_text(RULE, encoding="utf-8")
        (self.root / "src").mkdir()
        (self.root / "src/a.py").write_text("a = 1\n", encoding="utf-8")
        self.ctx = _Ctx(str(self.root))

    def tearDown(self):
        self._tmp.cleanup()

    def _task(self, touch=("src/a.py",), curation=None):
        return {"id": "t-spec", "plan": {"touch_paths": list(touch)}, "curation": curation or []}

    def test_concrete_match_is_registered_without_task_curate(self):
        entries = tasks.matched_curation_entries(self.ctx, self._task())
        self.assertEqual([entry["path"] for entry in entries], [".wf/spec/rules/a.md"])
        self.assertTrue(entries[0]["auto"])
        self.assertIn("auto:", entries[0]["purpose"])

    def test_existing_curation_is_not_duplicated(self):
        task = self._task(curation=[{"path": ".wf/spec/rules/a.md", "purpose": "人写的依据"}])
        self.assertEqual(tasks.matched_curation_entries(self.ctx, task), [])

    def test_wildcard_surface_is_deferred(self):
        self.assertEqual(tasks.matched_curation_entries(self.ctx, self._task(("src/**",))), [])

    def test_auto_entry_satisfies_curation_and_read_is_guidance(self):
        task = self._task()
        paths = [entry["path"] for entry in tasks.matched_curation_entries(self.ctx, task)]
        state = tasks.spec_read_state(self.ctx, task, extra_curated=paths)
        # S3：curation 已满足；本会话读没读不再阻断（读是指引）。
        self.assertTrue(state["complete"], state)


class DigestChangedStillBlocksTest(unittest.TestCase):
    def test_curated_content_change_is_reported(self):
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            rule = rules / "a.md"
            rule.write_text(RULE, encoding="utf-8")
            ctx = _Ctx(root)
            old_digest = records.file_digest(str(rule))
            old_info = spec_mod.load_spec(root, ".wf/spec/rules/a.md")
            task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]},
                    "curation": [{"path": ".wf/spec/rules/a.md", "digest": old_digest,
                                  "substantive_digest": spec_mod.rule_digest(old_info["metadata"]),
                                  "purpose": "auto"}]}
            rule.write_text(RULE.replace('check: "grep -n x"', 'check: "grep -n y"'), encoding="utf-8")
            state = tasks.spec_read_state(ctx, task)
            self.assertFalse(state["complete"])
            self.assertEqual(state["missing"][0]["reason"], "substantive rule changed since curation")


class PureDocumentRuleCurationTest(unittest.TestCase):
    """纯文档规则（无 check/clauses）的当前 schema 实质摘要就是 None，不能被当成旧记录。"""

    PURE = """---
schema_version: 1
paths: ["src/a.py"]
status: "active"
verified_at: "2026-12-07"
author: "human"
counterexample: "不算违反：只读核对。"
---

# 纯文档规则
"""

    def test_curated_pure_rule_is_complete_after_curation(self):
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            rule = rules / "a.md"
            rule.write_text(self.PURE, encoding="utf-8")
            ctx = _Ctx(root)
            task = {"id": "t-pure", "plan": {"touch_paths": ["src/a.py"]}}
            entries = tasks.matched_curation_entries(ctx, task)
            state = tasks.spec_read_state(ctx, task, extra_curated=[
                entry["path"] for entry in entries])
            self.assertTrue(state["complete"], state)

    def test_pure_rule_check_anchor_uses_none_not_file_digest(self):
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            (rules / "a.md").write_text(self.PURE, encoding="utf-8")
            ctx = _Ctx(root)
            task = {"id": "t-pure", "plan": {"touch_paths": ["src/a.py"]}}
            versions = check_mod.spec_versions(
                ctx, task, classified={"buckets": {"e": ["src/a.py"]}})
            self.assertEqual(versions[0]["digest"], None)


if __name__ == "__main__":
    unittest.main()

class CheckAndPruneCurationTest(unittest.TestCase):
    """Check 按实际交付路径登记已读规则；重新批准按新面收回不再命中的自动条目。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        rules = self.root / ".wf/spec/rules"
        rules.mkdir(parents=True)
        (rules / "a.md").write_text(RULE, encoding="utf-8")
        (rules / "b.md").write_text(RULE.replace('["src/a.py"]', '["src/b.py"]'), encoding="utf-8")
        (self.root / ".wf/baseline.md").write_text("# 基线\n", encoding="utf-8")
        (self.root / ".wf/project-config.json").write_text('{"schema_version": 1}\n',
                                                          encoding="utf-8")
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
        import subprocess
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.email=t@e", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        # 交付路径必须是"本任务实际触碰的未提交路径"，否则 Check 的对象集合为空
        (self.root / "src" / "a.py").write_text("a = 2\n", encoding="utf-8")
        self.ctx = _Ctx(str(self.root))
        self.task = {"id": "t-check", "status": "in_progress", "phase": "check",
                     "baseline_head": None,
                     "entry_snapshot": {"touch_paths": ["src/a.py"]},
                     "plan": {"version": "v1", "complexity": "light",
                              "touch_paths": ["src/a.py"], "acceptance": [],
                              "verifications": []},
                     "execution": {"required_steps": [], "actions": [],
                                   "human_decisions": [], "debug_declarations": []}}

    def tearDown(self):
        self._tmp.cleanup()

    def test_match_is_auto_curated_at_check_without_read_proof(self):
        from wflib import check
        coverage = check._spec_coverage(self.ctx, dict(self.task), [])
        self.assertEqual(coverage["auto_curated"], [".wf/spec/rules/a.md"])
        self.assertEqual(coverage["missing_curation"], [])

    def test_explicit_none_conflicts_with_actual_match(self):
        from wflib import check
        task = dict(self.task, curation_declared_none={"purpose": "人写：无相关规则"})
        coverage = check._spec_coverage(self.ctx, task, [])
        self.assertEqual(coverage["auto_curated"], [])
        self.assertEqual(coverage["missing_curation"], [".wf/spec/rules/a.md"])

    def test_prune_drops_stale_auto_entries_only(self):
        task = {"curation": [
            {"path": ".wf/spec/rules/a.md", "purpose": "auto: 旧面", "auto": True},
            {"path": ".wf/spec/rules/b.md", "purpose": "auto: 旧面", "auto": True},
            {"path": ".wf/spec/rules/b.md", "purpose": "我写的依据"},
        ]}
        pruned = tasks.pruned_curation_entries(self.ctx, task, ["src/a.py"])
        self.assertEqual(pruned, [".wf/spec/rules/b.md"], "只收回不再命中的 auto 条目")

    def test_wildcard_surface_does_not_prune(self):
        task = {"curation": [{"path": ".wf/spec/rules/b.md", "purpose": "auto: x", "auto": True}]}
        self.assertEqual(tasks.pruned_curation_entries(self.ctx, task, ["src/**"]), [])

    def test_curation_records_replay_is_idempotent(self):
        """prepare/定稿重读记录后必须重放自动策展，且按路径幂等。"""
        task = {"curation": [{"path": ".wf/spec/rules/b.md", "purpose": "已有"}]}
        records_ = [{"path": ".wf/spec/rules/a.md", "digest": "sha256:x", "purpose": "auto"},
                    {"path": ".wf/spec/rules/b.md", "digest": "sha256:y", "purpose": "auto"}]
        tasks.apply_curation_records(task, records_)
        self.assertEqual([entry["path"] for entry in task["curation"]],
                         [".wf/spec/rules/b.md", ".wf/spec/rules/a.md"])
        tasks.apply_curation_records(task, records_)
        self.assertEqual(len(task["curation"]), 2, "重放同一批不得重复登记")

    def test_curation_entries_skip_existing_and_structure(self):
        task = {"curation": [{"path": ".wf/spec/rules/a.md", "purpose": "已有"}]}
        entries = tasks.curation_entries_for_paths(self.ctx, task, [".wf/spec/rules/a.md",
                                                                   ".wf/spec/index.md"])
        self.assertEqual(entries, [])


class SubstantiveCurationDigestTest(unittest.TestCase):
    RULE = '''---
schema_version: 1
paths: ["src/**"]
status: "active"
verified_at: "2026-01-01"
author: "human"
counterexample: "反例"
check: "grep -n x"
---

# 规则
'''

    def test_formatting_only_change_does_not_block(self):
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            rule = rules / "a.md"
            rule.write_text(self.RULE, encoding="utf-8")
            ctx = _Ctx(root)
            info = spec_mod.load_spec(root, ".wf/spec/rules/a.md")
            entry = {"path": ".wf/spec/rules/a.md",
                     "digest": records.file_digest(str(rule)),
                     "substantive_digest": spec_mod.rule_digest(info["metadata"])}
            rule.write_text(self.RULE.replace("# 规则", "#   规则   "), encoding="utf-8")
            task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]},
                    "curation": [entry]}
            state = tasks.spec_read_state(ctx, task)
            self.assertTrue(state["complete"], state)

    def test_legacy_record_without_substantive_digest_falls_back_to_file_digest(self):
        """旧记录没有 substantive_digest：D1 起不再回退，必须重新策展。"""
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            rule = rules / "a.md"
            rule.write_text(self.RULE, encoding="utf-8")
            ctx = _Ctx(root)
            entry = {"path": ".wf/spec/rules/a.md",
                     "digest": records.file_digest(str(rule))}
            rule.write_text(self.RULE.replace('check: "grep -n x"', 'check: "grep -n y"'), encoding="utf-8")
            task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]},
                    "curation": [entry]}
            state = tasks.spec_read_state(ctx, task)
            self.assertFalse(state["complete"])
            self.assertIn("legacy curation entry lacks substantive_digest", state["missing"][0]["reason"])

    def test_substantive_change_blocks(self):
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            rule = rules / "a.md"
            rule.write_text(self.RULE, encoding="utf-8")
            ctx = _Ctx(root)
            info = spec_mod.load_spec(root, ".wf/spec/rules/a.md")
            entry = {"path": ".wf/spec/rules/a.md",
                     "digest": records.file_digest(str(rule)),
                     "substantive_digest": spec_mod.rule_digest(info["metadata"])}
            rule.write_text(self.RULE.replace('check: "grep -n x"', 'check: "grep -n y"'), encoding="utf-8")
            task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]},
                    "curation": [entry]}
            state = tasks.spec_read_state(ctx, task)
            self.assertFalse(state["complete"])
            self.assertEqual(state["missing"][0]["reason"], "substantive rule changed since curation")

    def test_formatting_only_change_has_same_conclusion_across_stages(self):
        """同一规则只改排版：开工、Check、审查三处都判未变；实质变化三处都判变。"""
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            rule = rules / "a.md"
            rule.write_text(self.RULE, encoding="utf-8")
            ctx = _Ctx(root)
            info = spec_mod.load_spec(root, ".wf/spec/rules/a.md")
            entry = {"path": ".wf/spec/rules/a.md",
                     "digest": records.file_digest(str(rule)),
                     "substantive_digest": spec_mod.rule_digest(info["metadata"])}
            task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]},
                    "curation": [entry]}

            rule.write_text(self.RULE.replace("# 规则", "#   规则   "), encoding="utf-8")
            start = tasks.spec_read_state(ctx, task)
            self.assertTrue(start["complete"], start)
            with mock.patch.object(scope_mod, "classify_candidates",
                                   return_value={"buckets": {"e": []}}):
                versions = check_mod.spec_versions(ctx, task)
            self.assertEqual(versions[0]["digest"], entry["substantive_digest"])
            with mock.patch.object(review_mod, "curation_changed",
                                   wraps=review_mod.curation_changed), \
                    mock.patch.object(check_mod, "spec_versions", return_value=versions), \
                    mock.patch.object(scope_mod, "_expand_authorization_patterns", return_value=[]):
                _index, changed = review_mod.assertion_index(ctx, task)
            self.assertNotIn(".wf/spec/rules/a.md", changed)

            rule.write_text(self.RULE.replace('check: "grep -n x"', 'check: "grep -n y"'),
                            encoding="utf-8")
            start = tasks.spec_read_state(ctx, task)
            self.assertFalse(start["complete"])
            with mock.patch.object(scope_mod, "classify_candidates",
                                   return_value={"buckets": {"e": []}}):
                versions = check_mod.spec_versions(ctx, task)
            self.assertNotEqual(versions[0]["digest"], entry["substantive_digest"])
            with mock.patch.object(check_mod, "spec_versions", return_value=versions), \
                    mock.patch.object(scope_mod, "_expand_authorization_patterns", return_value=[]):
                _index, changed = review_mod.assertion_index(ctx, task)
            self.assertIn(".wf/spec/rules/a.md", changed)


class UnrelatedPathProblemTest(unittest.TestCase):
    def _write(self, root, name, paths):
        rules = Path(root) / ".wf/spec/rules"
        rules.mkdir(parents=True, exist_ok=True)
        (rules / name).write_text(
            f'''---
schema_version: 1
paths: {json.dumps(paths)}
status: "active"
verified_at: "2026-01-01"
author: "human"
counterexample: "反例"
---

# 规则
''', encoding="utf-8")

    def test_unrelated_path_error_is_not_a_match(self):
        with tempfile.TemporaryDirectory() as root:
            self._write(root, "other.md", ["other/**", "../bad/**"])
            _matched, unparsed = spec_mod.match(root, ["src/a.py"])
            path_items = [item for item in unparsed if item.get("kind") == "path"]
            self.assertTrue(path_items)
            self.assertFalse(path_items[0]["matches"])

    def test_related_path_error_is_a_match(self):
        with tempfile.TemporaryDirectory() as root:
            self._write(root, "src.md", ["src/**", "../bad/**"])
            _matched, unparsed = spec_mod.match(root, ["src/a.py"])
            path_items = [item for item in unparsed if item.get("kind") == "path"]
            self.assertTrue(path_items)
            self.assertTrue(path_items[0]["matches"])


class UnrelatedMetadataProblemTest(unittest.TestCase):
    def _write(self, root, name, paths, author="human"):
        rules = Path(root) / ".wf/spec/rules"
        rules.mkdir(parents=True, exist_ok=True)
        (rules / name).write_text(
            f'''---
schema_version: 1
paths: {json.dumps(paths)}
status: "active"
verified_at: "2026-01-01"
author: "{author}"
counterexample: "反例"
---

# 规则
''', encoding="utf-8")

    def test_unrelated_metadata_error_is_not_a_match(self):
        with tempfile.TemporaryDirectory() as root:
            self._write(root, "other.md", ["other/**"], author="not-a-valid-author")
            _matched, unparsed = spec_mod.match(root, ["src/a.py"])
            metadata = [item for item in unparsed if item.get("kind") == "metadata"]
            self.assertTrue(metadata)
            self.assertFalse(metadata[0]["matches"])

    def test_related_metadata_error_is_a_match(self):
        with tempfile.TemporaryDirectory() as root:
            self._write(root, "src.md", ["src/**"], author="not-a-valid-author")
            _matched, unparsed = spec_mod.match(root, ["src/a.py"])
            metadata = [item for item in unparsed if item.get("kind") == "metadata"]
            self.assertTrue(metadata)
            self.assertTrue(metadata[0]["matches"])


class MatchedBatchIgnoresUnrelatedMetadataTest(unittest.TestCase):
    def test_valid_rule_is_read_even_if_unrelated_rule_metadata_is_bad(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            (rules / "src.md").write_text('''---
schema_version: 1
paths: ["src/**"]
status: "active"
verified_at: "2026-01-01"
author: "human"
counterexample: "反例"
---

# src
''', encoding="utf-8")
            (rules / "other.md").write_text('''---
schema_version: 1
paths: ["other/**"]
status: "active"
verified_at: "2026-01-01"
author: "not-a-valid-author"
counterexample: "反例"
---

# other
''', encoding="utf-8")
            task_dir = Path(root) / ".wf/tasks/t-1"
            task_dir.mkdir(parents=True)
            (task_dir / "task.json").write_text(json.dumps({
                "id": "t-1", "title": "t", "status": "in_progress", "phase": "plan",
                "plan": {"touch_paths": ["src/a.py"]}}), encoding="utf-8")
            payload = cli.cmd_spec(SimpleNamespace(root=root, json_output=True), cli.Args(["--task", "t-1", "--matched"]))
            self.assertEqual(payload.get("code"), "WF_OK")
            paths = [item.get("path") for item in payload["facts"]["files"]]
            self.assertIn(".wf/spec/rules/src.md", paths)
            self.assertEqual([item.get("path") for item in payload["facts"]["unparsed"]],
                             [".wf/spec/rules/other.md"])


class SpecIncompleteExitTest(unittest.TestCase):
    def test_default_exit_is_actionable(self):
        from wflib import codes
        text = codes.exit_of("WF_SPEC_INCOMPLETE")
        self.assertIn("task-curate", text)
        self.assertNotIn("分批读取全文", text)


class MatchedBadRuleBlocksTest(unittest.TestCase):
    def _write(self, root, author="human"):
        rules = Path(root) / ".wf/spec/rules"
        rules.mkdir(parents=True)
        (rules / "src.md").write_text(
            f'''---
schema_version: 1
paths: ["src/**"]
status: "active"
verified_at: "2026-01-01"
author: "{author}"
counterexample: "反例"
---

# src
''', encoding="utf-8")

    def test_matched_metadata_problem_enters_path_problems(self):
        from types import SimpleNamespace
        from wflib import check as check_mod
        with tempfile.TemporaryDirectory() as root:
            self._write(root, author="bad")
            task = {"id": "t", "status": "in_progress", "phase": "execute",
                    "entry_snapshot": {"touch_paths": ["src/a.py"]}, "curation": []}
            with mock.patch.object(check_mod, "object_paths", return_value=["src/a.py"]):
                coverage = check_mod._spec_coverage(SimpleNamespace(root=root), task, [])
            self.assertEqual([item["path"] for item in coverage["path_problems"]],
                             [".wf/spec/rules/src.md"])

    def test_explicit_none_conflict_enters_missing_curation(self):
        from types import SimpleNamespace
        from wflib import check as check_mod
        with tempfile.TemporaryDirectory() as root:
            self._write(root, author="human")
            task = {"id": "t", "status": "in_progress", "phase": "execute",
                    "entry_snapshot": {"touch_paths": ["src/**"]}, "curation": [],
                    "curation_declared_none": {"at": "2026-01-01", "purpose": "none"}}
            with mock.patch.object(check_mod, "object_paths", return_value=["src/a.py"]):
                coverage = check_mod._spec_coverage(SimpleNamespace(root=root), task, [])
            self.assertEqual(coverage["missing_curation"], [".wf/spec/rules/src.md"])


class MatchedBatchAcceptsBadPathEntryTest(unittest.TestCase):
    def test_valid_rule_with_bad_sibling_path_still_reads(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            (rules / "src.md").write_text('''---
schema_version: 1
paths: ["src/**", "../bad/**"]
status: "active"
verified_at: "2026-01-01"
author: "human"
counterexample: "反例"
---

# src
''', encoding="utf-8")
            task_dir = Path(root) / ".wf/tasks/t-1"
            task_dir.mkdir(parents=True)
            (task_dir / "task.json").write_text(json.dumps({
                "id": "t-1", "title": "t", "status": "in_progress", "phase": "plan",
                "plan": {"touch_paths": ["src/a.py"]}}), encoding="utf-8")
            payload = cli.cmd_spec(SimpleNamespace(root=root, json_output=True),
                                   cli.Args(["--task", "t-1", "--matched"]))
            self.assertEqual(payload.get("code"), "WF_OK")
            self.assertIn(".wf/spec/rules/src.md",
                          [item.get("path") for item in payload["facts"]["files"]])
            self.assertTrue(payload["facts"].get("unparsed"))
