"""六轮-6 / 2026-12-07：复杂度四项条件只报**可证事实**（设计稿 §4.3）。

① 扩面判包含关系（`paths.subsumes`），不判"是否相交"——`src/a.py → src/**` 相交却扩大了面；
   具体路径条数只说明"改了几处"，是提示档（`hint`），不是"明显扩张"的证明；
② 验收口径变化判**摘要**并分两档：id/引用/验证定义变了是结构变化（复杂）；
   只改措辞是提示档，由 AI 判断、人在同一份批准决定里确认；
③ `AGENTS.md` 只把安装器托管块（`TRELLIS:START`…`TRELLIS:END`）算契约面，
   块外项目文字改动不因此升为复杂（无法证明时保守判变）。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import fingerprint, scope, tasks  # noqa: E402


def _acceptance(statement="文件内容为 ok"):
    return [{"id": "a1", "statement": statement, "verification_ids": []}]


class ExpansionConditionTest(unittest.TestCase):
    def test_widening_a_glob_is_an_expansion(self):
        value, fact = scope.expansion_condition(["src/a.py"], ["src/**"])
        self.assertEqual(value, "true", fact)

    def test_narrowing_to_an_approved_file_is_within_previous(self):
        value, fact = scope.expansion_condition(["src/**"], ["src/a.py"])
        self.assertEqual(value, "false", fact)

    def test_new_covering_entry_is_within_previous(self):
        value, fact = scope.expansion_condition(["src/**"], ["src/a.py", "src/b.py"])
        self.assertEqual(value, "false", fact)

    def test_one_unrelated_file_is_a_hint_not_complex(self):
        """2026-12-07：具体路径不改变批准面形态，只作提示（人同批确认）。"""
        value, fact = scope.expansion_condition(["src/**"], ["docs/x.md"])
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "scope-expanded-paths")

    def test_three_unrelated_files_are_a_hint_not_an_expansion(self):
        """补实现+测试+fixture 是日常：条数不是承诺变化，不得自动升复杂。"""
        value, fact = scope.expansion_condition(
            ["src/**"], ["docs/a.md", "docs/b.md", "docs/c.md"])
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "scope-expanded-paths")

    def test_wildcard_expansion_is_an_expansion(self):
        value, fact = scope.expansion_condition(["pkg/**"], ["docs/**"])
        self.assertEqual(value, "true", fact)

    def test_first_approval_has_no_previous(self):
        value, fact = scope.expansion_condition([], ["src/**"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "no-previous-approval")


class AcceptanceChangeTest(unittest.TestCase):
    def test_same_ids_with_new_wording_is_a_change_but_not_structural(self):
        previous = {"acceptance_ids": ["a1"],
                    "acceptance_digest": fingerprint.acceptance_digest(_acceptance("旧判据"))}
        change = tasks.acceptance_change(previous, {"acceptance": _acceptance("新判据")})
        self.assertIsNotNone(change, "同 id 改判据文本仍是变化（要让人看见）")
        self.assertEqual(change["current_ids"], ["a1"])
        self.assertFalse(change["structural"], "只改措辞属提示档，不是结构变化")

    def test_new_acceptance_id_is_structural(self):
        previous = {"acceptance_ids": ["a1"],
                    "acceptance_digest": fingerprint.acceptance_digest(_acceptance())}
        block = {"acceptance": _acceptance() + [{"id": "a2", "statement": "新增",
                                                 "verification_ids": []}]}
        change = tasks.acceptance_change(previous, block)
        self.assertTrue(change["structural"])

    def test_verification_change_alone_is_a_hint(self):
        """只改验证命令（验收正文不动）也进提示：不能因验收未变而漏报。"""
        verifications_old = [{"id": "v1", "invocation": {"kind": "argv", "argv": ["old"]},
                              "cwd": ".", "input_refs": [], "required": True,
                              "consume_at": "check"}]
        verifications_new = [{"id": "v1", "invocation": {"kind": "argv", "argv": ["new"]},
                              "cwd": ".", "input_refs": [], "required": True,
                              "consume_at": "check"}]
        previous = {"acceptance_ids": ["a1"],
                    "acceptance_digest": fingerprint.acceptance_digest(_acceptance()),
                    "acceptance": _acceptance(),
                    "verifications": verifications_old}
        change = tasks.acceptance_change(
            previous, {"acceptance": _acceptance(), "verifications": verifications_new})
        self.assertIsNotNone(change)
        self.assertFalse(change["acceptance_changed"])
        self.assertTrue(change["verifications_changed"])
        self.assertFalse(change["structural"])
        value, fact = scope.acceptance_surface_condition(None, ["pkg/**"], change)
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "verification-definition-changed")

    def test_acceptance_surface_path_hit_is_only_a_hint(self):
        value, fact = scope.acceptance_surface_condition(
            None, [".wf/project-config.json"], None)
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "acceptance-surface")

    def test_verification_ref_change_is_structural(self):
        previous = {"acceptance_ids": ["a1"],
                    "acceptance_digest": fingerprint.acceptance_digest(_acceptance()),
                    "acceptance": _acceptance()}
        block = {"acceptance": [{"id": "a1", "statement": "文件内容为 ok",
                                 "verification_ids": ["v1"]}]}
        change = tasks.acceptance_change(previous, block)
        self.assertTrue(change["structural"], "验收引用的验证变了是承诺形态变化")

    def test_identical_acceptance_is_not_a_change(self):
        digest = fingerprint.acceptance_digest(_acceptance())
        previous = {"acceptance_ids": ["a1"], "acceptance_digest": digest}
        self.assertIsNone(tasks.acceptance_change(previous, {"acceptance": _acceptance()}))

    def test_first_approval_has_no_previous(self):
        self.assertIsNone(tasks.acceptance_change({}, {"acceptance": _acceptance()}))


class AgentsManagedBlockTest(unittest.TestCase):
    BLOCK = "<!-- TRELLIS:START -->\nmanaged v1\n<!-- TRELLIS:END -->\n"

    def _repo(self, committed_text, current_text=None):
        root = tempfile.mkdtemp(prefix="wf-agents-")
        path = os.path.join(root, "AGENTS.md")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(committed_text)
        for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "t@example.com"],
                    ["git", "config", "user.name", "t"], ["git", "add", "-A"],
                    ["git", "commit", "-qm", "init"]):
            subprocess.run(cmd, cwd=root, check=True, capture_output=True)
        if current_text is not None:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(current_text)
        return root

    def test_outside_block_edit_is_not_a_contract_change(self):
        repo = self._repo("# 项目说明\n\n" + self.BLOCK + "\n项目文字。\n",
                          "# 项目说明（改过）\n\n" + self.BLOCK + "\n项目文字。\n")
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "agents-outside-block")

    def test_inside_block_edit_is_a_contract_change(self):
        repo = self._repo(self.BLOCK,
                          "<!-- TRELLIS:START -->\nmanaged v2\n<!-- TRELLIS:END -->\n")
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "true", fact)
        self.assertEqual(fact.get("fact"), "agents-managed-block")

    def test_agents_without_head_is_a_hint_not_a_change(self):
        """无 HEAD 时"托管块变了没有"无法证明：作提示交 AI 判断，不转成复杂任务义务。

        （2026-12-11 降级；旧行为是保守判变 ⇒ 直接提出 complex，把初始化/环境问题变成流程成本。）
        """
        root = tempfile.mkdtemp(prefix="wf-agents-untracked-")
        with open(os.path.join(root, "AGENTS.md"), "w", encoding="utf-8") as handle:
            handle.write(self.BLOCK)
        value, fact = scope.contract_surface_condition(root, ["AGENTS.md"])
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "agents-block-unavailable")
        self.assertIn("HEAD", fact.get("reason", ""))

    def test_new_managed_block_in_tracked_repo_is_a_contract_change(self):
        """HEAD 里没有该文件、工作树新增托管块 = 块是新增的（可证变），仍按契约面判。"""
        root = tempfile.mkdtemp(prefix="wf-agents-newblock-")
        with open(os.path.join(root, "AGENTS.md"), "w", encoding="utf-8") as handle:
            handle.write("# 项目\n")
        for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "t@example.com"],
                    ["git", "config", "user.name", "t"], ["git", "add", "-A"],
                    ["git", "commit", "-qm", "init"]):
            subprocess.run(cmd, cwd=root, check=True, capture_output=True)
        with open(os.path.join(root, "AGENTS.md"), "w", encoding="utf-8") as handle:
            handle.write("# 项目\n\n" + self.BLOCK)
        value, fact = scope.contract_surface_condition(root, ["AGENTS.md"])
        self.assertEqual(value, "true", fact)
        self.assertEqual(fact.get("fact"), "agents-managed-block")

    def test_no_managed_block_on_both_sides_is_outside_block(self):
        """纯 wf 项目（两侧都无托管块）改 AGENTS.md 不因单列规则升复杂（F1 盲审 2026-11-29）。"""
        repo = self._repo("# 项目说明\n普通文字。\n", "# 项目说明（改过）\n普通文字。\n")
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "agents-outside-block")

    def test_plain_sentence_with_start_and_end_words_is_not_a_managed_block(self):
        repo = self._repo(
            "# 项目\n\nWe removed the old TRELLIS:START and TRELLIS:END instructions.\n",
            "# 项目\n\nWe removed the old TRELLIS:START and TRELLIS:END instructions (updated).\n")
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "agents-outside-block")

    def test_blank_line_outside_managed_block_is_not_a_change(self):
        repo = self._repo("# 项目\n\n" + self.BLOCK,
                          "# 项目\n\n\n" + self.BLOCK)
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "agents-outside-block")

    def test_fenced_example_and_mismatched_markers_are_not_a_block(self):
        self.assertIsNotNone(scope._agents_block(self.BLOCK))
        self.assertIsNone(scope._agents_block(
            "```markdown\n<!-- TRELLIS:START -->\nfake\n<!-- TRELLIS:END -->\n```\n"))
        self.assertIsNone(scope._agents_block(
            "<!-- TRELLIS:START -->\nmanaged\n<!-- TRELLIS:COPILOT-GUIDANCE:END -->\n"))
        self.assertIsNone(scope._agents_block(
            "<!-- TRELLIS:COPILOT-GUIDANCE:START -->\nmanaged\n<!-- TRELLIS:END -->\n"))
        self.assertIsNone(scope._agents_block(
            "普通文字里的 TRELLIS:START 和 TRELLIS:END 不是标记行。\n"))

    def test_fenced_example_edit_is_not_a_contract_change(self):
        fenced = "```markdown\n<!-- TRELLIS:START -->\nexample v1\n<!-- TRELLIS:END -->\n```\n"
        changed = fenced.replace("example v1", "example v2")
        repo = self._repo(fenced, changed)
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "agents-outside-block")

    def test_block_deleted_from_agents_is_a_contract_change(self):
        """工作树删掉托管块（HEAD 有块）仍判变——修复不得削弱删除检测。"""
        repo = self._repo("# 项目\n\n" + self.BLOCK + "\n", "# 项目（块被删）\n")
        value, fact = scope.contract_surface_condition(repo, ["AGENTS.md"])
        self.assertEqual(value, "true", fact)
        self.assertEqual(fact.get("fact"), "agents-managed-block")

    def test_contract_surface_patterns_still_escalate(self):
        repo = self._repo(self.BLOCK)
        value, fact = scope.contract_surface_condition(repo, [".wf/templates/**"])
        self.assertEqual(value, "true", fact)
        self.assertEqual(fact.get("fact"), "contract-surface")


if __name__ == "__main__":
    unittest.main()

class ContractHintConservativeTest(unittest.TestCase):
    """第十轮盲审 P1（2026-12-01）：契约 hint 用保守相交，宽 glob 触碰面不得判 false。

    旧实现 hint 用 match_path 字面匹配：`**/api/**` 对 `src/**` 不命中→条件② false→
    复杂任务静默降级 light、绕过双异种审查——违反设计稿 §4.3"不自动判 false/宁高不低"。
    AGENTS.md 触碰不进 hint 判定（否则宽 hint 与字面 AGENTS.md 无法证不相交→恒 unknown，
    架空托管块单列规则）。
    """

    def test_root_api_prefix_is_not_a_contract_hint(self):
        """2026-12-04 盲审（r41 P5）：目录名 `api/**` 不再作为契约面提示。

        常规后端仓库几乎都有 `api/` 目录，用目录名把普通改动默认顶到 complex
        （必须补 design/implement + 双异种审查 CLI）是"每改一次就走重流程"，
        与"指导 AI 发挥"相反。真正的契约信号（openapi/schema.sql/proto 等）保留。
        """
        value, fact = scope.contract_surface_condition(None, ["api/users.py"])
        self.assertEqual(value, "false", fact)

    def test_openapi_touch_is_a_hint(self):
        """2026-12-11：路径形态只作提示（文件里可能只是改注释），由 AI 看实际 diff 判断。"""
        value, fact = scope.contract_surface_condition(None, ["docs/openapi.yaml"])
        self.assertEqual(value, "hint", fact)
        self.assertEqual((fact or {}).get("fact"), "contract-surface-hint")
        self.assertIn("contract_changes", fact.get("note", ""))

    def test_wide_glob_outside_contract_roots_is_false(self):
        # touch=src/** 与根前缀 api/** 可证不相交（目录前缀域不重叠）→ false；
        # 不因任意深度旧形态（**/api/**）把无关宽 glob 提成 unknown（第二轮 P4 过宽根因）。
        value, fact = scope.contract_surface_condition(None, ["src/**"])
        self.assertEqual(value, "false", fact)

    def test_filename_hint_still_matches_any_depth(self):
        # 文件名形态（openapi/schema/proto）保留任意深度匹配：计划触碰 openapi.yaml → 提示（hint）。
        value, fact = scope.contract_surface_condition(None, ["config/openapi.yaml"])
        self.assertEqual(value, "hint", fact)

    def test_hint_does_not_mask_a_real_contract_surface(self):
        """同一计划既碰 .proto 又碰契约面：提示不得抢先返回（旧实现早退会漏掉真证据）。"""
        value, fact = scope.contract_surface_condition(
            None, ["schema.sql", ".wf/templates/x.md"])
        self.assertEqual(value, "true", fact)
        self.assertEqual(fact.get("fact"), "contract-surface")

    def test_agents_md_not_hijacked_by_hints(self):
        # AGENTS.md 触碰走托管块单列规则：纯 wf 项目（无块）改 AGENTS.md 不因 hint 升复杂。
        # （无 HEAD 的临时根走 `agents-block-unavailable` 提示档；
        # 本断言锁的是"不被 **/api/** hint 判成 unknown"。）
        with tempfile.TemporaryDirectory() as root:
            value, fact = scope.contract_surface_condition(root, ["AGENTS.md"])
            self.assertNotEqual((value, (fact or {}).get("fact")), ("unknown", "contract-surface-hint"),
                                f"AGENTS.md 触碰被 hint 劫持：{fact}")


class DeclaredContractChangesTest(unittest.TestCase):
    """2026-12-10 dogfood 复核：PRD 机读块写 `contract_changes: true` 是合法声明。

    旧实现把布尔值直接交给 `list(declared)`，抛 `TypeError` 后被调用方吞成
    `contract-surface-unavailable`——分级侥幸仍 complex，facts 却把"类型不匹配"
    说成"证据不可读"。声明形态在此收口，非法类型报记录错误。
    """

    def test_true_declaration_is_normalized(self):
        self.assertEqual(scope.declared_contract_changes(True), ["<prd-plan-block>"])
        self.assertIsNone(scope.declared_contract_changes(False))
        self.assertIsNone(scope.declared_contract_changes(None))
        self.assertEqual(scope.declared_contract_changes(["api/openapi.yaml"]),
                         ["api/openapi.yaml"])
        self.assertEqual(scope.declared_contract_changes("openapi"), ["openapi"])

    def test_bool_declaration_yields_truthful_facts(self):
        value, fact = scope.contract_surface_condition(None, ["src/**"], True)
        self.assertEqual(value, "true", fact)
        self.assertEqual(fact.get("fact"), "declared")
        self.assertEqual(fact.get("declared_type"), "bool")
        self.assertTrue(fact.get("contract_changes"))

    def test_unsupported_declaration_raises_value_error(self):
        with self.assertRaises(ValueError):
            scope.contract_surface_condition(None, ["src/**"], 123)

    def test_complexity_proposal_reports_declared_contract(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = mock.Mock()
            ctx.root = root
            task = {"id": "t", "kind": "ordinary", "plan": {}}
            block = {"touch_paths": ["src/**"], "acceptance": [], "verifications": []}
            proposed, reasons, _hints = tasks._complexity_proposal(
                ctx, task, block, {"contract": {"contract_changes": True}})
        self.assertEqual(proposed, "complex")
        self.assertTrue(any(item.get("condition") == "contract"
                            and item.get("value") == "true" for item in reasons), reasons)

    def test_complexity_proposal_rejects_bad_declaration(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = mock.Mock()
            ctx.root = root
            task = {"id": "t", "kind": "ordinary", "plan": {}}
            block = {"touch_paths": ["src/**"], "acceptance": [], "verifications": []}
            with self.assertRaises(tasks.TaskError) as caught:
                tasks._complexity_proposal(
                    ctx, task, block, {"contract": {"contract_changes": 123}})
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

class GovernanceLiteralDisjointTest(unittest.TestCase):
    """2026-12-10：触碰面是**精确文件**时，治理面是否命中可精确判定。

    此前 `src/*-schema.py` 对 `src/date-utils.py` 只因共享 `src/` 就无法排除相交，
    精确列出的文件仍被提议为复杂任务。
    """

    def _root(self, patterns):
        root = tempfile.mkdtemp(prefix="wf-gov-")
        os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
        block = {"paths": patterns, "reason": "用例", "decided_by": "human:test",
                 "decided_at": "2026-12-10T00:00:00Z"}
        text = ("# 基线\n\n## 治理面\n\n<!-- wf-governance:v1 -->\n````json\n"
                + json.dumps(block, ensure_ascii=False) + "\n````\n")
        with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
            handle.write(text)
        os.makedirs(os.path.join(root, "src"), exist_ok=True)
        return root

    def test_literal_touch_outside_the_governance_glob_is_disjoint(self):
        root = self._root(["src/*-schema.py"])
        open(os.path.join(root, "src", "date-utils.py"), "w").write("x\n")
        value, fact = scope.governance_condition(root, ["src/date-utils.py"])
        self.assertEqual(value, "false", fact)
        self.assertEqual(fact.get("fact"), "disjoint")

    def test_literal_touch_inside_the_governance_glob_is_witnessed(self):
        root = self._root(["src/*-schema.py"])
        open(os.path.join(root, "src", "user-schema.py"), "w").write("x\n")
        value, fact = scope.governance_condition(root, ["src/user-schema.py"])
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "witnessed")


class TouchPatternLiteralTest(unittest.TestCase):
    """touch_paths 按 glob 解析，但文件名本身可能含 `[`/`*`（2026-12-10）。

    批准时写的就是这个实际路径时按字面命中它本身；否则才交给 glob。此前
    `app/items/[id]/page.tsx` 被当字符类，Check 判"未交付"。
    """

    def _root(self):
        root = tempfile.mkdtemp(prefix="wf-touch-")
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        target = os.path.join(root, "app", "items", "[id]")
        os.makedirs(target, exist_ok=True)
        with open(os.path.join(target, "page.tsx"), "w", encoding="utf-8") as handle:
            handle.write("x\n")
        return root

    def test_literal_pattern_matches_only_its_exact_path(self):
        from wflib import paths
        root = self._root()
        self.assertTrue(paths.match_repo(root, "app/items/[id]/page.tsx",
                                         "app/items/[id]/page.tsx"))
        # 字面文件存在时，条目不再按 glob 命中 `i`/`d` 等同形路由
        self.assertFalse(paths.match_repo(root, "app/items/[id]/page.tsx",
                                          "app/items/i/page.tsx"))
        self.assertFalse(paths.match_repo(root, "app/items/[id]/page.tsx",
                                          "app/items/other/page.tsx"))

    def test_glob_still_matches(self):
        from wflib import paths
        root = self._root()
        self.assertTrue(paths.match_repo(root, "src/*.py", "src/a.py"))
        self.assertFalse(paths.match_repo(root, "src/*.py", "src/sub/a.py"))

class GovernanceDeclarationLiteralTest(unittest.TestCase):
    """治理门禁：实际路径名含 `[` 时，批准条目写的就是它本身要能算作已声明。"""

    def _root(self, patterns):
        root = tempfile.mkdtemp(prefix="wf-gov-decl-")
        os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
        block = {"paths": patterns, "reason": "用例", "decided_by": "human:t",
                 "decided_at": "2026-12-10T00:00:00Z"}
        with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
            handle.write("# 基线\n\n## 治理面\n\n<!-- wf-governance:v1 -->\n````json\n"
                         + json.dumps(block, ensure_ascii=False) + "\n````\n")
        return root

    def test_literal_dynamic_route_is_witnessed(self):
        root = self._root(["app/governed/**"])
        target = os.path.join(root, "app", "governed", "[id]", "page.tsx")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("x\n")
        value, fact = scope.governance_condition(root, ["app/governed/[id]/page.tsx"])
        self.assertEqual(value, "hint", fact)
        self.assertEqual(fact.get("fact"), "witnessed")

    def test_literal_dynamic_route_counts_as_declared(self):
        root = self._root(["app/governed/**"])
        actual = "app/governed/[id]/page.tsx"
        violations, _facts = scope.declaration_violations(
            [actual], ["app/governed/[id]/page.tsx"], root)
        self.assertEqual(violations, [])

    def test_literal_dynamic_route_declared_under_single_star(self):
        """治理面写成 `app/governed/*/page.tsx` 时，精确条目仍算包含。"""
        root = self._root(["app/governed/*/page.tsx"])
        actual = "app/governed/[id]/page.tsx"
        violations, _facts = scope.declaration_violations(
            [actual], ["app/governed/[id]/page.tsx"], root)
        self.assertEqual(violations, [])


class ProposalFromHintsTest(unittest.TestCase):
    """2026-12-11：路径形态与"证据不可读"只作提示，不再直接提出复杂（提案层的正反例）。"""

    def setUp(self):
        import tempfile as _tempfile
        from types import SimpleNamespace

        self._tmp = _tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        (root / ".wf").mkdir()
        (root / ".wf" / "baseline.md").write_text(
            '# 基线\n\n<!-- wf-governance:v1 -->\n```json\n{"paths": [".wf/lib/**"]}\n```\n',
            encoding="utf-8")
        (root / ".wf" / "project-config.json").write_text("{}\n", encoding="utf-8")
        self.ctx = SimpleNamespace(root=str(root))

    def _proposal(self, touch):
        task = {"id": "t1", "kind": "feature", "plan": {},
                "entry_snapshot": {"touch_paths": list(touch)}}
        return tasks._complexity_proposal(self.ctx, task, {"touch_paths": list(touch)})

    def test_proto_touch_proposes_light_with_a_hint(self):
        proposed, reasons, hints = self._proposal(["proto/x.proto"])
        self.assertEqual(proposed, "light")
        self.assertEqual(reasons, [])
        self.assertEqual([item["fact"] for item in hints], ["contract-surface-hint"])

    def test_framework_contract_surface_is_still_complex(self):
        proposed, reasons, _hints = self._proposal([".wf/lib/wflib/x.py"])
        self.assertEqual(proposed, "complex")
        self.assertIn("contract-surface", [item["fact"] for item in reasons])

    def test_ordinary_source_has_no_hint(self):
        proposed, reasons, hints = self._proposal(["src/a.py"])
        self.assertEqual((proposed, reasons, hints), ("light", [], []))
