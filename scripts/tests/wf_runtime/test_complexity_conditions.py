"""六轮-6 / 2026-12-07：复杂度四项条件只报**可证事实**（设计稿 §4.3）。

① 扩面判包含关系（`paths.subsumes`），不判"是否相交"——`src/a.py → src/**` 相交却扩大了面；
   具体路径条数只说明"改了几处"，是提示档（`hint`），不是"明显扩张"的证明；
② 验收口径变化判**摘要**并分两档：id/引用/验证定义变了是结构变化（复杂）；
   只改措辞是提示档，由 AI 判断、人在同一份批准决定里确认；
③ `AGENTS.md` 只把安装器托管块（`TRELLIS:START`…`TRELLIS:END`）算契约面，
   块外项目文字改动不因此升为复杂（无法证明时保守判变）。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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

    def test_untracked_agents_file_is_conservative(self):
        root = tempfile.mkdtemp(prefix="wf-agents-untracked-")
        with open(os.path.join(root, "AGENTS.md"), "w", encoding="utf-8") as handle:
            handle.write(self.BLOCK)
        value, fact = scope.contract_surface_condition(root, ["AGENTS.md"])
        self.assertEqual(value, "true", fact)

    def test_no_managed_block_on_both_sides_is_outside_block(self):
        """纯 wf 项目（两侧都无托管块）改 AGENTS.md 不因单列规则升复杂（F1 盲审 2026-11-29）。"""
        repo = self._repo("# 项目说明\n普通文字。\n", "# 项目说明（改过）\n普通文字。\n")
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

    def test_openapi_touch_still_yields_unknown(self):
        value, fact = scope.contract_surface_condition(None, ["docs/openapi.yaml"])
        self.assertEqual(value, "unknown", fact)
        self.assertEqual((fact or {}).get("fact"), "contract-surface-hint")

    def test_wide_glob_outside_contract_roots_is_false(self):
        # touch=src/** 与根前缀 api/** 可证不相交（目录前缀域不重叠）→ false；
        # 不因任意深度旧形态（**/api/**）把无关宽 glob 提成 unknown（第二轮 P4 过宽根因）。
        value, fact = scope.contract_surface_condition(None, ["src/**"])
        self.assertEqual(value, "false", fact)

    def test_filename_hint_still_matches_any_depth(self):
        # 文件名形态（openapi/schema/proto）保留任意深度匹配：计划触碰 openapi.yaml → unknown。
        value, fact = scope.contract_surface_condition(None, ["config/openapi.yaml"])
        self.assertEqual(value, "unknown", fact)

    def test_agents_md_not_hijacked_by_hints(self):
        # AGENTS.md 触碰走托管块单列规则：纯 wf 项目（无块）改 AGENTS.md 不因 hint 升复杂。
        # （用无 HEAD 的临时根：_agents_block_changed 保守判变→true 也合法；
        # 本断言锁的是"不被 **/api/** hint 判成 unknown"。）
        with tempfile.TemporaryDirectory() as root:
            value, fact = scope.contract_surface_condition(root, ["AGENTS.md"])
            self.assertNotEqual((value, (fact or {}).get("fact")), ("unknown", "contract-surface-hint"),
                                f"AGENTS.md 触碰被 hint 劫持：{fact}")
