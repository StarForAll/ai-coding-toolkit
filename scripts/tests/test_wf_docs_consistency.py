"""Build-time docs consistency check: current docs pass; a known drift is caught."""

import importlib.util
import sys
import tempfile
import types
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
        body = text
        offenders = [line for line in body.splitlines()
                     if "debug-ruling" in line and "退役" not in line]
        self.assertEqual(offenders, [])
        # 历史机制已迁到作者侧修订记录（机制稿 §13 不再内嵌），旧裁定存档在那里。
        history = (REPO / "docs" / "workflows" / "wf" / "analysis"
                   / "revisions-mechanism.md").read_text(encoding="utf-8")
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


class ShippedTombstoneTest(unittest.TestCase):
    def _with_surface(self, module, root: Path):
        workflows = root / "workflows"
        skills = root / "skills"
        payload = root / "payload"
        workflows.mkdir(parents=True, exist_ok=True)
        skills.mkdir(parents=True, exist_ok=True)
        (payload / "protocol").mkdir(parents=True, exist_ok=True)
        old = (module.WORKFLOWS, module.SKILLS, module.PAYLOAD)
        module.WORKFLOWS, module.SKILLS, module.PAYLOAD = workflows, skills, payload
        return workflows, skills, payload, old

    @staticmethod
    def _restore(module, old):
        module.WORKFLOWS, module.SKILLS, module.PAYLOAD = old

    def test_current_acceptance_and_rejection_rules_are_not_tombstones(self):
        """当前规则（只接受/给出即拒/不存在/没有 bind）不得被墓碑机检误伤。"""
        current_lines = [
            "归档决定只接受 finish 条目",
            "给出 commit 条目即 `WF_RECORD_INVALID`",
            "请求中出现 reviewers 字段即 `WF_REVIEW_INVALID` 拒绝",
            "请求中出现 reviewers/slots/implementation_clis/attempts 即 `WF_REVIEW_INVALID` 拒绝",
            "对象不存在时返回 `WF_TARGET_MISSING`",
            "没有 `bind` 命令，不设持久会话身份",
            "未声明 observation_allowed 的项不接受 `ai:observation`",
            "协议取值只接受 `wf-review-min-v1`（`wf-review-v1` 等其他协议值明确拒绝）",
        ]
        module = _load()
        with tempfile.TemporaryDirectory() as tmp:
            workflows, skills, _payload, old = self._with_surface(module, Path(tmp))
            try:
                (workflows / "current.md").write_text(
                    "\n".join(current_lines) + "\n", encoding="utf-8")
                md_problems: list[dict] = []
                module._check_workflow_retired_terms(md_problems)
                fake_cli = types.SimpleNamespace(COMMAND_HELP={
                    "archive": {
                        "purpose": "正常归档；归档决定只接受 finish 条目",
                        "inputs": {"decision[]": "给出 commit 条目即 WF_RECORD_INVALID"},
                    },
                    "review-launch": {
                        "inputs": {"--launch-request": {
                            "reviewers": "不声明份数：请求中出现 reviewers/slots 即 WF_REVIEW_INVALID 拒绝"}},
                    },
                    "status": {"purpose": "对象不存在时报错；没有 bind 命令"},
                })
                help_problems: list[dict] = []
                module._check_help_text(help_problems, fake_cli)
            finally:
                self._restore(module, old)
        self.assertEqual(md_problems, [])
        self.assertEqual(help_problems, [])

    def test_tombstone_lines_not_exempted_by_negative_or_retired_markers(self):
        module = _load()
        tombstone_lines = [
            "逐次提交授权已退役，finish 决定绑定的 commit_contents 即授权提交",
            "旧 session-bindings 残留不读不巡检",
            "旧 writer.json 残留不读",
            "旧兼容目录残留不巡检",
            "读取侧车已移除，只按当前规则核对",
            "旧兼容机制已删除",
            "旧判定逻辑不再存在",
            "归档决定只接受 finish 条目（commit 条目已退役，给出即 WF_RECORD_INVALID）",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            workflows, skills, _payload, old = self._with_surface(module, Path(tmp))
            try:
                (workflows / "bad.md").write_text(
                    "\n".join(tombstone_lines) + "\n", encoding="utf-8")
                problems: list[dict] = []
                module._check_workflow_retired_terms(problems)
            finally:
                self._restore(module, old)
        reported_lines = {item["line"] for item in problems}
        self.assertEqual(reported_lines, set(range(1, len(tombstone_lines) + 1)),
                         problems)
        for item in problems:
            self.assertIn("tombstone", item["reason"])

    def test_help_retired_tokens_not_exempted_by_retired_or_no_longer(self):
        """旧实现遇到含“已退役/不再接受”的 help 文本就跳过，必须收回该豁免。"""
        fake_cli = types.SimpleNamespace(COMMAND_HELP={
            "task-check": {"args": {"--decision":
                                     "debug-ruling 已退役，不再接受人工调试声明"}},
            "archive": {"note": "`facts.receipt` 已退役"},
            "spec": {"purpose": "读取留痕已退役，不再写入"},
            "run": {"purpose": "内部字段 commit_draft 已删除说明"},
        })
        problems: list[dict] = []
        _load()._check_help_text(problems, fake_cli)
        self.assertEqual({item["command"] for item in problems},
                         {"task-check", "archive", "spec", "run"}, problems)

    def test_authoring_docs_and_py_comments_keep_exemption_but_shipped_do_not(self):
        module = _load()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            workflows, skills, payload, old = self._with_surface(module, base)
            design = base / "wf-framework-design.md"
            design.write_text("`debug-ruling` 已退役，不再使用。\n", encoding="utf-8")
            (workflows / "flow.md").write_text("`debug-ruling` 已退役，不再使用。\n",
                                               encoding="utf-8")
            (workflows / "release.md").write_text("`definition prepare` 已退役。\n",
                                                  encoding="utf-8")
            wflib = payload / "lib" / "wflib"
            wflib.mkdir(parents=True, exist_ok=True)
            (wflib / "mod.py").write_text("# 历史注释：definition prepare 已退役\n",
                                           encoding="utf-8")
            old_design = module.DESIGN
            module.DESIGN = design
            try:
                drift: list[dict] = []
                module._check_known_drift(drift)
                release: list[dict] = []
                module._check_retired_release_terms(release)
            finally:
                module.DESIGN = old_design
                self._restore(module, old)
        self.assertEqual(len(drift), 1, drift)
        self.assertTrue(drift[0]["file"].endswith("flow.md"), drift)
        self.assertEqual(len(release), 1, release)
        self.assertTrue(release[0]["file"].endswith("release.md"), release)


class ParallelCopiesConsistencyTest(unittest.TestCase):
    """P5：五处并行/显式对象副本的正向关键断言机检。"""

    REL_PATHS = {
        "session-flow": ("workflows", Path("session-flow.md")),
        "wf-continue": ("skills", Path("wf-continue/SKILL.md")),
        "wf-start": ("skills", Path("wf-start/SKILL.md")),
        "wf-finish": ("skills", Path("wf-finish/SKILL.md")),
        "quick-reference": ("workflows", Path("quick-reference.md")),
    }

    FRAGMENTS = {
        "explicit_object": "对象由显式 `--task/--run` 给出",
        "no_default_object": "不设默认对象",
        "parallel_distinct_objects": "多会话并行时各会话各带各的显式对象 id",
        "same_object_multi_session": "同一对象也可由多个会话接续处理",
        "layered_locks": ("同一对象记录写由对象级锁串行化、不同对象可并行，"
                          "维护/跨对象操作用项目级 `.wf-lock` 排他"),
        "owner_pointer": "完整口径见 `wf-continue`「工作习惯」",
    }

    def _frag_ids(self, name: str) -> list[str]:
        base = [aid for aid in self.FRAGMENTS if aid != "owner_pointer"]
        if name != "wf-continue":
            base.append("owner_pointer")
        return base

    def _wrap(self, name: str, body: str, owner_section: bool = True) -> str:
        if name == "wf-continue":
            heading = "## 工作习惯（唯一完整定义位）\n\n" if owner_section else "## 其他\n\n"
            return f"# wf-continue\n\n{heading}{body}\n"
        if name == "wf-start":
            return f"# wf-start\n\n## 7. 工作习惯与纪律\n\n- {body}\n\n## 出口\n\n其余\n"
        if name == "wf-finish":
            return f"# wf-finish\n\n## 工作习惯\n\n- {body}\n\n## 纪律\n\n其余\n"
        if name == "session-flow":
            return f"# 会话流程\n\n## 运行约定\n\n6. **并行与显式对象**：{body}\n\n### 执行器\n\n其余\n"
        return f"# 速查\n\n> {body}\n\n| 时刻 | 入口 |\n|---|---|\n"

    def _valid_texts(self, variants: dict | None = None) -> dict:
        texts = {}
        for name in self.REL_PATHS:
            parts = [(variants or {}).get(aid) or self.FRAGMENTS[aid]
                     for aid in self._frag_ids(name)]
            texts[name] = self._wrap(name, "；".join(parts))
        return texts

    def _check(self, root: Path, texts: dict):
        module = _load()
        (root / "workflows").mkdir(parents=True, exist_ok=True)
        (root / "skills").mkdir(parents=True, exist_ok=True)
        for name, (group, rel) in self.REL_PATHS.items():
            target = root / group / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(texts[name], encoding="utf-8")
        old = (module.WORKFLOWS, module.SKILLS)
        module.WORKFLOWS = root / "workflows"
        module.SKILLS = root / "skills"
        try:
            problems: list[dict] = []
            module._check_parallel_copies(problems)
        finally:
            module.WORKFLOWS, module.SKILLS = old
        return problems

    def test_real_five_copies_pass_and_all_five_are_registered(self):
        module = _load()
        specs = module.parallel_copy_specs()
        self.assertEqual({name for name, _p, _o in specs}, set(self.REL_PATHS))
        self.assertEqual([o for _n, _p, o in specs].count(True), 1,
                         "完整论述唯一位应为 wf-continue")
        problems: list[dict] = []
        module._check_parallel_copies(problems)
        self.assertEqual(problems, [], problems)

    def test_each_file_missing_each_assertion_fails_and_names_file_and_assertion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = self._valid_texts()
            self.assertEqual(self._check(root, baseline), [])
            for target_name in self.REL_PATHS:
                for aid in self._frag_ids(target_name):
                    parts = [self.FRAGMENTS[k] for k in self._frag_ids(target_name)
                             if k != aid]
                    broken = dict(baseline)
                    broken[target_name] = self._wrap(target_name, "；".join(parts))
                    problems = self._check(root, broken)
                    target_file = str(root / self.REL_PATHS[target_name][0]
                                      / self.REL_PATHS[target_name][1])
                    target_problems = [p for p in problems if p["copy"] == target_name]
                    with self.subTest(copy=target_name, missing=aid):
                        self.assertTrue(target_problems, problems)
                        self.assertIn(aid, {p["assertion"] for p in target_problems},
                                      problems)
                        self.assertTrue(all(p["file"] == target_file for p in target_problems),
                                        target_problems)
                        self.assertTrue(all("assertion" in p for p in target_problems))
                whole_broken = dict(baseline)
                whole_broken[target_name] = (
                    "# wf-continue\n\n## 其他\n\n无关文本\n"
                    if target_name == "wf-continue" else
                    self._wrap(target_name, "这里只说别的事情。"))
                problems = self._check(root, whole_broken)
                self.assertTrue(any(p["copy"] == target_name for p in problems),
                                (target_name, problems))

    def test_owner_section_and_non_owner_pointer_are_independently_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = self._valid_texts()
            no_owner_sec = dict(baseline)
            body = "；".join(self.FRAGMENTS[k] for k in self._frag_ids("wf-continue"))
            no_owner_sec["wf-continue"] = self._wrap("wf-continue", body, owner_section=False)
            problems = self._check(root, no_owner_sec)
            self.assertIn("owner_section", {p["assertion"] for p in problems}, problems)

            for name in self.REL_PATHS:
                if name == "wf-continue":
                    continue
                bad_ptr = dict(baseline)
                bad_ptr[name] = bad_ptr[name].replace("wf-continue", "session-flow")
                problems = self._check(root, bad_ptr)
                self.assertIn("owner_pointer", {p["assertion"] for p in problems if p["copy"] == name},
                              (name, problems))

    def test_legitimate_wording_spacing_quote_variants_pass(self):
        variants = {
            "explicit_object": "对象由**显式** `--task`/\n  `--run` 给出",
            "no_default_object": "不共享“默认指针”",
            "parallel_distinct_objects": "不同聊天各带各的 id",
            "same_object_multi_session": "同一对象可被多个聊天显式处理",
            "layered_locks": ("同一对象记录写由**对象级锁串行化**，**不同对象可并行**；"
                              "维护/跨对象操作用 `.wf-lock` 排他"),
            "owner_pointer": "多会话操作约定见 **wf-continue** 的「工作习惯」",
        }
        with tempfile.TemporaryDirectory() as tmp:
            problems = self._check(Path(tmp), self._valid_texts(variants))
            self.assertEqual(problems, [], problems)

    def test_full_run_fails_when_one_copy_breaks_assertion(self):
        module = _load()
        texts = self._valid_texts()
        texts["wf-finish"] = texts["wf-finish"].replace("不设默认对象", "")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._check(root, texts)
            old = (module.WORKFLOWS, module.SKILLS)
            module.WORKFLOWS = root / "workflows"
            module.SKILLS = root / "skills"
            try:
                result = module.run()
            finally:
                module.WORKFLOWS, module.SKILLS = old
        self.assertFalse(result["ok"])
        self.assertTrue(any(p.get("reason") == "parallel copy missing key assertion"
                            and p.get("copy") == "wf-finish"
                            and p.get("assertion") == "no_default_object"
                            for p in result["problems"]), result["problems"])
        self.assertEqual(result["checked"]["parallel_copies"], 5)


if __name__ == "__main__":
    unittest.main()
