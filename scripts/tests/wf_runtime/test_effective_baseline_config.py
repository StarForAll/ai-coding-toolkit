"""有效基线/项目配置快照（2026-12-22 规则）与放弃残留分支回归。

全部用例都在真实临时 Git 项目上，经部署后的 `.wf/bin/wf.py` 公开入口执行；
不 mock 内部函数，也不直接改 `.wf/tasks/**` 推进状态。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / "tests"))

from wf_acceptance import harness as H, scenarios as S  # noqa: E402


LEFTOVER_BLOCK = H.plan_block(
    ["src/**"],
    [{"id": "a1", "statement": "src 下的改动可由本任务处置",
      "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)

LEFTOVER_PRD = H.prd(
    "放弃残留分支回归",
    "验证放弃操作在固定计划之外出现新的任务面内改动时返回结构化残留。",
    "- `src/**`",
    "修改 `src/calc.py` 后放弃；固定计划之外再新增 `src/extra-leftover.py`。",
    "不改测试断言、不改 README。",
    LEFTOVER_BLOCK,
)


class EffectiveConfigLifecycleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wf-effective-config-")
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    # -- 真实项目准备（全部走公开入口 / 工作树文件） -------------------------
    def _materialize(self, project, tdd_default):
        os.makedirs(project.path(".wf", "spec"), exist_ok=True)
        with open(project.path(".wf", "baseline.md"), "w", encoding="utf-8") as handle:
            handle.write(S.BASELINE + S.GOVERNANCE)
        with open(project.path(".wf", "templates", "project-config.skeleton.json"),
                  "r", encoding="utf-8") as handle:
            config = json.load(handle)
        config["tdd_default"] = tdd_default
        with open(project.path(".wf", "project-config.json"), "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        for name in ("index.md", "pre-dev-checklist.md", "quality-checklist.md"):
            with open(project.path(".wf", "templates", "spec", name),
                      "r", encoding="utf-8") as source:
                text = source.read()
            with open(project.path(".wf", "spec", name), "w", encoding="utf-8") as target:
                target.write(text)

    def _bootstrap(self, project, tdd_default=True):
        created = project.wf("task-new", "--kind", "bootstrap", "--title", "建立项目基线")
        task_id = created.fact("task_id")
        H.write_prd(project, created, S.BOOTSTRAP_PRD)
        H.approve(project, task_id, quote="批准基线建立")
        project.wf("task-start", "--task", task_id)
        self._materialize(project, tdd_default)
        H.baseline_apply(project, task_id, S.BASELINE_FILES)
        project.wf("task-check", "--task", task_id,
                   "--self-review", "骨架按模板生成并解析通过")
        archived = H.archive(project, task_id)
        H.expect_equal(archived.facts.get("terminal"), "normal", "首次接入归档终态")
        return task_id

    def _project(self, name="proj", tdd_default=True):
        project = H.create_project(self.root, name, files=S._bootstrap_files(), deploy="dev")
        self._bootstrap(project, tdd_default=tdd_default)
        return project

    def _start_bootstrap(self, project, title="更新基线"):
        created = project.wf("task-new", "--kind", "bootstrap", "--title", title)
        task_id = created.fact("task_id")
        H.write_prd(project, created, S.BOOTSTRAP_PRD)
        H.approve(project, task_id, quote="批准更新基线")
        project.wf("task-start", "--task", task_id)
        return task_id

    def _config_path(self, project):
        return project.path(".wf", "project-config.json")

    def _read_bytes(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def _write_config(self, project, tdd_default):
        path = self._config_path(project)
        with open(path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
        config["tdd_default"] = tdd_default
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")

    def _new_ordinary(self, project, title="普通任务"):
        created = project.wf("task-new", "--kind", "ordinary", "--title", title)
        task_id = created.fact("task_id")
        H.write_prd(project, created, S.BUGFIX_PRD)
        return task_id

    def _assert_changed_block(self, result, changed=(".wf/project-config.json",)):
        H.expect_equal(result.code, "WF_CAPABILITY_UNAVAILABLE", "有效配置缺失时的原因码")
        facts = result.facts
        for key in ("effective", "effective_source", "approved_files", "approved_digests",
                    "current_digests", "changed_after_approval", "pending_bootstrap"):
            H.check(key in facts, f"统一解析器 facts 缺少 {key}：{facts}")
        H.check({".wf/baseline.md", ".wf/project-config.json"}
                <= set(facts.get("approved_files") or []),
                f"approved_files 必须覆盖基线与配置：{facts}")
        H.check({".wf/baseline.md", ".wf/project-config.json"}
                <= set((facts.get("approved_digests") or {}).keys()),
                f"approved_digests 必须覆盖基线与配置：{facts}")
        H.check({".wf/baseline.md", ".wf/project-config.json"}
                <= set((facts.get("current_digests") or {}).keys()),
                f"current_digests 必须覆盖基线与配置：{facts}")
        H.check(facts.get("effective") is False, f"必须报告 effective=false：{facts}")
        H.check(set(changed) <= set(facts.get("changed_after_approval") or []),
                f"必须报告偏离批准摘要的路径：{facts}")
        H.check(any("baseline-apply" in item for item in facts.get("exits") or []),
                f"出口必须指向 baseline-apply：{facts}")
        H.check(any("恢复" in item for item in facts.get("exits") or []),
                f"出口必须包含恢复原字节：{facts}")

    # -- A/B/C/D：唯一有效配置解析路径 ------------------------------------
    def test_unapproved_bootstrap_config_change_blocks_task_new(self):
        project = self._project()
        original_config = self._read_bytes(self._config_path(project))
        original_baseline = self._read_bytes(project.path(".wf", "baseline.md"))
        self._start_bootstrap(project)
        self._write_config(project, False)
        blocked = project.wf("task-new", "--kind", "ordinary", "--title", "普通任务",
                             expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked)
        self.assertTrue(blocked.facts.get("pending_bootstrap"),
                        "在途 bootstrap 应作为事实报告")
        # baseline.md 单独偏离同样使批准快照失效。
        with open(self._config_path(project), "wb") as handle:
            handle.write(original_config)
        with open(project.path(".wf", "baseline.md"), "a", encoding="utf-8") as handle:
            handle.write("\n<!-- unapproved baseline change -->\n")
        blocked_baseline = project.wf("task-new", "--kind", "ordinary", "--title", "基线偏离任务",
                                      expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked_baseline, changed=(".wf/baseline.md",))
        with open(project.path(".wf", "baseline.md"), "wb") as handle:
            handle.write(original_baseline)

    def test_inflight_bootstrap_without_live_change_allows_ordinary(self):
        project = self._project()
        self._start_bootstrap(project)
        task_id = self._new_ordinary(project)
        approved = H.approve(project, task_id, quote="批准普通任务")
        H.expect_equal(approved.facts.get("tdd"), True, "旧批准配置继续生效（tdd=true）")
        H.expect_equal(approved.facts.get("tdd_source"), "decision", "TDD 来源随草稿值绑定")
        started = project.wf("task-start", "--task", task_id)
        H.expect_equal(started.position.get("phase"), "execute", "task-start 应可执行")

    def test_new_baseline_apply_approval_activates_new_config(self):
        project = self._project()
        second = self._start_bootstrap(project)
        self._write_config(project, False)
        H.baseline_apply(project, second, S.BASELINE_FILES, quote="批准更新后的配置")
        task_id = self._new_ordinary(project)
        approved = H.approve(project, task_id, quote="批准普通任务")
        H.expect_equal(approved.facts.get("tdd"), False, "新批准配置生效（tdd=false）")
        H.expect_equal(approved.facts.get("tdd_source"), "decision", "TDD 来源随草稿值绑定")

    def test_single_file_config_approval_after_full_bootstrap_activates(self):
        """首次完整批准后，新任务只批 config 也应让新配置生效（不要求重签 baseline）。"""
        project = self._project()
        second = self._start_bootstrap(project)
        self._write_config(project, False)
        H.baseline_apply(project, second, [".wf/project-config.json"],
                         quote="批准新的项目配置")
        task_id = self._new_ordinary(project)
        approved = H.approve(project, task_id, quote="批准普通任务")
        H.expect_equal(approved.facts.get("tdd"), False, "单文件配置批准应生效")
        H.expect_equal(approved.facts.get("tdd_source"), "decision", "TDD 来源随草稿值绑定")

    def test_same_bootstrap_task_single_file_supplement_keeps_full_approval(self):
        """同一接入任务先完整批准、再单文件补批，不得抹掉已成立的首次完整批准。"""
        project = H.create_project(self.root, "same-bootstrap-task",
                                   files=S._bootstrap_files(), deploy="dev")
        created = project.wf("task-new", "--kind", "bootstrap", "--title", "建立项目基线")
        task_id = created.fact("task_id")
        H.write_prd(project, created, S.BOOTSTRAP_PRD)
        H.approve(project, task_id, quote="批准基线建立")
        project.wf("task-start", "--task", task_id)
        self._materialize(project, True)
        H.baseline_apply(project, task_id, S.BASELINE_FILES)
        os.remove(project.path(".wf/.runtime/drafts", task_id, "baseline.json"))
        self._write_config(project, False)
        H.baseline_apply(project, task_id, [".wf/project-config.json"],
                         quote="补批配置")
        ordinary = self._new_ordinary(project)
        approved = H.approve(project, ordinary, quote="批准普通任务")
        H.expect_equal(approved.facts.get("tdd"), False,
                       "同一接入任务补批配置后完整批准仍成立")

    def test_two_single_file_approvals_do_not_pass_bootstrap_check(self):
        """累计 files 齐全但缺同一份完整提案时，接入任务 Check 必须按同一判据阻断。"""
        project = H.create_project(self.root, "split-bootstrap-task",
                                   files=S._bootstrap_files(), deploy="dev")
        created = project.wf("task-new", "--kind", "bootstrap", "--title", "建立项目基线")
        task_id = created.fact("task_id")
        H.write_prd(project, created, S.BOOTSTRAP_PRD)
        H.approve(project, task_id, quote="批准基线建立")
        project.wf("task-start", "--task", task_id)
        self._materialize(project, True)
        H.baseline_apply(project, task_id, [".wf/baseline.md"], quote="先批基线")
        os.remove(project.path(".wf/.runtime/drafts", task_id, "baseline.json"))
        H.baseline_apply(project, task_id, [".wf/project-config.json"], quote="再批配置")
        blocked = project.wf("task-check", "--task", task_id,
                             expect="WF_ACTION_INCOMPLETE")
        self.assertIn("baseline", json.dumps(blocked.facts, ensure_ascii=False))

    def _config_task(self, project, title):
        block = H.plan_block(
            [".wf/baseline.md", ".wf/project-config.json"],
            [{"id": "a1", "statement": "项目配置和基线可解析",
              "verification_ids": ["v1"]}],
            [{"id": "v1",
              "invocation": {"kind": "argv", "argv": [
                  "python3", "-c",
                  "import json; json.load(open('.wf/project-config.json'))"]},
              "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
        prd = H.prd(title, "更新已批准项目配置。",
                    "- `.wf/baseline.md`\n- `.wf/project-config.json`",
                    "按已审提案更新。", "不改业务代码。", block)
        created = project.wf("task-new", "--kind", "ordinary", "--title", title)
        task_id = created.fact("task_id")
        H.write_prd(project, created, prd)
        H.approve(project, task_id, quote="批准配置更新任务")
        project.wf("task-start", "--task", task_id)
        return task_id

    def test_interleaved_baseline_approval_does_not_revive_old_config(self):
        """A 先批 config，B 后批新 config，A 再只批 baseline：B 的配置仍须是最新。"""
        project = self._project()
        task_a = self._config_task(project, "配置任务 A")
        self._write_config(project, False)
        H.baseline_apply(project, task_a, [".wf/project-config.json"],
                         quote="A 批准配置 false")
        os.remove(project.path(".wf/.runtime/drafts", task_a, "baseline.json"))
        task_b = self._config_task(project, "配置任务 B")
        self._write_config(project, True)
        H.baseline_apply(project, task_b, [".wf/project-config.json"],
                         quote="B 批准配置 true")
        with open(project.path(".wf/baseline.md"), "a", encoding="utf-8") as handle:
            handle.write("\n<!-- A later baseline-only approval -->\n")
        H.baseline_apply(project, task_a, [".wf/baseline.md"],
                         quote="A 后续只批准基线")
        task_c = self._new_ordinary(project, "交错更新后的普通任务")
        approved = H.approve(project, task_c, quote="批准普通任务")
        H.expect_equal(approved.facts.get("tdd"), True,
                       "B 的配置批准不能被 A 稍后的基线批准时间覆盖")

    def test_invalid_config_is_rejected_at_preview_before_approval(self):
        project = self._project()
        second = self._start_bootstrap(project)
        self._write_config(project, "false")
        preview = project.wf("baseline-apply", "--task", second,
                             "--files", ".wf/project-config.json",
                             "--preview", expect="WF_RECORD_INVALID")
        H.check(any(item.get("key") == "tdd_default"
                    for item in (preview.facts.get("problems") or [])),
                f"预览必须在批准前报告 tdd_default 类型错误：{preview.facts}")

    def test_invalid_baseline_governance_is_rejected_at_preview(self):
        project = self._project()
        second = self._start_bootstrap(project)
        baseline = Path(project.path(".wf/baseline.md"))
        text = baseline.read_text(encoding="utf-8")
        broken = text.replace('"paths": []', '"paths": [', 1)
        H.check(broken != text, "测试夹具必须真的改坏治理块 JSON")
        baseline.write_text(broken, encoding="utf-8")
        preview = project.wf("baseline-apply", "--task", second,
                             "--files", ".wf/baseline.md",
                             "--preview", expect="WF_RECORD_INVALID")
        self.assertTrue(any("governance" in str(item.get("reason"))
                            for item in preview.facts.get("problems") or []),
                        preview.facts)

    def test_executor_repair_recovery_commits_receipt_then_reactivates_config(self):
        """repair 移除已批准执行器键后：先提交回执，再 baseline-apply，普通任务恢复可用。"""
        import sys
        project = self._project(tdd_default=False)
        config_task = self._start_bootstrap(project, "批准项目执行器")
        config_path = Path(project.path(".wf/project-config.json"))
        config = json.loads(config_path.read_text(encoding="utf-8"))
        venv_python = Path(project.path(".venv", "bin", "python"))
        venv_python.parent.mkdir(parents=True, exist_ok=True)
        home = os.path.dirname(os.path.realpath(sys.executable))
        version = f"{sys.version_info.major}.{sys.version_info.minor}.0"
        Path(project.path(".venv", "pyvenv.cfg")).write_text(
            f"home = {home}\nversion = {version}\n"
            "include-system-site-packages = false\n", encoding="utf-8")
        Path(project.path(".venv", "bin", "activate")).write_text("# venv activate\n",
                                                                   encoding="utf-8")
        if not venv_python.exists():
            os.symlink(sys.executable, venv_python)
        config["python_executable"] = str(venv_python)
        config_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        H.baseline_apply(project, config_task, [".wf/project-config.json"],
                         quote="批准项目执行器配置")
        project.wf("task-check", "--task", config_task,
                   "--self-review", "执行器配置与验证通过")
        H.archive(project, config_task)

        preview = project.wf("repair", "--unset-python-executable", expect="WF_OK")
        applied = project.wf("repair", "--unset-python-executable", "--apply",
                             "--preview-digest", preview.fact("preview_fingerprint"),
                             expect="WF_OK")
        self.assertIn("提交", applied.next or applied.facts.get("next") or "", applied.facts)
        project.git("add", ".wf/project-config.json", ".wf/install/maintenance.jsonl")
        project.git("commit", "-qm", "human: commit repair receipt and config")

        repair_task = self._start_bootstrap(project, "修复后补批项目配置")
        H.baseline_apply(project, repair_task, [".wf/project-config.json"],
                         quote="批准移除执行器键后的配置")
        checked = project.wf("task-check", "--task", repair_task,
                             "--self-review", "补批当前配置并通过验证")
        H.expect_equal(checked.code, "WF_OK", "补批任务识别 baseline-apply 结果后可直接 Check")
        H.archive(project, repair_task)
        ordinary = self._new_ordinary(project, "修复恢复后的普通任务")
        approved = H.approve(project, ordinary, quote="批准普通任务")
        H.expect_equal(approved.code, "WF_OK", "提交回执并补批配置后可创建并批准普通任务")

    def test_draft_tdd_binding_survives_project_default_change(self):
        project = self._project(tdd_default=False)
        task_id = self._new_ordinary(project, "草稿展示 TDD 关闭")
        rel = f".wf/.runtime/drafts/{task_id}/approve.json"
        draft = project.wf("task-approve", "--task", task_id, "--draft", "--out", rel)
        H.expect_equal(draft.facts.get("tdd", {}).get("value"), False, "草稿展示 TDD 关闭")
        entry = next(item for item in draft.facts.get("draft") or []
                     if item.get("choice") == "approve")
        H.expect_equal(entry.get("plan", {}).get("tdd"), False, "草稿决定绑定展示的 TDD 值")
        bootstrap = self._start_bootstrap(project)
        self._write_config(project, True)
        H.baseline_apply(project, bootstrap, [".wf/project-config.json"],
                         quote="B 批准项目默认 TDD 开启")
        path = project.fill_draft(rel, "批准按原草稿方案")
        approved = project.wf("task-approve", "--task", task_id, "--from-draft", path,
                              "--quote", "批准按原草稿方案", "--source", "human:tester")
        H.expect_equal(approved.facts.get("tdd"), False,
                       "原草稿按显示的 TDD 关闭批准，不能被后改的项目默认翻成开启")

    def test_ready_does_not_recommend_ordinary_task_when_config_not_effective(self):
        project = self._project()
        task_id = self._new_ordinary(project, "就绪视图中的普通任务")
        H.approve(project, task_id, quote="批准普通任务")
        before = project.wf("ready")
        entry_before = next((item for item in before.facts.get("tasks") or []
                             if item.get("id") == task_id), None)
        H.check(entry_before and entry_before.get("ready") is True,
                f"配置生效时已批准任务应可开工：{entry_before}")
        self._start_bootstrap(project)
        self._write_config(project, False)
        after = project.wf("ready")
        entry_after = next((item for item in after.facts.get("tasks") or []
                            if item.get("id") == task_id), None)
        H.check(entry_after and entry_after.get("ready") is False
                and "WF_CAPABILITY_UNAVAILABLE" in (entry_after.get("blockers") or []),
                f"配置未生效时 ready 不得推荐会被 gate/start 拒绝的任务：{entry_after}")
        H.check("task-approve" not in (after.next or ""),
                f"配置未生效时 next 不得把 AI 导向会拒绝的 task-approve：{after.next}")
        H.check("task-start" not in (after.next or ""),
                f"配置未生效时 next 不得指向会拒绝的 task-start：{after.next}")

    def test_baseline_apply_rejects_approval_draft_from_another_task(self):
        project = self._project()
        task_a = self._config_task(project, "基线任务 A")
        task_b = self._config_task(project, "基线任务 B")
        self._write_config(project, False)
        rel = f".wf/.runtime/drafts/{task_a}/baseline-a.json"
        preview = project.wf("baseline-apply", "--task", task_a,
                             "--files", ".wf/project-config.json",
                             "--preview", "--out", rel)
        draft_path = project.fill_draft(preview.fact("written") or rel, "批准 A 的配置提案")
        rejected = project.wf("baseline-apply", "--task", task_b,
                              "--files", ".wf/project-config.json",
                              "--decision", draft_path, expect="WF_RECORD_INVALID")
        H.expect_equal(rejected.facts.get("decision_task"), task_a,
                       "批准草稿的 task 字段必须与 --task 一致")
        H.check("task" in (rejected.next or ""),
                f"对象不符应给出结构化出口：{rejected.next}")

    def test_prompt_only_config_change_keeps_ordinary_task_available(self):
        project = self._project()
        config_path = Path(project.path(".wf/project-config.json"))
        values = json.loads(config_path.read_text(encoding="utf-8"))
        values["inspection_every_tasks"] = 2
        config_path.write_text(json.dumps(values, ensure_ascii=False, sort_keys=True) + "\n",
                               encoding="utf-8")
        created = project.wf("task-new", "--kind", "ordinary", "--title", "提示配置变更后创建任务")
        H.check(created.fact("task_id"),
                f"仅提示类配置变化不应阻断普通任务创建：{created.facts}")

    def test_restoring_approved_bytes_restores_old_approval(self):
        project = self._project()
        original = self._read_bytes(self._config_path(project))
        self._start_bootstrap(project)
        self._write_config(project, False)
        project.wf("task-new", "--kind", "ordinary", "--title", "被阻断任务",
                   expect="WF_CAPABILITY_UNAVAILABLE")
        with open(self._config_path(project), "wb") as handle:
            handle.write(original)
        task_id = self._new_ordinary(project)
        approved = H.approve(project, task_id, quote="批准普通任务")
        H.expect_equal(approved.facts.get("tdd"), True, "恢复旧字节后旧批准重新生效")
        H.expect_equal(approved.facts.get("tdd_source"), "decision", "TDD 来源随草稿值绑定")

    # -- E/F/G：批准、开工、实例生成子任务都必须复核 ----------------------
    def test_task_approve_rechecks_config_changed_after_creation(self):
        project = self._project()
        task_id = self._new_ordinary(project)
        rel = f".wf/.runtime/drafts/{task_id}/approve.json"
        draft = project.wf("task-approve", "--task", task_id, "--draft", "--out", rel)
        path = project.fill_draft(draft.fact("written") or rel, "批准普通任务")
        self._start_bootstrap(project)
        self._write_config(project, False)
        blocked = project.wf("task-approve", "--task", task_id, "--from-draft", path,
                             "--quote", "批准普通任务", "--source", "human:tester",
                             expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked)
        draft_after = project.wf("task-approve", "--task", task_id, "--draft",
                                 "--out", f".wf/.runtime/drafts/{task_id}/approve-after.json",
                                 expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(draft_after)

    def test_task_start_rechecks_effective_config(self):
        project = self._project()
        task_id = self._new_ordinary(project)
        H.approve(project, task_id, quote="批准普通任务")
        self._start_bootstrap(project)
        self._write_config(project, False)
        blocked = project.wf("task-start", "--task", task_id,
                             expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked)

    def test_rework_and_replace_creation_use_effective_config_gate(self):
        project = self._project()
        task_id = self._new_ordinary(project, "待返工或替换任务")
        H.approve(project, task_id, quote="批准普通任务")
        project.wf("task-start", "--task", task_id)
        rework_rel = f".wf/.runtime/drafts/{task_id}/rework.json"
        draft = project.wf("task-rework", "--task", task_id, "--draft", "--out", rework_rel)
        rework_path = project.fill_draft(draft.fact("written") or rework_rel, "返工")
        replace_rel = S._replace_decision(project, task_id)
        self._start_bootstrap(project)
        self._write_config(project, False)
        active_before = sorted(os.listdir(project.path(".wf", "tasks")))
        blocked_rework = project.wf("task-rework", "--task", task_id,
                                    "--decision", rework_path,
                                    expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked_rework)
        blocked_replace = project.wf("task-replace", "--task", task_id,
                                     "--decision", replace_rel,
                                     expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked_replace)
        H.expect_equal(sorted(os.listdir(project.path(".wf", "tasks"))), active_before,
                       "rework/replace 被阻断时不得创建 R/S 任务目录")

    def test_check_and_gate_recheck_effective_config(self):
        project = self._project()
        task_id = self._new_ordinary(project)
        H.approve(project, task_id, quote="批准普通任务")
        project.wf("task-start", "--task", task_id)
        with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
            handle.write(S.CALC_OK + "\n# delivered before config change\n")
        self._start_bootstrap(project)
        self._write_config(project, False)
        for label, args in (
                ("gate", ("gate", "--task", task_id, "--due", "before_check")),
                ("task-check", ("task-check", "--task", task_id,
                                "--self-review", "配置未批准")),
                ("run-verification", ("task-check", "--task", task_id,
                                      "--run-verification", "v1"))):
            blocked = project.wf(*args, expect="WF_CAPABILITY_UNAVAILABLE")
            self._assert_changed_block(blocked)

    def test_run_advance_uses_same_effective_config_gate(self):
        project = self._project()
        os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
        with open(project.path(".wf", "user-workflows", f"{S.DEFINITION_ID}.md"),
                  "w", encoding="utf-8") as handle:
            handle.write(S.DEFINITION)
        run_id = S._create_instance(project)
        for rel in (f".wf/.runtime/drafts/run/{S.DEFINITION_ID}-creation.json",
                    f".wf/.runtime/drafts/run/{S.DEFINITION_ID}-authorization.json"):
            try:
                os.remove(project.path(rel))
            except FileNotFoundError:
                pass
        run_with_task = S._create_instance(project)
        project.wf("run", "advance", "--run", run_with_task)
        self._start_bootstrap(project)
        self._write_config(project, False)
        blocked = project.wf("run", "advance", "--run", run_id,
                             expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked)
        blocked_gate = project.wf("gate", "--run", run_with_task, "--due", "before_check",
                                  expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked_gate)

    # -- I：失败/中断后的草稿不能成为生效配置 -----------------------------
    def test_failed_baseline_apply_does_not_activate_draft(self):
        project = self._project()
        original = self._read_bytes(self._config_path(project))
        second = self._start_bootstrap(project)
        self._write_config(project, False)
        rel = f".wf/.runtime/drafts/{second}/baseline.json"
        preview = project.wf("baseline-apply", "--task", second,
                             "--files", ",".join(S.BASELINE_FILES),
                             "--preview", "--out", rel)
        path = project.fill_draft(preview.fact("written") or rel, "批准基线内容")
        with open(path, "r", encoding="utf-8") as handle:
            entries = json.load(handle)
        entries[0]["object_digest"] = "sha256:" + "0" * 64
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
        failed = project.wf("baseline-apply", "--task", second,
                            "--files", ",".join(S.BASELINE_FILES),
                            "--decision", path, expect="WF_APPROVAL_MISSING")
        H.check(failed.code == "WF_APPROVAL_MISSING", "批准摘要失配应拒绝 baseline-apply")
        blocked = project.wf("task-new", "--kind", "ordinary", "--title", "普通任务",
                             expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked)
        with open(self._config_path(project), "wb") as handle:
            handle.write(original)
        task_id = self._new_ordinary(project, "恢复后普通任务")
        approved = H.approve(project, task_id, quote="批准恢复后的普通任务")
        H.expect_equal(approved.facts.get("tdd"), True, "失败后恢复旧字节应回到旧批准")

    def test_abandoned_bootstrap_draft_does_not_activate(self):
        project = self._project()
        original = self._read_bytes(self._config_path(project))
        second = self._start_bootstrap(project)
        self._write_config(project, False)
        decision_rel, disposition_rel = self._abandon_files(project, second, action="retain")
        abandoned = project.wf("task-abandon", "--task", second,
                               "--decision", decision_rel, "--disposition", disposition_rel)
        H.expect_equal(abandoned.facts.get("terminal"), "abnormal", "放弃 bootstrap 的终态")
        blocked = project.wf("task-new", "--kind", "ordinary", "--title", "普通任务",
                             expect="WF_CAPABILITY_UNAVAILABLE")
        self._assert_changed_block(blocked)
        with open(self._config_path(project), "wb") as handle:
            handle.write(original)
        task_id = self._new_ordinary(project, "恢复后普通任务")
        approved = H.approve(project, task_id, quote="批准恢复后的普通任务")
        H.expect_equal(approved.facts.get("tdd"), True, "bootstrap 放弃后恢复旧字节应回到旧批准")

    # -- K：_apply_abandon 的 leftover 分支不再 NameError -----------------
    def _abandon_files(self, project, task_id, action="commit"):
        rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
        draft = project.wf("task-abandon", "--task", task_id, "--draft", "--out", rel)
        with open(project.path(rel), "r", encoding="utf-8") as handle:
            entries = json.load(handle)
        entries = entries if isinstance(entries, list) else [entries]
        for entry in entries:
            if isinstance(entry.get("source"), str) and entry["source"].startswith("TODO"):
                entry["source"] = "human:tester"
            if isinstance(entry.get("reason"), str) and entry["reason"].startswith("TODO"):
                entry["reason"] = "放弃本任务"
            entry.setdefault("object_digest", "")
        with open(project.path(rel), "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
        disposition_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
        disposition = json.loads(json.dumps(draft.fact("disposition_draft") or {}))
        for item in disposition.get("changes") or []:
            item["action"] = action
            item["reason"] = "按授权提交" if action == "commit" else "保留现场"
        with open(project.path(disposition_rel), "w", encoding="utf-8") as handle:
            json.dump(disposition, handle, ensure_ascii=False)
        return rel, disposition_rel

    def test_apply_abandon_leftover_returns_structured_unresolved(self):
        project = self._project()
        created = project.wf("task-new", "--kind", "ordinary", "--title", "放弃残留分支")
        task_id = created.fact("task_id")
        H.write_prd(project, created, LEFTOVER_PRD)
        H.approve(project, task_id, quote="批准普通任务")
        project.wf("task-start", "--task", task_id)
        with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
            handle.write(S.CALC_OK + "\n# pending abandon\n")
        pending_bytes = self._read_bytes(project.path("src", "calc.py"))
        decision_rel, disposition_rel = self._abandon_files(project, task_id, action="commit")
        hook = project.path(".git", "hooks", "pre-commit")
        with open(hook, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\nprintf 'def add(a, b):\\n    return 999\\n' > src/calc.py\n"
                         "git add -- src/calc.py\n")
        os.chmod(hook, 0o755)
        try:
            failed = project.wf("task-abandon", "--task", task_id,
                                "--decision", decision_rel,
                                "--disposition", disposition_rel,
                                expect="WF_PERSISTENCE_FAILED")
            H.expect_equal(failed.fact("stage"), "abandon.changes", "首次提交失败阶段")
        finally:
            os.remove(hook)
        with open(project.path("src", "calc.py"), "wb") as handle:
            handle.write(pending_bytes)
        # 首次失败已固定计划；随后出现计划外的新未提交路径。
        with open(project.path("src", "extra-leftover.py"), "w", encoding="utf-8") as handle:
            handle.write("leftover\n")
        # 坏提交仍在 HEAD 时，仅把工作树恢复 pending_bytes 不构成提交级处置：
        # 必须先由人回退该提交，才进入未提交残留路径判定。
        still_violating = project.wf("task-abandon", "--task", task_id,
                                     "--decision", decision_rel,
                                     "--disposition", disposition_rel,
                                     expect="WF_PERSISTENCE_FAILED")
        H.check("src/calc.py" in (still_violating.fact("changed") or []),
                f"提交里的改写未回退前仍报违规：{still_violating.facts}")
        project.git("reset", "--mixed", "HEAD^")
        leftover = project.wf("task-abandon", "--task", task_id,
                              "--decision", decision_rel,
                              "--disposition", disposition_rel,
                              expect="WF_WORKSPACE_UNRESOLVED")
        H.check("src/extra-leftover.py" in (leftover.facts.get("leftover") or []),
                f"必须结构化报告 leftover：{leftover.facts}")
        H.check("src/calc.py" in (leftover.facts.get("granted") or []),
                f"granted 必须是实际授权路径集合：{leftover.facts}")
        H.check("残留" in (leftover.next or ""), "下一步应指向残留路径处置")

    # -- L：作者侧测试/验收资产不得进入 payload ---------------------------
    def test_payload_has_no_test_assets(self):
        manifest_path = REPO / "docs" / "workflows" / "wf" / "dev-manifest.json"
        with open(manifest_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        forbidden = ("scripts/tests/", "wf_acceptance/", "analysis/acceptance-matrix.md",
                     "scripts/tests/wf_acceptance/")
        for asset in manifest.get("assets") or []:
            source = str(asset.get("source_path") or "")
            self.assertFalse(source.startswith("scripts/"),
                             f"作者侧脚本进入发行资产：{source}")
            self.assertFalse(any(token in source for token in forbidden),
                             f"作者侧测试/验收资产进入发行资产：{source}")
        payload = REPO / "docs" / "workflows" / "wf" / "payload"
        for path in payload.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(payload).as_posix()
            self.assertFalse(rel.startswith("scripts/tests/"), rel)
            self.assertFalse(rel.endswith("acceptance-matrix.md"), rel)
            self.assertNotIn("wf_acceptance", rel)


if __name__ == "__main__":
    unittest.main()
