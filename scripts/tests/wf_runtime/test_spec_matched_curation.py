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

from wflib import records, spec as spec_mod, tasks  # noqa: E402

RULE = """---
schema_version: 1
paths: ["src/a.py"]
status: "active"
verified_at: "2026-12-07"
author: "human"
counterexample: "不算违反：只读核对。"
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

    def test_auto_entry_satisfies_curation_but_still_needs_a_read(self):
        task = self._task()
        paths = [entry["path"] for entry in tasks.matched_curation_entries(self.ctx, task)]
        state = tasks.spec_read_state(self.ctx, task, extra_curated=paths)
        self.assertFalse(state["complete"])
        self.assertEqual([item["reason"] for item in state["missing"]],
                         ["not read in this session"])
        # 写入本会话读回执后，同一状态变 complete —— 策展不再需要单独一条命令
        side = self.root / ".wf/.runtime/spec-reads/sess-spec.json"
        side.parent.mkdir(parents=True)
        side.write_text(json.dumps({"specs": [{
            "path": ".wf/spec/rules/a.md",
            "digest": records.file_digest(str(self.root / ".wf/spec/rules/a.md")),
            "complete": True,
        }]}), encoding="utf-8")
        state = tasks.spec_read_state(self.ctx, task, extra_curated=paths)
        self.assertTrue(state["complete"], state)


class IncompleteReadStillBlocksTest(unittest.TestCase):
    def test_partial_read_is_reported(self):
        with tempfile.TemporaryDirectory() as root:
            rules = Path(root) / ".wf/spec/rules"
            rules.mkdir(parents=True)
            (rules / "a.md").write_text(RULE, encoding="utf-8")
            ctx = _Ctx(root)
            task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]}, "curation": []}
            side = Path(root) / ".wf/.runtime/spec-reads/sess-spec.json"
            side.parent.mkdir(parents=True)
            side.write_text(json.dumps({"specs": [{
                "path": ".wf/spec/rules/a.md",
                "digest": records.file_digest(str(rules / "a.md")),
                "complete": False,
            }]}), encoding="utf-8")
            state = tasks.spec_read_state(ctx, task, extra_curated=[".wf/spec/rules/a.md"])
            self.assertFalse(state["complete"])
            self.assertEqual(state["missing"][0]["reason"], "incomplete read")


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

    def _receipt(self, path):
        side = self.root / ".wf/.runtime/spec-reads/sess-spec.json"
        side.parent.mkdir(parents=True, exist_ok=True)
        side.write_text(json.dumps({"specs": [{
            "path": path, "digest": records.file_digest(str(self.root / path)), "complete": True,
        }]}), encoding="utf-8")

    def test_read_rule_is_auto_curated_at_check(self):
        from wflib import check
        self._receipt(".wf/spec/rules/a.md")
        coverage = check._spec_coverage(self.ctx, dict(self.task), [])
        self.assertEqual(coverage["auto_curated"], [".wf/spec/rules/a.md"])
        self.assertEqual(coverage["missing_curation"], [])

    def test_unread_rule_still_blocks(self):
        from wflib import check
        coverage = check._spec_coverage(self.ctx, dict(self.task), [])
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
