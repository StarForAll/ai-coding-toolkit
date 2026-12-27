"""task.replace 跨对象操作与恢复的作者侧持久回归（全部经公开 CLI，不依赖 /tmp 审查脚本）。

覆盖：
- replay95 九项保护（前置继承/重试单继任者/实例重试/终止计划同改/暂停与竞态/归档输入缺口）；
- replay96 七个业务场景（settled、instance-settled、preview-drift、late-prereq、cycle、successor、no-draft）；
- P1-3 未落地新决定重签闭环与已落地拒绝保护；
- §五 先提交后替换 vs 替换内 commit 的统一继承口径与 S 的 Check/归档体验；
- 中断期 dep 增删守卫、冲突图/冲突下游的「零写入拒绝 → 执行 exits → 恢复到完成」闭环；
- 受控返工 R 的 sequence_changes/游标/返工来源与实例暂停恢复；跨进程与草稿目录删除恢复；
  旧残缺意图缺固定关系快照时 fail-closed 且不猜测重建。
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / "tests"))
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wf_acceptance import harness as H, scenarios as S  # noqa: E402
from wflib import tasks as tasks_mod  # noqa: E402

V_CALC_A = "def add(a, b):\n    return a + b + 100\n"
V_CALC_B = "def add(a, b):\n    return a + b + 100  # formatted B\n"


def _deploy_mode():
    """默认源码 dev 部署；阶段 C 可用环境变量切到临时候选 release 安装复跑同一套测试。"""
    return os.environ.get("WF_TASK_REPLACE_TEST_DEPLOY") or "dev"


def _task(p, tid):
    return json.loads(S._u_record_bytes(p, tid))


def _ordinary(p, title):
    return p.wf("task-new", "--kind", "ordinary", "--title", title).fact("task_id")


def _graph(p):
    rows = {}
    for f in Path(p.root, ".wf/tasks").rglob("task.json"):
        doc = json.loads(f.read_bytes())
        if doc.get("kind") == "ordinary":
            rows[doc["id"]] = doc
    return rows


def _assert_dag(test, rows):
    graph = {k: list(v.get("prerequisites") or []) for k, v in rows.items()}
    visiting, done = set(), set()

    def walk(node):
        test.assertNotIn(node, visiting, f"dependency cycle at {node}: {graph.get(node)}")
        if node in done:
            return
        visiting.add(node)
        for nxt in graph.get(node, []):
            walk(nxt)
        visiting.discard(node)
        done.add(node)

    for node in list(graph):
        walk(node)


class TaskReplaceRecoveryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wf-tr-recovery-")
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    # ------------------------------------------------------------------ helpers
    def _project(self, name="p"):
        root = tempfile.mkdtemp(prefix=f"{name}-", dir=self.root)
        return S._bootstrap_ready_project(
            H.Environment(root=root, deploy=_deploy_mode()), "project")

    def _state(self, p):
        tasks_bytes = {}
        for base in (".wf/tasks", ".wf/workflow-runs"):
            for f in Path(p.root, base).rglob("*.json"):
                if base == ".wf/tasks" and f.name != "task.json":
                    continue
                tasks_bytes[str(f.relative_to(p.root))] = f.read_bytes()
        return {
            "head": p.git("rev-parse", "HEAD").stdout.strip(),
            "stage": p.git("ls-files", "--stage").stdout,
            "status": p.git("status", "--porcelain").stdout,
            "records": tasks_bytes,
            "calc": (Path(p.root, "src/calc.py").read_bytes()
                     if Path(p.root, "src/calc.py").exists() else None),
        }

    def _hook(self, p, body, guard_archive=False):
        hook = Path(p.root, ".git/hooks/pre-commit")
        guard = "git diff --cached --name-only | grep -q task.json || exit 0\n" if guard_archive else ""
        hook.write_text("#!/bin/sh\n" + guard + body + "\n", encoding="utf-8")
        hook.chmod(0o755)
        return hook

    def _replace(self, p, t, touch_paths=("src/calc.py",), name="replace.json",
                 disposition_actions=None, touch_override=None):
        seed_rel = S._replace_decision(p, t, name=name, touch_paths=touch_paths)
        cmd = ("task-replace", "--task", t, "--decision", seed_rel)
        pr = p.wf(*cmd, "--preview")
        d = pr.fact("decision_draft")
        d.update(source="human:tester", reason="换方案，继任者接手")
        d["disposition"] = S._v_disposition(pr, disposition_actions)
        if touch_override is not None:
            d["touch_paths"] = list(touch_override)
        S._write_json(p, seed_rel, [d])
        return cmd, pr, seed_rel

    def _s_prd(self, p, s, touch_paths=("src/calc.py",)):
        block = H.plan_block(
            list(touch_paths),
            [{"id": "a1", "statement": "目标达成且既有测试通过", "verification_ids": ["v1"]}],
            [{"id": "v1",
              "invocation": {"kind": "argv",
                             "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
              "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
        prd = H.prd("继任任务接手说明", "在 README 补说明并验证继承成果，不重复改写已提交代码。",
                    "\n".join(f"- `{item}`" for item in touch_paths),
                    "最小说明改动与核对。", "不改已由 T 提交的 calc 字节。", block)
        directory = S._u_task_directory(p, s)
        Path(p.root, directory, "prd.md").write_text(prd, encoding="utf-8")

    def _successor_ids(self, p, t):
        found = []
        for f in Path(p.root, ".wf/tasks").rglob("task.json"):
            obj = json.loads(f.read_text(encoding="utf-8"))
            if any(row.get("source_task") == t
                   for row in (obj.get("attribution") or {}).get("inherited", [])
                   if isinstance(row, dict)):
                found.append(obj["id"])
        return sorted(found)

    def _remove_prereq_fixture(self, p, task_id, prereq):
        """隔离夹具：直接制造“下游已失去固定边”的既有冲突态（公开 dep 已按新契约拒绝改写占用边）。"""
        directory = S._u_task_directory(p, task_id)
        path = Path(p.root, directory, "task.json")
        record = json.loads(path.read_bytes())
        record["prerequisites"] = [item for item in (record.get("prerequisites") or [])
                                   if item != prereq]
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")

    def _run_exits(self, p, exits):
        self.assertTrue(exits, "冲突出口必须非空")
        for cmd in exits:
            out = p.wf(*shlex.split(cmd), expect=None)
            self.assertEqual(out.code, "WF_OK",
                             f"出口命令 {cmd} 自身未执行成功：{out.text()[:500]}")

    # ============================================================ replay96 组
    def test_settled_replay_ordinary_and_instance_is_pure_read_only(self):
        for instance in (False, True):
            p = self._project(f"settled-{instance}")
            if instance:
                rid = S._create_instance(p)
                p.wf("run", "advance", "--run", rid)
                t = S._cursor_task_id(p, rid)
                S._instance_task_prd(p, t, "第一步：补说明注释", "在 src/calc.py 补说明注释")
                H.approve(p, t)
                p.wf("task-start", "--task", t)
                child = None
            else:
                t = S._u_new_started(p, "旧任务", ["src/calc.py"])
                child = _ordinary(p, "下游")
                p.wf("dep", "add", "--task", child, "--prereq", t)
            Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
            cmd, _pr, rel = self._replace(p, t)
            first = p.wf(*cmd)
            sid = first.fact("successor")
            self.assertTrue(sid)
            before = self._state(p)
            old = _task(p, t)
            self.assertEqual(old["terminal"], "abnormal")
            self.assertEqual(old["successor_id"], sid)
            record_rel = S._u_task_directory(p, t) + "/task.json"
            committed_t = json.loads(p.git("show", f"HEAD:{record_rel}").stdout)
            self.assertEqual(committed_t, old, "首次替换后 T 记录未原样入库")
            if child:
                self.assertEqual(_task(p, child)["prerequisites"], [sid])
            self.assertEqual(old["action"]["state"], "done")
            self.assertTrue(all(step["state"] == "done" for step in old["action"]["steps"]))
            target_ids = {item.get("id") for item in old["action"].get("targets", [])}
            self.assertIn(sid, target_ids)
            self.assertIn(t, target_ids)

            trace = []
            for args in (cmd[:3], cmd):
                res = p.wf(*args, expect=None)
                self.assertEqual(res.code, "WF_OK", res.text()[:400])
                self.assertIn(sid, res.next or "")
                now = self._state(p)
                self.assertEqual(now, before, "已结清替换重入产生了记录/Git/工作树变化")
                trace.append((_task(p, t)["revision"], now["head"]))
            self.assertEqual(len(set(trace)), 1, f"revision/HEAD 发生漂移：{trace}")

            if not instance:
                # S 已批准/开工后，重入 next 不得仍声称 S 未批准
                self._s_prd(p, sid)
                H.approve(p, sid)
                p.wf("task-start", "--task", sid)
                approved_view = self._state(p)
                res = p.wf(*cmd[:3])
                self.assertEqual(res.code, "WF_OK")
                self.assertNotIn("未批准", res.next or "")
                self.assertEqual(self._state(p), approved_view)

    def test_no_draft_and_draft_directory_removed_cross_process_resume(self):
        p = self._project("no-draft")
        t = S._u_new_started(p, "旧任务", ["src/calc.py"])
        child = _ordinary(p, "现有下游")
        p.wf("dep", "add", "--task", child, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t).get("successor_id")
        self.assertTrue(sid)
        # 不只删决定文件，直接删掉整个任务草稿目录，再跨进程仅凭 --task T 恢复
        import shutil
        shutil.rmtree(Path(p.root, f".wf/.runtime/drafts/{t}"))
        r = p.wf(*cmd[:3])
        self.assertEqual(r.code, "WF_OK")
        self.assertEqual(r.fact("successor"), sid)
        self.assertEqual(_task(p, t)["successor_id"], sid)
        self.assertEqual(_task(p, t)["terminal"], "abnormal")
        self.assertEqual(_task(p, child)["prerequisites"], [sid])
        self.assertEqual(p.git("show", "HEAD:src/calc.py").stdout, V_CALC_A)
        self.assertEqual(self._successor_ids(p, t), [sid])

    def test_preview_drift_downstream_and_prereq_zero_write_and_repreview(self):
        p = self._project("preview-drift")
        t = S._u_new_started(p, "旧任务", ["src/calc.py"])
        child = _ordinary(p, "现有下游")
        p.wf("dep", "add", "--task", child, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, pr, rel = self._replace(p, t)
        extra = _ordinary(p, "预览后追加的下游")
        self.assertNotIn(extra, pr.fact("downstream_to_repoint"))
        p.wf("dep", "add", "--task", extra, "--prereq", t)
        before = self._state(p)
        r = p.wf(*cmd, expect=None)
        self.assertEqual(r.code, "WF_PREVIEW_STALE", r.text()[:400])
        self.assertIn("--preview", r.next or "")
        self.assertEqual(self._state(p), before, "preview-drift 拒绝前后完整状态不一致")

        # 人重新预览确认包含 E 的新下游集合后可正常执行，两个下游都重连到同一 S
        d2 = p.wf(*cmd, "--preview").fact("decision_draft")
        d2.update(source="human:tester", reason="确认新下游也一起替换")
        d2["disposition"] = S._v_disposition(p.wf(*cmd, "--preview"))
        S._write_json(p, rel, [d2])
        done = p.wf(*cmd)
        sid2 = done.fact("successor")
        self.assertEqual(_task(p, child)["prerequisites"], [sid2])
        self.assertEqual(_task(p, extra)["prerequisites"], [sid2])

        # 预览后新增 T 的前置（尚未登记意图）：同样被预期前置快照核对拒绝
        p2 = self._project("preview-prereq-drift")
        t2 = S._u_new_started(p2, "旧任务2", ["src/calc.py"])
        Path(p2.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd2, _pr2, _rel2 = self._replace(p2, t2)
        pred = _ordinary(p2, "新前置")
        p2.wf("dep", "add", "--task", t2, "--prereq", pred)
        before2 = self._state(p2)
        r2 = p2.wf(*cmd2, expect=None)
        self.assertEqual(r2.code, "WF_PREVIEW_STALE", r2.text()[:400])
        self.assertEqual(self._state(p2), before2)

    def test_interrupted_double_failure_and_action_steps_postcondition_projection(self):
        p = self._project("double-fail")
        pred = _ordinary(p, "前置")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        down = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", t, "--prereq", pred)
        p.wf("dep", "add", "--task", down, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        base_head = p.git("rev-parse", "HEAD").stdout.strip()
        first_fail = p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        self.assertEqual(first_fail.fact("stage"), "abandon.changes")
        rec1 = _task(p, t)
        sid = rec1["successor_id"]
        self.assertTrue(sid)
        down_rev_after_first = _task(p, down)["revision"]
        # 第二次带同一决定失败：不新建 S，不空涨已重连下游的 revision
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        rec2 = _task(p, t)
        self.assertEqual(rec2["successor_id"], sid)
        self.assertEqual(self._successor_ids(p, t), [sid])
        self.assertEqual(_task(p, down)["revision"], down_rev_after_first,
                         "下游已是目标后像却仍被重复 save_task")
        self.assertEqual(p.git("rev-parse", "HEAD").stdout.strip(), base_head)

        # 中断期 action.steps 按真实后置投影，不再六步全 pending / next_step=preflight
        act = rec2.get("action") or {}
        self.assertEqual(act.get("kind"), "task.replace")
        self.assertEqual((act.get("inputs") or {}).get("successor"), sid)
        pending_op = rec2.get("pending_operation") or {}
        self.assertEqual(pending_op.get("operation"), "task.replace")
        po_inputs = ((pending_op.get("action") or {}).get("inputs")) or {}
        self.assertEqual(po_inputs, act.get("inputs"), "task.action 与 pending_operation 意图不一致")
        self.assertIsInstance(act["inputs"].get("relation"), dict)
        self.assertIn("decisions", po_inputs)
        steps = {item["id"]: item["state"] for item in act.get("steps", [])}
        self.assertEqual(steps.get("preflight"), "done")
        self.assertEqual(steps.get("create_successor"), "done")
        self.assertEqual(steps.get("reconnect_downstream"), "done")
        self.assertEqual(steps.get("abandon_task"), "pending")
        self.assertNotEqual(act.get("next_step"), "preflight")
        target_ids = {item.get("id") for item in act.get("targets", [])}
        self.assertTrue({t, sid, down}.issubset(target_ids), f"targets 未覆盖关联对象：{target_ids}")
        pending_plan = pending_op.get("plan") or {}
        self.assertIn("segments", pending_plan)
        changes_seg = pending_plan["segments"]["changes"]
        self.assertIn("src/calc.py", changes_seg.get("expected_ids", {}))

        # 无关任务之间的关系边正常增删不受中断替换影响
        u1, u2 = _ordinary(p, "无关U"), _ordinary(p, "无关V")
        self.assertEqual(p.wf("dep", "add", "--task", u1, "--prereq", u2).code, "WF_OK")
        self.assertEqual(p.wf("dep", "rm", "--task", u1, "--prereq", u2).code, "WF_OK")

        again = p.wf(*cmd[:3])
        self.assertEqual(again.code, "WF_OK")
        self.assertEqual(again.fact("successor"), sid)
        self.assertEqual(_task(p, down)["prerequisites"], [sid])
        self.assertEqual(_task(p, sid)["prerequisites"], [pred])

    # ============================================================ 守卫与冲突闭环
    def test_dep_guards_and_exit_commands_are_executable(self):
        p = self._project("dep-guard")
        pred = _ordinary(p, "原前置")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        down = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", t, "--prereq", pred)
        p.wf("dep", "add", "--task", down, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        extra = _ordinary(p, "中断后任务")

        forbidden = [
            ("dep", "add", "--task", t, "--prereq", extra),        # 给 T 新增前置
            ("dep", "add", "--task", extra, "--prereq", t),        # 给 T 新增下游认领
            ("dep", "add", "--task", sid, "--prereq", extra),      # 给 S 新增非固定前置
            ("dep", "rm", "--task", sid, "--prereq", pred),        # 删 S 固定继承前置
        ]
        for args in forbidden:
            before = self._state(p)
            r = p.wf(*args, expect=None)
            self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", f"{args} -> {r.code}")
            self.assertNotEqual(r.returncode, 0)
            self.assertNotEqual(r.payload.get("tier"), "pass")
            self.assertEqual(r.next, f"task-replace --task {t}")
            self.assertIn(f"task-replace --task {t}", r.fact("exits") or [])
            self.assertEqual(self._state(p), before, f"被拒的 {args} 产生了副作用")

        # 已存在边的幂等 dep add 不制造变化且照常放行
        idem = p.wf("dep", "add", "--task", sid, "--prereq", pred)
        self.assertEqual(idem.code, "WF_OK")
        # exits 里的命令逐条真实执行可完成恢复
        conflict_err = p.wf("dep", "add", "--task", extra, "--prereq", t, expect=None)
        self._run_exits(p, conflict_err.fact("exits"))
        self.assertEqual(_task(p, t)["terminal"], "abnormal")
        self.assertEqual(_task(p, sid)["prerequisites"], [pred])
        self.assertEqual(_task(p, down)["prerequisites"], [sid])
        _assert_dag(self, _graph(p))

    def test_downstream_conflict_zero_write_then_execute_exits_to_completion(self):
        p = self._project("downstream-conflict")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        child = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", child, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        # 下游已重连 S；第三方通过公开 dep rm 移除了 S 这条边，形成非前像非后像的冲突
        self._remove_prereq_fixture(p, child, sid)
        self.assertEqual(_task(p, child)["prerequisites"], [])
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, expect=None)
        self.assertEqual(r.code, "WF_SEMANTIC_DECISION")
        self.assertIsNotNone(r.next)
        self.assertEqual(self._state(p), before, "冲突拒绝必须在任何写入之前")
        conflicts = r.fact("conflicting_downstream") or []
        self.assertEqual([item["task"] for item in conflicts], [child])
        self._run_exits(p, r.fact("exits"))
        self.assertEqual(_task(p, child)["prerequisites"], [sid])
        self.assertEqual(_task(p, t)["status"], "archived")
        _assert_dag(self, _graph(p))
        after = self._state(p)
        self.assertEqual(p.wf("task-replace", "--task", t).code, "WF_OK")
        self.assertEqual(self._state(p), after)

    def test_preexisting_candidate_cycle_exits_resolve_with_public_dep_rm(self):
        p = self._project("cycle-conflict")
        pred = _ordinary(p, "固定前置")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        down = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", t, "--prereq", pred)
        p.wf("dep", "add", "--task", down, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        e = _ordinary(p, "环冲突 E")
        p.wf("dep", "add", "--task", e, "--prereq", sid)
        # 公开 dep add 已阻止直接造环；在一次性测试项目里布置「存量异常图 S↔E」
        # 检验恢复入口的全图无环防御与出口自洽（S 同时保留固定前置 pred）。
        s_dir = S._u_task_directory(p, sid)
        s_rec = _task(p, sid)
        S._write_json(p, f"{s_dir}/task.json", dict(s_rec, prerequisites=[pred, e]))
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, expect=None)
        self.assertIn(r.code, ("WF_DEPENDENCY_UNMET", "WF_SEMANTIC_DECISION",
                               "WF_ACTION_INCOMPLETE", "WF_PREVIEW_STALE"))
        self.assertEqual(self._state(p), before, "成环候选拒绝不得写入任何记录")
        self.assertTrue(r.fact("cycle"), f"未报告具体 cycle：{r.facts}")
        exits = r.fact("exits") or []
        expected_rm = f"dep rm --task {sid} --prereq {e}"
        self.assertIn(expected_rm, exits)
        self.assertNotIn(f"dep rm --task {sid} --prereq {pred}", exits)
        # next 与 exits 里的 dep 命令本身都能被公开 CLI 接受并执行
        self.assertEqual(r.next, exits[0])
        self._run_exits(p, exits)
        self.assertEqual(_task(p, t)["terminal"], "abnormal")
        self.assertEqual(_task(p, sid)["prerequisites"], [pred])
        self.assertEqual(_task(p, down)["prerequisites"], [sid])
        _assert_dag(self, _graph(p))

    def test_successor_progress_guard_only_until_business_landed(self):
        p = self._project("successor-guard")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]

        # S 的 PRD 起草、只读 status/gate、只读草稿骨架均不被冻结
        self._s_prd(p, sid)
        self.assertEqual(p.wf("status", "--task", sid).code, "WF_OK")
        gate = p.wf("gate", "--task", sid, "--due", "before_execute", expect=None)
        self.assertIsNone((gate.facts or {}).get("blocking_source_task"))
        draft_rel = f".wf/.runtime/drafts/{sid}/appr.json"
        draft = p.wf("task-approve", "--task", sid, "--draft", "--out", draft_rel, expect=None)
        self.assertEqual(draft.code, "WF_OK")
        p.fill_draft(draft_rel, "批准")

        for args in (
            ("task-approve", "--task", sid, "--from-draft", draft_rel,
             "--quote", "批准", "--source", "human:tester"),
            ("task-start", "--task", sid),
        ):
            before = self._state(p)
            r = p.wf(*args, expect=None)
            self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", f"{args} -> {r.code}")
            self.assertNotEqual(r.returncode, 0)
            self.assertNotEqual(r.payload.get("tier"), "pass")
            self.assertEqual(r.fact("blocking_source_task"), t)
            self.assertEqual(r.next, f"task-replace --task {t}")
            self.assertIn(f"task-replace --task {t}", r.fact("exits") or [])
            self.assertEqual(self._state(p), before)

        # S 不得在 T 业务未落地时归档；恢复 T 后守卫解除，S 可正常批准开工
        r_resume = p.wf(*cmd[:3], expect=None)
        self.assertEqual(r_resume.code, "WF_OK")
        self.assertNotEqual(_task(p, sid).get("terminal"), "normal")
        self.assertEqual(_task(p, t)["status"], "archived")
        self._s_prd(p, sid)
        H.approve(p, sid)
        started = p.wf("task-start", "--task", sid, expect=None)
        self.assertEqual(started.code, "WF_OK", started.text()[:500])

    def test_record_pending_allows_successor_archive_then_late_record_resume(self):
        for instance in (False, True):
            p = self._project(f"record-pending-{instance}")
            base = p.git("rev-parse", "HEAD").stdout.strip()
            if instance:
                rid = S._create_instance(p)
                p.wf("run", "advance", "--run", rid)
                t = S._cursor_task_id(p, rid)
                S._instance_task_prd(p, t, "第一步", "在 src/calc.py 补注释")
                H.approve(p, t)
                p.wf("task-start", "--task", t)
            else:
                t = S._u_new_started(p, "原任务", ["src/calc.py"])
            t_calc = "def add(a, b):\n    return a + b  # T task change\n"
            Path(p.root, "src/calc.py").write_text(t_calc, encoding="utf-8")
            cmd, _pr, rel = self._replace(p, t)
            hook = S._record_commit_hook(p)
            try:
                failed = p.wf(*cmd, expect="WF_PERSISTENCE_FAILED",
                              allow=("WF_PERSISTENCE_FAILED",))
                self.assertEqual(failed.fact("stage"), "abandon.record")
            finally:
                os.remove(hook)
            sid = _task(p, t)["successor_id"]
            old_record = S._archived_record_rel(p, t)
            self.assertIsNone(S._head_text(p, f"{old_record}/task.json"))
            self.assertEqual(_task(p, t)["status"], "archived")

            # T 仅剩记录组未闭合：S 正常走完整生命周期并归档，游标随后也离开 S
            if instance:
                S._instance_task_flow(
                    p, sid, "第一步（继任）：补说明注释", "在 src/calc.py 补说明注释",
                    write=lambda: Path(p.root, "src/calc.py").write_text(S.CALC_TOUCHED, encoding="utf-8"))
                p.wf("run", "advance", "--run", rid)
            else:
                self._s_prd(p, sid, touch_paths=("src/calc.py", "README.md"))
                H.approve(p, sid)
                p.wf("task-start", "--task", sid)
                Path(p.root, "README.md").write_text(
                    Path(p.root, "README.md").read_text(encoding="utf-8") + "\nsuccessor note\n",
                    encoding="utf-8")
                p.wf("task-check", "--task", sid, "--self-review", "说明已补，测试通过")
                archived = H.archive(p, sid)
                self.assertEqual(archived.fact("terminal"), "normal")
            self.assertEqual(_task(p, sid)["terminal"], "normal")

            # S 已归档、游标已离开 S：仅凭 --task T 重入仍能完成 T 的记录组提交
            Path(p.root, rel).unlink(missing_ok=True)
            head_before_resume = p.git("rev-parse", "HEAD").stdout.strip()
            resumed = p.wf("task-replace", "--task", t)
            self.assertEqual(resumed.code, "WF_OK")
            self.assertEqual(resumed.fact("terminal"), "abnormal")
            self.assertIsNotNone(S._head_text(p, f"{old_record}/task.json"))
            self.assertEqual(S._porcelain(p, old_record), [])
            self.assertEqual(p.wf("status").facts.get("pending_records"), [])
            head_after_resume = p.git("rev-parse", "HEAD").stdout.strip()
            self.assertNotEqual(head_before_resume, head_after_resume)
            # 这次恢复提交只补记录组，绝不产生新的业务文件提交或重复 T 的业务提交
            resumed_paths = p.git("diff", "--name-only", head_before_resume, head_after_resume).stdout.splitlines()
            self.assertTrue(resumed_paths and all(item.startswith(".wf/tasks/") for item in resumed_paths),
                            f"记录组恢复混入业务提交路径：{resumed_paths}")
            abandon_business_commits = [
                item for item in S._commits_since(p, base)
                if item.get("subject", "").startswith(f"wf: abandon {t}") and "src/calc.py" in item["paths"]
            ]
            self.assertEqual(len(abandon_business_commits), 1, f"T 业务提交被重复：{abandon_business_commits}")

            settled_before = self._state(p)
            self.assertEqual(p.wf("task-replace", "--task", t).code, "WF_OK")
            self.assertEqual(self._state(p), settled_before)

    def test_candidate_cycle_public_closure_with_both_t_and_s_conflict(self):
        # 额外覆盖下游同时含 T 与 S 的非幂等冲突分支（fixture 布置）→ 公开 dep rm 出口恢复
        p = self._project("both-ts-conflict")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        child = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", child, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        # 构造下游同时引用 T 与 S 的歧义态（公开 dep add --prereq T 已被守卫拒绝）
        c_dir = S._u_task_directory(p, child)
        S._write_json(p, f"{c_dir}/task.json",
                      dict(_task(p, child), prerequisites=[t, sid]))
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, expect=None)
        self.assertEqual(r.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(self._state(p), before)
        self._run_exits(p, r.fact("exits"))
        self.assertEqual(_task(p, child)["prerequisites"], [sid])
        self.assertEqual(_task(p, t)["status"], "archived")

    # ============================================================ P1-3 与 §五
    def test_p13_hook_rewrite_new_decision_re_sign_closure(self):
        p = self._project("p13-resign")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, rel_a = self._replace(p, t)
        # hook 把 A 格式化为 B 并拒绝提交
        hook = self._hook(p, "printf '%s' 'def add(a, b):\n    return a + b + 100  # formatted B\n' > src/calc.py\nexit 1")
        r1 = p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        self.assertEqual(r1.fact("stage"), "abandon.changes")
        hook.unlink()
        head_after_fail = p.git("rev-parse", "HEAD").stdout.strip()
        self.assertIn("formatted B", Path(p.root, "src/calc.py").read_text(encoding="utf-8"))
        fixed_sid = _task(p, t)["successor_id"]

        # 旧决定重试被拒且零多余提交
        r_old = p.wf(*cmd, expect=None)
        self.assertNotEqual(r_old.code, "WF_OK")
        self.assertEqual(p.git("rev-parse", "HEAD").stdout.strip(), head_after_fail)

        # 用全新种子决定文件重新 --preview（不带旧 preview 的 successor_id），
        # 正式带新决定执行仍必须沿用固定 S id，不另建第二个 S。
        fresh_seed = S._replace_decision(p, t, name="replace-b-seed.json")
        pr_b = p.wf("task-replace", "--task", t, "--decision", fresh_seed, "--preview")
        self.assertIn("src/calc.py", pr_b.fact("inherited_paths"))
        d_b = pr_b.fact("decision_draft")
        d_b.update(source="human:tester", reason="人确认采用格式化后的 B 内容")
        d_b["disposition"] = S._v_disposition(pr_b)
        rel_b = f".wf/.runtime/drafts/{t}/replace-b.json"
        S._write_json(p, rel_b, [d_b])
        r2 = p.wf("task-replace", "--task", t, "--decision", rel_b, expect=None)
        self.assertEqual(r2.code, "WF_OK", r2.text()[:800])
        self.assertEqual(r2.fact("successor"), fixed_sid)
        self.assertEqual(p.git("show", "HEAD:src/calc.py").stdout, V_CALC_B)
        self.assertEqual(_task(p, t)["status"], "archived")
        self.assertEqual(_task(p, t)["terminal"], "abnormal")
        self.assertEqual(_task(p, fixed_sid)["attribution"]["inherited"][0]["paths"], ["src/calc.py"])
        self.assertEqual(self._successor_ids(p, t), [fixed_sid])
        _assert_dag(self, _graph(p))

        settled_before = self._state(p)
        self.assertEqual(p.wf("task-replace", "--task", t).code, "WF_OK")
        self.assertEqual(p.wf("task-replace", "--task", t, "--decision", rel_b).code, "WF_OK")
        self.assertEqual(self._state(p), settled_before)

    def test_inherited_parity_between_precommit_and_replace_commit(self):
        # 路径 A：先提交带 T 标记的业务路径，再替换
        p_a = self._project("inherit-a")
        t_a = S._u_new_started(p_a, "路径A", ["src/calc.py"])
        Path(p_a.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        p_a.git("add", "src/calc.py")
        p_a.git("commit", "-qm", f"wf: pre-deliver\n\nwf-task: {t_a}")
        pr_a = p_a.wf("task-replace", "--task", t_a, "--decision",
                      S._replace_decision(p_a, t_a, touch_paths=("README.md",)), "--preview")

        # 路径 B：同一业务路径在替换 disposition 中以 commit 去向提交
        p_b = self._project("inherit-b")
        t_b = S._u_new_started(p_b, "路径B", ["src/calc.py"])
        calc_b = "def add(a, b):\n    return a + b  # inherited correct implementation\n"
        Path(p_b.root, "src/calc.py").write_text(calc_b, encoding="utf-8")
        cmd_b, pr_b, rel_b = self._replace(p_b, t_b, touch_paths=("README.md",),
                                           touch_override=["README.md"])
        self.assertEqual(pr_a.fact("inherited_paths"), ["src/calc.py"])
        self.assertEqual(pr_b.fact("inherited_paths"), pr_a.fact("inherited_paths"))
        self.assertEqual(pr_b.fact("uncovered_by_touch_paths"), ["src/calc.py"])

        # 正式入口以确认 disposition 重算 inherited：两条路径在 touch_paths 未覆盖时同样拒绝且零写入
        narrow_b = p_b.wf(*cmd_b, expect=None)
        self.assertEqual(narrow_b.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(narrow_b.fact("uncovered"), ["src/calc.py"])
        narrow_a_rel = S._replace_decision(p_a, t_a, name="narrow-a.json",
                                           touch_paths=("README.md",))
        narrow_a_cmd = ("task-replace", "--task", t_a, "--decision", narrow_a_rel)
        narrow_preview = p_a.wf(*narrow_a_cmd, "--preview")
        narrow_draft = dict(narrow_preview.fact("decision_draft") or {})
        narrow_draft.update(source="human:tester", reason="窄触碰面未覆盖继承路径")
        narrow_draft["disposition"] = S._v_disposition(narrow_preview)
        narrow_draft["touch_paths"] = ["README.md"]
        S._write_json(p_a, narrow_a_rel, [narrow_draft])
        narrow_a = p_a.wf(*narrow_a_cmd, expect=None)
        self.assertEqual(narrow_a.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(narrow_a.fact("uncovered"), ["src/calc.py"])

        # 路径 A 覆盖后正式执行：S 继承 src/calc.py（干净树无 disposition 亦合法）
        wide_a_rel = S._replace_decision(p_a, t_a, name="wide-a.json",
                                         touch_paths=("src/calc.py", "README.md"))
        pr_a_wide = p_a.wf("task-replace", "--task", t_a, "--decision", wide_a_rel, "--preview")
        d_a = pr_a_wide.fact("decision_draft")
        d_a.update(source="human:tester", reason="覆盖继承路径", touch_paths=["src/calc.py", "README.md"])
        d_a.pop("disposition", None)
        S._write_json(p_a, wide_a_rel, [d_a])
        done_a = p_a.wf("task-replace", "--task", t_a, "--decision", wide_a_rel)
        s_a = done_a.fact("successor")
        self.assertIn("src/calc.py", _task(p_a, s_a)["attribution"]["inherited"][0]["paths"])
        self.assertTrue(_task(p_a, s_a)["attribution"]["inherited"][0]["commits"])

        # 路径 B 覆盖后正式执行：commit 进 T 名下的 src/calc.py 同样进入 S 继承，
        # 且 S 只实现 README 新工作即可正常 Check 和归档（不重改已由 T 提交的 calc）。
        d_b = pr_b.fact("decision_draft")
        d_b.update(source="human:tester", reason="覆盖后替换", touch_paths=["src/calc.py", "README.md"])
        d_b["disposition"] = S._v_disposition(pr_b)
        S._write_json(p_b, rel_b, [d_b])
        done_b = p_b.wf("task-replace", "--task", t_b, "--decision", rel_b)
        s_b = done_b.fact("successor")
        self.assertIn("src/calc.py", done_b.fact("inherited"))
        self.assertIn("src/calc.py", _task(p_b, s_b)["attribution"]["inherited"][0]["paths"])
        self._s_prd(p_b, s_b, touch_paths=("src/calc.py", "README.md"))
        H.approve(p_b, s_b)
        p_b.wf("task-start", "--task", s_b)
        Path(p_b.root, "README.md").write_text(
            Path(p_b.root, "README.md").read_text(encoding="utf-8") + "\nadd sums integers.\n",
            encoding="utf-8")
        checked = p_b.wf("task-check", "--task", s_b, "--self-review", "README 说明与继承实现一致")
        self.assertEqual(checked.code, "WF_OK")
        archived = H.archive(p_b, s_b)
        self.assertEqual(archived.fact("terminal"), "normal")
        self.assertEqual(p_b.git("show", "HEAD:src/calc.py").stdout, calc_b)

    # ============================================================ 实例 / 返工 / replay95 保护
    def test_instance_rework_replace_sequence_mapping_and_pause_resume(self):
        p = self._project("rework-replace")
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        orig = S._cursor_task_id(p, rid)
        S._instance_task_prd(p, orig, "第一步", "在 src/calc.py 补注释")
        H.approve(p, orig)
        p.wf("task-start", "--task", orig)
        rrel = f".wf/.runtime/drafts/{orig}/rework.json"
        p.wf("task-rework", "--task", orig, "--draft", "--out", rrel)
        p.fill_draft(rrel, "实现需要返工")
        rw = p.wf("task-rework", "--task", orig, "--decision", rrel)
        rework = rw.fact("rework") or rw.fact("rework_id")
        S._instance_task_prd(p, rework, "返工修正", "修正实现")
        H.approve(p, rework)
        p.wf("task-start", "--task", rework)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, rework)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        successor = _task(p, rework)["successor_id"]

        # 中断期实例暂停：重入拒绝且不改变 R 状态；run resume 后无草稿恢复成功
        p.wf("run", "pause", "--run", rid, "--reason", "中断期暂停")
        before_paused = self._state(p)
        blocked = p.wf("task-replace", "--task", rework, expect=None)
        self.assertEqual(blocked.code, "WF_ACTION_INCOMPLETE")
        self.assertIn("run resume", blocked.next or "")
        self.assertEqual(self._state(p), before_paused)
        p.wf("run", "resume", "--run", rid)
        Path(p.root, cmd[-1]).unlink(missing_ok=True)
        done = p.wf("task-replace", "--task", rework)
        self.assertEqual(done.code, "WF_OK")
        run_doc = S._read_json(p, f".wf/workflow-runs/{rid}.json")
        self.assertEqual((run_doc.get("cursor") or {}).get("task_id"), successor)
        seq = [item for item in run_doc.get("sequence_changes", []) if isinstance(item, dict)]
        entry = next(item for item in seq if item.get("task_id") == successor)
        self.assertIn(rework, entry.get("superseded_ids") or [])
        self.assertFalse(any(item.get("task_id") == rework for item in seq))
        self.assertEqual(_task(p, successor)["rework_of"], orig)
        self.assertEqual(_task(p, rework)["terminal"], "abnormal")

        settled_before = self._state(p)
        self.assertEqual(p.wf("task-replace", "--task", rework).code, "WF_OK")
        run_after = S._read_json(p, f".wf/workflow-runs/{rid}.json")
        self.assertEqual(run_after, run_doc, "结清重入修改了实例 sequence_changes/superseded_ids")
        self.assertEqual(self._state(p), settled_before)

    def test_r95_prerequisite_inheritance_downstream_and_successor_unmet_prereq(self):
        p = self._project("r95-inherit")
        Path(p.root, "src/calc.py").write_text(S.CALC_BUGGY, encoding="utf-8")
        p.git("commit", "-qam", "introduce regression")
        pred = _ordinary(p, "前置")
        old = p.wf("task-new", "--kind", "ordinary", "--title", "原任务")
        down = p.wf("task-new", "--kind", "ordinary", "--title", "下游")
        t, child = old.fact("task_id"), down.fact("task_id")
        H.write_prd(p, old, S.BUGFIX_PRD)
        H.approve(p, t)
        for dest, src in [(t, pred), (child, t)]:
            p.wf("dep", "add", "--task", dest, "--prereq", src)
        p.wf("task-start", "--task", t, expect="WF_DEPENDENCY_UNMET")
        cmd, preview, _rel = self._replace(p, t, touch_paths=("src/calc.py",))
        self.assertEqual(preview.fact("predecessor_prerequisites"), [pred])
        rr = p.wf(*cmd)
        s = rr.fact("successor")
        self.assertEqual(_task(p, s).get("prerequisites"), [pred])
        self.assertEqual(_task(p, child).get("prerequisites"), [s])
        H.write_prd(p, rr, S.BUGFIX_PRD)
        H.approve(p, s)
        started = p.wf("task-start", "--task", s, expect=None)
        self.assertEqual(started.code, "WF_DEPENDENCY_UNMET")
        self.assertEqual(_task(p, pred)["status"], "not_started")
        self.assertEqual(_task(p, t)["terminal"], "abnormal")

    def test_r95_instance_interrupted_retry_single_successor(self):
        p = self._project("r95-instance-retry")
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        t = S._cursor_task_id(p, rid)
        S._instance_task_prd(p, t, "第一步：补说明注释", "在 src/calc.py 补注释")
        H.approve(p, t)
        p.wf("task-start", "--task", t)
        Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        first = _task(p, t).get("successor_id")
        again = p.wf(*cmd, expect=None)
        rec = _task(p, t)
        successors = self._successor_ids(p, t)
        self.assertEqual(again.code, "WF_OK")
        self.assertEqual(rec.get("terminal"), "abnormal")
        self.assertEqual(successors, [first])
        self.assertEqual(rec.get("successor_id"), first)
        self.assertEqual(S._cursor_task_id(p, rid), first)
        self.assertEqual(p.git("show", "HEAD:src/calc.py").stdout, V_CALC_A)

    def test_r95_terminate_same_and_changed_plan_protections(self):
        for mutate in (False, True):
            p = self._project(f"terminate-{mutate}")
            rid = S._create_instance(p)
            p.wf("run", "advance", "--run", rid)
            t = S._cursor_task_id(p, rid)
            S._instance_task_prd(p, t, "第一步：补说明注释", "在 src/calc.py 补注释")
            H.approve(p, t)
            p.wf("task-start", "--task", t)
            Path(p.root, "src/calc.py").write_text(V_CALC_A, encoding="utf-8")
            rel = S._terminate_plan(p, rid, [t])
            plan = S._read_json(p, rel)
            plan[0]["disposition"] = S._terminate_disposition(
                p, rid, t, {"src/calc.py": ("commit", "提交")})
            S._write_json(p, rel, plan)
            cmd = ("run", "terminate", "--run", rid, "--plan", rel)
            hook = self._hook(p, "exit 1", guard_archive=True)
            try:
                p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
            finally:
                hook.unlink()
            p.wf("task-abandon", "--task", t)
            path = f".wf/workflow-runs/{rid}.json"
            original = S._read_json(p, path)["closing"]["decision"]
            if mutate:
                plan[0]["disposition"]["changes"][0]["action"] = "retain"
                plan[0]["decision_ref"]["reason"] = "保留全部改动，禁止提交"
                S._write_json(p, rel, plan)
            result = p.wf(*cmd, expect=None)
            closing = S._read_json(p, path)["closing"]
            self.assertEqual(original, closing["decision"])
            self.assertEqual(_task(p, t)["disposition"]["changes"][0]["action"], "commit")
            if not mutate:
                self.assertEqual(result.code, "WF_OK")
                self.assertTrue(result.fact("persisted"))
                self.assertEqual(
                    json.loads(p.git("show", "HEAD:" + path).stdout)["closing"]["decision"],
                    original)
            else:
                self.assertNotEqual(result.code, "WF_OK")

    def test_r95_paused_instance_approval_and_lock_window_race(self):
        for concurrent in (False, True):
            p = self._project(f"pause-{concurrent}")
            rid = S._create_instance(p)
            p.wf("run", "advance", "--run", rid)
            t = S._cursor_task_id(p, rid)
            S._instance_task_prd(p, t, "第一步：补说明注释", "在 src/calc.py 补注释")
            rel = f".wf/.runtime/drafts/{t}/appr.json"
            dr = p.wf("task-approve", "--task", t, "--draft", "--out", rel)
            path = p.fill_draft(dr.fact("written") or rel, "批准")
            args = ["task-approve", "--task", t, "--from-draft", path,
                    "--quote", "批准", "--source", "human:tester"]
            pause = ["run", "pause", "--run", rid, "--reason", "稍后再处理"]
            if not concurrent:
                p.wf(*pause)
                code = p.wf(*args, expect=None).code
            else:
                lock_path = Path(p.root, ".wf/.runtime/locks",
                                 hashlib.sha256(b"spec").hexdigest()[:32] + ".lock")
                with lock_path.open("a+") as fd:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    proc = subprocess.Popen(
                        [H.SUT_PYTHON, p.wf_path(), *args, "--json"], cwd=p.root,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                    try:
                        end = time.monotonic() + 3
                        while proc.poll() is None and time.monotonic() < end:
                            if any(f.resolve() == lock_path
                                   for f in Path(f"/proc/{proc.pid}/fd").iterdir()):
                                break
                            time.sleep(.01)
                        else:
                            self.fail("未观测到 CLI 等待 spec 锁，检查夹具锁实现是否变化")
                        p.wf(*pause)
                        stopped = _task(p, t)
                        self.assertTrue(stopped.get("paused") and not stopped["plan"].get("approval"))
                    finally:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                        out, _err = proc.communicate(timeout=30)
                code = json.loads(out)["code"]
            obj = _task(p, t)
            self.assertEqual(code, "WF_ACTION_INCOMPLETE")
            self.assertTrue(obj.get("paused"))
            self.assertFalse(obj["plan"].get("approval"))

    def test_r95_archive_verification_inputs_gap_and_included(self):
        for include in (False, True):
            p = self._project(f"inputs-{include}")
            Path(p.root, "src/config.py").write_text("OFFSET=0\n", encoding="utf-8")
            t = S._u_new_started(p, "输入缺口", ["src/calc.py", "src/config.py"],
                                 [{"from": "project", "path": "src/config.py"}])
            Path(p.root, "src/calc.py").write_text(
                "from src.config import OFFSET\ndef add(a,b): return a+b+OFFSET\n", encoding="utf-8")
            p.wf("task-check", "--task", t, "--self-review", "本机验证")
            rel = f".wf/.runtime/drafts/{t}/finish.json"
            dr = p.wf("archive", "--task", t, "--draft", "--out", rel,
                      *(["--include-preexisting"] if include else []))
            result = p.wf("archive", "--task", t,
                          "--from-draft", p.fill_draft(rel, "确认收工"),
                          "--quote", "确认收工", "--source", "human:tester")
            clone = str(p.root) + "-fresh"
            p.git("clone", "-q", str(p.root), clone)
            test = p.run_tool([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                              cwd=clone)
            expected = [] if include else ["src/config.py"]
            self.assertEqual((result.fact("verification_inputs") or {}).get("not_committed"), expected)
            if include:
                self.assertEqual(test.returncode, 0, test.stderr[-400:])
            else:
                self.assertNotEqual(test.returncode, 0)
                self.assertIn("No module named 'src.config'", test.stderr)


    def test_successor_id_collision_with_existing_task_rejected_zero_write(self):
        p = self._project("sid-collision")
        x = _ordinary(p, "无关既有任务 X")
        q = _ordinary(p, "X 的前置 Q")
        p.wf("dep", "add", "--task", x, "--prereq", q)
        t = S._u_new_started(p, "被替换任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        rel = S._replace_decision(p, t)
        pr = p.wf("task-replace", "--task", t, "--decision", rel, "--preview")
        d = pr.fact("decision_draft")
        d.update(source="human:tester", reason="恶意或误填碰撞的 S id")
        d["disposition"] = S._v_disposition(pr)
        d["successor_id"] = x  # 指向已存在的无关任务 X
        S._write_json(p, rel, [d])
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, "--decision", rel, expect=None)
        self.assertEqual(r.code, "WF_TARGET_COLLISION", f"碰撞既有任务必须拒绝：{r.code} {r.text()[:400]}")
        self.assertEqual(self._state(p), before, "successor_id 碰撞拒绝必须零记录/零 Git 写入")
        self.assertEqual(_task(p, x).get("attribution", {}).get("inherited"), [])
        self.assertNotEqual(_task(p, t).get("successor_id"), x)

    def test_conflict_exits_preserve_unrelated_downstream_prereq(self):
        p = self._project("keep-pother")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        down = _ordinary(p, "下游")
        p_other = _ordinary(p, "第三方新增前置 P_other")
        p.wf("dep", "add", "--task", down, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        # 公开路径制造冲突：先删已重连的 S 边，再让第三方新增无关前置 P_other
        self._remove_prereq_fixture(p, down, sid)
        p.wf("dep", "add", "--task", down, "--prereq", p_other)
        self.assertEqual(set(_task(p, down)["prerequisites"]), {p_other})
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, expect=None)
        self.assertEqual(r.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(self._state(p), before)
        self.assertFalse(any(f"prereq {p_other}" in cmd for cmd in r.fact("exits")),
                         f"出口不得建议删掉第三方合法前置 P_other：{r.fact('exits')}")
        self.assertEqual(r.fact("repair_commands"), [f"dep add --task {down} --prereq {sid}"])
        self.assertEqual(r.next, f"dep add --task {down} --prereq {sid}")
        self.assertFalse(r.next.startswith("wf ") or "<" in r.next)
        self._run_exits(p, r.fact("exits"))
        self.assertEqual(set(_task(p, down)["prerequisites"]), {p_other, sid},
                         "修复后既保留 P_other 又重连到 S")
        self.assertEqual(_task(p, t)["status"], "archived")
        _assert_dag(self, _graph(p))

    def test_unlanded_pending_intent_survives_pause_resume_action_overwrite(self):
        p = self._project("overwrite-action")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        # 普通动作覆盖 task.action，意图仍必须从 pending_operation 完整恢复
        p.wf("task-pause", "--task", t, "--reason", "中断后普通暂停覆盖 action")
        paused_rec = _task(p, t)
        po = paused_rec.get("pending_operation") or {}
        self.assertEqual(po.get("operation"), "task.replace")
        self.assertIsInstance(((po.get("action") or {}).get("inputs") or {}).get("relation"), dict)
        p.wf("task-resume", "--task", t)
        Path(p.root, rel).unlink()
        r = p.wf("task-replace", "--task", t)
        self.assertEqual(r.code, "WF_OK")
        self.assertEqual(r.fact("successor"), sid)
        self.assertEqual(self._successor_ids(p, t), [sid])

    def test_same_decision_keeps_fixed_inherited_despite_external_t_trailer_commit(self):
        p = self._project("fixed-inherited")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        self.assertEqual(_task(p, sid)["attribution"]["inherited"][0]["paths"], ["src/calc.py"])
        # 中断期出现另一条带 T trailer 的独立提交触碰新路径 src/extra.py
        Path(p.root, "src/extra.py").write_text("X = 1\n", encoding="utf-8")
        p.git("add", "src/extra.py")
        p.git("commit", "-qm", f"external delivery\n\nwf-task: {t}", "--", "src/extra.py")
        # 不带 --decision 的同决定续做仍消费固定继承快照，不混入外部新增路径
        r = p.wf("task-replace", "--task", t, expect=None)
        self.assertEqual(r.code, "WF_OK", r.text()[:600])
        self.assertEqual(_task(p, sid)["attribution"]["inherited"][0]["paths"], ["src/calc.py"])
        self.assertEqual(_task(p, t)["status"], "archived")
        self.assertEqual(p.git("show", "HEAD:src/extra.py").stdout, "X = 1\n")

    def test_task_rework_guarded_during_unlanded_replace(self):
        p = self._project("rework-guard")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        for target in (t, sid):
            rrel = f".wf/.runtime/drafts/{target}/rw.json"
            p.wf("task-rework", "--task", target, "--draft", "--out", rrel)
            p.fill_draft(rrel, "尝试绕过替换占有返工")
            before = self._state(p)
            r = p.wf("task-rework", "--task", target, "--decision", rrel, expect=None)
            self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", f"target={target} -> {r.code}")
            self.assertEqual(r.next, f"task-replace --task {t}")
            self.assertFalse(r.next.startswith("wf "))
            self.assertEqual(self._state(p), before)



    def test_new_decision_conflict_exits_carry_new_decision_and_complete(self):
        p = self._project("new-decision-conflict")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        down = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", down, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        # 内容变为 B，用新决定文件重新预览取得新的 disposition 内容身份
        Path(p.root, "src/calc.py").write_text(S.CALC_TOUCHED, encoding="utf-8")
        hook = self._hook(p, "exit 1")
        pr_new = p.wf("task-replace", "--task", t, "--decision", rel, "--preview", expect=None)
        hook.unlink()
        d_new = pr_new.fact("decision_draft")
        d_new.update(source="human:tester", reason="换成新决定处置 B")
        d_new["disposition"] = S._v_disposition(pr_new)
        rel_new = ".wf/.runtime/drafts/%s/new-decision.json" % t
        S._write_json(p, rel_new, [d_new])
        # 制造下游冲突：D 已重连 S，又被人删掉 S 边且不补 T
        self._remove_prereq_fixture(p, down, sid)
        r = p.wf("task-replace", "--task", t, "--decision", rel_new, expect=None)
        self.assertEqual(r.code, "WF_SEMANTIC_DECISION", r.text()[:600])
        exits = r.fact("exits")
        self.assertIn(f"task-replace --task {t} --decision {rel_new}", exits,
                      f"新决定失败出口必须带真实新决定文件：{exits}")
        self._run_exits(p, exits)
        self.assertEqual(p.git("show", "HEAD:src/calc.py").stdout, S.CALC_TOUCHED)
        self.assertEqual(_task(p, t)["status"], "archived")
        _assert_dag(self, _graph(p))

    def test_stop_archive_abandon_guarded_during_unlanded_replace(self):
        p = self._project("occupancy-guards")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        expected_next = f"task-replace --task {t}"
        for command, target in (("archive", t), ("task-abandon", t), ("task-abandon", sid)):
            rel = f".wf/.runtime/drafts/{target}/{command}.json"
            p.wf(command, "--task", target, "--draft", "--out", rel)
            p.fill_draft(rel, "中断期尝试其他入口")
            before = self._state(p)
            r = p.wf(command, "--task", target, "--decision", rel, expect=None)
            self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", f"{command} {target} -> {r.code}")
            self.assertEqual(r.next, expected_next, f"{command} {target}")
            self.assertFalse(r.next.startswith("wf "))
            self.assertEqual(self._state(p), before, f"{command} {target} 必须零写入")
        r_check = p.wf("task-check", "--task", sid, "--self-review", "绕过守卫", expect=None)
        self.assertEqual(r_check.code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(r_check.next, expected_next)
        r = p.wf("task-replace", "--task", t)
        self.assertEqual(r.code, "WF_OK")
        self.assertEqual(_task(p, t)["status"], "archived")

    def test_dead_successor_conflict_zero_write(self):
        p = self._project("dead-successor")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        s_rec_path = Path(p.root) / S._u_task_directory(p, sid) / "task.json"
        s_rec = json.loads(s_rec_path.read_bytes())
        s_rec.update(status="archived", terminal="normal")
        s_rec_path.write_text(json.dumps(s_rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        before_t = S._u_record_bytes(p, t)
        before_s = s_rec_path.read_bytes()
        r = p.wf("task-replace", "--task", t, expect=None)
        self.assertEqual(r.code, "WF_HISTORY_UNRESOLVED", r.text()[:600])
        self.assertEqual(r.next, f"status --task {sid}")
        self.assertEqual(s_rec_path.read_bytes(), before_s, "不得改写已冻结的继任者记录")
        self.assertEqual(S._u_record_bytes(p, t), before_t)

    def test_replace_stage_five_phase_projection_on_real_records(self):
        import types

        p = self._project("stage-phases")
        ctx = types.SimpleNamespace(root=str(p.root))

        def stage(tid, intent):
            rec = tasks_mod.load_task(str(p.root), tid)
            return tasks_mod._replace_stage(ctx, rec, intent)

        def intent_of(tid):
            rec = tasks_mod.load_task(str(p.root), tid)
            return tasks_mod._replace_intent(rec)

        t_none = S._u_new_started(p, "未开始替换", ["src/calc.py"])
        self.assertEqual(stage(t_none, None), "not_started")
        r_none = p.wf("task-replace", "--task", t_none, expect=None)
        self.assertEqual(r_none.code, "WF_USAGE_INVALID")

        t_part = S._u_new_started(p, "部分落地", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t_part)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        self.assertEqual(stage(t_part, intent_of(t_part)), "partially_applied")
        r_part = p.wf("task-replace", "--task", t_part)
        self.assertEqual(r_part.code, "WF_OK")
        self.assertEqual(stage(t_part, intent_of(t_part)), "settled")

        t_done = S._u_new_started(p, "已结清替换", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd_done, _pr2, _rel2 = self._replace(p, t_done)
        p.wf(*cmd_done)
        self.assertEqual(stage(t_done, intent_of(t_done)), "settled")

        # 干净树替换：业务段为空，首个失败即记录段 -> 业务已落地、记录待补
        t_rec = S._u_new_started(p, "记录段待补", ["README.md"])
        rel_rec = S._replace_decision(p, t_rec, ["README.md"])
        pr_rec = p.wf("task-replace", "--task", t_rec, "--decision", rel_rec, "--preview")
        d_rec = pr_rec.fact("decision_draft")
        d_rec.update(source="human:tester", reason="干净树替换")
        S._write_json(p, rel_rec, [d_rec])
        hook = self._hook(p, "exit 1")
        p.wf("task-replace", "--task", t_rec, "--decision", rel_rec, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        self.assertEqual(stage(t_rec, intent_of(t_rec)), "business_landed_record_pending")
        r_rec = p.wf("task-replace", "--task", t_rec)
        self.assertEqual(r_rec.code, "WF_OK")
        self.assertEqual(stage(t_rec, intent_of(t_rec)), "settled")

        t_conf = S._u_new_started(p, "冲突", ["src/conf.py"])
        down = _ordinary(p, "下游")
        p.wf("dep", "add", "--task", down, "--prereq", t_conf)
        Path(p.root, "src/conf.py").write_text("CONF = 1\n", encoding="utf-8")
        cmd_conf, _pr3, _rel3 = self._replace(p, t_conf, touch_paths=("src/conf.py",))
        hook = self._hook(p, "exit 1")
        p.wf(*cmd_conf, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid_conf = _task(p, t_conf)["successor_id"]
        self._remove_prereq_fixture(p, down, sid_conf)
        self.assertEqual(stage(t_conf, intent_of(t_conf)), "conflicted")
        r_conf = p.wf("task-replace", "--task", t_conf, expect=None)
        self.assertEqual(r_conf.code, "WF_SEMANTIC_DECISION")


    def test_run_terminate_and_instance_abandon_blocked_by_unlanded_replace(self):
        p = self._project("run-terminate-occupancy")
        os.makedirs(p.path(".wf", "user-workflows"), exist_ok=True)
        Path(p.root, ".wf", "user-workflows", f"{S.DEFINITION_ID}.md").write_text(
            S.DEFINITION, encoding="utf-8")
        p.wf("definition", "validate", "--id", S.DEFINITION_ID)
        creation_rel = f".wf/.runtime/drafts/run/{S.DEFINITION_ID}-creation.json"
        created = p.wf("run", "create", "--creation-draft", "--id", S.DEFINITION_ID,
                       "--out", creation_rel)
        creation_path = created.fact("written") or creation_rel
        auth_rel = f".wf/.runtime/drafts/run/{S.DEFINITION_ID}-authorization.json"
        p.wf("run", "create", "--authorization-draft", "--creation", creation_path, "--out", auth_rel)
        auth_entries = json.loads(Path(p.root, auth_rel).read_bytes())
        entries = auth_entries if isinstance(auth_entries, list) else [auth_entries]
        for entry in entries:
            if isinstance(entry.get("source"), str) and entry["source"].startswith("TODO"):
                entry["source"] = "human:tester"
            if isinstance(entry.get("reason"), str) and entry["reason"].startswith("TODO"):
                entry["reason"] = "确认这组版本与输入"
        S._write_json(p, auth_rel, entries)
        created_run = p.wf("run", "create", "--creation", creation_path,
                          "--authorization", auth_rel)
        rid = created_run.fact("run_id") or (created_run.fact("run") or {}).get("id")
        p.wf("run", "advance", "--run", rid)
        task_id = p.wf("status", "--run", rid).facts["run"]["cursor"]["task_id"]
        task_dir_rel = S._u_task_directory(p, task_id)
        block = H.plan_block(
            ["src/calc.py"],
            [{"id": "a1", "statement": "注释已添加", "verification_ids": ["v1"]}],
            [{"id": "v1", "invocation": {"kind": "argv",
                                         "argv": ["python3", "-m", "unittest", "discover",
                                                  "-s", "tests", "-t", "."]},
              "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
        Path(p.root, task_dir_rel, "prd.md").write_text(
            H.prd("实例任务", "补注释", "- `src/calc.py`", "补注释", "不改行为", block),
            encoding="utf-8")
        approve_rel = f".wf/.runtime/drafts/{task_id}/approve.json"
        p.wf("task-approve", "--task", task_id, "--draft", "--out", approve_rel)
        p.fill_draft(approve_rel, "批准")
        p.wf("task-approve", "--task", task_id, "--decision", approve_rel)
        p.wf("task-start", "--task", task_id)
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        rel = S._replace_decision(p, task_id)
        pr = p.wf("task-replace", "--task", task_id, "--decision", rel, "--preview")
        d = pr.fact("decision_draft")
        d.update(source="human:tester", reason="实例任务替换")
        d["disposition"] = S._v_disposition(pr)
        S._write_json(p, rel, [d])
        hook = self._hook(p, "exit 1")
        p.wf("task-replace", "--task", task_id, "--decision", rel,
             expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        self.assertTrue(_task(p, task_id)["successor_id"])
        # 实例步骤任务的 T：task-abandon 在游标已移走后仍按占有守卫报同码同出口
        ab_rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
        S._write_json(p, ab_rel, [{
            "source": "human:tester", "at": "2026-12-13T00:00:00Z",
            "subject": f"放弃 {task_id}", "task": task_id, "choice": "放弃",
            "object_digest": "", "reason": "尝试放弃"}])
        r_ab = p.wf("task-abandon", "--task", task_id, "--decision", ab_rel, expect=None)
        self.assertEqual(r_ab.code, "WF_ACTION_INCOMPLETE", r_ab.text()[:400])
        self.assertEqual(r_ab.next, f"task-replace --task {task_id}")
        # run terminate 计划里的 keep 条目同样不得覆盖未落地替换
        def _keep_entry(tid):
            return {"object": tid,
                    "decision_ref": {"source": "human:tester",
                                     "at": "2026-12-13T00:00:00Z",
                                     "subject": f"保留 {tid}", "task": tid,
                                     "choice": "保留", "object_digest": "",
                                     "reason": "保留该任务"},
                    "reason": "保留该任务"}

        sid = _task(p, task_id)["successor_id"]
        plan_rel = f".wf/.runtime/drafts/run/{rid}-keep.json"
        S._write_json(p, plan_rel, [_keep_entry(task_id), _keep_entry(sid)])
        r_term = p.wf("run", "terminate", "--run", rid, "--plan", plan_rel, expect=None)
        self.assertEqual(r_term.code, "WF_ACTION_INCOMPLETE", r_term.text()[:400])
        self.assertEqual(r_term.next, f"task-replace --task {task_id}")
        # 已发布 S 的条目同样被拒（S 在计划里先出现时先命中 S 侧守卫）
        plan_s = f".wf/.runtime/drafts/run/{rid}-keep-s.json"
        S._write_json(p, plan_s, [_keep_entry(sid), _keep_entry(task_id)])
        r_term_s = p.wf("run", "terminate", "--run", rid, "--plan", plan_s, expect=None)
        self.assertEqual(r_term_s.code, "WF_ACTION_INCOMPLETE", r_term_s.text()[:400])
        self.assertEqual(r_term_s.next, f"task-replace --task {task_id}")
        r = p.wf("task-replace", "--task", task_id)
        self.assertEqual(r.code, "WF_OK")


    def _cancel_decision(self, p, t, rel=None, choice="撤回", task_override=None, reason="不再替换，继续原任务"):
        rel = rel or f".wf/.runtime/drafts/{t}/cancel-replace.json"
        record = _task(p, t)
        pending = record.get("pending_operation") if isinstance(record, dict) else None
        action = pending.get("action") if isinstance(pending, dict) else None
        inputs = action.get("inputs") if isinstance(action, dict) else None
        relation = inputs.get("relation") if isinstance(inputs, dict) else None
        successor = ((inputs or {}).get("successor")
                     or (relation or {}).get("successor"))
        operation_id = ((action or {}).get("id")
                        or ((pending or {}).get("plan") or {}).get("action_id"))
        payload = {
            "source": "human:tester", "at": "2026-12-13T00:00:00Z",
            "subject": f"撤回替换 {t}", "task": task_override or t,
            "choice": choice, "object_digest": "", "reason": reason}
        if successor:
            payload["successor_id"] = successor
        if operation_id:
            payload["operation_id"] = operation_id
        S._write_json(p, rel, [payload])
        return rel

    def _run_json(self, p, rid):
        for path in Path(p.root, ".wf/workflow-runs").glob("*.json"):
            obj = json.loads(path.read_bytes())
            if isinstance(obj, dict) and obj.get("id") == rid:
                return obj
        return None

    def test_cancel_unlanded_replace_restores_t_downstream_and_detaches_s(self):
        p = self._project("cancel-ordinary")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        down = _ordinary(p, "下游")
        p_other = _ordinary(p, "第三方前置")
        p.wf("dep", "add", "--task", down, "--prereq", t)
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        p.wf("dep", "add", "--task", down, "--prereq", p_other)
        self.assertEqual(set(_task(p, down)["prerequisites"]), {sid, p_other})
        pending = _task(p, t).get("pending_operation") or {}
        self.assertEqual(pending.get("operation"), "task.replace")
        s_replace_rel = f".wf/.runtime/drafts/{sid}/replace-preview.json"
        S._write_json(p, s_replace_rel, [{
            "source": "human:tester", "at": "2026-12-13T00:00:00Z",
            "subject": f"替换 {sid}", "task": sid, "choice": "替换",
            "object_digest": "", "reason": "尝试替换继任者"}])
        r_s_replace = p.wf("task-replace", "--task", sid, "--decision", s_replace_rel,
                           "--preview", expect=None)
        self.assertEqual(r_s_replace.code, "WF_ACTION_INCOMPLETE", r_s_replace.text()[:300])
        self.assertIsInstance(((pending.get("action") or {}).get("inputs") or {}).get("prior_state"), dict)
        cancel_rel = self._cancel_decision(p, t)
        r = p.wf("task-replace", "--task", t, "--decision", cancel_rel)
        self.assertEqual(r.code, "WF_OK", r.text()[:600])
        self.assertTrue(r.fact("canceled"))
        self.assertEqual(r.fact("successor"), sid)
        self.assertEqual(r.fact("successor_disposition"), "detached")
        self.assertEqual(r.fact("restored_downstream"), [down])
        t_now = _task(p, t)
        self.assertNotEqual(t_now.get("status"), "archived")
        self.assertIsNone(t_now.get("successor_id"))
        self.assertIsNone(t_now.get("pending_operation"))
        self.assertIsNone(t_now.get("disposition"))
        self.assertIsNone(t_now.get("commit_failure"))
        self.assertEqual(set(_task(p, down)["prerequisites"]), {t, p_other},
                         "撤回只把 S 边换回 T，保留第三方新增前置")
        s_now = _task(p, sid)
        self.assertEqual([row for row in (s_now.get("attribution") or {}).get("inherited", [])
                          if isinstance(row, dict) and row.get("source_task") == t], [])
        self.assertIsNone(s_now.get("run_id"))
        self.assertIsNone(s_now.get("rework_of"))
        self.assertEqual(self._successor_ids(p, t), [])
        # 占有守卫随意图一起解除：可再给 T 加前置
        p.wf("dep", "add", "--task", t, "--prereq", p_other)
        before = self._state(p)
        r2 = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r2.code, "WF_USAGE_INVALID")
        self.assertEqual(self._state(p), before)

    def test_cancel_restores_instance_mapping_and_cursor(self):
        p = self._project("cancel-instance")
        rid = S._create_instance(p)
        p.wf("run", "advance", "--run", rid)
        t = S._cursor_task_id(p, rid)
        S._instance_task_prd(p, t, "第一步：补说明注释", "在 src/calc.py 补说明注释")
        H.approve(p, t)
        p.wf("task-start", "--task", t)
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        run_now = self._run_json(p, rid)
        self.assertEqual(run_now["cursor"]["task_id"], sid)
        cancel_rel = self._cancel_decision(p, t)
        r = p.wf("task-replace", "--task", t, "--decision", cancel_rel)
        self.assertEqual(r.code, "WF_OK", r.text()[:600])
        self.assertTrue(r.fact("run_mapping_restored"))
        run_after = self._run_json(p, rid)
        self.assertEqual(run_after["cursor"]["task_id"], t)
        mapping = (run_after.get("task_map") or {}).get("s1") or {}
        self.assertEqual(mapping.get("task_id"), t)
        self.assertNotIn(t, mapping.get("superseded_ids") or [])
        self.assertIsNone(_task(p, sid).get("run_id"))
        self.assertEqual(p.wf("status", "--run", rid).code, "WF_OK")

    def test_cancel_refused_when_landed_or_archived_and_bad_binding(self):
        p = self._project("cancel-refuse")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, rel = self._replace(p, t)
        # 记录段失败：T 已归档，只能补记录，不能撤回
        hook = self._hook(p, "exit 1", guard_archive=True)
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        cancel_rel = self._cancel_decision(p, t)
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:500])
        self.assertEqual(r.next, f"task-replace --task {t}")
        self.assertEqual(self._state(p), before)
        # 已结清替换上的撤回同样拒绝（不静默当成成功重入）
        p.wf("task-replace", "--task", t)
        before = self._state(p)
        r2 = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r2.code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(self._state(p), before)
        # 绑定错任务的决定零写入拒绝
        t2 = S._u_new_started(p, "另一个任务", ["src/calc.py"])
        bad_rel = self._cancel_decision(p, t2, task_override=t)
        before = self._state(p)
        r3 = p.wf("task-replace", "--task", t2, "--decision", bad_rel, expect=None)
        self.assertEqual(r3.code, "WF_RECORD_INVALID")
        self.assertEqual(self._state(p), before)
        # 无意图撤回
        r4 = p.wf("task-replace", "--task", t2, "--decision", bad_rel, expect=None)
        self.assertEqual(r4.code, "WF_RECORD_INVALID")
        r5 = p.wf("task-replace", "--task", t2, "--decision", self._cancel_decision(p, t2), expect=None)
        self.assertEqual(r5.code, "WF_USAGE_INVALID")

    def test_cancel_preview_rejected_and_current_cancel_succeeds(self):
        p = self._project("cancel-preview")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        cancel_rel = self._cancel_decision(p, t)
        r = p.wf("task-replace", "--task", t, "--decision", cancel_rel, "--preview", expect=None)
        self.assertEqual(r.code, "WF_USAGE_INVALID")
        self.assertIn(f"task-replace --task {t} --decision {cancel_rel}", r.next or "")
        r2 = p.wf("task-replace", "--task", t, "--decision", cancel_rel)
        self.assertEqual(r2.code, "WF_OK")


    def test_cancel_refuses_incomplete_prior_state_or_missing_plan(self):
        p = self._project("cancel-incomplete")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        rec_rel = S._u_task_directory(p, t) + "/task.json"
        original = json.loads(Path(p.root, rec_rel).read_bytes())
        cancel_rel = self._cancel_decision(p, t)

        # prior_state 缺键：不得静默清空 T 字段
        broken = json.loads(json.dumps(original))
        broken["pending_operation"]["action"]["inputs"]["prior_state"].pop("action")
        S._write_json(p, rec_rel, broken)
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r.code, "WF_RECORD_INVALID", r.text()[:400])
        self.assertEqual(self._state(p), before)

        # 权威 pending_operation 计划缺失：不得凭 action 回退放行撤回
        broken = json.loads(json.dumps(original))
        broken["pending_operation"] = None
        S._write_json(p, rec_rel, broken)
        before = self._state(p)
        r2 = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r2.code, "WF_RECORD_INVALID", r2.text()[:400])
        self.assertEqual(self._state(p), before)

        # relation 形状异常（run 非 dict / downstream 条目缺 id）同样零写入拒绝
        broken = json.loads(json.dumps(original))
        broken["pending_operation"]["action"]["inputs"]["relation"]["run"] = "bad"
        S._write_json(p, rec_rel, broken)
        before = self._state(p)
        r3 = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r3.code, "WF_RECORD_INVALID")
        self.assertEqual(self._state(p), before)
        broken = json.loads(json.dumps(original))
        broken["pending_operation"]["action"]["inputs"]["relation"]["downstream"] = [{"before": []}]
        S._write_json(p, rec_rel, broken)
        before = self._state(p)
        r4 = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r4.code, "WF_RECORD_INVALID")
        self.assertEqual(self._state(p), before)

        # 恢复原记录后撤回仍可正常完成
        S._write_json(p, rec_rel, original)
        r5 = p.wf("task-replace", "--task", t, "--decision", cancel_rel)
        self.assertEqual(r5.code, "WF_OK")
        self.assertEqual(self._successor_ids(p, t), [])
        self.assertTrue(_task(p, sid))

    def test_cancel_refuses_frozen_or_busy_successor_and_s_lifecycle(self):
        p = self._project("cancel-s-guards")
        t = S._u_new_started(p, "原任务", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        cmd, _pr, _rel = self._replace(p, t)
        hook = self._hook(p, "exit 1")
        p.wf(*cmd, expect="WF_PERSISTENCE_FAILED")
        hook.unlink()
        sid = _task(p, t)["successor_id"]
        s_rel = S._u_task_directory(p, sid) + "/task.json"
        s_original = json.loads(Path(p.root, s_rel).read_bytes())
        cancel_rel = self._cancel_decision(p, t)

        # S 自身有未完成操作：拒绝撤回，零写入
        busy = json.loads(json.dumps(s_original))
        busy["pending_operation"] = {"schema": 1, "operation": "task.replace",
                                     "action": {}, "plan": {"segments": {}}}
        S._write_json(p, s_rel, busy)
        before = self._state(p)
        r = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r.code, "WF_ACTION_INCOMPLETE", r.text()[:400])
        self.assertEqual(self._state(p), before)
        # S 已归档/终态：拒绝撤回，零写入
        frozen = json.loads(json.dumps(s_original))
        frozen.update(status="archived", terminal="normal")
        S._write_json(p, s_rel, frozen)
        before = self._state(p)
        r2 = p.wf("task-replace", "--task", t, "--decision", cancel_rel, expect=None)
        self.assertEqual(r2.code, "WF_HISTORY_UNRESOLVED", r2.text()[:400])
        self.assertEqual(self._state(p), before)
        # 恢复 S 记录后撤回，并确认 S 成为可独立推进的普通任务
        S._write_json(p, s_rel, s_original)
        r3 = p.wf("task-replace", "--task", t, "--decision", cancel_rel)
        self.assertEqual(r3.code, "WF_OK")
        self._s_prd(p, sid)
        H.approve(p, sid)
        p.wf("task-start", "--task", sid)
        self.assertEqual(p.wf("status", "--task", sid).code, "WF_OK")


class TaskReplacePureUnitTest(unittest.TestCase):
    """纯函数契约：规范意图形状唯一、阶段推导纯函数输入约定、未定义名清理。"""

    def test_replace_intent_canonical_from_pending_or_action(self):
        inputs = {"task": "T", "successor": "S", "decisions": [{"task": "T"}],
                  "relation": {"successor": "S", "downstream": []}}
        action = {"kind": "task.replace", "id": "a1", "state": "applying", "inputs": inputs}
        via_pending = tasks_mod._replace_intent({
            "action": {"kind": "task.pause", "inputs": {}},
            "pending_operation": {"operation": "task.replace", "action": action,
                                  "plan": {"segments": {}, "action_id": "a1"}},
        })
        via_action = tasks_mod._replace_intent({"action": action, "status": "archived",
                                                   "terminal": "abnormal"})
        self.assertIsNone(tasks_mod._replace_intent({"action": action}))
        self.assertIsNotNone(via_pending)
        self.assertIsNotNone(via_action)
        self.assertEqual(via_pending["inputs"], via_action["inputs"])
        self.assertEqual(via_pending["id"], via_action["id"])
        self.assertIsNone(tasks_mod._replace_intent({"action": {"kind": "task.abandon", "inputs": {}}}))

    def test_finish_intent_rejects_non_create_without_nameerror(self):
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod._finish_intent(None, "k", {"steps": []}, "task.replace", [])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_terminal_run_mapping_not_rewritten_and_conflict_pure_rules(self):
        import types
        from wflib import runs as runs_mod

        root_dir = Path(tempfile.mkdtemp(prefix="wf-tr-pure-"))
        self.addCleanup(__import__("shutil").rmtree, root_dir, True)
        ctx = types.SimpleNamespace(root=str(root_dir))
        run_dir = root_dir / ".wf" / "workflow-runs"
        run_dir.mkdir(parents=True)
        run_doc = {"schema_version": 2, "id": "r1", "terminal": "abnormal",
                   "cursor": {"step_id": "s1", "task_id": "T"},
                   "task_map": {"s1": {"task_id": "T", "superseded_ids": []}},
                   "sequence_changes": []}
        runs_mod.save_run(str(root_dir), run_doc)
        before_bytes = (run_dir / "r1.json").read_bytes()
        info = {"run_id": "r1", "step_id": "s1", "task_map_step": True,
                "seq_index": None, "seq_resume_was_task": False}
        self.assertFalse(tasks_mod._replace_run_mapping_apply(ctx, info, "T", "S", task={"id": "T"}))
        self.assertEqual((run_dir / "r1.json").read_bytes(), before_bytes)
        self.assertTrue(tasks_mod._replace_run_postcondition(run_doc, info, "T", "S", check_cursor=True))

        def _put(tid, **fields):
            d = root_dir / ".wf" / "tasks" / f"{tid}-task"
            d.mkdir(parents=True, exist_ok=True)
            rec = dict(tasks_mod.new_task_record("ordinary", tid), id=tid,
                       prerequisites=[], status="in_progress")
            rec.update(fields)
            tasks_mod.save_task(str(root_dir), str(d), rec)
            return rec

        # 首次冲突：S 未发布时给恢复前像的 dep add（D 是固定下游），且重入命令带 --decision
        t_rec = _put("T", pending_operation={
            "schema": 1, "operation": "task.replace",
            "action": {"id": "a1", "kind": "task.replace",
                       "inputs": {"task": "T", "successor": "S",
                                  "relation": {"task": "T", "successor": "S",
                                               "downstream_ids": ["D"], "downstream": []}}},
            "plan": {"segments": {}}})
        _put("D")
        relation = {"task": "T", "successor": "S", "prerequisites": [], "inherited": [],
                    "inherited_commits": [], "downstream_ids": ["D"],
                    "downstream": [{"id": "D", "before": ["T"], "after": ["S"]}], "run": None}
        conflict = tasks_mod._replace_relation_conflict(ctx, t_rec, relation,
                                                        decision_path="seed.json")
        self.assertIsNotNone(conflict)
        self.assertEqual(conflict["facts"]["repair_commands"], ["dep add --task D --prereq T"])
        for cmd in conflict["facts"]["exits"]:
            self.assertFalse(cmd.startswith("wf ") or "<" in cmd, cmd)
        resume = [c for c in conflict["facts"]["exits"] if c.startswith("task-replace")]
        self.assertEqual(resume, ["task-replace --task T --decision seed.json"])
        self.assertFalse(conflict["next"].startswith("wf ") or "<" in conflict["next"])

        # 既有 S 已冻结：只给只读诊断，不产生会写冻结记录的 dep 命令
        _put("S", status="archived", terminal="normal")
        dead = tasks_mod._replace_relation_conflict(ctx, {"id": "T"}, relation,
                                                    decision_path=None)
        self.assertEqual(dead["code"], "WF_HISTORY_UNRESOLVED")
        self.assertEqual(dead["facts"]["exits"], ["status --task S"])

        # 下游属于已终止实例：不给会被 CLI 以 write_scope 拒绝的 dep 命令
        _put("S")
        run_term = {"schema_version": 2, "id": "r1", "terminal": "abnormal",
                    "cursor": {"step_id": "s1", "task_id": "D"},
                    "task_map": {"s1": {"task_id": "D", "superseded_ids": []}},
                    "sequence_changes": []}
        runs_mod.save_run(str(root_dir), run_term)
        _put("D", run_id="r1")
        term = tasks_mod._replace_relation_conflict(ctx, {"id": "T"}, relation,
                                                    decision_path=None)
        self.assertEqual(term["facts"]["repair_commands"], [])
        self.assertEqual(term["facts"]["exits"], ["status --task T"])
