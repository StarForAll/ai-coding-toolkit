"""R5：`task-approve` 帮助里的取值域由 `decisions.DOMAINS` 生成。

dogfood 的病灶是帮助与登记域各写一份（帮助写 `approve-light|approve-complex|mechanical`，
登记域只接受 `approve/批准` 与 `机械修订`）。本用例要求帮助文本里出现的每个取值都能被
对应域接受，且旧写法不再出现。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from wflib import cli, decisions, judgments  # noqa: E402


def _choice_help():
    inputs = cli.COMMAND_HELP["task-approve"]["inputs"]
    entry = inputs.get("decision[]") or {}
    return str(entry.get("choice") or "")


class HelpDomainTest(unittest.TestCase):
    def test_every_listed_choice_is_registered(self):
        text = _choice_help()
        self.assertIn("批准：", text)
        self.assertIn("机械修订：", text)
        approval, _, rest = text.partition("；")
        mechanical = rest.split("（", 1)[0]
        for token in approval.split("：", 1)[1].split("|"):
            self.assertTrue(decisions.accepts("plan_approval", token.strip()), token)
        for token in mechanical.split("：", 1)[1].split("|"):
            self.assertTrue(decisions.accepts("mechanical_revision", token.strip()), token)

    def test_stale_choices_are_gone(self):
        text = _choice_help()
        for stale in ("approve-light", "approve-complex", "mechanical"):
            self.assertNotIn(stale, text)


class JudgmentKindDomainTest(unittest.TestCase):
    """`judgments` 的 kind 取值域只有一个登记处（`KINDS`），帮助是派生不是手抄。

    2026-12-02：帮助里的取值域此前是手写副本（`归属|关闭|…|框架改动`）。副本能过审，
    但下一次加 kind 时帮助会静默落后——AI 按帮助写 kind、入口按 KINDS 拒，正是
    「两处各写一份」的旧病。本用例锁住派生关系。
    """

    def test_help_kind_domain_equals_registry(self):
        text = cli.COMMAND_HELP["judgments"]["inputs"]["--file"]["kind"]
        domain = text.split("（", 1)[0]
        self.assertEqual(domain.split("|"), list(judgments.KINDS))

    def test_registry_entries_are_unique_and_non_empty(self):
        self.assertEqual(len(set(judgments.KINDS)), len(judgments.KINDS))
        for kind in judgments.KINDS:
            self.assertTrue(kind.strip(), kind)


if __name__ == "__main__":
    unittest.main()


class ExampleFileTest(unittest.TestCase):
    """2026-11-21（dogfood 二轮 AC2）：archive/stop 的 example_file 断言。

    - example_file 存在且每条字段 ⊆ DECISION_FIELDS（模块常量，六键唯一事实源）；
    - archive 的 example_file 同时含 finish 与 commit 两类 choice（决定域形状）；
    - stop 的 example_file 只需合法决定（choice ∈ stop_choice）。
    """

    def test_archive_and_stop_have_example_file(self):
        for name in ("archive", "stop"):
            entry = cli.COMMAND_HELP[name]
            self.assertIn("example_file", entry, f"{name} 缺 example_file")
            for item in entry["example_file"]:
                self.assertTrue(isinstance(item, dict), item)
                for field in cli.DECISION_FIELDS:
                    self.assertIn(field, item, f"{name} example 缺 {field}")

    def test_archive_example_covers_both_choices(self):
        choices = {item["choice"] for item in cli.COMMAND_HELP["archive"]["example_file"]}
        self.assertIn("finish", choices)
        self.assertIn("commit", choices)

    def test_stop_example_choice_is_valid(self):
        for item in cli.COMMAND_HELP["stop"]["example_file"]:
            self.assertTrue(decisions.accepts("stop_choice", item["choice"]), item["choice"])


class SystemCommandHelpTest(unittest.TestCase):
    """升级入口是系统级 wf 命令；运行期 help 不再登记 upgrade。"""

    def test_runtime_help_has_no_local_upgrade(self):
        from wflib import cli

        self.assertNotIn("upgrade", cli.COMMAND_HELP)
        self.assertNotIn("upgrade", cli.COMMANDS)

    def test_system_help_names_install_and_upgrade(self):
        import sys

        repo = Path(__file__).resolve().parents[3]
        sys.path.insert(0, str(repo / "docs/workflows/wf-cli"))
        try:
            import wf_cli.main as module
        finally:
            sys.path.pop(0)
        self.assertIn("wf install", module.HELP)
        self.assertIn("wf upgrade", module.HELP)
        self.assertIn("--release-ref", module.RETIRED)
        self.assertIn("--source", module.RETIRED)


class UsageRegistryTest(unittest.TestCase):
    """2026-11-21（五轮审查 P0-1/P0-2）：help 全覆盖 + 用法校验注册表一致性。"""

    def test_help_covers_every_command(self):
        self.assertEqual(set(cli.COMMAND_HELP), set(cli.COMMANDS),
                         f"help 缺: {sorted(set(cli.COMMANDS) - set(cli.COMMAND_HELP))}")

    def test_usage_registry_covers_every_command(self):
        self.assertEqual(set(cli.COMMAND_FLAGS), set(cli.COMMANDS),
                         f"flag 注册表缺: {sorted(set(cli.COMMANDS) - set(cli.COMMAND_FLAGS))}")

    def test_every_documented_flag_is_in_registry(self):
        """帮助里写的每个 flag 都必须在注册表里（否则合法调用会被用法校验拒绝）。"""
        import json as _json

        for name, entry in cli.COMMAND_HELP.items():
            documented = set()
            for key in (entry.get("args") or {}):
                if key.startswith("--"):
                    documented.add(key)
            registry = cli.GLOBAL_FLAGS + tuple(cli.COMMAND_FLAGS.get(name, ()))
            missing = sorted(documented - set(registry))
            self.assertFalse(missing, f"{name} 帮助声明但注册表缺: {missing}")


    def test_every_registered_flag_is_documented(self):
        """反向：注册表里的每个 flag 都必须写进 help——help 是唯一发现通道，漏写等于不可发现。"""
        problems = []
        for name, flags in cli.COMMAND_FLAGS.items():
            entry = cli.COMMAND_HELP.get(name) or {}
            documented = set()
            for key in (entry.get("args") or {}):
                if key.startswith("--"):
                    documented.add(key)
            missing = sorted(flags - documented)
            if missing:
                problems.append(f"{name}: {missing}")
        self.assertFalse(problems, f"注册表有但 help 未写: {problems}")


class UsageValidationTest(unittest.TestCase):
    """dispatch 前的用法校验：未知 flag/未知子命令不再静默。"""

    def _dispatch(self, argv):
        from wflib import cli as cli_mod

        try:
            cli_mod.dispatch(type("C", (), {"root": "/tmp", "command": None})(), list(argv))
        except cli_mod.CliError as exc:
            return exc.code
        return "WF_OK"

    def test_unknown_flag_is_rejected(self):
        self.assertEqual(self._dispatch(["stop", "--prevew"]), "WF_USAGE_INVALID")

    def test_unknown_subcommand_is_rejected(self):
        self.assertEqual(self._dispatch(["writter", "acquire"]), "WF_USAGE_INVALID")

    def test_removed_sampling_command_is_rejected(self):
        """`sampling` 命令族已删除（2026-12-05）；再调用是未知命令而非未知子命令。"""
        self.assertEqual(self._dispatch(["sampling", "pik"]), "WF_USAGE_INVALID")

    def test_missing_required_arg_is_usage_code(self):
        self.assertEqual(self._dispatch(["help", "no-such-cmd"]), "WF_USAGE_INVALID")


class RegistryCompletenessTest(unittest.TestCase):
    """注册表完备性：每个 handler 实际消费的 flag 必须在注册表（防静默拒绝合法调用）。

    2026-11-23（dogfood 五轮）：原实现用闭包 `cell_contents` 取源码，而 `_task_command`
    的闭包只含字符串名 → 20 余个委托型命令的 `flags` 为空并被 `if not flags: continue`
    跳过，断言对它们**空跑**。现在改用 `command_introspection`（与 `test_help_contract`
    共用同一实现），委托型命令解到真实模块函数 + 一层同模块助手。
    """

    def test_registry_covers_all_consumed_flags(self):
        import command_introspection as ci
        from wflib import cli

        # 共享分派器（`_review_command(kind)` 生成的四个 review-* 用同一闭包）无法按命令
        # 静态分离旗标：按 handler 对象分组，组内比并集，组外逐命令比。
        groups = {}
        for name in sorted(cli.COMMANDS):
            sources = ci.handler_sources(cli, name, ci.example_argv(cli, name))
            key = sources[0] if sources else f"none:{name}"
            groups.setdefault(key, []).append(name)
        problems = []
        covered = 0
        for members in groups.values():
            flags = set()
            for name in members:
                consumed, _dynamic = ci.consumed_flags(cli, name, ci.example_argv(cli, name))
                flags |= consumed
            if not flags:
                continue
            covered += 1
            registered = set(cli.GLOBAL_FLAGS)
            for name in members:
                registered |= set(cli.COMMAND_FLAGS.get(name, ()))
            missing = flags - registered
            if missing:
                problems.append(f"{'/'.join(members)}: {sorted(missing)}")
        self.assertFalse(problems, f"handler 消费但注册表缺: {problems}")
        # 覆盖下限：委托型命令解不开时这条断言会掉到个位数，静默盲区不能靠"总绿"掩盖
        self.assertGreater(covered, 20, f"只有 {covered} 个命令的消费集合被静态核到")


class SubcommandFlagNarrowingTest(unittest.TestCase):
    """九轮审查 b-2：run 子命令参数收窄——对当前子命令无效的参数在用法层拒绝。"""

    def _usage(self, argv):
        from wflib import cli as cli_mod

        # require_activation stub：activation 检查（2026-12-01 起覆盖 run 族写子命令）
        # 在 handler 之前；本套件只测用法层，放行 activation 让 WF_USAGE_INVALID 断言
        # 继续锚在 validate_usage/handler 的用法拒绝上。
        class _Ctx(type("C", (), {"root": "/tmp", "command": None})):
            def require_activation(self):
                return None

        try:
            cli_mod.dispatch(_Ctx(), list(argv))
        except cli_mod.CliError as exc:
            return exc.code
        except Exception:
            return "PASS"      # 用法层放行、进入 handler 后因缺项目布局失败——即所需证明
        return "PASS"

    def test_finish_rejects_preview_flag(self):
        # finish 不收 --preview：按并集放行会静默执行真实收尾
        self.assertEqual(self._usage(["run", "finish", "--run", "R", "--decision", "D", "--preview"]),
                         "WF_USAGE_INVALID")

    def test_terminate_accepts_preview_flag(self):
        code = self._usage(["run", "terminate", "--run", "R", "--preview"])
        self.assertNotEqual(code, "WF_USAGE_INVALID")

    def test_inline_value_form_is_accepted(self):
        """Args.value 支持 --flag=value：用法校验不再拒绝该形态。"""
        code = self._usage(["task-new", "--title=x", "--json"])
        self.assertNotEqual(code, "WF_USAGE_INVALID")


class HelpExampleUsableTest(unittest.TestCase):
    """十一轮审查 P1-1：帮助是唯一发现通道——每条 example 必须能过用法校验。"""

    def test_every_example_passes_validate_usage(self):
        problems = []
        for name, entry in cli.COMMAND_HELP.items():
            for key, example in entry.items():
                if not key.startswith("example") or key == "example_file":
                    continue
                if not isinstance(example, str) or not example.strip():
                    continue
                parts = example.split()
                if parts and parts[0] == "wf.py":
                    parts = parts[2:]      # 跳过 wf.py 与命令名：validate_usage 收 argv[1:]
                try:
                    cli.validate_usage(name, parts)
                except cli.CliError as exc:
                    problems.append(f"{name}.{key}: {exc.facts.get('reason')}")
        self.assertFalse(problems, f"help 示例被用法校验拒绝: {problems}")


class DispositionDomainTest(unittest.TestCase):
    """R5：`review-decide` 的处置取值域由 `review.disposition_choices()` 生成。

    帮助与校验各写一份的旧病在这里锁住：列出的每个值都必须被校验接受，旧值不得再出现在
    帮助的取值域里（只作兼容读取）。
    """

    def _domain(self):
        text = cli.COMMAND_HELP["review-decide"]["inputs"]["--plan"][0]["decision"]
        return text.split("（", 1)[0].split("|")

    def test_help_matches_the_validator(self):
        from wflib import review

        listed = self._domain()
        self.assertEqual(listed, review.disposition_choices())
        proposers = {review.finding_key(1, "pi", "f1"): {"slot": "pi", "round": 1}}
        for value in listed:
            problems = review.dispositions_problems(
                [{"finding_id": "f1", "decision": value, "reason": "r", "recheck_by": "pi"}],
                proposers)
            domain_problems = [item for item in problems
                               if "decision must be" in str(item.get("reason"))]
            self.assertEqual(domain_problems, [], value)

    def test_legacy_values_are_not_in_the_help_domain(self):
        listed = self._domain()
        for stale in ("accepted", "amended"):
            self.assertNotIn(stale, listed)
