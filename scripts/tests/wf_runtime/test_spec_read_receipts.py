"""读取留痕（spec-reads 侧车）的机制契约：诚实回执、截断入册、损坏自愈。

2026-12-09 审查修复锁住三件事（机制稿 §8.3、设计稿 §6.2）：
- 批量读取按**实际写入结果**回执（不再"带 key 即 written"），写失败可见并提示重读；
- 截断条目按 `complete=false` 入册（"不把提醒/摘要标为 complete"），让「正文被预算截断」
  这一门禁事实可核——不记下来它就退化成"没读"（unread 事实、不阻断）；
- 侧车是可丢弃运行态：损坏按"没有回执"处理（重读即自愈），不阻断读取/开工/Check。

区分力：去掉 `record_reads` 的截断入册，`test_truncated_entry_is_recorded_incomplete` 即红；
去掉 `load_sidecar` 的损坏容忍，`test_corrupt_sidecar_*` 即红。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, spec, tasks  # noqa: E402

RULE = """---
schema_version: 1
paths: ["src/a.py"]
status: "active"
verified_at: "2026-12-09"
author: "human"
counterexample: "不算违反：只读核对。"
---

# 规则正文
"""


def _ctx(root, key="task:t-1"):
    return SimpleNamespace(root=str(root), json_output=True,
                           key=lambda required=False: key)


def _make_rule(root, name="a.md", size=0):
    rules = Path(root) / ".wf/spec/rules"
    rules.mkdir(parents=True, exist_ok=True)
    text = RULE + ("x" * size)
    (rules / name).write_text(text, encoding="utf-8")
    return f".wf/spec/rules/{name}"


def _sidecar_path(root, key="task:t-1"):
    return Path(root) / ".wf/.runtime/spec-reads" / f"{key}.json"


class BatchReceiptTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.small = _make_rule(self.root, "small.md", 0)
        self.large = _make_rule(self.root, "large.md", 300)
        # 预算取「两文件总量 - 10」：单文件都不超预算（不触发整文件超额输出），
        # 但第二个文件装不进剩余预算 → 走预算降级（短提醒、truncated）。
        small_cp = len((self.root / self.small).read_text(encoding="utf-8"))
        large_cp = len((self.root / self.large).read_text(encoding="utf-8"))
        budget = small_cp + large_cp - 10
        (self.root / ".wf").mkdir(exist_ok=True)
        (self.root / ".wf/project-config.json").write_text(
            json.dumps({"schema_version": 1, "spec_output_codepoints": budget}) + "\n",
            encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _batch(self, key="task:t-1"):
        return cli._cmd_spec_batch(
            _ctx(self.root, key), cli.Args([]),
            f"{self.small},{self.large}", key, spec)

    def test_truncated_entry_is_recorded_incomplete(self):
        """预算截断的条目必须以 complete=false 入册，否则门禁事实无处可核。"""
        payload = self._batch()
        facts = payload["facts"]
        self.assertEqual(facts["receipt"], "written")
        side = json.loads(_sidecar_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(side["schema_version"], 1)
        by_path = {entry["path"]: entry for entry in side["specs"]}
        self.assertTrue(by_path[self.small]["complete"])
        self.assertFalse(by_path[self.large]["complete"],
                         "截断条目不得记为完整读取（机制稿 §8.3）")
        # 截断条目的 codepoints 记实际交付的提醒长度，不是文件全长
        large_cp = len((self.root / self.large).read_text(encoding="utf-8"))
        self.assertLess(by_path[self.large]["codepoints"], large_cp)

    def test_batch_receipt_is_honest_on_write_failure(self):
        """侧车写失败时 receipt 必须如实报 not_recorded，并给可执行的恢复出口。"""
        blocker = _sidecar_path(self.root).parent
        blocker.parent.mkdir(parents=True)
        blocker.write_text("not a directory", encoding="utf-8")
        payload = self._batch()
        facts = payload["facts"]
        self.assertEqual(facts["receipt"], "not_recorded")
        self.assertFalse(facts["sidecar"]["written"])
        self.assertTrue(any(item.get("note") == "读取回执未写入"
                            for item in payload.get("warnings") or []),
                        "写失败必须降级可见（设计稿 §6.2）")
        self.assertIn("重跑一次本命令即恢复", payload["next"])

    def test_batch_preserves_other_entries(self):
        """批量写入只替换本批路径，既有其他条目保留（同键续读不丢事实）。"""
        spec.record_read(str(self.root), "task:t-1", ".wf/spec/rules/other.md",
                         complete=True, deliver_codepoints=10, budget=200,
                         digest="sha256:" + "1" * 64)
        self._batch()
        side = json.loads(_sidecar_path(self.root).read_text(encoding="utf-8"))
        paths = {entry["path"] for entry in side["specs"]}
        self.assertIn(".wf/spec/rules/other.md", paths)
        self.assertIn(self.small, paths)

    def test_batch_without_key_records_nothing(self):
        payload = self._batch(key=None)
        self.assertEqual(payload["facts"]["receipt"], "not_recorded")
        self.assertFalse(_sidecar_path(self.root).exists())


class CorruptSidecarTest(unittest.TestCase):
    """侧车损坏按"没有回执"处理：不阻断、重读自愈（可丢弃运行态）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.rule = _make_rule(self.root)
        side = _sidecar_path(self.root)
        side.parent.mkdir(parents=True)
        side.write_text("{corrupt json", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_load_sidecar_treats_corrupt_as_missing(self):
        self.assertIsNone(spec.load_sidecar(str(self.root), "task:t-1"))

    def test_read_receipts_do_not_raise_on_corrupt_sidecar(self):
        self.assertEqual(tasks.spec_read_receipts(_ctx(self.root)), {})

    def test_corrupt_sidecar_shows_as_unread_not_blocking(self):
        """损坏回执 → 按未读事实（不阻断开工），不抛 RecordInvalid 卡死流程。"""
        task = {"id": "t-1", "plan": {"touch_paths": ["src/a.py"]},
                "curation": [{"path": self.rule, "released": False}]}
        state = tasks.spec_read_state(_ctx(self.root), task)
        self.assertTrue(state["complete"], state)
        self.assertEqual(state["unread"], [self.rule])

    def test_reread_overwrites_corrupt_sidecar(self):
        """重读一次即自愈：损坏侧车被整份覆盖重建。"""
        result = spec.record_read(str(self.root), "task:t-1", self.rule,
                                  complete=True, deliver_codepoints=100, budget=200,
                                  digest="sha256:" + "2" * 64)
        self.assertTrue(result["written"])
        side = json.loads(_sidecar_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual([entry["path"] for entry in side["specs"]], [self.rule])


class TruncatedReceiptGateTest(unittest.TestCase):
    """截断回执（complete=false）对已策展条目保持门禁未满足（机制稿 §8.3）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.rule = _make_rule(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_truncated_receipt_keeps_start_gate_unmet(self):
        from wflib import records
        digest = records.file_digest(str(Path(self.root) / self.rule))
        result = spec.record_read(str(self.root), "task:t-1", self.rule,
                                  complete=False, deliver_codepoints=160, budget=200,
                                  digest=digest)
        self.assertTrue(result["written"])
        task = {"id": "t-1", "plan": {"touch_paths": ["src/a.py"]},
                "curation": [{"path": self.rule, "released": False}]}
        state = tasks.spec_read_state(_ctx(self.root), task)
        self.assertFalse(state["complete"], state)
        self.assertEqual(state["missing"][0]["reason"], "incomplete read")


class ReceiptMergeTest(unittest.TestCase):
    """同路径回执合并：门禁凭据是「这个版本有没有完整读过」，不是「最近一次读全没有」。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.rule = _make_rule(self.root)
        from wflib import records
        self.digest = records.file_digest(str(Path(self.root) / self.rule))

    def tearDown(self):
        self._tmp.cleanup()

    def _entry(self):
        side = json.loads(_sidecar_path(self.root).read_text(encoding="utf-8"))
        return {e["path"]: e for e in side["specs"]}[self.rule]

    def test_same_digest_truncation_keeps_complete(self):
        """同版本先完整交付过，后来的截断读取不把门禁凭据降级（避免假阻断与多余重读）。"""
        spec.record_read(str(self.root), "task:t-1", self.rule, complete=True,
                         deliver_codepoints=105, budget=200, digest=self.digest)
        spec.record_reads(str(self.root), "task:t-1", [
            {"path": self.rule, "digest": self.digest, "complete": False,
             "codepoints": 160, "budget": 200}])
        entry = self._entry()
        self.assertTrue(entry["complete"])
        self.assertEqual(entry["digest"], self.digest)

    def test_new_digest_truncation_downgrades(self):
        """文件变了：旧完整读取对应旧版本，不能背书新版本 → 截断即 incomplete。"""
        spec.record_read(str(self.root), "task:t-1", self.rule, complete=True,
                         deliver_codepoints=105, budget=200, digest=self.digest)
        new_digest = "sha256:" + "9" * 64
        spec.record_reads(str(self.root), "task:t-1", [
            {"path": self.rule, "digest": new_digest, "complete": False,
             "codepoints": 160, "budget": 200}])
        entry = self._entry()
        self.assertFalse(entry["complete"])
        self.assertEqual(entry["digest"], new_digest)

    def test_complete_reread_refreshes_after_downgrade(self):
        new_digest = "sha256:" + "9" * 64
        spec.record_reads(str(self.root), "task:t-1", [
            {"path": self.rule, "digest": new_digest, "complete": False,
             "codepoints": 160, "budget": 200}])
        spec.record_reads(str(self.root), "task:t-1", [
            {"path": self.rule, "digest": new_digest, "complete": True,
             "codepoints": 105, "budget": 200}])
        self.assertTrue(self._entry()["complete"])


class BadShapeSidecarTest(unittest.TestCase):
    """合法 JSON 但形状不对的侧车：与非法 JSON 同等对待（按丢失、重读自愈）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.side = _sidecar_path(self.root)
        self.side.parent.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _shapes(self):
        return [("list", "[1]"), ("specs-int", '{"specs": 5}'),
                ("specs-not-list", '{"schema_version": 1, "specs": "x"}'),
                ("entry-not-dict", '{"schema_version": 1, "specs": [1]}'),
                ("unknown-version", '{"schema_version": 99, "specs": []}'),
                ("no-version", '{"specs": []}')]

    def test_bad_shapes_load_as_missing(self):
        for name, text in self._shapes():
            with self.subTest(shape=name):
                self.side.write_text(text, encoding="utf-8")
                self.assertIsNone(spec.load_sidecar(str(self.root), "task:t-1"))

    def test_bad_shapes_do_not_crash_consumers(self):
        from types import SimpleNamespace
        for name, text in self._shapes():
            with self.subTest(shape=name):
                self.side.write_text(text, encoding="utf-8")
                ctx = SimpleNamespace(root=str(self.root),
                                      key=lambda required=False: "task:t-1")
                self.assertEqual(tasks.spec_read_receipts(ctx), {})
                out = spec.record_reads(str(self.root), "task:t-1", [
                    {"path": ".wf/spec/rules/a.md", "digest": "sha256:" + "1" * 64,
                     "complete": True, "codepoints": 10, "budget": 200}])
                self.assertTrue(out["written"], "写入侧应整份覆盖重建（自愈）")
                healed = spec.load_sidecar(str(self.root), "task:t-1")
                self.assertEqual(healed.get("schema_version"), 1)


class CuratedBadRuleGateTest(unittest.TestCase):
    """已策展规则的 frontmatter 坏掉：Check 覆盖核对按 path_problems 阻断（不静默退出执法）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        rules = Path(self.root) / ".wf/spec/rules"
        rules.mkdir(parents=True)
        (rules / "bad.md").write_text("no frontmatter at all\n", encoding="utf-8")
        Path(self.root, "src").mkdir()
        Path(self.root, "src", "a.py").write_text("a = 1\n", encoding="utf-8")
        import subprocess
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.email=t@e", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *args], cwd=str(self.root), check=True, capture_output=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _task(self, curation):
        return {"id": "t-1", "status": "in_progress", "phase": "check",
                "baseline_head": None,
                "entry_snapshot": {"touch_paths": ["src/a.py"]},
                "plan": {"version": "v1", "complexity": "light",
                         "touch_paths": ["src/a.py"], "acceptance": [], "verifications": []},
                "curation": curation,
                "execution": {"required_steps": [], "actions": [],
                              "human_decisions": [], "debug_declarations": []}}

    def test_curated_bad_rule_blocks_via_path_problems(self):
        """已策展坏规则进阻断面；此前拿规则路径比交付源码路径（方向反了）恒空命中。"""
        from wflib import check
        task = self._task([{"path": ".wf/spec/rules/bad.md", "released": False}])
        coverage = check._spec_coverage(_ctx(self.root), task, [])
        self.assertEqual([item.get("path") for item in coverage["path_problems"]],
                         [".wf/spec/rules/bad.md"])

    def test_uncurated_bad_rule_only_warns(self):
        """未策展且交付路径未命中该规则：只提示（无关条目不阻断）。"""
        from wflib import check
        task = self._task([])
        coverage = check._spec_coverage(_ctx(self.root), task, [])
        self.assertEqual(coverage["path_problems"], [])
        self.assertTrue(coverage["unparsed"])


if __name__ == "__main__":
    unittest.main()
