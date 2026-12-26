"""task.replace 操作/决定身份、组合关系与升级生命周期回归（作者侧，全部经公开 CLI）。

覆盖 0.0.97 审查六项反例的新契约：
- 两份合法预览不得交叉使用（换继任者/换内容/换关系快照）；
- 撤回决定绑定当前未落地操作与继任者，旧轮次撤回不得撤回新一轮；
- 正式替换首次执行必须具备完整关系预览身份，缺字段/漂移零写入拒绝并给重新预览出口；
- 未完成替换占有的受控边提前拒绝其他合法操作，不能靠恢复重新引入已淘汰前置；
- 未批准任务的预览与正式入口使用同一 PRD/object_digest 来源，草稿可直接补全执行；
- 旧版在途替换按目标发行能力决定：无接管能力的目标仍阻止升级；声明接管能力的新发行允许安装并由运行时按事实接管。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / "tests"))
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wf_acceptance import harness as H, scenarios as S  # noqa: E402

FILE = "src/calc.py"
V_A = S.V_CALC_A
V_B = S.V_CALC_B
OLD = "99cdb50ea9cba4099a0d8c386420065891a1ed8b"


def _deploy_mode():
    return os.environ.get("WF_TASK_REPLACE_TEST_DEPLOY") or "dev"


def _task(p, tid):
    return json.loads(S._u_record_bytes(p, tid))


def _snap(p):
    records = {str(f.relative_to(p.root)): f.read_bytes()
               for f in Path(p.root, ".wf/tasks").rglob("*") if f.is_file()}
    return (p.git("rev-parse", "HEAD").stdout.strip(), p.git("ls-files", "--stage").stdout,
            p.git("status", "--porcelain").stdout,
            Path(p.root, FILE).read_bytes() if Path(p.root, FILE).exists() else None,
            records)


class TaskReplaceIdentityTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wf-tr-identity-")
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    def _project(self, name="p"):
        root = tempfile.mkdtemp(prefix=f"{name}-", dir=self.root)
        return S._bootstrap_ready_project(
            H.Environment(root=root, deploy=_deploy_mode()), "project")

    def _started(self, p, title="计算模块", path=FILE):
        t = S._u_new_started(p, title, [path])
        Path(p.root, path).write_text(V_A, encoding="utf-8")
        return t

    def _hook_fail(self, p):
        hook = Path(p.root, ".git/hooks/pre-commit")
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        return hook

    def _preview(self, p, t, name="replace.json", touch_paths=(FILE,),
                 successor_id=None, object_digest=None, source_seed=None):
        if source_seed is None:
            rel = S._replace_decision(p, t, name=name, touch_paths=touch_paths)
            seed = json.loads(Path(p.root, rel).read_text(encoding="utf-8"))
        else:
            rel = source_seed
            seed = json.loads(Path(p.root, rel).read_text(encoding="utf-8"))
        if successor_id is not None:
            seed[0]["successor_id"] = successor_id
        if object_digest is not None:
            seed[0]["object_digest"] = object_digest
        S._write_json(p, rel, seed)
        cmd = ("task-replace", "--task", t, "--decision", rel)
        pr = p.wf(*cmd, "--preview")
        draft = dict(pr.fact("decision_draft") or {})
        draft.update(source="human:tester", reason="确认本次替换")
        draft["disposition"] = S._v_disposition(pr)
        S._write_json(p, rel, [draft])
        return cmd, draft, rel, pr

    def _interrupt(self, p, cmd):
        hook = self._hook_fail(p)
        try:
            r = p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        finally:
            hook.unlink()
        self.assertEqual(r.fact("stage"), "abandon.changes")
        return r

    def _interrupt_rework_publish(self, p, cmd):
        lib = Path(p.root, ".wf/lib/wflib/tasks.py")
        raw = lib.read_text()
        anchor = ('        if not published:\n'
                  '            _publish_task_tree(ctx, directory, staging,\n'
                  '                               join(ctx.root, ".wf/templates/task"), rework)')
        at = raw.index(anchor, raw.index("def cmd_task_rework(")) + len(anchor)
        lib.write_text(raw[:at] + '\n        __import__("os")._exit(95)\n' + raw[at:])
        try:
            r = p.wf(*cmd, expect=None)
            self.assertEqual(r.returncode, 95)
        finally:
            lib.write_text(raw)
        return r

    def _interrupt_rework_mapping(self, p, cmd):
        lib = Path(p.root, ".wf/lib/wflib/tasks.py")
        raw = lib.read_text()
        anchor = "                runs_mod.save_run(ctx.root, run)"
        at = raw.index(anchor, raw.index("def cmd_task_rework("))
        lib.write_text(raw[:at] + '                __import__("os")._exit(96)\n' + raw[at:])
        try:
            r = p.wf(*cmd, expect=None)
            self.assertEqual(r.returncode, 96)
        finally:
            lib.write_text(raw)
        return r

    def _interrupt_replace_before_abandon(self, p, cmd):
        lib = Path(p.root, ".wf/lib/wflib/tasks.py")
        raw = lib.read_text()
        anchor = "        try:\n            payload, replace_lock = _apply_abandon("
        at = raw.index(anchor, raw.index("def cmd_task_replace("))
        lib.write_text(raw[:at] + '        __import__("os")._exit(94)\n' + raw[at:])
        try:
            r = p.wf(*cmd, expect=None)
            self.assertEqual(r.returncode, 94)
        finally:
            lib.write_text(raw)
        rec = _task(p, cmd[2])
        action = (rec.get("pending_operation") or {}).get("action") or rec.get("action") or {}
        sid = ((action.get("inputs") or {}).get("successor") or rec.get("successor_id"))
        self.assertTrue(sid)
        return sid, rec

    def _interrupt_record(self, p, cmd):
        hook = Path(p.root, ".git/hooks/pre-commit")
        hook.write_text("#!/bin/sh\ngit diff --cached --name-only | grep -q '^.wf/tasks/archive/' "
                        "&& exit 1\nexit 0\n", encoding="utf-8")
        hook.chmod(0o755)
        try:
            r = p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        finally:
            hook.unlink()
        self.assertEqual(r.fact("stage"), "abandon.record")
        return r

    def _resume(self, p, cmd):
        return p.wf(*cmd[:3])

    def _set_prereqs_fixture(self, p, task_id, prereqs):
        directory = S._u_task_directory(p, task_id)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        record["prerequisites"] = list(prereqs)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")

    def _set_rework_intent(self, p, task_id, rework_id, decision):
        directory = S._u_task_directory(p, task_id)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        record["action"] = {
            "kind": "task.rework",
            "id": "sha256:" + uuid.uuid4().hex * 2,
            "state": "applying",
            "inputs": {"task": task_id, "rework": rework_id,
                       "same_instance": False, "decision": decision},
        }
        record["suspended"] = False
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")

    def _archive_abnormal_fixture(self, p, task_id):
        directory = S._u_task_directory(p, task_id)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        record["status"] = "archived"
        record["terminal"] = "abnormal"
        record["archived_at"] = "2026-12-25T00:00:00Z"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")

    # ------------------------------------------------------------ 决定身份
    def test_competing_previews_reject_cross_use(self):
        p = self._project("competing")
        t = self._started(p)
        cmd_a, a, _ra, _pra = self._preview(p, t, "A.json")
        cmd_b, b, _rb, _prb = self._preview(p, t, "B.json")
        self.assertNotEqual(a["successor_id"], b["successor_id"], "两份预览应固定不同继任者")
        self._interrupt(p, cmd_b)
        before = _snap(p)
        r = p.wf(*cmd_a, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:600])
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(r.next and "--preview" in r.next, f"必须给重新预览出口：{r.next}")
        self.assertEqual(_snap(p), before, "交叉决定拒绝必须零副作用")
        done = self._resume(p, cmd_b)
        self.assertEqual(done.fact("successor"), b["successor_id"], "原合法 B 必须仍可完成")
        rec = _task(p, t)
        self.assertEqual(rec.get("successor_id"), b["successor_id"])
        self.assertEqual(rec.get("terminal"), "abnormal")

    def test_competing_reverse_order_and_same_successor_different_content(self):
        # 反向顺序：A 中断后 B 被拒，A 可继续
        p = self._project("reverse")
        t = self._started(p)
        cmd_a, a, _ra, _pra = self._preview(p, t, "A.json")
        cmd_b, b, _rb, _prb = self._preview(p, t, "B.json")
        self._interrupt(p, cmd_a)
        before = _snap(p)
        r = p.wf(*cmd_b, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:500])
        self.assertEqual(_snap(p), before)
        self.assertEqual(self._resume(p, cmd_a).fact("successor"), a["successor_id"])

        # 同一继任者、不同内容：内容身份必须检查
        p2 = self._project("same-sid-content")
        t2 = self._started(p2)
        cmd1, d1, _r1, pr1 = self._preview(p2, t2, "one.json")
        sid = d1["successor_id"]
        Path(p2.root, FILE).write_text(V_B, encoding="utf-8")
        seed2 = S._replace_decision(p2, t2, name="two.json", touch_paths=[FILE])
        seed_data = json.loads(Path(p2.root, seed2).read_text(encoding="utf-8"))
        seed_data[0]["successor_id"] = sid
        S._write_json(p2, seed2, seed_data)
        pr2 = p2.wf("task-replace", "--task", t2, "--decision", seed2, "--preview")
        d2 = dict(pr2.fact("decision_draft") or {})
        d2.update(source="human:tester", reason="确认 B 内容")
        d2["disposition"] = S._v_disposition(pr2)
        S._write_json(p2, seed2, [d2])
        cmd2 = ("task-replace", "--task", t2, "--decision", seed2)
        self.assertEqual(d2["successor_id"], sid, "两份预览应固定同一继任者")
        self._interrupt(p2, cmd2)
        before2 = _snap(p2)
        r2 = p2.wf(*cmd1, expect=None)
        self.assertEqual(r2.code, "WF_PREVIEW_STALE", r2.text()[:600])
        self.assertEqual(_snap(p2), before2, "同继任者不同内容的旧决定必须零副作用拒绝")
        done2 = self._resume(p2, cmd2)
        self.assertEqual(done2.fact("successor"), sid)
        self.assertEqual(p2.git("show", f"HEAD:{FILE}").stdout, V_B)

    def test_pending_record_wrong_decision_rejected(self):
        p = self._project("record-wrong")
        t = self._started(p)
        cmd_a, a, _ra, _pra = self._preview(p, t, "A.json")
        cmd_b, b, _rb, _prb = self._preview(p, t, "B.json")
        self.assertNotEqual(a["successor_id"], b["successor_id"])
        self._interrupt_record(p, cmd_b)
        before = _snap(p)
        r = p.wf(*cmd_a, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:800])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(_snap(p), before, "记录段错决定必须零副作用")
        done = self._resume(p, cmd_b)
        self.assertEqual(done.fact("successor"), b["successor_id"])
        self.assertEqual(_task(p, t).get("successor_id"), b["successor_id"])

    def test_settled_wrong_decision_rejected(self):
        p = self._project("settled-wrong")
        t = self._started(p)
        cmd_a, a, _ra, _pra = self._preview(p, t, "A.json")
        cmd_b, b, _rb, _prb = self._preview(p, t, "B.json")
        self.assertNotEqual(a["successor_id"], b["successor_id"])
        done = p.wf(*cmd_b)
        self.assertEqual(done.fact("successor"), b["successor_id"])
        before = _snap(p)
        r = p.wf(*cmd_a, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:800])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(_snap(p), before, "结清后错决定必须零副作用")
        again = p.wf(*cmd_b)
        self.assertEqual(again.fact("successor"), b["successor_id"])
        self.assertEqual(_snap(p), before, "原决定重复调用仍应幂等")

    def _append_extra_decision(self, p, rel, t):
        data = json.loads(Path(p.root, rel).read_text(encoding="utf-8"))
        data.append({"source": "human:tester", "at": "2026-12-25T00:00:00Z",
                     "subject": f"额外提交 {t}", "task": t, "choice": "commit",
                     "object_digest": "", "reason": "已退役的额外提交条目"})
        S._write_json(p, rel, data)

    def test_pending_record_rejects_extra_decision_entries(self):
        p = self._project("record-extra")
        t = self._started(p)
        cmd, _draft, rel, _pr = self._preview(p, t, "A.json")
        self._interrupt_record(p, cmd)
        self._append_extra_decision(p, rel, t)
        before = _snap(p)
        r = p.wf(*cmd, expect=None)
        self.assertEqual(r.code, "WF_RECORD_INVALID", r.text()[:800])
        self.assertEqual(_snap(p), before, "追加 commit 条目必须零写入拒绝")
        self.assertEqual(self._resume(p, cmd).fact("successor"), _task(p, t)["successor_id"])

    def test_settled_rejects_extra_missing_and_corrupt_decisions(self):
        p = self._project("settled-inputs")
        t = self._started(p)
        cmd, _draft, rel, _pr = self._preview(p, t, "A.json")
        self.assertEqual(p.wf(*cmd).code, "WF_OK")
        original = Path(p.root, rel).read_bytes()
        before = _snap(p)
        self._append_extra_decision(p, rel, t)
        r_extra = p.wf(*cmd, expect=None)
        self.assertEqual(r_extra.code, "WF_RECORD_INVALID", r_extra.text()[:800])
        self.assertEqual(_snap(p), before, "结清后追加条目必须零写入拒绝")
        Path(p.root, rel).unlink()
        r_missing = p.wf(*cmd, expect=None)
        self.assertNotEqual(r_missing.returncode, 0)
        self.assertEqual(_snap(p), before, "结清后缺失显式决定必须零写入拒绝")
        Path(p.root, rel).write_text("{not-json", encoding="utf-8")
        r_corrupt = p.wf(*cmd, expect=None)
        self.assertNotEqual(r_corrupt.returncode, 0)
        self.assertEqual(_snap(p), before, "结清后损坏显式决定必须零写入拒绝")
        Path(p.root, rel).write_bytes(original)
        self.assertEqual(p.wf(*cmd).code, "WF_OK")
        self.assertEqual(_snap(p), before, "原完整决定重复调用仍应幂等零写")

    def test_operation_id_isolation_rejects_wrong_operation(self):
        p = self._project("operation-only")
        t = self._started(p)
        cmd, draft, _rel, _pr = self._preview(p, t, "start.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        pr = p.wf("task-replace", "--task", t, "--preview")
        fresh = dict(pr.fact("decision_draft") or {})
        self.assertEqual(fresh.get("successor_id"), sid)
        self.assertTrue(fresh.get("operation_id"))
        fresh.update(source="human:tester", reason="确认当前内容")
        fresh["disposition"] = S._v_disposition(pr)
        good = f".wf/.runtime/drafts/{t}/operation-good.json"
        S._write_json(p, good, [fresh])
        bad = f".wf/.runtime/drafts/{t}/operation-bad.json"
        changed = dict(fresh)
        changed["operation_id"] = "different-operation"
        S._write_json(p, bad, [changed])
        before = _snap(p)
        r = p.wf("task-replace", "--task", t, "--decision", bad, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:800])
        self.assertEqual(_snap(p), before, "只换 operation_id 也必须零副作用拒绝")
        done = p.wf("task-replace", "--task", t, "--decision", good)
        self.assertEqual(done.fact("successor"), sid)
        self.assertEqual(p.git("show", f"HEAD:{FILE}").stdout, V_A)

    # ------------------------------------------------------------ 撤回身份
    def _cancel_decision(self, p, t, successor_id, operation_id, name="cancel.json"):
        rel = f".wf/.runtime/drafts/{t}/{name}"
        S._write_json(p, rel, [{
            "source": "human:tester", "at": "2026-12-25T00:00:00Z",
            "subject": f"撤回 {t} 的替换 {successor_id}",
            "task": t, "choice": "撤回", "reason": "撤回当前这一次替换",
            "successor_id": successor_id, "operation_id": operation_id,
            "object_digest": ""}])
        return rel

    def test_cancel_binds_current_operation_and_successor(self):
        p = self._project("cancel-bind")
        t = self._started(p)
        cmd1, d1, _r1, _pr1 = self._preview(p, t, "first.json")
        self._interrupt(p, cmd1)
        rec = _task(p, t)
        sid1 = rec["successor_id"]
        op1 = (rec["pending_operation"]["action"] or {}).get("id")
        # 状态/预览提供撤回材料
        view = p.wf("status", "--task", t)
        proj = ((view.facts.get("task") or {}).get("pending_operation")
                or view.facts.get("pending_operation") or {})
        self.assertEqual(proj.get("successor"), sid1)
        self.assertEqual(proj.get("operation_id"), op1)
        pr = p.wf("task-replace", "--task", t, "--decision", _r1, "--preview")
        cancel_draft = pr.fact("cancel_draft") or {}
        self.assertEqual(cancel_draft.get("successor_id"), sid1)
        self.assertEqual(cancel_draft.get("operation_id"), op1)
        # 新契约：旧式只绑任务的撤回决定拒绝，零副作用
        legacy = f".wf/.runtime/drafts/{t}/legacy-cancel.json"
        S._write_json(p, legacy, [{
            "source": "human:tester", "at": "2026-12-25T00:00:00Z",
            "subject": f"撤回 {t}", "task": t, "choice": "撤回",
            "object_digest": "", "reason": "旧式撤回"}])
        before = _snap(p)
        r_legacy = p.wf("task-replace", "--task", t, "--decision", legacy, expect=None)
        self.assertEqual(r_legacy.code, "WF_RECORD_INVALID", r_legacy.text()[:500])
        self.assertEqual(_snap(p), before, "旧式撤回拒绝必须零副作用")
        # 绑定当前操作/继任者的撤回成功
        cancel1 = self._cancel_decision(p, t, sid1, op1)
        r1 = p.wf("task-replace", "--task", t, "--decision", cancel1)
        self.assertTrue(r1.fact("canceled"))
        self.assertNotEqual(_task(p, t).get("status"), "archived")
        self.assertIsNone(_task(p, t).get("pending_operation"))
        # 第一轮替换决定不能作为新一轮操作的决定重新使用
        before_old = _snap(p)
        old_replace = p.wf(*cmd1, expect=None)
        self.assertIn(old_replace.code, {"WF_PREVIEW_STALE", "WF_TARGET_COLLISION"},
                      old_replace.text()[:500])
        self.assertIn("--preview", old_replace.next or "")
        self.assertEqual(_snap(p), before_old, "旧操作决定拒绝必须零副作用")
        # 第二轮替换后，第一轮撤回决定不得撤回第二轮
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        cmd2, d2, _r2, _pr2 = self._preview(p, t, "second.json")
        self._interrupt(p, cmd2)
        rec2 = _task(p, t)
        sid2 = rec2["successor_id"]
        op2 = (rec2["pending_operation"]["action"] or {}).get("id")
        self.assertNotEqual(sid2, sid1)
        self.assertNotEqual(op2, op1)
        before2 = _snap(p)
        r_old = p.wf("task-replace", "--task", t, "--decision", cancel1, expect=None)
        self.assertEqual(r_old.code, "WF_RECORD_INVALID", r_old.text()[:500])
        self.assertEqual(_snap(p), before2, "旧轮次撤回拒绝必须零副作用")
        done = self._resume(p, cmd2)
        self.assertEqual(done.fact("successor"), sid2)

    # ------------------------------------------------------------ 关系预览身份
    def test_relation_preview_fields_and_snapshot_required(self):
        for field in ("successor_id", "expected_downstream",
                      "expected_prerequisites", "relation_digest"):
            p = self._project(f"missing-{field}")
            t = self._started(p)
            cmd, draft, rel, _pr = self._preview(p, t, "decision.json")
            draft.pop(field)
            S._write_json(p, rel, [draft])
            before = _snap(p)
            r = p.wf(*cmd, expect=None)
            self.assertEqual(r.code, "WF_PREVIEW_STALE", f"{field}: {r.text()[:500]}")
            self.assertNotEqual(r.returncode, 0)
            self.assertTrue(r.next and "--preview" in r.next, f"{field}: 必须给重新预览出口")
            self.assertEqual(_snap(p), before, f"{field}: 缺字段拒绝必须零副作用")
            # 原合法决定仍可完成
            cmd_ok, _draft_ok, _rel_ok, _pr_ok = self._preview(p, t, "good.json")
            self.assertEqual(p.wf(*cmd_ok).code, "WF_OK")

        # 下游/前置/关系快照漂移都必须拒绝并重新预览
        p = self._project("drift")
        t = self._started(p)
        child = S._u_new_started(p, "已有下游", ["README.md"])
        p.wf("dep", "add", "--task", child, "--prereq", t)
        cmd, draft, rel, _pr = self._preview(p, t, "decision.json")
        # 预览后改变下游的第三方前置：集合/关系快照漂移
        other = p.wf("task-new", "--kind", "ordinary", "--title", "第三方前置").fact("task_id")
        p.wf("dep", "add", "--task", child, "--prereq", other)
        before = _snap(p)
        r = p.wf(*cmd, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:500])
        self.assertEqual(_snap(p), before)
        fresh, fresh_draft, fresh_rel, _fpr = self._preview(p, t, "decision.json")
        done = p.wf(*fresh)
        self.assertEqual(done.code, "WF_OK")
        sid = done.fact("successor")
        self.assertEqual(set(_task(p, child)["prerequisites"]), {sid, other})

    # ------------------------------------------------------------ 组合关系
    def test_cross_task_replace_serialized_no_obsolete_prereq(self):
        p = self._project("edge")
        a = S._u_new_started(p, "前置模块", ["src/pre.py"])
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", a)
        cmd_t, _dt, _rt, _prt = self._preview(p, t, "t.json")
        self._interrupt(p, cmd_t)
        sid = _task(p, t)["successor_id"]
        # 另一个合法操作要替换 P（A）→ Q：预览与正式都必须在发布 Q/改写边前拒绝
        Path(p.root, "src/pre.py").write_text("ready=True\n", encoding="utf-8")
        seed_a = S._replace_decision(p, a, name="a-seed.json", touch_paths=("src/pre.py",))
        before = _snap(p)
        r_preview = p.wf("task-replace", "--task", a, "--decision", seed_a,
                         "--preview", expect=None)
        self.assertEqual(r_preview.code, "WF_ACTION_INCOMPLETE", r_preview.text()[:600])
        self.assertIn(t, r_preview.next or "", f"必须指出先完成 T 的替换：{r_preview.next}")
        r = p.wf("task-replace", "--task", a, "--decision", seed_a, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:600])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(t, r.next or "", f"必须指出先完成 T 的替换：{r.next}")
        self.assertEqual(_snap(p), before, "冲突拒绝必须零副作用（不得发布 Q）")
        # 无关边仍可并行
        u1 = p.wf("task-new", "--kind", "ordinary", "--title", "无关1").fact("task_id")
        u2 = p.wf("task-new", "--kind", "ordinary", "--title", "无关2").fact("task_id")
        self.assertEqual(p.wf("dep", "add", "--task", u1, "--prereq", u2).code, "WF_OK")
        self.assertEqual(p.wf("dep", "rm", "--task", u1, "--prereq", u2).code, "WF_OK")
        # A 恢复完成后 B 才能完成
        self.assertEqual(self._resume(p, cmd_t).fact("successor"), sid)
        self.assertEqual(_task(p, sid)["prerequisites"], [a])
        cmd_a2, da2, _ra2, _pra2 = self._preview(p, a, "a2.json", touch_paths=("src/pre.py",))
        done_a = p.wf(*cmd_a2)
        new_a = done_a.fact("successor")
        self.assertEqual(_task(p, sid)["prerequisites"], [new_a], "旧前置 P 不得复活")
        # 完成 Q 后 S 可开工（不被已淘汰的 P 挡住）
        S._tr_s_prd(p, new_a, ["src/pre.py"])
        H.approve(p, new_a)
        p.wf("task-start", "--task", new_a)
        p.wf("task-check", "--task", new_a, "--self-review", "前置完成")
        H.archive(p, new_a)
        S._tr_s_prd(p, sid, [FILE])
        H.approve(p, sid)
        self.assertEqual(p.wf("task-start", "--task", sid).code, "WF_OK")

    def test_cross_task_reverse_order_p_then_t(self):
        p = self._project("edge-reverse")
        a = S._u_new_started(p, "前置模块", ["src/pre.py"])
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", a)
        Path(p.root, "src/pre.py").write_text("ready=True\n", encoding="utf-8")
        # B 先完成：替换 P → Q，T 的依赖被合法改指 Q
        cmd_a, _da, _ra, _pra = self._preview(p, a, "a.json", touch_paths=("src/pre.py",))
        done_a = p.wf(*cmd_a)
        new_a = done_a.fact("successor")
        self.assertEqual(_task(p, t)["prerequisites"], [new_a])
        # A 再开始：T 的预览/正式必须继承当前 Q，而不是旧 P
        cmd_t, dt, _rt, _prt = self._preview(p, t, "t.json")
        self.assertEqual(dt["expected_prerequisites"], [new_a])
        done_t = p.wf(*cmd_t)
        sid = done_t.fact("successor")
        self.assertEqual(_task(p, sid)["prerequisites"], [new_a])
        # 完成 Q 后 S 可开工；旧 P 不出现
        S._tr_s_prd(p, new_a, ["src/pre.py"])
        H.approve(p, new_a)
        p.wf("task-start", "--task", new_a)
        p.wf("task-check", "--task", new_a, "--self-review", "前置完成")
        H.archive(p, new_a)
        S._tr_s_prd(p, sid, [FILE])
        H.approve(p, sid)
        self.assertEqual(p.wf("task-start", "--task", sid).code, "WF_OK")
        self.assertNotIn(a, _task(p, sid)["prerequisites"])

    def test_legacy_run_mapping_claim_blocks_advance_and_takeover(self):
        p = self._project("legacy-run")
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        t = S._cursor_task_id(p, rid)
        S._instance_task_prd(p, t, "实例第一步", "在 src/calc.py 顶部补说明注释")
        H.approve(p, t, draft_name="approve.json")
        p.wf("task-start", "--task", t)
        Path(p.root, FILE).write_text(V_A, encoding="utf-8")
        cmd, _d, _rel, _pr = self._preview(p, t, "instance.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        # 去掉固定关系/前态，模拟旧版 relation.run 缺失；task_map/cursor 仍指向 S
        directory = S._u_task_directory(p, t)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        for container in (record.get("pending_operation"), record):
            action = (container or {}).get("action") if isinstance(container, dict) else None
            inputs = (action or {}).get("inputs") if isinstance(action, dict) else None
            if isinstance(inputs, dict):
                inputs.pop("relation", None)
                inputs.pop("prior_state", None)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        rel_run = f".wf/workflow-runs/{rid}.json"
        run_before = S._read_json(p, rel_run)
        blocked = p.wf("run", "advance", "--run", rid, expect=None)
        self.assertEqual(blocked.code, "WF_ACTION_INCOMPLETE", blocked.text()[:600])
        self.assertIn(t, blocked.next or "")
        self.assertEqual(S._read_json(p, rel_run), run_before,
                         "legacy run claim 拒绝必须不改实例游标/映射")
        # 公开接管：按当前映射补 run 关系并完成
        seed = S._replace_decision(p, t, name="takeover.json", touch_paths=[FILE])
        pr = p.wf("task-replace", "--task", t, "--decision", seed, "--preview")
        draft = dict(pr.fact("decision_draft") or {})
        self.assertTrue(draft.get("legacy_takeover"), draft)
        draft.update(source="human:tester", reason="按当前实例映射接管")
        draft["disposition"] = S._v_disposition(pr)
        S._write_json(p, seed, [draft])
        done = p.wf("task-replace", "--task", t, "--decision", seed)
        self.assertEqual(done.fact("successor"), sid)
        self.assertEqual(_task(p, t).get("terminal"), "abnormal")
        cursor = (p.wf("status", "--run", rid).facts.get("run") or {}).get("cursor") or {}
        self.assertEqual(cursor.get("task_id"), sid)

    def test_legacy_run_claim_missing_run_record_degrades_without_crash(self):
        from wflib import tasks as tasks_mod
        with tempfile.TemporaryDirectory(prefix="wf-legacy-run-missing-") as root:
            Path(root, ".wf/workflow-runs").mkdir(parents=True)
            task_rec = {"id": "t1", "successor_id": "s1", "run_id": "missing-run",
                        "prerequisites": []}
            self.assertIsNone(tasks_mod._legacy_run_claim(root, task_rec, "s1"),
                              "读不出 run 记录时只读守卫按无占用降级，不得抛异常")

    # ------------------------------------------------------------ 未批准预览
    def test_unapproved_preview_round_trip_and_prd_change_invalidates(self):
        p = self._project("unapproved")
        created = p.wf("task-new", "--kind", "ordinary", "--title", "未批准规划")
        t = created.fact("task_id")
        H.write_prd(p, created, S.BUGFIX_PRD)
        Path(p.root, FILE).write_text(V_A, encoding="utf-8")
        rel = f".wf/.runtime/drafts/{t}/seed.json"
        seed = {"task": t, "at": "2026-12-25T00:00:00Z", "source": "human:tester",
                "subject": f"替换 {t}", "choice": "replace", "touch_paths": [FILE],
                "object_digest": "", "reason": "预览未批准任务的替换"}
        S._write_json(p, rel, [seed])
        cmd = ("task-replace", "--task", t, "--decision", rel)
        pr = p.wf(*cmd, "--preview", expect=None)
        self.assertEqual(pr.code, "WF_OK", f"未批准任务预览不应靠报错取摘要：{pr.text()[:600]}")
        draft = dict(pr.fact("decision_draft") or {})
        self.assertTrue(draft.get("object_digest"), f"草稿必须带 PRD 摘要：{draft}")
        draft.update(source="human:tester", reason="批准此替换")
        draft["disposition"] = S._v_disposition(pr)
        S._write_json(p, rel, [draft])
        done = p.wf(*cmd, expect=None)
        self.assertEqual(done.code, "WF_OK", f"补全后的草稿必须可直接执行：{done.text()[:800]}")
        self.assertEqual(done.fact("successor"), draft["successor_id"])

        # PRD 修改后旧草稿失效，必须重新预览
        p2 = self._project("unapproved-prd-change")
        created2 = p2.wf("task-new", "--kind", "ordinary", "--title", "PRD 变更")
        t2 = created2.fact("task_id")
        H.write_prd(p2, created2, S.BUGFIX_PRD)
        Path(p2.root, FILE).write_text(V_A, encoding="utf-8")
        rel2 = f".wf/.runtime/drafts/{t2}/seed.json"
        seed2 = {"task": t2, "at": "2026-12-25T00:00:00Z", "source": "human:tester",
                 "subject": f"替换 {t2}", "choice": "replace", "touch_paths": [FILE],
                 "object_digest": "", "reason": "预览"}
        S._write_json(p2, rel2, [seed2])
        cmd2 = ("task-replace", "--task", t2, "--decision", rel2)
        pr2 = p2.wf(*cmd2, "--preview")
        d2 = dict(pr2.fact("decision_draft") or {})
        d2.update(source="human:tester", reason="确认")
        d2["disposition"] = S._v_disposition(pr2)
        S._write_json(p2, rel2, [d2])
        H.write_prd(p2, created2, S.BUGFIX_PRD + "\n\n新增需求：必须重新预览。\n")
        before = _snap(p2)
        stale = p2.wf(*cmd2, expect=None)
        self.assertEqual(stale.code, "WF_APPROVAL_MISSING", stale.text()[:500])
        self.assertIn("--preview", stale.next or "")
        self.assertEqual(_snap(p2), before, "PRD 变更后旧草稿拒绝必须零副作用")
        accepted = stale.fact("accepted_object_digests") or []
        self.assertTrue(accepted, "拒绝必须给出当前 PRD 摘要供重新预览")
        seed2["object_digest"] = accepted[0]
        S._write_json(p2, rel2, [seed2])
        fresh = p2.wf(*cmd2, "--preview")
        fd = dict(fresh.fact("decision_draft") or {})
        fd.update(source="human:tester", reason="重新确认")
        fd["disposition"] = S._v_disposition(fresh)
        S._write_json(p2, rel2, [fd])
        self.assertEqual(p2.wf(*cmd2).code, "WF_OK")

    # ------------------------------------------------------------ 实例与组合
    def test_instance_replace_cursor_mapping_and_successor_flow(self):
        p = self._project("instance")
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        t = S._cursor_task_id(p, rid)
        S._instance_task_prd(p, t, "第一步：补说明注释", "在 src/calc.py 顶部补说明注释")
        H.approve(p, t, draft_name="approve.json")
        p.wf("task-start", "--task", t)
        Path(p.root, FILE).write_text(V_A, encoding="utf-8")
        cmd, d, _rel, _pr = self._preview(p, t, "instance.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        run_view = p.wf("status", "--run", rid)
        cursor = (run_view.facts.get("run") or {}).get("cursor") or {}
        self.assertEqual(cursor.get("task_id"), sid, "中断后游标必须指向固定继任者")
        # 实例 task_map/游标写入与其他关系入口共用守卫：未完成替换期间 advance 不得移动游标
        run_rel = f".wf/workflow-runs/{rid}.json"
        run_before = S._read_json(p, run_rel)
        blocked = p.wf("run", "advance", "--run", rid, expect=None)
        self.assertEqual(blocked.code, "WF_ACTION_INCOMPLETE", blocked.text()[:500])
        self.assertIn(t, blocked.next or "")
        self.assertEqual(S._read_json(p, run_rel), run_before, "advance 拒绝必须不改实例游标/映射")
        done = self._resume(p, cmd)
        self.assertEqual(done.fact("successor"), sid)
        # 继任者在实例内正常完成 Check/归档，旧任务记录保持异常归档
        archived = S._instance_task_flow(
            p, sid, "第一步（继任）：补说明注释", "在 src/calc.py 顶部补说明注释",
            write=lambda: Path(p.root, FILE).write_text(V_A + "\n# successor\n", encoding="utf-8"))
        self.assertEqual(archived.fact("terminal"), "normal")
        locate = p.wf("run", "locate", "--run", rid)
        mapping = next((item for item in (locate.facts.get("task_map") or {}).values()
                        if isinstance(item, dict) and item.get("task_id") == sid), None)
        self.assertTrue(mapping and t in (mapping.get("superseded_ids") or []),
                        f"实例映射必须保留被替换的旧任务：{mapping}")
        self.assertEqual(_task(p, t).get("terminal"), "abnormal")

    def test_unrelated_staged_file_preserved_across_replace(self):
        p = self._project("staging")
        t = self._started(p)
        Path(p.root, "README.md").write_text("用户独立暂存\n", encoding="utf-8")
        p.git("add", "README.md")
        staged_before = p.git("diff", "--cached", "--", "README.md").stdout
        cmd, d, _rel, _pr = self._preview(p, t, "staging.json")
        done = p.wf(*cmd)
        sid = done.fact("successor")
        self.assertEqual(p.git("diff", "--cached", "--", "README.md").stdout, staged_before,
                         "替换不得覆盖或提交用户独立暂存")
        # 继任者后续开工/Check/归档仍保留该暂存
        S._tr_s_prd(p, sid, [FILE])
        H.approve(p, sid)
        p.wf("task-start", "--task", sid)
        p.wf("task-check", "--task", sid, "--self-review", "继承实现正确")
        H.archive(p, sid)
        self.assertEqual(p.git("diff", "--cached", "--", "README.md").stdout, staged_before,
                         "继任者归档后用户独立暂存仍须原样保留")
        self.assertEqual(_task(p, t).get("terminal"), "abnormal")
        self.assertEqual(_task(p, sid).get("terminal"), "normal")

    # ------------------------------------------------------------ 复核补强
    def test_rework_fixed_downstream_blocked_until_replace_finishes(self):
        p = self._project("rework-downstream")
        t = self._started(p)
        d = S._u_new_started(p, "下游任务", ["README.md"])
        p.wf("dep", "add", "--task", d, "--prereq", t)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        # 回到“意图已登记、固定下游尚未重连”的前像态：返工仍必须被拒绝
        self._set_prereqs_fixture(p, d, [t])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        before = _snap(p)
        dirs_before = sorted(str(x.relative_to(p.root)) for x in Path(p.root, ".wf/tasks").iterdir())
        r = p.wf("task-rework", "--task", d, "--decision", rel_rw, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:600])
        self.assertIn(t, r.next or "")
        self.assertEqual(_snap(p), before, "固定下游返工拒绝必须零副作用")
        self.assertEqual(
            sorted(str(x.relative_to(p.root)) for x in Path(p.root, ".wf/tasks").iterdir()),
            dirs_before, "拒绝不得发布返工任务 R")
        self.assertEqual(self._resume(p, cmd).fact("successor"), _task(p, t)["successor_id"])
        # 替换完成后固定关系解除，返工可正常发起
        self.assertEqual(p.wf("task-rework", "--task", d, "--decision", rel_rw).code, "WF_OK")

    def test_existing_rework_continuation_blocked_until_replace_finishes(self):
        p = self._project("rework-continue")
        t = self._started(p)
        d = S._u_new_started(p, "下游任务", ["README.md"])
        p.wf("dep", "add", "--task", d, "--prereq", t)
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        decision = json.loads(Path(p.root, rel_rw).read_text(encoding="utf-8"))[0]
        rid = "2026-" + uuid.uuid4().hex
        self._set_rework_intent(p, d, rid, decision)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        before = _snap(p)
        r = p.wf("task-rework", "--task", d, "--decision", rel_rw, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:800])
        self.assertIn(f"task-replace --task {t}", r.next or "")
        self.assertEqual(_snap(p), before, "续做返工不得在替换未落地时发布 R")
        self.assertFalse(list(Path(p.root, ".wf/tasks").glob(f"*{rid}*")),
                         "续做返工不得在替换未落地时发布 R")
        self.assertEqual(self._resume(p, cmd).fact("successor"), sid)
        done = p.wf("task-rework", "--task", d, "--decision", rel_rw)
        self.assertEqual(done.code, "WF_OK")
        self.assertEqual(_task(p, rid)["prerequisites"], [sid],
                         "替换完成后 R 继承当前固定后像 S")
        self.assertIn(rid, _task(p, d)["prerequisites"])
        self.assertNotIn(t, _task(p, rid)["prerequisites"])

    def test_existing_rework_continuation_after_cancel_keeps_source_prereq(self):
        p = self._project("rework-cancel")
        t = self._started(p)
        d = S._u_new_started(p, "下游任务", ["README.md"])
        p.wf("dep", "add", "--task", d, "--prereq", t)
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        decision = json.loads(Path(p.root, rel_rw).read_text(encoding="utf-8"))[0]
        rid = "2026-" + uuid.uuid4().hex
        self._set_rework_intent(p, d, rid, decision)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        rec = _task(p, t)
        sid = rec["successor_id"]
        op = (rec["pending_operation"]["action"] or {}).get("id")
        cancel = self._cancel_decision(p, t, sid, op)
        self.assertTrue(p.wf("task-replace", "--task", t, "--decision", cancel).fact("canceled"))
        done = p.wf("task-rework", "--task", d, "--decision", rel_rw)
        self.assertEqual(done.code, "WF_OK")
        self.assertEqual(_task(p, rid)["prerequisites"], [t],
                         "撤回后 R 继承恢复的原前置 T，不得保留脱离的 S")
        self.assertNotIn(sid, _task(p, rid)["prerequisites"])
        self.assertIn(rid, _task(p, d)["prerequisites"])
        self.assertNotIn(sid, _task(p, d)["prerequisites"],
                         "撤回后 D 不得保留脱离的 S 边")
        self.assertEqual(sorted(_task(p, d)["prerequisites"]), sorted([t, rid]))

    def test_multi_source_mixed_plan_and_pointer_shapes_frozen(self):
        p = self._project("multi-mixed")
        t1 = self._started(p, "来源一")
        cmd, _d, _r, _pr = self._preview(p, t1, "t1.json")
        self._interrupt(p, cmd)
        s = _task(p, t1)["successor_id"]
        t2 = self._started(p, "来源二")
        directory = S._u_task_directory(p, s)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        record["attribution"] = {"inherited": [{"source_task": t1}, {"source_task": t2}]}
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        before = _snap(p)
        r_bare = p.wf("task-replace", "--task", t1, expect=None)
        self.assertEqual(r_bare.code, "WF_HISTORY_UNRESOLVED", r_bare.text()[:800])
        self.assertEqual(r_bare.next, "inspect")
        for source in (t1, t2):
            seed = S._replace_decision(p, source, name=f"{source}-mixed-seed.json",
                                       touch_paths=[FILE])
            r_prev = p.wf("task-replace", "--task", source, "--decision", seed,
                          "--preview", expect=None)
            self.assertEqual(r_prev.code, "WF_HISTORY_UNRESOLVED", r_prev.text()[:800])
            self.assertEqual(r_prev.next, "inspect")
            r_formal = p.wf("task-replace", "--task", source, "--decision", seed, expect=None)
            self.assertEqual(r_formal.code, "WF_HISTORY_UNRESOLVED", r_formal.text()[:800])
            self.assertEqual(r_formal.next, "inspect")
        r_start = p.wf("task-start", "--task", s, expect=None)
        self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
        self.assertEqual(r_start.next, "inspect")
        rec = _task(p, t1)
        cancel = self._cancel_decision(p, t1, rec["successor_id"],
                                       (rec["pending_operation"]["action"] or {}).get("id"))
        r_cancel = p.wf("task-replace", "--task", t1, "--decision", cancel, expect=None)
        self.assertEqual(r_cancel.code, "WF_HISTORY_UNRESOLVED", r_cancel.text()[:800])
        self.assertEqual(r_cancel.next, "inspect")
        r_ar = p.wf("archive", "--task", t1, "--draft", expect=None)
        self.assertEqual(r_ar.next, "inspect")
        r_ab = p.wf("task-abandon", "--task", t1, "--draft", expect=None)
        self.assertEqual(r_ab.next, "inspect")
        view = p.wf("status", "--task", t1)
        proj = (view.facts.get("task") or {}).get("pending_operation") or {}
        self.assertTrue(proj.get("ambiguous"))
        self.assertFalse(proj.get("cancel_available"))
        self.assertNotIn("cancel_draft", proj)
        self.assertEqual(_snap(p), before, "混合来源歧义必须全部零副作用冻结")

        # 只有 successor_id + 旧暂停 action 的来源形状同样冻结
        p2 = self._project("multi-pointer")
        a = self._started(p2, "来源A")
        b = self._started(p2, "来源B")
        s2 = p2.wf("task-new", "--kind", "ordinary", "--title", "共同继任者二").fact("task_id")
        directory2 = S._u_task_directory(p2, s2)
        path2 = Path(p2.root, directory2, "task.json")
        rec2 = json.loads(path2.read_bytes())
        rec2["attribution"] = {"inherited": [{"source_task": a}, {"source_task": b}]}
        path2.write_text(json.dumps(rec2, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
        a_dir = S._u_task_directory(p2, a)
        a_path = Path(p2.root, a_dir, "task.json")
        a_rec = json.loads(a_path.read_bytes())
        a_rec["successor_id"] = s2
        a_rec["action"] = {"kind": "task.pause", "id": "pause", "state": "done", "inputs": {}}
        a_path.write_text(json.dumps(a_rec, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        before2 = _snap(p2)
        r_prev = p2.wf("task-replace", "--task", a, expect=None)
        self.assertEqual(r_prev.code, "WF_HISTORY_UNRESOLVED", r_prev.text()[:800])
        self.assertEqual(r_prev.next, "inspect")
        r_start2 = p2.wf("task-start", "--task", s2, expect=None)
        self.assertEqual(r_start2.code, "WF_ACTION_INCOMPLETE", r_start2.text()[:800])
        self.assertEqual(r_start2.next, "inspect")
        self.assertEqual(_snap(p2), before2, "指针形状歧义必须零副作用冻结")

        # 一个源任务对应多个 S：不能把无法合成唯一意图当成普通无意图任务
        p3 = self._project("multi-successors")
        t = self._started(p3, "单一来源")
        s1 = p3.wf("task-new", "--kind", "ordinary", "--title", "继任一").fact("task_id")
        s2b = p3.wf("task-new", "--kind", "ordinary", "--title", "继任二").fact("task_id")
        for sid in (s1, s2b):
            directory = S._u_task_directory(p3, sid)
            path = Path(p3.root, directory, "task.json")
            rec = json.loads(path.read_bytes())
            rec["attribution"] = {"inherited": [{"source_task": t}]}
            path.write_text(json.dumps(rec, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
        before3 = _snap(p3)
        view3 = p3.wf("status", "--task", t)
        proj3 = (view3.facts.get("task") or {}).get("pending_operation") or {}
        self.assertTrue(proj3.get("ambiguous"))
        self.assertFalse(proj3.get("cancel_available"))
        self.assertIn("多个继任者", view3.next or "")
        rel_ab = f".wf/.runtime/drafts/{t}/abandon.json"
        ab3 = p3.wf("task-abandon", "--task", t, "--draft", "--out", rel_ab, expect=None)
        self.assertEqual(ab3.next, "inspect")
        p3.fill_draft(rel_ab, "尝试放弃")
        r_ab3 = p3.wf("task-abandon", "--task", t, "--decision", rel_ab, expect=None)
        self.assertEqual(r_ab3.code, "WF_ACTION_INCOMPLETE", r_ab3.text()[:800])
        self.assertEqual(r_ab3.next, "inspect")
        r_start3 = p3.wf("task-start", "--task", s1, expect=None)
        self.assertEqual(r_start3.code, "WF_ACTION_INCOMPLETE", r_start3.text()[:800])
        self.assertEqual(r_start3.next, "inspect")
        self.assertEqual(_snap(p3), before3, "一源多 S 歧义必须零副作用冻结")

    def test_rework_intent_blocks_check_and_dep_but_not_unrelated_tasks(self):
        p = self._project("rework-write-guard")
        d = S._u_new_started(p, "下游任务", [FILE])
        prereq = S._u_new_started(p, "既有前置", ["docs/pre.md"])
        unrelated = S._u_new_started(p, "无关任务", ["docs/u.md"])
        self.assertEqual(p.wf("dep", "add", "--task", d, "--prereq", prereq).code, "WF_OK")
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        before = _snap(p)
        r_check = p.wf("task-check", "--task", d, "--self-review", "提前检查", expect=None)
        self.assertEqual(r_check.code, "WF_ACTION_INCOMPLETE", r_check.text()[:800])
        self.assertEqual(r_check.next, f"task-rework --task {d} --decision {rel_rw}")
        self.assertEqual(_snap(p), before, "Check 不得覆盖未完成返工动作")
        r_rm = p.wf("dep", "rm", "--task", d, "--prereq", prereq, expect=None)
        self.assertEqual(r_rm.code, "WF_ACTION_INCOMPLETE", r_rm.text()[:800])
        self.assertEqual(_snap(p), before, "删边不得覆盖未完成返工动作")
        r_add = p.wf("dep", "add", "--task", d, "--prereq", unrelated, expect=None)
        self.assertEqual(r_add.code, "WF_ACTION_INCOMPLETE", r_add.text()[:800])
        self.assertEqual(_snap(p), before, "加边不得覆盖未完成返工动作")
        self.assertEqual(_task(p, d)["action"]["kind"], "task.rework")
        # 无关任务与无关边仍可正常写入
        self.assertEqual(p.wf("dep", "add", "--task", unrelated, "--prereq", prereq).code, "WF_OK")
        Path(p.root, "docs").mkdir(parents=True, exist_ok=True)
        Path(p.root, "docs/u.md").write_text("无关任务交付\n", encoding="utf-8")
        self.assertEqual(p.wf("task-check", "--task", unrelated, "--self-review", "无关任务检查").code, "WF_OK")
        self.assertEqual(p.wf("task-pause", "--task", d, "--reason", "暂存返工").code, "WF_OK")
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), rid)
        self.assertIn(rid, _task(p, d)["prerequisites"])
        Path(p.root, "docs/pre.md").write_text("前置交付\n", encoding="utf-8")
        self.assertEqual(p.wf("task-check", "--task", prereq, "--self-review", "前置完成").code, "WF_OK")
        H.archive(p, prereq)
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        p.wf("task-start", "--task", rid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid, "--self-review", "返工完成")
        H.archive(p, rid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

    def test_rework_mapping_window_blocks_terminate_with_original_decision(self):
        p = self._project("rework-mapping-window")
        run_id = S._create_instance(p)
        p.wf("run", "advance", "--run", run_id)
        t = S._cursor_task_id(p, run_id)
        S._instance_task_prd(p, t, "实例返工来源", "改 src/calc.py")
        H.approve(p, t)
        p.wf("task-start", "--task", t)
        rel = f".wf/.runtime/drafts/{t}/rework.json"
        p.wf("task-rework", "--task", t, "--draft", "--out", rel)
        p.fill_draft(rel, "确认返工")
        cmd_rw = ("task-rework", "--task", t, "--decision", rel)
        self._interrupt_rework_mapping(p, cmd_rw)
        rec = _task(p, t)
        rid = rec["action"]["inputs"]["rework"]
        self.assertEqual(rec["action"]["state"], "done")
        self.assertTrue(rec.get("suspended"))
        self.assertIn(rid, rec.get("prerequisites") or [])
        self.assertEqual(S._cursor_task_id(p, run_id), t)
        self.assertFalse(any(isinstance(item, dict) and item.get("task_id") == rid
                             for item in (S._read_json(p, f".wf/workflow-runs/{run_id}.json")
                                          .get("sequence_changes") or [])))
        cmd_recovery = f"task-rework --task {t} --decision {rel}"

        r_start = p.wf("task-start", "--task", rid, expect=None)
        self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
        self.assertEqual(r_start.next, cmd_recovery)
        preview = p.wf("run", "terminate", "--run", run_id, "--preview")
        self.assertEqual(preview.next, cmd_recovery)
        self.assertTrue(preview.fact("rework_mapping_pending"))
        before = _snap(p)
        for rows, name in (([t], "mapping-t.json"), ([t, rid], "mapping-tr.json")):
            plan = S._terminate_plan(p, run_id, rows, choice="保留", name=name)
            blocked = p.wf("run", "terminate", "--run", run_id, "--plan", plan, expect=None)
            self.assertEqual(blocked.code, "WF_ACTION_INCOMPLETE", blocked.text()[:800])
            self.assertEqual(blocked.next, cmd_recovery)
        self.assertEqual(_snap(p), before, "映射窗口终止计划必须零写入")
        view_t = p.wf("status", "--task", t)
        self.assertIn(cmd_recovery, view_t.next or "")
        view_run = p.wf("status", "--run", run_id)
        self.assertIn(cmd_recovery, view_run.next or "")
        inspected = p.wf("inspect")
        self.assertTrue(any(item.get("area") == "rework_mapping"
                            and item.get("command") == cmd_recovery
                            for item in inspected.warnings))
        rel_ar = f".wf/.runtime/drafts/{t}/archive.json"
        ar_t = p.wf("archive", "--task", t, "--draft", "--out", rel_ar, expect=None)
        self.assertEqual(ar_t.next, cmd_recovery)
        rel_ar_r = f".wf/.runtime/drafts/{rid}/archive.json"
        ar_r = p.wf("archive", "--task", rid, "--draft", "--out", rel_ar_r, expect=None)
        self.assertEqual(ar_r.next, cmd_recovery)
        self.assertEqual((ar_r.facts.get("formal_blocker") or {}).get("kind"), "rework_mapping")

        # 原决定补齐同一个 R 的映射后，终止可持久化
        self.assertEqual(p.wf(*cmd_rw).code, "WF_OK")
        self.assertEqual(S._cursor_task_id(p, run_id), rid)
        plan = S._terminate_plan(p, run_id, [t, rid], choice="保留", name="after-mapping.json")
        self.assertEqual(p.wf("run", "terminate", "--run", run_id, "--plan", plan).code, "WF_OK")
        self.assertEqual(S._read_json(p, f".wf/workflow-runs/{run_id}.json").get("terminal"),
                         "abnormal")

    def test_stop_preserves_rework_intent_and_rejects_before_write(self):
        p = self._project("stop-rework")
        d = S._u_new_started(p, "下游任务", ["README.md"])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        rel_stop = f".wf/.runtime/drafts/{d}/stop.json"
        S._write_json(p, rel_stop, [{
            "task": d, "source": "human:tester", "at": "2026-12-26T00:00:00Z",
            "subject": [], "choice": "keep", "object_digest": "",
            "reason": "正常保留"}])
        before = _snap(p)
        r_keep = p.wf("stop", "--task", d, "--decision", rel_stop, expect=None)
        self.assertEqual(r_keep.code, "WF_ACTION_INCOMPLETE", r_keep.text()[:800])
        self.assertEqual(r_keep.next, f"status --task {d}")
        self.assertEqual(_snap(p), before, "无业务改动 stop 必须在写入前拒绝")
        self.assertEqual(_task(p, d)["action"]["kind"], "task.rework")

        # 有 WIP 的 keep / commit 收工同样在写入前拒绝，不覆盖返工意图
        Path(p.root, "README.md").write_text("用户未提交说明\n", encoding="utf-8")
        rel_wip = f".wf/.runtime/drafts/{d}/stop-wip.json"
        S._write_json(p, rel_wip, [{
            "task": d, "source": "human:tester", "at": "2026-12-26T00:00:00Z",
            "subject": ["README.md"], "choice": "keep", "object_digest": "",
            "reason": "保留 WIP"}])
        before_wip = _snap(p)
        r_wip = p.wf("stop", "--task", d, "--decision", rel_wip, expect=None)
        self.assertEqual(r_wip.code, "WF_ACTION_INCOMPLETE", r_wip.text()[:800])
        self.assertEqual(_snap(p), before_wip)
        draft = p.wf("stop", "--task", d, "--draft")
        entries = S._signed_delivery_entries(draft, ["README.md"], "提交 WIP")
        rel_commit = f".wf/.runtime/drafts/{d}/stop-commit.json"
        S._write_json(p, rel_commit, entries)
        before_commit = _snap(p)
        r_commit = p.wf("stop", "--task", d, "--decision", rel_commit, expect=None)
        self.assertEqual(r_commit.code, "WF_ACTION_INCOMPLETE", r_commit.text()[:800])
        self.assertEqual(_snap(p), before_commit)
        self.assertEqual(_task(p, d)["action"]["kind"], "task.rework")

        # 暂停/恢复仍保留返工意图，原决定可继续原 R
        self.assertTrue(p.wf("task-pause", "--task", d, "--reason", "暂存返工").fact("action_preserved"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")
        self.assertEqual(_task(p, d)["action"]["kind"], "task.rework")
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), rid)
        self.assertIn(rid, _task(p, d)["prerequisites"])
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        p.wf("task-start", "--task", rid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid, "--self-review", "返工完成")
        H.archive(p, rid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

    def _instance_rework_setup(self, name):
        p = self._project(name)
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        t = S._cursor_task_id(p, rid)
        S._instance_task_prd(p, t, "实例返工来源", "改 src/calc.py")
        H.approve(p, t)
        p.wf("task-start", "--task", t)
        rel = f".wf/.runtime/drafts/{t}/rework.json"
        p.wf("task-rework", "--task", t, "--draft", "--out", rel)
        p.fill_draft(rel, "确认返工")
        r = p.wf("task-rework", "--task", t, "--decision", rel).fact("rework")
        self.assertTrue(_task(p, t).get("suspended"))
        self.assertIn(r, _task(p, t).get("prerequisites") or [])
        self.assertEqual(S._cursor_task_id(p, rid), r)
        return p, rid, t, r

    def _terminate_plan_mixed(self, p, rid, t, r, t_choice, r_choice, name="mixed.json"):
        rel = f".wf/.runtime/drafts/run/{rid}-{name}"
        entries = []
        for task_id, choice in ((t, t_choice), (r, r_choice)):
            entries.append({
                "object": task_id,
                "decision_ref": {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
                                 "subject": f"{choice} {task_id}", "task": task_id,
                                 "choice": choice, "object_digest": "",
                                 "reason": "终止实例并处置"},
                "reason": "终止实例并处置"})
        S._write_json(p, rel, entries)
        return rel

    def test_run_terminate_rework_parent_child_batch(self):
        # 正常登记返工：缺子任务处置拒绝；全保留合法；混合处置拒绝
        p, rid, t, r = self._instance_rework_setup("terminate-rework-keep")
        missing_plan = S._terminate_plan(p, rid, [t], choice="保留", name="missing.json")
        before_missing = _snap(p)
        r_missing = p.wf("run", "terminate", "--run", rid, "--plan", missing_plan, expect=None)
        self.assertIn(r_missing.code, {"WF_RECORD_INVALID", "WF_ACTION_INCOMPLETE"},
                      r_missing.text()[:800])
        self.assertEqual(_snap(p), before_missing, "缺返工子任务处置必须零写入")
        mixed_bad = self._terminate_plan_mixed(p, rid, t, r, "放弃", "保留", "mixed-abandon-keep.json")
        before_mixed = _snap(p)
        r_mixed = p.wf("run", "terminate", "--run", rid, "--plan", mixed_bad, expect=None)
        self.assertEqual(r_mixed.code, "WF_ACTION_INCOMPLETE", r_mixed.text()[:800])
        self.assertEqual(r_mixed.next, "inspect")
        self.assertEqual(_snap(p), before_mixed, "父放弃+子保留必须零写入拒绝")
        keep_plan = S._terminate_plan(p, rid, [t, r], choice="保留", name="keep.json")
        self.assertEqual(p.wf("run", "terminate", "--run", rid, "--plan", keep_plan).code, "WF_OK")
        self.assertEqual(S._read_json(p, f".wf/workflow-runs/{rid}.json").get("terminal"), "abnormal")
        self.assertTrue(_task(p, t).get("independent_resume"))
        self.assertTrue(_task(p, r).get("independent_resume"))

        # 全放弃合法
        p2, rid2, t2, r2 = self._instance_rework_setup("terminate-rework-abandon")
        abandon_plan = S._terminate_plan(p2, rid2, [t2, r2], choice="放弃", name="abandon.json")
        self.assertEqual(p2.wf("run", "terminate", "--run", rid2, "--plan", abandon_plan).code, "WF_OK")
        self.assertEqual(S._read_json(p2, f".wf/workflow-runs/{rid2}.json").get("terminal"), "abnormal")
        self.assertEqual(_task(p2, t2).get("terminal"), "abnormal")
        self.assertEqual(_task(p2, r2).get("terminal"), "abnormal")

        # 半写入返工（R 已发布、T 未登记边/挂起）必须零写入拒绝
        p3 = self._project("terminate-rework-partial")
        rid3 = S._create_instance(p3)
        p3.wf("run", "advance", "--run", rid3)
        t3 = S._cursor_task_id(p3, rid3)
        S._instance_task_prd(p3, t3, "实例返工来源", "改 src/calc.py")
        H.approve(p3, t3)
        p3.wf("task-start", "--task", t3)
        rel3 = f".wf/.runtime/drafts/{t3}/rework.json"
        p3.wf("task-rework", "--task", t3, "--draft", "--out", rel3)
        p3.fill_draft(rel3, "确认返工")
        cmd_rw3 = ("task-rework", "--task", t3, "--decision", rel3)
        self._interrupt_rework_publish(p3, cmd_rw3)
        r3 = _task(p3, t3)["action"]["inputs"]["rework"]
        self.assertNotIn(r3, _task(p3, t3).get("prerequisites") or [])
        partial_plan = S._terminate_plan(p3, rid3, [t3], choice="保留", name="partial.json")
        before3 = _snap(p3)
        r_partial = p3.wf("run", "terminate", "--run", rid3, "--plan", partial_plan, expect=None)
        self.assertEqual(r_partial.code, "WF_ACTION_INCOMPLETE", r_partial.text()[:800])
        self.assertEqual(r_partial.next, f"task-rework --task {t3} --decision {rel3}")
        self.assertEqual(_snap(p3), before3, "半写入返工终止必须零写入拒绝")

        # 已归档项：R 正常归档后，原 keep 计划应直接完成，不要求已归档项有 independent_resume
        p4, rid4, t4, r4 = self._instance_rework_setup("terminate-rework-archived")
        S._tr_s_prd(p4, r4, [FILE])
        H.approve(p4, r4)
        p4.wf("task-start", "--task", r4)
        Path(p4.root, FILE).write_text(V_B, encoding="utf-8")
        p4.wf("task-check", "--task", r4, "--self-review", "返工完成")
        H.archive(p4, r4)
        keep4 = S._terminate_plan(p4, rid4, [t4, r4], choice="保留", name="keep-archived.json")
        self.assertEqual(p4.wf("run", "terminate", "--run", rid4, "--plan", keep4).code, "WF_OK")
        self.assertEqual(S._read_json(p4, f".wf/workflow-runs/{rid4}.json").get("terminal"), "abnormal")
        self.assertTrue(_task(p4, t4).get("independent_resume"))

        # 父保留 + 子放弃允许：父保持挂起，后续显式删边/复评/恢复（不自动删边）
        p5, rid5, t5, r5 = self._instance_rework_setup("terminate-rework-mixed-allow")
        mixed5 = self._terminate_plan_mixed(p5, rid5, t5, r5, "保留", "放弃", "mixed-keep-abandon.json")
        self.assertEqual(p5.wf("run", "terminate", "--run", rid5, "--plan", mixed5).code, "WF_OK")
        self.assertEqual(S._read_json(p5, f".wf/workflow-runs/{rid5}.json").get("terminal"), "abnormal")
        self.assertEqual(_task(p5, r5).get("terminal"), "abnormal")
        self.assertFalse(_task(p5, t5).get("terminal"))
        self.assertTrue(_task(p5, t5).get("suspended"))
        self.assertIn(r5, _task(p5, t5).get("prerequisites") or [])
        self.assertEqual(p5.wf("dep", "rm", "--task", t5, "--prereq", r5).code, "WF_OK")
        self.assertNotIn(r5, _task(p5, t5).get("prerequisites") or [])
        self.assertTrue(p5.wf("task-reassess", "--task", t5).fact("reassessed"))
        self.assertEqual(p5.wf("task-resume", "--task", t5).code, "WF_OK")

    def test_rework_multihop_waits_middle_unlanded_and_recovers(self):
        for mode in ("cancel", "finish"):
            p = self._project(f"rework-multihop-{mode}")
            d = S._u_new_started(p, "下游任务", ["README.md"])
            rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
            p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
            p.fill_draft(rel_rw, "下游需要返工")
            cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
            self._interrupt_rework_publish(p, cmd_rw)
            rid = _task(p, d)["action"]["inputs"]["rework"]
            S._tr_s_prd(p, rid, [FILE])
            H.approve(p, rid)
            cmd_r, _dr, _rr, _prr = self._preview(p, rid, "r.json")
            rid2 = p.wf(*cmd_r).fact("successor")
            S._tr_s_prd(p, rid2, [FILE])
            H.approve(p, rid2)
            cmd_s, _ds, _rs, _prs = self._preview(p, rid2, "s.json")
            sid_u, rec_s = self._interrupt_replace_before_abandon(p, cmd_s)
            before = _snap(p)
            blocked = p.wf(*cmd_rw, expect=None)
            self.assertEqual(blocked.code, "WF_ACTION_INCOMPLETE", blocked.text()[:800])
            self.assertEqual(blocked.next, f"task-replace --task {rid2}")
            self.assertEqual(_snap(p), before, "多跳中间未落地时返工续做必须零写入")
            self.assertNotIn(sid_u, _task(p, d).get("prerequisites") or [])
            if mode == "cancel":
                op = ((rec_s.get("pending_operation") or {}).get("action") or {}).get("id")
                cancel = self._cancel_decision(p, rid2, sid_u, op)
                self.assertTrue(p.wf("task-replace", "--task", rid2, "--decision", cancel).fact("canceled"))
                effective = rid2
            else:
                self.assertEqual(p.wf("task-replace", "--task", rid2).code, "WF_OK")
                effective = sid_u
            done = p.wf(*cmd_rw)
            self.assertEqual(done.fact("rework"), effective)
            self.assertIn(effective, _task(p, d)["prerequisites"])
            self.assertNotIn(sid_u if mode == "cancel" else rid2,
                             _task(p, d)["prerequisites"])
            if mode == "finish":
                S._tr_s_prd(p, effective, [FILE])
                H.approve(p, effective)
            p.wf("task-start", "--task", effective)
            Path(p.root, FILE).write_text(V_B, encoding="utf-8")
            p.wf("task-check", "--task", effective, "--self-review", "多跳返工完成")
            H.archive(p, effective)
            self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
            self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

    def test_rework_pause_preserves_intent_and_lost_action_freezes(self):
        p = self._project("rework-pause")
        d = S._u_new_started(p, "下游任务", ["README.md"])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        paused = p.wf("task-pause", "--task", d, "--reason", "暂存返工现场")
        self.assertTrue(paused.fact("action_preserved"))
        self.assertEqual(_task(p, d)["action"]["kind"], "task.rework")
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), rid)
        self.assertIn(rid, _task(p, d)["prerequisites"])
        reworks = [json.loads(f.read_text(encoding="utf-8")).get("id")
                   for f in Path(p.root, ".wf/tasks").rglob("task.json")
                   if json.loads(f.read_text(encoding="utf-8")).get("rework_of") == d]
        self.assertEqual(reworks, [rid])
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        p.wf("task-start", "--task", rid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid, "--self-review", "返工完成")
        H.archive(p, rid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

        # 意图已被旧状态覆盖时，不能靠重放决定创建第二个 R
        p2 = self._project("rework-lost-intent")
        d2 = S._u_new_started(p2, "下游任务二", ["README.md"])
        rel2 = f".wf/.runtime/drafts/{d2}/rework.json"
        p2.wf("task-rework", "--task", d2, "--draft", "--out", rel2)
        p2.fill_draft(rel2, "下游需要返工")
        cmd2 = ("task-rework", "--task", d2, "--decision", rel2)
        self._interrupt_rework_publish(p2, cmd2)
        rid2 = _task(p2, d2)["action"]["inputs"]["rework"]
        directory = S._u_task_directory(p2, d2)
        path = Path(p2.root, directory, "task.json")
        rec = json.loads(path.read_bytes())
        rec["action"] = {"kind": "task.pause", "id": "pause", "state": "done", "inputs": {}}
        path.write_text(json.dumps(rec, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        before = _snap(p2)
        blocked = p2.wf(*cmd2, expect=None)
        self.assertEqual(blocked.code, "WF_HISTORY_UNRESOLVED", blocked.text()[:800])
        self.assertEqual(blocked.next, "inspect")
        self.assertEqual(_snap(p2), before, "丢失意图时不得创建第二个 R")
        reworks2 = [json.loads(f.read_text(encoding="utf-8")).get("id")
                    for f in Path(p2.root, ".wf/tasks").rglob("task.json")
                    if json.loads(f.read_text(encoding="utf-8")).get("rework_of") == d2]
        self.assertEqual(reworks2, [rid2])

    def test_unfinished_rework_blocks_source_replace_archive_abandon_and_r_progress(self):
        p = self._project("rework-partial")
        d = S._u_new_started(p, "下游任务", ["README.md"])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        self.assertNotIn(rid, _task(p, d).get("prerequisites") or [])
        view = p.wf("status", "--task", d)
        self.assertIn("task-rework", view.next or "")
        before = _snap(p)
        cmd_recovery = f"task-rework --task {d} --decision {rel_rw}"
        r_start = p.wf("task-start", "--task", rid, expect=None)
        self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
        self.assertEqual(r_start.next, cmd_recovery)
        r_check = p.wf("task-check", "--task", rid, "--self-review", "提前检查", expect=None)
        self.assertEqual(r_check.code, "WF_ACTION_INCOMPLETE", r_check.text()[:800])
        self.assertEqual(r_check.next, cmd_recovery)
        rel_ar_r = f".wf/.runtime/drafts/{rid}/archive.json"
        r_ar_r = p.wf("archive", "--task", rid, "--draft", "--out", rel_ar_r, expect=None)
        self.assertEqual(r_ar_r.next, cmd_recovery)
        self.assertEqual((r_ar_r.facts.get("formal_blocker") or {}).get("kind"), "rework_progress")
        seed = S._replace_decision(p, d, name="d-seed.json", touch_paths=[FILE])
        r_prev = p.wf("task-replace", "--task", d, "--decision", seed, "--preview", expect=None)
        self.assertEqual(r_prev.code, "WF_ACTION_INCOMPLETE", r_prev.text()[:800])
        self.assertEqual(r_prev.next, cmd_recovery)
        r_formal = p.wf("task-replace", "--task", d, "--decision", seed, expect=None)
        self.assertEqual(r_formal.code, "WF_ACTION_INCOMPLETE", r_formal.text()[:800])
        self.assertEqual(r_formal.next, cmd_recovery)
        rel_ar = f".wf/.runtime/drafts/{d}/archive.json"
        r_ar = p.wf("archive", "--task", d, "--draft", "--out", rel_ar, expect=None)
        self.assertEqual(r_ar.next, cmd_recovery)
        p.fill_draft(rel_ar, "尝试归档")
        r_ar_formal = p.wf("archive", "--task", d, "--decision", rel_ar, expect=None)
        self.assertEqual(r_ar_formal.code, "WF_ACTION_INCOMPLETE", r_ar_formal.text()[:800])
        self.assertEqual(r_ar_formal.next, cmd_recovery)
        rel_ab = f".wf/.runtime/drafts/{d}/abandon.json"
        r_ab = p.wf("task-abandon", "--task", d, "--draft", "--out", rel_ab, expect=None)
        self.assertEqual(r_ab.next, cmd_recovery)
        p.fill_draft(rel_ab, "尝试放弃")
        r_ab_formal = p.wf("task-abandon", "--task", d, "--decision", rel_ab, expect=None)
        self.assertEqual(r_ab_formal.code, "WF_ACTION_INCOMPLETE", r_ab_formal.text()[:800])
        self.assertEqual(r_ab_formal.next, cmd_recovery)
        self.assertEqual(_snap(p), before, "未完成返工子任务必须冻结来源替换/归档/放弃与 R 推进")
        # 继续原返工，登记边和挂起后 R 才可推进
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), rid)
        self.assertIn(rid, _task(p, d)["prerequisites"])
        self.assertNotIn(d, _task(p, rid)["prerequisites"],
                         "修边后 R 不得保留反向的 D 前置")
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        p.wf("task-start", "--task", rid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid, "--self-review", "返工完成")
        H.archive(p, rid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

    def test_rework_replaced_successor_resumes_without_second_r(self):
        p = self._project("rework-replaced")
        t = self._started(p)
        d = S._u_new_started(p, "下游任务", ["README.md"])
        p.wf("dep", "add", "--task", d, "--prereq", t)
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        made = p.wf("task-rework", "--task", d, "--decision", rel_rw)
        rid = made.fact("rework")
        self.assertTrue(rid)
        # R 已发布（活动）时，原返工决定重入应幂等，不建第二个 R
        retry_published = p.wf("task-rework", "--task", d, "--decision", rel_rw)
        self.assertEqual(retry_published.fact("rework"), rid)
        self.assertFalse(retry_published.fact("rework_archived"))
        # T → S；R 和 D 都作为下游改挂 S
        cmd_t, _dt, _rt, _prt = self._preview(p, t, "t.json")
        sid = p.wf(*cmd_t).fact("successor")
        self.assertIn(rid, _task(p, d)["prerequisites"])
        # 先让 R 可被替换（未开工，独立批准）
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        cmd_r, _dr, _rr, _prr = self._preview(p, rid, "r.json")
        rid2 = p.wf(*cmd_r).fact("successor")
        self.assertEqual(_task(p, rid).get("terminal"), "abnormal")
        self.assertIn(rid2, _task(p, d)["prerequisites"])
        self.assertNotIn(rid, _task(p, d)["prerequisites"])
        # 原返工意图续做：必须迁移到 R 的唯一继任者，不生成第二个 R
        retry = p.wf("task-rework", "--task", d, "--decision", rel_rw)
        self.assertEqual(retry.fact("rework"), rid2)
        reworks = []
        for rec_path in Path(p.root, ".wf/tasks").rglob("task.json"):
            item = json.loads(rec_path.read_text(encoding="utf-8"))
            if item.get("rework_of") == d:
                reworks.append(item.get("id"))
        self.assertEqual(sorted(reworks), sorted([rid, rid2]))
        # 完成 S 与 R2 后，D 可复评并恢复
        S._tr_s_prd(p, sid, [FILE])
        H.approve(p, sid)
        p.wf("task-start", "--task", sid)
        p.wf("task-check", "--task", sid, "--self-review", "继任完成")
        H.archive(p, sid)
        S._tr_s_prd(p, rid2, [FILE])
        H.approve(p, rid2)
        p.wf("task-start", "--task", rid2)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid2, "--self-review", "返工继任完成")
        H.archive(p, rid2)
        # R 的继任者已归档：原返工决定重入应识别完成态并指向复评
        retry_archived = p.wf("task-rework", "--task", d, "--decision", rel_rw)
        self.assertEqual(retry_archived.fact("rework"), rid2)
        self.assertTrue(retry_archived.fact("rework_archived"))
        self.assertIn("task-reassess", retry_archived.next or "")
        reassess = p.wf("task-reassess", "--task", d)
        self.assertTrue(reassess.fact("reassessed"), reassess.text()[:800])
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")
        self.assertFalse(_task(p, d).get("suspended"))

    def test_rework_waits_for_unlanded_replacement_then_cancel_recovers(self):
        p = self._project("rework-unlanded")
        d = S._u_new_started(p, "下游任务", ["README.md"])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        self.assertNotIn(rid, _task(p, d).get("prerequisites") or [])
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        cmd_r, _dr, _rr, _prr = self._preview(p, rid, "r.json")
        lib = Path(p.root, ".wf/lib/wflib/tasks.py")
        raw = lib.read_text()
        anchor = "        try:\n            payload, replace_lock = _apply_abandon("
        at = raw.index(anchor, raw.index("def cmd_task_replace("))
        lib.write_text(raw[:at] + '        __import__("os")._exit(94)\n' + raw[at:])
        try:
            r = p.wf(*cmd_r, expect=None)
            self.assertEqual(r.returncode, 94)
        finally:
            lib.write_text(raw)
        rec = _task(p, rid)
        _pending = rec.get("pending_operation") or {}
        _action = _pending.get("action") or rec.get("action") or {}
        sid = ((_action.get("inputs") or {}).get("successor")
               or rec.get("successor_id"))
        self.assertTrue(sid)
        self.assertNotEqual(rec.get("status"), "archived")
        before = _snap(p)
        retry = p.wf(*cmd_rw, expect=None)
        self.assertEqual(retry.code, "WF_ACTION_INCOMPLETE", retry.text()[:800])
        self.assertIn(f"task-replace --task {rid}", retry.next or "")
        self.assertEqual(_snap(p), before, "R 替换未落地时返工续做必须零写入")
        self.assertNotIn(sid, _task(p, d).get("prerequisites") or [])
        op = (rec["pending_operation"]["action"] or {}).get("id")
        cancel = self._cancel_decision(p, rid, sid, op)
        self.assertTrue(p.wf("task-replace", "--task", rid, "--decision", cancel).fact("canceled"))
        self.assertNotIn(sid, _task(p, d).get("prerequisites") or [])
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), rid)
        self.assertIn(rid, _task(p, d)["prerequisites"])
        self.assertNotIn(sid, _task(p, d)["prerequisites"])
        # R 可实际开工并完成，D 随后复评恢复
        p.wf("task-start", "--task", rid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid, "--self-review", "返工完成")
        H.archive(p, rid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

    def test_rework_waits_for_unlanded_replacement_then_finish_migrates(self):
        p = self._project("rework-unlanded-finish")
        d = S._u_new_started(p, "下游任务", ["README.md"])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        cmd_r, _dr, _rr, _prr = self._preview(p, rid, "r.json")
        lib = Path(p.root, ".wf/lib/wflib/tasks.py")
        raw = lib.read_text()
        anchor = "        try:\n            payload, replace_lock = _apply_abandon("
        at = raw.index(anchor, raw.index("def cmd_task_replace("))
        lib.write_text(raw[:at] + '        __import__("os")._exit(94)\n' + raw[at:])
        try:
            r = p.wf(*cmd_r, expect=None)
            self.assertEqual(r.returncode, 94)
        finally:
            lib.write_text(raw)
        rec = _task(p, rid)
        _action = (rec.get("pending_operation") or {}).get("action") or rec.get("action") or {}
        sid = ((_action.get("inputs") or {}).get("successor")
               or rec.get("successor_id"))
        blocked = p.wf(*cmd_rw, expect=None)
        self.assertEqual(blocked.code, "WF_ACTION_INCOMPLETE", blocked.text()[:800])
        self.assertEqual(p.wf("task-replace", "--task", rid).code, "WF_OK")
        self.assertEqual(_task(p, rid).get("terminal"), "abnormal")
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), sid)
        self.assertIn(sid, _task(p, d)["prerequisites"])
        self.assertNotIn(rid, _task(p, d)["prerequisites"])
        S._tr_s_prd(p, sid, [FILE])
        H.approve(p, sid)
        p.wf("task-start", "--task", sid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", sid, "--self-review", "返工继任完成")
        H.archive(p, sid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))
        self.assertEqual(p.wf("task-resume", "--task", d).code, "WF_OK")

    def test_rework_continuation_cycle_rejected_then_repaired(self):
        p = self._project("rework-cycle")
        d = S._u_new_started(p, "下游任务", ["README.md"])
        rel_rw = f".wf/.runtime/drafts/{d}/rework.json"
        p.wf("task-rework", "--task", d, "--draft", "--out", rel_rw)
        p.fill_draft(rel_rw, "下游需要返工")
        cmd_rw = ("task-rework", "--task", d, "--decision", rel_rw)
        self._interrupt_rework_publish(p, cmd_rw)
        rid = _task(p, d)["action"]["inputs"]["rework"]
        self.assertEqual(p.wf("dep", "add", "--task", rid, "--prereq", d).code, "WF_OK")
        before = _snap(p)
        blocked = p.wf(*cmd_rw, expect=None)
        self.assertEqual(blocked.code, "WF_DEPENDENCY_UNMET", blocked.text()[:800])
        self.assertEqual(blocked.next, f"dep rm --task {rid} --prereq {d}")
        self.assertEqual(_snap(p), before, "返工续做成环必须零写入拒绝")
        self.assertEqual(p.wf("dep", "rm", "--task", rid, "--prereq", d).code, "WF_OK")
        done = p.wf(*cmd_rw)
        self.assertEqual(done.fact("rework"), rid)
        self.assertIn(rid, _task(p, d)["prerequisites"])
        S._tr_s_prd(p, rid, [FILE])
        H.approve(p, rid)
        p.wf("task-start", "--task", rid)
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        p.wf("task-check", "--task", rid, "--self-review", "返工完成")
        H.archive(p, rid)
        self.assertTrue(p.wf("task-reassess", "--task", d).fact("reassessed"))

    def test_multiple_sources_same_successor_freeze_and_no_double_takeover(self):
        p = self._project("multi-source")
        t1 = self._started(p, "来源一")
        t2 = self._started(p, "来源二")
        s = p.wf("task-new", "--kind", "ordinary", "--title", "共同继任者").fact("task_id")
        directory = S._u_task_directory(p, s)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        record["attribution"] = {"inherited": [{"source_task": t1}, {"source_task": t2}]}
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        before = _snap(p)
        r_start = p.wf("task-start", "--task", s, expect=None)
        self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
        self.assertEqual(r_start.next, "inspect")
        for source in (t1, t2):
            seed = S._replace_decision(p, source, name=f"{source}-seed.json", touch_paths=[FILE])
            r_prev = p.wf("task-replace", "--task", source, "--decision", seed,
                          "--preview", expect=None)
            self.assertEqual(r_prev.code, "WF_HISTORY_UNRESOLVED", r_prev.text()[:800])
            self.assertEqual(r_prev.next, "inspect")
            r_formal = p.wf("task-replace", "--task", source, "--decision", seed, expect=None)
            self.assertEqual(r_formal.code, "WF_HISTORY_UNRESOLVED", r_formal.text()[:800])
            self.assertEqual(r_formal.next, "inspect")
        self.assertEqual(_snap(p), before, "多来源歧义必须零副作用")
        self.assertNotEqual(_task(p, t1).get("status"), "archived")
        self.assertNotEqual(_task(p, t2).get("status"), "archived")

    def test_dead_fixed_prerequisite_blocks_abandon_and_gives_exit(self):
        p = self._project("dead-prereq")
        pre = S._u_new_started(p, "前置模块", ["src/pre.py"])
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", pre)
        cmd, _draft, rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        # 固定前置不能被异常归档：先完成替换
        rel_ab = f".wf/.runtime/drafts/{pre}/abandon.json"
        p.wf("task-abandon", "--task", pre, "--draft", "--out", rel_ab)
        p.fill_draft(rel_ab, "放弃前置")
        before = _snap(p)
        r_ab = p.wf("task-abandon", "--task", pre, "--decision", rel_ab, expect=None)
        self.assertEqual(r_ab.code, "WF_ACTION_INCOMPLETE", r_ab.text()[:600])
        self.assertIn(t, r_ab.next or "")
        self.assertEqual(_snap(p), before, "固定前置放弃拒绝必须零副作用")
        # 夹具制造“前置已异常归档”的存量/冲突态：status 不得循环，预览不得给不可消费草稿
        self._archive_abnormal_fixture(p, pre)
        view = p.wf("status", "--task", t)
        proj = (view.facts.get("task") or {}).get("pending_operation") or {}
        self.assertIn(pre, [item.get("task") for item in proj.get("dead_prerequisites") or []])
        self.assertIn("inspect", view.next or "")
        self.assertIn("固定前置", view.next or "")
        pr_dead = p.wf("task-replace", "--task", t, "--decision", rel, "--preview", expect=None)
        self.assertEqual(pr_dead.code, "WF_SEMANTIC_DECISION", pr_dead.text()[:600])
        self.assertIn(pre, [item.get("task") for item in pr_dead.fact("dead_prerequisites") or []])
        cancel_draft = pr_dead.fact("cancel_draft")
        self.assertTrue(cancel_draft, "有 prior_state 的现场必须给可执行撤回草稿")
        self.assertEqual(cancel_draft.get("successor_id"), sid)
        self.assertTrue(cancel_draft.get("operation_id"))
        cancel_draft.update(source="human:tester", reason="撤回死前置的替换")
        cancel_rel = f".wf/.runtime/drafts/{t}/cancel-dead.json"
        S._write_json(p, cancel_rel, [cancel_draft])
        r_cancel = p.wf("task-replace", "--task", t, "--decision", cancel_rel)
        self.assertTrue(r_cancel.fact("canceled"))
        self.assertNotEqual(_task(p, t).get("status"), "archived")

    def test_downstream_edge_guard_public_paths(self):
        p = self._project("dep-guard-downstream")
        t = self._started(p)
        d = S._u_new_started(p, "下游任务", ["README.md"])
        p.wf("dep", "add", "--task", d, "--prereq", t)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        # 目标后像只指 S：删 S / 加 T 都破坏固定关系，必须拒绝且零副作用
        for args in (("dep", "rm", "--task", d, "--prereq", sid),
                     ("dep", "add", "--task", d, "--prereq", t)):
            before = _snap(p)
            r = p.wf(*args, expect=None)
            self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", f"{args}: {r.text()[:400]}")
            self.assertEqual(_snap(p), before, f"{args}: 拒绝必须零副作用")
        other = p.wf("task-new", "--kind", "ordinary", "--title", "无关前置").fact("task_id")
        self.assertEqual(p.wf("dep", "add", "--task", d, "--prereq", other).code, "WF_OK")
        # 前像态（只剩 T）：允许恢复前像，但不允许删掉唯一前像
        self._set_prereqs_fixture(p, d, [])
        self.assertEqual(p.wf("dep", "add", "--task", d, "--prereq", t).code, "WF_OK")
        before = _snap(p)
        r = p.wf("dep", "rm", "--task", d, "--prereq", t, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:400])
        self.assertEqual(_snap(p), before)
        # 同时存在 T/S 的冲突态：允许删 T 保 S 修复
        self._set_prereqs_fixture(p, d, [t, sid])
        self.assertEqual(p.wf("dep", "rm", "--task", d, "--prereq", t).code, "WF_OK")
        self.assertEqual(_task(p, d)["prerequisites"], [sid])

    def test_same_operation_content_identity_checked(self):
        p = self._project("same-op-content")
        t = self._started(p)
        cmd0, _d0, _r0, _p0 = self._preview(p, t, "first.json")
        self._interrupt(p, cmd0)
        sid = _task(p, t)["successor_id"]
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        cmd_b, b2, _rb, _pb = self._preview(p, t, "b.json")
        Path(p.root, FILE).write_text(V_A, encoding="utf-8")
        cmd_a, a2, _ra, _pa = self._preview(p, t, "a.json")
        self.assertEqual(a2.get("operation_id"), b2.get("operation_id"))
        self.assertEqual(a2.get("relation_digest"), b2.get("relation_digest"))
        self.assertEqual(a2.get("successor_id"), sid)
        # 当前工作树是 B：同一操作/关系/继任者但内容为 A 的旧预览必须因内容身份被拒
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        before = _snap(p)
        r = p.wf(*cmd_a, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:600])
        self.assertEqual(_snap(p), before, "内容身份不符拒绝必须零副作用")
        done = p.wf(*cmd_b)
        self.assertEqual(done.fact("successor"), sid)
        self.assertEqual(p.git("show", f"HEAD:{FILE}").stdout, V_B)

    def test_installer_upgrade_prerequisite_version_gate(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "wf_install_identity_test", REPO / "docs/workflows/wf/payload/install.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(prefix="wf-install-gate-") as root:
            install_dir = Path(root, ".wf/install")
            install_dir.mkdir(parents=True)
            task_dir = Path(root, ".wf/tasks/t1")
            task_dir.mkdir(parents=True)
            legacy = {"id": "t1", "status": "in_progress", "paused": True,
                      "pending_operation": {"operation": "task.replace",
                                            "action": {"inputs": {"successor": "s1"}},
                                            "plan": {"segments": {}}}}
            (task_dir / "task.json").write_text(json.dumps(legacy), encoding="utf-8")
            (install_dir / "installation.json").write_text(
                json.dumps({"version": "0.0.96"}), encoding="utf-8")
            problems, _wip = module.upgrade_prerequisites(root)
            self.assertTrue(any(p.get("reason") == "pending task.replace intent is not consumable by this release"
                                for p in problems), problems)
            # 已升级到 0.0.97 的现场由运行时接管，不重复阻断升级
            (install_dir / "installation.json").write_text(
                json.dumps({"version": "0.0.97"}), encoding="utf-8")
            problems2, _wip2 = module.upgrade_prerequisites(root)
            self.assertFalse(any(p.get("reason") == "pending task.replace intent is not consumable by this release"
                                 for p in problems2), problems2)
            # action-only 0.0.96 在途意图同样不可消费
            (install_dir / "installation.json").write_text(
                json.dumps({"version": "0.0.96"}), encoding="utf-8")
            action_only = {"id": "t1", "status": "in_progress", "paused": True,
                           "action": {"kind": "task.replace", "state": "applying",
                                      "inputs": {"successor": "s1"}}}
            (task_dir / "task.json").write_text(json.dumps(action_only), encoding="utf-8")
            problems3, _wip3 = module.upgrade_prerequisites(root)
            item = next((p for p in problems3
                         if p.get("reason") == "pending task.replace intent is not consumable by this release"),
                        None)
            self.assertTrue(item, problems3)
            self.assertIn("relation", item.get("missing") or [])
            self.assertIn("prior_state", item.get("missing") or [])
            self.assertIn("pending_operation.plan.segments", item.get("missing") or [])
            # 旧版 pause 覆盖 action 后只剩 successor_id/S 继承关系：升级前仍须阻断
            orphan = {"id": "t1", "status": "in_progress", "paused": True,
                      "successor_id": "s1",
                      "action": {"kind": "task.pause", "state": "applying", "inputs": {}}}
            (task_dir / "task.json").write_text(json.dumps(orphan), encoding="utf-8")
            problems4, _wip4 = module.upgrade_prerequisites(root)
            item4 = next((p for p in problems4
                          if p.get("reason") == "pending task.replace intent is not consumable by this release"),
                         None)
            self.assertTrue(item4, problems4)
            self.assertEqual(item4.get("successor"), "s1")
            self.assertIn("replace_intent", item4.get("missing") or [])
            # S 的继承来源足以反查活动源任务，即使源记录没有 successor_id
            source = {"id": "t1", "status": "in_progress", "paused": True,
                      "action": {"kind": "task.pause", "state": "applying", "inputs": {}}}
            (task_dir / "task.json").write_text(json.dumps(source), encoding="utf-8")
            successor_dir = Path(root, ".wf/tasks/s1-task")
            successor_dir.mkdir(parents=True)
            (successor_dir / "task.json").write_text(json.dumps({
                "id": "s1", "status": "not_started",
                "attribution": {"inherited": [{"source_task": "t1"}]},
            }), encoding="utf-8")
            problems5, _wip5 = module.upgrade_prerequisites(root)
            item5 = next((p for p in problems5
                          if p.get("reason") == "pending task.replace intent is not consumable by this release"),
                         None)
            self.assertTrue(item5, problems5)
            self.assertEqual(item5.get("task"), "t1")
            self.assertEqual(item5.get("successor"), "s1")
            # 目标发行声明接管能力后，同一旧现场允许安装并由运行时接管
            capable = {"version": "0.0.97",
                       "features": {"legacy_replace_takeover": True}}
            problems6, _wip6 = module.upgrade_prerequisites(root, capable)
            self.assertFalse(any(p.get("reason") == "pending task.replace intent is not consumable by this release"
                                 for p in problems6), problems6)

    def test_legacy_action_only_takeover(self):
        with tempfile.TemporaryDirectory(prefix="wf-tr-action-only-") as root:
            p = self._old_project(root)
            t = self._started(p)
            cmd, _draft, _rel, _pr = self._preview(p, t, "old.json")
            self._interrupt(p, cmd)
            sid = _task(p, t)["successor_id"]
            pending = _task(p, t)["pending_operation"]
            action = pending["action"]
            p.wf("task-pause", "--task", t, "--reason", "准备升级")
            directory = S._u_task_directory(p, t)
            path = Path(p.root, directory, "task.json")
            record = json.loads(path.read_bytes())
            record["pending_operation"] = None
            record["action"] = action
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
            H.upgrade_project(p, "dev")
            view = p.wf("status", "--task", t)
            self.assertIn("inspect", view.next or "")
            seed = S._replace_decision(p, t, name="takeover-seed.json", touch_paths=[FILE])
            cmd_t = ("task-replace", "--task", t, "--decision", seed)
            pr = p.wf(*cmd_t, "--preview")
            draft = dict(pr.fact("decision_draft") or {})
            self.assertTrue(draft.get("legacy_takeover"))
            self.assertIsNone(pr.fact("cancel_draft"))
            draft.update(source="human:tester", reason="接管 action-only 旧意图")
            draft["disposition"] = S._v_disposition(pr)
            S._write_json(p, seed, [draft])
            hook = self._hook_fail(p)
            try:
                failed = p.wf(*cmd_t, expect="WF_PERSISTENCE_FAILED")
            finally:
                hook.unlink()
            mid = _task(p, t)
            mid_inputs = ((mid.get("pending_operation") or {}).get("action") or {}).get("inputs") or {}
            self.assertIsNone(mid_inputs.get("prior_state"), "接管不得伪造 prior_state")
            self.assertTrue(mid_inputs.get("legacy_takeover"), "接管意图必须标记 legacy_takeover")
            self.assertTrue((mid.get("legacy_pending_operation") or [{}])[0].get("action"),
                            "action-only 接管必须保留原始 task.action")
            done = p.wf(*cmd_t, expect=None)
            self.assertEqual(done.code, "WF_OK", done.text()[:800])
            self.assertEqual(done.fact("successor"), sid)
            rec = _task(p, t)
            self.assertEqual(rec.get("terminal"), "abnormal")
            legacy = rec.get("legacy_pending_operation") or []
            self.assertTrue(legacy and isinstance(legacy[0].get("action"), dict),
                            "action-only 接管必须保留原始 task.action")

    def test_status_and_draft_exits_share_replace_blockers(self):
        p = self._project("exit-blockers")
        t = self._started(p)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        # 业务内容变化后 status 不得再推荐必然失败的裸重入
        Path(p.root, FILE).write_text(V_B, encoding="utf-8")
        view = p.wf("status", "--task", t)
        self.assertIn(f"task-replace --task {t} --preview", view.next or "")
        before = _snap(p)
        retry = p.wf("task-replace", "--task", t, expect=None)
        self.assertEqual(retry.code, "WF_PERSISTENCE_FAILED", retry.text()[:600])
        self.assertIn(f"task-replace --task {t} --preview", retry.next or "")
        self.assertEqual(_snap(p), before, "裸重入拒绝必须零副作用")
        # 重新预览后可用新内容完成
        pr = p.wf("task-replace", "--task", t, "--preview")
        fresh = dict(pr.fact("decision_draft") or {})
        fresh.update(source="human:tester", reason="确认新内容")
        fresh["disposition"] = S._v_disposition(pr)
        rel = f".wf/.runtime/drafts/{t}/fresh.json"
        S._write_json(p, rel, [fresh])
        self.assertEqual(p.wf("task-replace", "--task", t, "--decision", rel).code, "WF_OK")
        self.assertEqual(p.git("show", f"HEAD:{FILE}").stdout, V_B)

        # Check/归档/放弃草稿与正式入口共享同一阻断
        p2 = self._project("draft-blockers")
        t2 = self._started(p2)
        cmd2, _d2, _r2, _p2 = self._preview(p2, t2, "t.json")
        self._interrupt(p2, cmd2)
        sid2 = _task(p2, t2)["successor_id"]
        Path(p2.root, FILE).write_text(V_B, encoding="utf-8")
        chk = p2.wf("task-check", "--task", t2, "--self-review", "实现正确")
        self.assertIn(f"task-replace --task {t2} --preview", chk.next or "")
        self.assertNotIn("可直接收工", chk.next or "")
        rel_ar = f".wf/.runtime/drafts/{t2}/archive.json"
        ar = p2.wf("archive", "--task", t2, "--draft", "--out", rel_ar)
        self.assertEqual(ar.next, f"task-replace --task {t2} --preview")
        self.assertTrue(ar.fact("formal_blocker"))
        p2.fill_draft(rel_ar, "尝试归档")
        r_ar = p2.wf("archive", "--task", t2, "--decision", rel_ar, expect=None)
        self.assertEqual(r_ar.code, "WF_ACTION_INCOMPLETE", r_ar.text()[:600])
        self.assertIn(f"task-replace --task {t2} --preview", r_ar.next or "")
        rel_ab = f".wf/.runtime/drafts/{sid2}/abandon.json"
        ab = p2.wf("task-abandon", "--task", sid2, "--draft", "--out", rel_ab)
        self.assertEqual(ab.next, f"task-replace --task {t2} --preview")
        self.assertTrue(ab.fact("formal_blocker"))
        p2.fill_draft(rel_ab, "尝试放弃")
        r_ab = p2.wf("task-abandon", "--task", sid2, "--decision", rel_ab, expect=None)
        self.assertEqual(r_ab.code, "WF_ACTION_INCOMPLETE", r_ab.text()[:600])
        self.assertIn(f"task-replace --task {t2} --preview", r_ab.next or "")
        self.assertEqual(p2.wf("task-replace", "--task", t2, "--preview").code, "WF_OK")

    def test_prd_stale_digest_refresh_exit_is_executable(self):
        p = self._project("prd-refresh")
        created = p.wf("task-new", "--kind", "ordinary", "--title", "未批准任务")
        t = created.fact("task_id")
        Path(p.root, FILE).write_text(V_A, encoding="utf-8")
        H.write_prd(p, created, H.prd("未批准任务", "替换前先预览",
                                     f"- `{FILE}`", "最小改动", "不改基线", H.plan_block(
                                         [FILE], [{"id": "a1", "statement": "测试通过",
                                                   "verification_ids": ["v1"]}],
                                         [{"id": "v1", "invocation": {
                                             "kind": "argv", "argv": ["python3", "-m", "unittest",
                                                                     "discover", "-s", "tests", "-t", "."]},
                                           "cwd": ".", "input_refs": [], "required": True,
                                           "consume_at": "check"}])))
        rel = f".wf/.runtime/drafts/{t}/approve.json"
        p.wf("task-approve", "--task", t, "--draft", "--out", rel)
        seed = S._replace_decision(p, t, name="seed.json", touch_paths=[FILE])
        pr = p.wf("task-replace", "--task", t, "--decision", seed, "--preview")
        draft = dict(pr.fact("decision_draft") or {})
        draft.update(source="human:tester", reason="确认替换")
        draft["disposition"] = S._v_disposition(pr)
        S._write_json(p, seed, [draft])
        # PRD 漂移：旧摘要正式执行被拒，出口必须是可执行的刷新预览
        prd = Path(p.root, S._u_task_directory(p, t), "prd.md")
        prd.write_text(prd.read_text(encoding="utf-8") + "\n补充说明\n", encoding="utf-8")
        before = _snap(p)
        r = p.wf("task-replace", "--task", t, "--decision", seed, expect=None)
        self.assertEqual(r.code, "WF_APPROVAL_MISSING", r.text()[:800])
        self.assertIn("--refresh-object-digest", r.next or "")
        self.assertEqual(_snap(p), before, "旧摘要拒绝必须零副作用")
        pr2 = p.wf("task-replace", "--task", t, "--decision", seed, "--preview",
                   "--refresh-object-digest")
        fresh = dict(pr2.fact("decision_draft") or {})
        self.assertTrue(fresh.get("object_digest"))
        fresh.update(source="human:tester", reason="按当前 PRD 刷新")
        fresh["disposition"] = S._v_disposition(pr2)
        S._write_json(p, seed, [fresh])
        self.assertEqual(p.wf("task-replace", "--task", t, "--decision", seed).code, "WF_OK")

    def test_cancel_binding_refusal_next_is_executable_status(self):
        p = self._project("cancel-next")
        t = self._started(p)
        cmd, _d, _r, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        legacy = f".wf/.runtime/drafts/{t}/legacy-cancel.json"
        S._write_json(p, legacy, [{
            "source": "human:tester", "at": "2026-12-25T00:00:00Z",
            "subject": f"撤回 {t}", "task": t, "choice": "撤回",
            "object_digest": "", "reason": "旧式撤回",
        }])
        before = _snap(p)
        r = p.wf("task-replace", "--task", t, "--decision", legacy, expect=None)
        self.assertEqual(r.code, "WF_RECORD_INVALID", r.text()[:600])
        self.assertEqual(r.next, f"status --task {t}")
        self.assertNotIn("--preview", r.next or "")
        self.assertEqual(_snap(p), before, "旧式撤回拒绝必须零副作用")
        self.assertEqual(p.wf("status", "--task", t).code, "WF_OK")

    def test_landed_business_disables_cancel_draft_and_preview(self):
        p = self._project("landed-cancel")
        t = self._started(p)
        cmd, _d, _r, _pr = self._preview(p, t, "t.json")
        lib = Path(p.root, ".wf/lib/wflib/tasks.py")
        raw = lib.read_text()
        anchor = '        task = _reload_after_git(ctx, task_id, path, task.get("revision"))'
        at = raw.index(anchor, raw.index("def _apply_abandon("))
        lib.write_text(raw[:at] + '        __import__("os")._exit(96)\n' + raw[at:])
        try:
            r = p.wf(*cmd, expect=None)
            self.assertEqual(r.returncode, 96)
        finally:
            lib.write_text(raw)
        self.assertEqual(p.git("show", f"HEAD:{FILE}").stdout, V_A)
        rec = _task(p, t)
        self.assertNotEqual(rec.get("status"), "archived")
        self.assertTrue(rec.get("pending_operation"))
        view = p.wf("status", "--task", t)
        proj = (view.facts.get("task") or {}).get("pending_operation") or {}
        self.assertEqual(proj.get("landing_state"), "landed")
        self.assertFalse(proj.get("cancel_available"), proj)
        self.assertNotIn("cancel_draft", proj)
        seed = S._replace_decision(p, t, name="new-seed.json", touch_paths=[FILE])
        before = _snap(p)
        pr = p.wf("task-replace", "--task", t, "--decision", seed, "--preview", expect=None)
        self.assertEqual(pr.code, "WF_ACTION_INCOMPLETE", pr.text()[:800])
        self.assertNotIn("cancel_draft", pr.facts or {})
        self.assertEqual(_snap(p), before, "已落地业务不得产生新预览/撤回草稿")
        done = p.wf("task-replace", "--task", t)
        self.assertEqual(done.fact("terminal"), "abnormal")
        self.assertEqual(p.git("show", f"HEAD:{FILE}").stdout, V_A)

    def test_normal_archive_fixed_prerequisite_allowed(self):
        p = self._project("archive-prereq")
        pre = S._u_new_started(p, "前置模块", ["src/pre.py"])
        Path(p.root, "src/pre.py").write_text("ready=True\n", encoding="utf-8")
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", pre)
        cmd, _d, _r, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        self.assertEqual(p.wf("task-check", "--task", pre, "--self-review", "前置完成").code, "WF_OK")
        archived = H.archive(p, pre)
        self.assertEqual(archived.fact("terminal"), "normal")
        self.assertEqual(_task(p, t).get("status"), "in_progress")
        # 正常归档固定前置后，原替换仍可撤回且保留 P
        rec = _task(p, t)
        sid = rec["successor_id"]
        op = (rec["pending_operation"]["action"] or {}).get("id")
        cancel = self._cancel_decision(p, t, sid, op)
        self.assertTrue(p.wf("task-replace", "--task", t, "--decision", cancel).fact("canceled"))
        self.assertEqual(_task(p, t)["prerequisites"], [pre])
        self.assertEqual(_task(p, pre).get("terminal"), "normal")

        # 另一条顺序：P 正常归档后 T→S 完成，S 继承已正常归档的 P 并可开工
        p2 = self._project("archive-prereq-forward")
        pre2 = S._u_new_started(p2, "前置模块", ["src/pre.py"])
        Path(p2.root, "src/pre.py").write_text("ready=True\n", encoding="utf-8")
        t2 = self._started(p2)
        p2.wf("dep", "add", "--task", t2, "--prereq", pre2)
        cmd2, _d2, _r2, _pr2 = self._preview(p2, t2, "t.json")
        self._interrupt(p2, cmd2)
        p2.wf("task-check", "--task", pre2, "--self-review", "前置完成")
        self.assertEqual(H.archive(p2, pre2).fact("terminal"), "normal")
        done = self._resume(p2, cmd2)
        sid2 = done.fact("successor")
        self.assertEqual(_task(p2, sid2)["prerequisites"], [pre2])
        S._tr_s_prd(p2, sid2, [FILE])
        H.approve(p2, sid2)
        self.assertEqual(p2.wf("task-start", "--task", sid2).code, "WF_OK")

    def test_reverse_interrupted_blocks_second_replace_and_preserves_cancel(self):
        p = self._project("reverse-interrupted")
        pre = S._u_new_started(p, "前置模块", ["src/pre.py"])
        Path(p.root, "src/pre.py").write_text("ready=True\n", encoding="utf-8")
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", pre)
        cmd_pre, _d, _r, _pr = self._preview(p, pre, "pre.json", touch_paths=("src/pre.py",))
        self._interrupt(p, cmd_pre)
        rec_pre = _task(p, pre)
        q = rec_pre["successor_id"]
        self.assertEqual(_task(p, t)["prerequisites"], [q])
        # T 是 P 替换的固定下游：预览与正式入口都必须拒绝，不能先给可执行草稿
        seed_t = S._replace_decision(p, t, name="t-seed.json", touch_paths=[FILE])
        before = _snap(p)
        r = p.wf("task-replace", "--task", t, "--decision", seed_t, "--preview", expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:800])
        self.assertIn(f"task-replace --task {pre}", r.next or "")
        self.assertEqual(_snap(p), before, "第二次替换预览拒绝必须零副作用")
        # 原替换仍可撤回，且 T 的前置恢复为 P
        op = (rec_pre["pending_operation"]["action"] or {}).get("id")
        cancel = self._cancel_decision(p, pre, q, op)
        self.assertTrue(p.wf("task-replace", "--task", pre, "--decision", cancel).fact("canceled"))
        self.assertEqual(_task(p, t)["prerequisites"], [pre])

    def test_fixed_downstream_abandon_guard_states(self):
        # 前像态放弃固定下游会破坏替换：必须拒绝且零副作用
        p = self._project("downstream-abandon-preimage")
        t = self._started(p)
        d = S._u_new_started(p, "下游任务", ["README.md"])
        p.wf("dep", "add", "--task", d, "--prereq", t)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        self._set_prereqs_fixture(p, d, [t])
        rel_ab = f".wf/.runtime/drafts/{d}/abandon.json"
        p.wf("task-abandon", "--task", d, "--draft", "--out", rel_ab)
        p.fill_draft(rel_ab, "放弃下游")
        before = _snap(p)
        r = p.wf("task-abandon", "--task", d, "--decision", rel_ab, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:500])
        self.assertIn(t, r.next or "")
        self.assertEqual(_snap(p), before, "前像态放弃固定下游拒绝必须零副作用")
        # target 态（已只指 S）冻结 D 仍会收走替换撤回能力：替换完成前拒绝
        p2 = self._project("downstream-abandon-target")
        t2 = self._started(p2)
        d2 = S._u_new_started(p2, "下游任务", ["README.md"])
        p2.wf("dep", "add", "--task", d2, "--prereq", t2)
        cmd2, _d2, _r2, _p2 = self._preview(p2, t2, "t.json")
        self._interrupt(p2, cmd2)
        rel_ab2 = f".wf/.runtime/drafts/{d2}/abandon.json"
        p2.wf("task-abandon", "--task", d2, "--draft", "--out", rel_ab2)
        p2.fill_draft(rel_ab2, "放弃已重连的下游")
        before2 = _snap(p2)
        r2 = p2.wf("task-abandon", "--task", d2, "--decision", rel_ab2, expect=None)
        self.assertEqual(r2.code, "WF_ACTION_INCOMPLETE", r2.text()[:600])
        self.assertIn(t2, r2.next or "")
        self.assertEqual(_snap(p2), before2, "target 态冻结固定下游也必须零副作用拒绝")
        self.assertEqual(self._resume(p2, cmd2).fact("terminal"), "abnormal")
        # 替换完成后不再存在撤回能力问题，D 可正常放弃
        self.assertEqual(p2.wf("task-abandon", "--task", d2, "--decision", rel_ab2).code, "WF_OK")

    def test_run_terminate_keep_fixed_prereq_allowed(self):
        p = self._project("terminate-keep-prereq")
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        pre = S._cursor_task_id(p, rid)
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", pre)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        plan_rel = f".wf/.runtime/drafts/run/{rid}-keep.json"
        S._write_json(p, plan_rel, [{
            "object": pre,
            "decision_ref": {"source": "human:tester", "at": "2026-12-25T00:00:00Z",
                             "subject": f"保留 {pre}", "task": pre, "choice": "保留",
                             "object_digest": "", "reason": "保留固定前置"},
            "reason": "保留固定前置"}])
        r = p.wf("run", "terminate", "--run", rid, "--plan", plan_rel, expect=None)
        self.assertNotEqual(r.code, "WF_ACTION_INCOMPLETE",
                            f"keep 不归档固定前置，不应被异常归档守卫拒绝：{r.text()[:600]}")
        self.assertEqual(r.code, "WF_OK", r.text()[:600])
        self.assertEqual(_task(p, pre).get("status"), "not_started")

    def test_legacy_relation_missing_dead_prereq_status_no_loop(self):
        p = self._project("legacy-dead-prereq")
        pre = S._u_new_started(p, "前置模块", ["src/pre.py"])
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", pre)
        cmd, _draft, rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        self._archive_abnormal_fixture(p, pre)
        # 模拟旧版 relation-missing 意图（去掉固定关系与前态）
        directory = S._u_task_directory(p, t)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        for container in (record.get("pending_operation"), record):
            action = (container or {}).get("action") if isinstance(container, dict) else None
            inputs = (action or {}).get("inputs") if isinstance(action, dict) else None
            if isinstance(inputs, dict):
                inputs.pop("relation", None)
                inputs.pop("prior_state", None)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        view = p.wf("status", "--task", t)
        proj = (view.facts.get("task") or {}).get("pending_operation") or {}
        self.assertIn(pre, [item.get("task") for item in proj.get("dead_prerequisites") or []])
        self.assertIn("inspect", view.next or "")
        self.assertIn("固定前置", view.next or "")
        self.assertNotIn("--preview --decision", view.next or "")
        pr = p.wf("task-replace", "--task", t, "--decision", rel, "--preview", expect=None)
        self.assertEqual(pr.code, "WF_SEMANTIC_DECISION", pr.text()[:500])

    def test_legacy_s_only_prereq_abandon_blocked(self):
        p = self._project("legacy-s-only-prereq")
        pre = S._u_new_started(p, "T 前置", ["src/pre.py"])
        t = self._started(p)
        p.wf("dep", "add", "--task", t, "--prereq", pre)
        cmd, _draft, _rel, _pr = self._preview(p, t, "t.json")
        self._interrupt(p, cmd)
        sid = _task(p, t)["successor_id"]
        s_only = S._u_new_started(p, "S 专属前置", ["src/s_only.py"])
        # 模拟旧版本期间对 S 的额外固定前置（公开 dep 现在会被守卫拒绝）
        self._set_prereqs_fixture(p, sid, list(_task(p, sid)["prerequisites"]) + [s_only])
        directory = S._u_task_directory(p, t)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        for container in (record.get("pending_operation"), record):
            action = (container or {}).get("action") if isinstance(container, dict) else None
            inputs = (action or {}).get("inputs") if isinstance(action, dict) else None
            if isinstance(inputs, dict):
                inputs.pop("relation", None)
                inputs.pop("prior_state", None)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        rel_ab = f".wf/.runtime/drafts/{s_only}/abandon.json"
        p.wf("task-abandon", "--task", s_only, "--draft", "--out", rel_ab)
        p.fill_draft(rel_ab, "放弃 S 专属前置")
        before = _snap(p)
        r = p.wf("task-abandon", "--task", s_only, "--decision", rel_ab, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:600])
        self.assertIn(t, r.next or "")
        self.assertEqual(_snap(p), before, "legacy S 专属固定前置放弃拒绝必须零副作用")

    # ------------------------------------------------------------ 升级生命周期
    def _old_project(self, root):
        src = Path(root, "old")
        def git(*args):
            return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()
        git("clone", "--quiet", "--no-hardlinks", "--no-checkout", str(REPO), str(src))
        git("-C", str(src), "switch", "--detach", OLD)
        ref = "wf-v0.0.96"
        if not git("-C", str(src), "tag", "--list", ref):
            git("-C", str(src), "tag", ref, OLD)
        current = H.RELEASE_ROOT
        H.RELEASE_ROOT = str(src / "docs/workflows/wf-release")
        try:
            return S._bootstrap_ready_project(H.Environment(root=root, deploy="release"), "sample")
        finally:
            H.RELEASE_ROOT = current

    def _upgrade_preview(self, p, source, ref):
        install = os.path.join(source, "install.py")
        base = [sys.executable, install, "--target", p.root, "--source", source,
                "--release-ref", ref, "--upgrade", "--json"]
        return p.run_tool(base)

    def test_upgrade_capable_target_allows_legacy_pending_plan(self):
        with tempfile.TemporaryDirectory(prefix="wf-tr-old-") as root:
            p = self._old_project(root)
            t = self._started(p)
            cmd, _d, _r, _pr = self._preview(p, t, "old.json")
            self._interrupt(p, cmd)
            p.wf("task-pause", "--task", t, "--reason", "准备升级")
            sid = _task(p, t)["successor_id"]
            # 目标发行声明了 legacy_replace_takeover：允许安装，由运行时接管
            H.upgrade_project(p, "dev")
            view = p.wf("status", "--task", t)
            proj = (view.facts.get("task") or {}).get("pending_operation") or {}
            self.assertEqual(proj.get("successor"), sid)
            self.assertEqual(p.wf("status", "--task", t).code, "WF_OK")

    def test_real_096_published_before_successor_pointer_takeover(self):
        with tempfile.TemporaryDirectory(prefix="wf-tr-before-pointer-") as root:
            p = self._old_project(root)
            t = self._started(p)
            dep = S._u_new_started(p, "下游任务", ["README.md"])
            p.wf("dep", "add", "--task", dep, "--prereq", t)
            cmd, _d, _r, _pr = self._preview(p, t, "old.json")
            lib = Path(p.root, ".wf/lib/wflib/tasks.py")
            raw = lib.read_text()
            anchor = ('        task["successor_id"] = successor_id\n'
                      '        task = dict(task, action=action)')
            at = raw.index(anchor, raw.index("def cmd_task_replace("))
            lib.write_text(raw[:at] + '        __import__("os")._exit(97)\n' + raw[at:])
            try:
                r = p.wf(*cmd, expect=None)
                self.assertEqual(r.returncode, 97)
            finally:
                lib.write_text(raw)
            rec = _task(p, t)
            sid = _task(p, dep)["prerequisites"][0]
            self.assertIsNone(rec.get("successor_id"))
            self.assertEqual(_task(p, dep)["prerequisites"], [sid])
            self.assertEqual(p.wf("task-pause", "--task", t, "--reason", "准备升级").code, "WF_OK")
            H.upgrade_project(p, "dev")
            view = p.wf("status", "--task", t)
            proj = (view.facts.get("task") or {}).get("pending_operation") or {}
            self.assertEqual(proj.get("successor"), sid)
            self.assertIn("inspect", view.next or "")
            r_start = p.wf("task-start", "--task", sid, expect=None)
            self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
            self.assertEqual(r_start.next, f"status --task {t}")
            self.assertEqual(p.wf("status", "--task", t).code, "WF_OK")
            before_dep = _snap(p)
            r_dep = p.wf("dep", "rm", "--task", dep, "--prereq", sid, expect=None)
            self.assertEqual(r_dep.code, "WF_ACTION_INCOMPLETE", r_dep.text()[:800])
            self.assertEqual(r_dep.next, f"status --task {t}")
            self.assertEqual(_task(p, dep)["prerequisites"], [sid],
                             "旧版已重连的 D→S 边必须被占用守卫保护")
            self.assertEqual(_snap(p), before_dep)
            seed = S._replace_decision(p, t, name="takeover-seed.json", touch_paths=[FILE])
            pr = p.wf("task-replace", "--task", t, "--decision", seed, "--preview")
            draft = dict(pr.fact("decision_draft") or {})
            self.assertTrue(draft.get("legacy_takeover"), draft)
            draft.update(source="human:tester", reason="按 S 继承来源接管")
            draft["disposition"] = S._v_disposition(pr)
            S._write_json(p, seed, [draft])
            done = p.wf("task-replace", "--task", t, "--decision", seed)
            self.assertEqual(done.fact("successor"), sid)
            self.assertEqual(_task(p, t).get("terminal"), "abnormal")
            self.assertEqual(_task(p, dep)["prerequisites"], [sid],
                             "接管后不得丢失已重连下游")
            S._tr_s_prd(p, sid, [FILE])
            H.approve(p, sid)
            self.assertEqual(p.wf("task-start", "--task", sid).code, "WF_OK")

    def test_legacy_landed_takeover_returns_inspect_not_crash(self):
        with tempfile.TemporaryDirectory(prefix="wf-tr-landed-") as root:
            p = self._old_project(root)
            t = self._started(p)
            cmd, _d, _r, _pr = self._preview(p, t, "old.json")
            lib = Path(p.root, ".wf/lib/wflib/tasks.py")
            raw = lib.read_text()
            anchor = '        task = _reload_after_git(ctx, task_id, path, task.get("revision"))'
            fn = raw.index("def _apply_abandon(")
            at = raw.index(anchor, fn)
            lib.write_text(raw[:at] + '        __import__("os")._exit(98)\n' + raw[at:])
            try:
                r = p.wf(*cmd, expect=None)
                self.assertEqual(r.returncode, 98)
            finally:
                lib.write_text(raw)
            self.assertEqual(p.git("show", f"HEAD:{FILE}").stdout, V_A)
            self.assertNotEqual(_task(p, t).get("status"), "archived")
            p.wf("task-pause", "--task", t, "--reason", "准备升级")
            H.upgrade_project(p, "dev")
            seed = S._replace_decision(p, t, name="takeover-seed.json", touch_paths=[FILE])
            before = _snap(p)
            pr = p.wf("task-replace", "--task", t, "--decision", seed, "--preview", expect=None)
            self.assertEqual(pr.code, "WF_ACTION_INCOMPLETE", pr.text()[:800])
            self.assertEqual(pr.fact("landing_state"), "landed")
            self.assertEqual(pr.next, f"status --task {t}")
            self.assertEqual(p.wf("status", "--task", t).code, "WF_OK")
            self.assertEqual(_snap(p), before, "已落地旧计划接管预览拒绝必须零副作用")

    def test_real_096_pause_covered_action_only_upgrade_and_takeover(self):
        with tempfile.TemporaryDirectory(prefix="wf-tr-action-published-") as root:
            p = self._old_project(root)
            t = self._started(p)
            dep = S._u_new_started(p, "下游任务", ["README.md"])
            p.wf("dep", "add", "--task", dep, "--prereq", t)
            cmd, _d, _r, _pr = self._preview(p, t, "old.json")
            lib = Path(p.root, ".wf/lib/wflib/tasks.py")
            raw = lib.read_text()
            start_fn = raw.index("def cmd_task_replace(")
            anchor = ("            payload, replace_lock = _apply_abandon(ctx, task_id, task, path, "
                      "list(decisions),")
            at = raw.index(anchor, start_fn)
            lib.write_text(raw[:at] + '            __import__("os")._exit(99)\n' + raw[at:])
            try:
                r = p.wf(*cmd, expect=None)
                self.assertEqual(r.returncode, 99)
            finally:
                lib.write_text(raw)
            rec = _task(p, t)
            sid = rec["successor_id"]
            self.assertEqual(rec["action"]["kind"], "task.replace")
            self.assertFalse(rec.get("pending_operation"))
            self.assertEqual(_task(p, dep)["prerequisites"], [sid])
            # 旧版真实 task-pause 覆盖 action.kind，但 successor_id 与下游重连仍在
            self.assertEqual(p.wf("task-pause", "--task", t, "--reason", "准备升级").code, "WF_OK")
            rec = _task(p, t)
            self.assertEqual(rec["action"]["kind"], "task.pause")
            self.assertEqual(rec["successor_id"], sid)
            H.upgrade_project(p, "dev")
            view = p.wf("status", "--task", t)
            proj = (view.facts.get("task") or {}).get("pending_operation") or {}
            self.assertEqual(proj.get("successor"), sid)
            self.assertIn("inspect", view.next or "")
            r_start = p.wf("task-start", "--task", sid, expect=None)
            self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
            self.assertIn(t, r_start.next or "")
            seed = S._replace_decision(p, t, name="takeover-seed.json", touch_paths=[FILE])
            pr = p.wf("task-replace", "--task", t, "--decision", seed, "--preview")
            draft = dict(pr.fact("decision_draft") or {})
            self.assertTrue(draft.get("legacy_takeover"), draft)
            draft.update(source="human:tester", reason="人确认接管旧版已发布替换")
            draft["disposition"] = S._v_disposition(pr)
            S._write_json(p, seed, [draft])
            done = p.wf("task-replace", "--task", t, "--decision", seed)
            self.assertEqual(done.fact("successor"), sid)
            self.assertEqual(_task(p, t).get("terminal"), "abnormal")
            self.assertTrue(_task(p, t).get("legacy_pending_operation"))
            # 接管后继任者可独立批准并开工
            S._tr_s_prd(p, sid, [FILE])
            H.approve(p, sid)
            self.assertEqual(p.wf("task-start", "--task", sid).code, "WF_OK")

    def test_legacy_takeover_after_upgrade(self):
        with tempfile.TemporaryDirectory(prefix="wf-tr-legacy-") as root:
            p = self._old_project(root)
            t = self._started(p)
            cmd, d, rel, _pr = self._preview(p, t, "old.json")
            self._interrupt(p, cmd)
            p.wf("task-pause", "--task", t, "--reason", "准备升级")
            sid = _task(p, t)["successor_id"]
            H.upgrade_project(p, "dev")
            # 状态不得再推荐必然失败的原样重入
            view = p.wf("status", "--task", t)
            self.assertNotIn(f"task-replace --task {t}`", view.next or "",
                             f"旧残缺意图不得形成 status→retry→status：{view.next}")
            r_start = p.wf("task-start", "--task", sid, expect=None)
            self.assertEqual(r_start.code, "WF_ACTION_INCOMPLETE", r_start.text()[:800])
            self.assertEqual(r_start.next, f"status --task {t}")
            self.assertEqual(p.wf("status", "--task", t).code, "WF_OK")
            # 用公开预览生成接管决定（基于当前可观察关系，不伪造 prior_state）
            seed = S._replace_decision(p, t, name="takeover-seed.json", touch_paths=[FILE])
            cmd_t = ("task-replace", "--task", t, "--decision", seed)
            pr = p.wf(*cmd_t, "--preview")
            self.assertIsNone(pr.fact("cancel_draft"),
                              "旧意图接管预览不得输出不可执行的撤回草稿")
            draft = dict(pr.fact("decision_draft") or {})
            self.assertTrue(draft.get("legacy_takeover"), f"接管预览必须显式标记：{draft}")
            draft.update(source="human:tester", reason="人确认按当前可观察关系接管")
            draft["disposition"] = S._v_disposition(pr)
            S._write_json(p, seed, [draft])
            done = p.wf(*cmd_t, expect=None)
            self.assertEqual(done.code, "WF_OK", f"已升级现场必须有可执行接管路径：{done.text()[:800]}")
            self.assertEqual(done.fact("successor"), sid)
            self.assertEqual(_task(p, t).get("terminal"), "abnormal")
            self.assertTrue(_task(p, t).get("legacy_pending_operation"),
                            "接管必须保留原始待办记录")
            self.assertEqual(_task(p, sid).get("attribution", {}).get("inherited", [])[0]
                             .get("source_task"), t)


if __name__ == "__main__":
    unittest.main()
