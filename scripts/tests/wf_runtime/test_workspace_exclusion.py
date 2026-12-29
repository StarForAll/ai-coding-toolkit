"""D3：外来未提交改动可被**摘要绑定**地排除（人确认"不属于本任务、保持原样"）。

防的失败（dogfood）：`.unipi/` 与 `.gitignore` 两次把 Check 挡在 `WF_WORKSPACE_UNRESOLVED`。
2026-12-02 人裁后口径改为：**与当前任务无关的外来未提交路径默认忽略**（只报告、不进交付、
不要求人签），只有人明确要求处置时才走排除声明/提交/移走/具名承接。

契约（本轮）：
- 声明形状：`{choice: 排除外来改动, paths: [具体路径], by/at/quote/source}`（乙口径）；
- 记录时按当时内容摘要固定；内容一变即失配 → 路径回到 c 桶（不是永久豁免）；
- 排除是"人明确要求处置"的通道：不进交付面、不进指纹、不构成提交授权；
- 路径不在 c 桶（属本任务/其他任务/记录）→ 整批拒绝。

断言：
1. 无声明时 `run_check_scope` 不阻断，`scope_facts.ignored_foreign` 列出这些路径；
2. 记录后 c 桶清空、x 桶列出被排除路径、交付面不变；
3. 被排除文件内容变化 → 排除失效、路径回到 c；
4. glob 与缺确认字段的声明被拒；
5. 路径不在 c 桶时被拒。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, records, scope, tasks as tasks_mod  # noqa: E402


def _run(root, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


class Ctx:
    def __init__(self, root):
        self.root = str(root)


def _declaration(paths, **overrides):
    payload = {"choice": "排除外来改动", "paths": list(paths), "reason": "这是本地工具的临时数据，不属本任务",
               "by": "human:xzc", "at": "2026-11-12T00:00:00Z",
               "quote": "这些不是我的交付，保持原样", "source": "user-declared"}
    payload.update(overrides)
    return payload


class WorkspaceExclusionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._decl_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _run(self.root, "init", "-q")
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "mine.py").write_text("base\n", encoding="utf-8")
        # 项目数据：Check 的范围核对要求活基线与治理面可用；放进首个提交，避免它们自己成为外来路径
        (self.root / ".wf").mkdir()
        (self.root / ".wf" / "baseline.md").write_text(
            "# 基线\n\n<!-- wf-governance:v1 -->\n```json\n"
            '{"paths": [], "reason": "用例", "decided_by": "human:test", '
            '"decided_at": "2026-12-02T00:00:00Z"}\n```\n', encoding="utf-8")
        (self.root / ".wf" / "project-config.json").write_text(
            '{"schema_version": 1}\n', encoding="utf-8")
        _run(self.root, "add", "-A")
        _run(self.root, "commit", "-qm", "base")
        self.baseline = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, check=True,
                                       capture_output=True, text=True).stdout.strip()
        # 本任务改动 + 外来未提交文件
        (self.root / "pkg" / "mine.py").write_text("changed\n", encoding="utf-8")
        (self.root / ".unipi").mkdir()
        (self.root / ".unipi" / "state.json").write_text('{"local": true}\n', encoding="utf-8")
        self.task_dir = self.root / ".wf" / "tasks" / "t1-task"
        self.task_dir.mkdir(parents=True)
        self.task = {"id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
                     "baseline_head": self.baseline,
                     "entry_snapshot": {"touch_paths": ["pkg/mine.py"]},
                     "plan": {"complexity": "light", "acceptance": [], "verifications": []},
                     "execution": {}}
        records.write_json(self.task_dir / "task.json", self.task)
        self.ctx = Ctx(self.root)

    def tearDown(self):
        self._tmp.cleanup()
        self._decl_dir.cleanup()

    def entries(self, payload=None):
        path = Path(self._decl_dir.name) / "exclusion.json"
        records.write_json(path, payload or _declaration([".unipi/state.json"]))
        return scope.load_exclusion_declarations(str(path))

    def test_dynamic_route_literal_path_is_accepted_with_root(self):
        route = self.root / "app" / "items" / "[id]" / "page.tsx"
        route.parent.mkdir(parents=True, exist_ok=True)
        route.write_text("export default function Page() { return null }\n", encoding="utf-8")
        path = Path(self._decl_dir.name) / "exclusion.json"
        records.write_json(path, _declaration(["app/items/[id]/page.tsx"]))
        entries, problems = scope.load_exclusion_declarations(str(path), root=self.root)
        self.assertEqual(problems, [])
        self.assertEqual(entries[0]["path"], "app/items/[id]/page.tsx")

    def test_without_declaration_unrelated_foreign_stays_out_of_delivery(self):
        """2026-12-02 人裁：无关外来改动默认忽略；不进交付面（端到端回显见
        `full/repro/check-exclusion-persists.py` 的第一段）。"""
        classified = scope.classify_candidates(self.root, dict(self.task))
        self.assertIn(".unipi/state.json", classified["buckets"]["c"])
        delivery = scope.delivery_set(self.root, dict(self.task), classified=classified)
        self.assertNotIn(".unipi/state.json", delivery["paths"])
        self.assertIn("pkg/mine.py", delivery["paths"])

    def test_start_snapshot_splits_preexisting_from_new(self):
        """开工快照是"无关外来"与"开工后新出现"的分界（2026-12-02 二次审查 a1/b-P1）。"""
        # 旧记录缺 preexisting_uncommitted：fail-closed，全部按"开工后新出现"
        classified = scope.classify_candidates(self.root, dict(self.task))
        self.assertIn(".unipi/state.json", classified["new_since_start"])
        # 路径和内容均与开工快照一致，才能确认它是未变的既有外来内容。
        relative = ".unipi/state.json"
        task = dict(self.task, entry_snapshot={"touch_paths": ["pkg/mine.py"],
                                               "preexisting_uncommitted": [relative]})
        self.assertIn(relative, scope.classify_candidates(self.root, task)["new_since_start"])
        task["entry_snapshot"]["preexisting_digests"] = {relative: scope.working_state(self.root, relative)}
        self.assertEqual(scope.classify_candidates(self.root, task)["new_since_start"], [])
        # 开工后才出现的面外文件：不能证明无关
        (self.root / "appeared-later.txt").write_text("x\n", encoding="utf-8")
        again = scope.classify_candidates(self.root, task)
        self.assertIn("appeared-later.txt", again["new_since_start"])
        self.assertNotIn(".unipi/state.json", again["new_since_start"])

    def test_preexisting_content_change_is_not_ignored(self):
        """路径开工前就在，不代表内容没变：摘要比对把"本任务改写过的旧脏文件"识别出来。"""
        state = scope.working_state(self.root, ".unipi/state.json")
        task = dict(self.task, entry_snapshot={
            "touch_paths": ["pkg/mine.py"],
            "preexisting_uncommitted": [".unipi/state.json"],
            "preexisting_digests": {".unipi/state.json": state}})
        self.assertEqual(scope.classify_candidates(self.root, task)["new_since_start"], [])
        (self.root / ".unipi" / "state.json").write_text('{"local": false}\n', encoding="utf-8")
        again = scope.classify_candidates(self.root, task)
        self.assertIn(".unipi/state.json", again["new_since_start"])

    def test_declaration_moves_the_path_to_the_excluded_bucket(self):
        entries, problems = self.entries()
        self.assertEqual(problems, [])
        classified = scope.classify_candidates(self.root, dict(self.task))
        self.assertIn(".unipi/state.json", classified["buckets"]["c"])
        task = dict(self.task, execution=dict(self.task["execution"]))
        classified = tasks_mod._apply_exclusion_entries(self.ctx, task, classified, entries)
        self.assertEqual(classified["buckets"]["c"], [])
        self.assertEqual(classified["buckets"]["x"], [".unipi/state.json"])
        self.assertEqual([item["path"] for item in classified["exclusions"]["applied"]],
                         [".unipi/state.json"])
        # 交付面不受影响（排除不是"算作本任务"）
        delivery = scope.delivery_set(self.root, task, classified=classified)
        self.assertNotIn(".unipi/state.json", delivery["paths"])
        self.assertIn("pkg/mine.py", delivery["paths"])

    def test_exclusion_lapses_when_the_content_changes(self):
        entries, _problems = self.entries()
        task = dict(self.task, execution=dict(self.task["execution"]))
        classified = tasks_mod._apply_exclusion_entries(self.ctx, task, scope.classify_candidates(self.root, task), entries)
        self.assertEqual(classified["buckets"]["c"], [])
        (self.root / ".unipi" / "state.json").write_text('{"local": false}\n', encoding="utf-8")
        again = scope.classify_candidates(self.root, task)
        self.assertEqual(again["buckets"]["x"], [])
        self.assertEqual(again["buckets"]["c"], [".unipi/state.json"])
        self.assertEqual([item["path"] for item in again["exclusions"]["lapsed"]], [".unipi/state.json"])

    def test_glob_and_missing_attestation_are_refused(self):
        _entries, problems = self.entries(_declaration([".unipi/**"]))
        self.assertTrue(any("glob" in item["reason"] for item in problems))
        _entries, problems = self.entries(_declaration([".unipi/state.json"], by="ai"))
        self.assertTrue(any(item.get("by") for item in problems))
        _entries, problems = self.entries(_declaration([".unipi/state.json"], quote=" "))
        self.assertTrue(problems)

    def test_unknown_choice_is_refused_not_ignored(self):
        _entries, problems = self.entries(_declaration([".unipi/state.json"], choice="排除"))
        self.assertTrue(any(item.get("choice") for item in problems))

    def test_in_scope_uncommitted_foreign_change_can_be_excluded(self):
        """并行会话在批准面内改了别的文件：人确认"当前字节不属本任务"后移出交付面。

        （2026-12-07：此前只接受 c 桶，A 只能等 B 先收工或回 Plan 缩窄范围。）
        """
        entries, _problems = self.entries(_declaration(["pkg/mine.py"]))
        task = dict(self.task, execution=dict(self.task["execution"]))
        classified = scope.classify_candidates(self.root, task)
        self.assertIn("pkg/mine.py", classified["buckets"]["e"])
        records_out, problems = scope.exclusion_records(self.root, classified, entries)
        self.assertEqual(problems, [])
        self.assertEqual([item["path"] for item in records_out], ["pkg/mine.py"])
        updated = tasks_mod._apply_exclusion_entries(self.ctx, task, classified, entries)
        self.assertNotIn("pkg/mine.py", updated["buckets"]["e"])
        self.assertIn("pkg/mine.py", updated["buckets"]["x"])
        self.assertEqual(updated["excluded_in_scope"], ["pkg/mine.py"])
        self.assertNotIn("pkg/mine.py", scope.delivery_set(self.root, task, classified=updated)["paths"])

    def test_committed_delivery_cannot_be_excluded(self):
        """本任务已提交过的路径不接受排除：已提交交付不能靠声明挪出交付面。"""
        _run(self.root, "add", "-A")
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "commit", "-qm", "work", "-m", "wf-task: t1"], cwd=self.root,
                       check=True, capture_output=True)
        (self.root / "pkg" / "mine.py").write_text("later\n", encoding="utf-8")
        entries, _problems = self.entries(_declaration(["pkg/mine.py"]))
        classified = scope.classify_candidates(self.root, dict(self.task))
        self.assertIn("pkg/mine.py", classified.get("attributed") or [])
        _records, problems = scope.exclusion_records(self.root, classified, entries)
        self.assertTrue(problems)
        self.assertIn("未提交", problems[0]["reason"])

    def test_task_record_template_declares_the_field(self):
        record = tasks_mod.new_task_record("ordinary", "t")
        self.assertEqual(record["execution"].get("workspace_exclusions"), [])

    def test_unreadable_or_missing_declaration_file_is_reported(self):
        entries, problems = scope.load_exclusion_declarations(str(self.root / "nope.json"))
        self.assertEqual(entries, [])
        self.assertTrue(problems)
        bad = self.root / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        entries, problems = scope.load_exclusion_declarations(str(bad))
        self.assertEqual(entries, [])
        self.assertTrue(problems)
        non_object = self.root / "non-object.json"
        records.write_json(non_object, ["x"])
        _entries, problems = scope.load_exclusion_declarations(str(non_object))
        self.assertTrue(problems)

    def test_quote_is_masked_and_attested(self):
        entries, _problems = self.entries(
            _declaration([".unipi/state.json"], quote="Authorization: Bearer abcdef123456 我确认"))
        classified = scope.classify_candidates(self.root, dict(self.task))
        records_out, _problems = scope.exclusion_records(self.root, classified, entries)
        self.assertNotIn("abcdef123456", records_out[0]["quote"])
        self.assertTrue(records_out[0]["attestation_digest"].startswith("sha256:"))

    def test_start_precheck_rejects_exclusion_for_non_ordinary_task(self):
        entries, problems = self.entries()
        self.assertEqual(problems, [])
        refusal = tasks_mod._precheck_task_start_scope(
            self.ctx, dict(self.task, kind="bootstrap"), entries)
        self.assertIsNotNone(refusal)
        self.assertEqual(refusal.code, "WF_USAGE_INVALID")

    def test_duplicate_paths_in_one_declaration_collapse(self):
        entries, _problems = self.entries(_declaration([".unipi/state.json", ".unipi/state.json"]))
        classified = scope.classify_candidates(self.root, dict(self.task))
        records_out, problems = scope.exclusion_records(self.root, classified, entries)
        self.assertEqual(problems, [])
        self.assertEqual([item["path"] for item in records_out], [".unipi/state.json"])

    def test_repeating_the_same_declaration_is_idempotent(self):
        entries, _problems = self.entries()
        task = dict(self.task, execution=dict(self.task["execution"]))
        tasks_mod._apply_exclusion_entries(self.ctx, task, scope.classify_candidates(self.root, task), entries)
        again = scope.classify_candidates(self.root, task)
        new_records, problems = scope.exclusion_records(self.root, again, entries)
        self.assertEqual(problems, [])
        self.assertEqual(new_records, [])
        self.assertEqual(again["buckets"]["c"], [])
        self.assertEqual(len(task["execution"]["workspace_exclusions"]), 1)


if __name__ == "__main__":
    unittest.main()


class OwnerBoundExclusionTest(unittest.TestCase):
    """面内并行改动按**归属证据**保持排除：对方还在写时，内容变化只作提示。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._decl_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _run(self.root, "init", "-q")
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "mine.py").write_text("base\n", encoding="utf-8")
        (self.root / ".wf").mkdir()
        (self.root / ".wf" / "baseline.md").write_text(
            "# 基线\n\n<!-- wf-governance:v1 -->\n```json\n"
            '{"paths": [], "reason": "用例", "decided_by": "human:test", '
            '"decided_at": "2026-12-02T00:00:00Z"}\n```\n', encoding="utf-8")
        (self.root / ".wf" / "project-config.json").write_text('{"schema_version": 1}\n',
                                                              encoding="utf-8")
        _run(self.root, "add", "-A")
        _run(self.root, "commit", "-qm", "base")
        (self.root / "pkg" / "mine.py").write_text("changed\n", encoding="utf-8")
        (self.root / "pkg" / "other.py").write_text("b v1\n", encoding="utf-8")
        for name, record in {
            "t1-owner": {"id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
                         "entry_snapshot": {"touch_paths": ["pkg/**"]},
                         "plan": {"complexity": "light", "touch_paths": ["pkg/**"],
                                  "acceptance": [], "verifications": []},
                         "execution": {}},
            "t2-other": {"id": "t2", "title": "o", "status": "in_progress", "phase": "execute",
                         "entry_snapshot": {"touch_paths": ["pkg/other.py"]},
                         "plan": {"complexity": "light", "touch_paths": ["pkg/other.py"],
                                  "acceptance": [], "verifications": []},
                         "execution": {}},
        }.items():
            directory = self.root / ".wf" / "tasks" / name
            directory.mkdir(parents=True)
            records.write_json(directory / "task.json", record)
        self.task = records.load_json(self.root / ".wf" / "tasks" / "t1-owner" / "task.json")
        self.ctx = Ctx(self.root)

    def tearDown(self):
        self._tmp.cleanup()
        self._decl_dir.cleanup()

    def _entries(self, owner):
        path = Path(self._decl_dir.name) / "exclusion.json"
        records.write_json(path, _declaration(["pkg/other.py"], owner_task=owner))
        return scope.load_exclusion_declarations(str(path))

    def test_owner_bound_exclusion_survives_owner_edits(self):
        entries, problems = self._entries("t2")
        self.assertEqual(problems, [])
        task = dict(self.task, execution=dict(self.task["execution"]))
        classified = tasks_mod._apply_exclusion_entries(
            self.ctx, task, scope.classify_candidates(self.root, task), entries)
        self.assertEqual(classified["excluded_in_scope"], ["pkg/other.py"])
        (self.root / "pkg" / "other.py").write_text("b v2\n", encoding="utf-8")
        again = scope.classify_candidates(self.root, task)
        self.assertIn("pkg/other.py", again["buckets"]["x"], "对方仍在写：保持排除")
        self.assertEqual(again["excluded_content_changed"], ["pkg/other.py"])

    def test_exclusion_lapses_when_the_owner_ends(self):
        entries, _problems = self._entries("t2")
        task = dict(self.task, execution=dict(self.task["execution"]))
        tasks_mod._apply_exclusion_entries(
            self.ctx, task, scope.classify_candidates(self.root, task), entries)
        (self.root / "pkg" / "other.py").write_text("b v2\n", encoding="utf-8")
        owner_path = self.root / ".wf" / "tasks" / "t2-other" / "task.json"
        records.write_json(owner_path, dict(records.load_json(owner_path), status="archived"))
        again = scope.classify_candidates(self.root, task)
        self.assertIn("pkg/other.py", again["buckets"]["e"], "归属任务结束后回到本任务交付面")
        self.assertEqual(again["excluded_content_changed"], [])

    def test_owner_claim_of_wip_is_consumed_not_conflicted(self):
        """B 保存 WIP 后，归属证据一致：A 的已签排除不再被推成冲突。"""
        entries, _problems = self._entries("t2")
        task = dict(self.task, execution=dict(self.task["execution"]))
        tasks_mod._apply_exclusion_entries(
            self.ctx, task, scope.classify_candidates(self.root, task), entries)
        owner_path = self.root / ".wf" / "tasks" / "t2-other" / "task.json"
        owner = records.load_json(owner_path)
        owner["handoff"] = {"wip": {"paths": [{"path": "pkg/other.py"}]}}
        records.write_json(owner_path, owner)
        classified = scope.classify_candidates(self.root, task)
        self.assertIn("pkg/other.py", classified["excluded_owner_claim"])
        self.assertIn("pkg/other.py", classified["buckets"]["x"])
        self.assertNotIn("pkg/other.py", classified["buckets"]["d"], "已确认的外来改动不是冲突")

    def test_owner_can_be_confirmed_after_the_wip_is_saved(self):
        """A 在 B 暂停后才发现归属：同一份归属证据必须得出同一结论。"""
        owner_path = self.root / ".wf" / "tasks" / "t2-other" / "task.json"
        owner = records.load_json(owner_path)
        owner["handoff"] = {"wip": {"paths": [{"path": "pkg/other.py"}]}}
        records.write_json(owner_path, owner)
        classified = scope.classify_candidates(self.root, dict(self.task))
        self.assertIn("pkg/other.py", classified["buckets"]["d"])
        # 不写 owner_task：拒绝（不知道归谁）
        entries, _problems = self._entries(None)
        _records, problems = scope.exclusion_records(self.root, classified, entries)
        self.assertTrue(problems)
        self.assertIn("owner_task", problems[0]["reason"])
        # 写明 owner_task=<登记方>：接受，并归入已确认外来
        entries, _problems = self._entries("t2")
        records_out, problems = scope.exclusion_records(self.root, classified, entries)
        self.assertEqual(problems, [])
        self.assertEqual(records_out[0]["owner_task"], "t2")
        task = dict(self.task, execution={})
        updated = tasks_mod._apply_exclusion_entries(self.ctx, task, classified, entries)
        self.assertIn("pkg/other.py", updated["buckets"]["x"])
        self.assertIn("pkg/other.py", updated["excluded_owner_claim"])
        self.assertNotIn("pkg/other.py", updated["buckets"]["d"])

    def test_owner_release_returns_the_path_to_delivery(self):
        """分工改判：人签 release 后，排除撤销、路径回到本任务交付面。"""
        entries, _problems = self._entries("t2")
        task = dict(self.task, execution=dict(self.task["execution"]))
        tasks_mod._apply_exclusion_entries(
            self.ctx, task, scope.classify_candidates(self.root, task), entries)
        self.assertEqual(task["execution"]["workspace_exclusions"][0]["path"], "pkg/other.py")
        release_path = Path(self._decl_dir.name) / "release.json"
        records.write_json(release_path, _declaration(["pkg/other.py"], action="release",
                                                      quote="b.py 由我接手，撤回排除"))
        releases, problems = scope.load_exclusion_declarations(str(release_path))
        self.assertEqual(problems, [])
        self.assertEqual(releases[0]["action"], "release")
        tasks_mod._apply_exclusion_entries(self.ctx, task, scope.classify_candidates(self.root, task),
                                           releases)
        again = scope.classify_candidates(self.root, task)
        self.assertIn("pkg/other.py", again["buckets"]["e"])
        self.assertEqual(again["excluded_in_scope"], [])
        self.assertEqual(len(again["exclusions"]["released"]), 1)

    def test_unknown_owner_is_refused(self):
        entries, _problems = self._entries("t-missing")
        classified = scope.classify_candidates(self.root, dict(self.task))
        _records, problems = scope.exclusion_records(self.root, classified, entries)
        self.assertTrue(problems)
        self.assertIn("owner_task", problems[0]["reason"])
