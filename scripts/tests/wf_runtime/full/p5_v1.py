#!/usr/bin/env python3
"""V1：宿主会话身份能力与固定绑定（F1v 夹具，capability 初值 unknown）。"""
import json, os, subprocess, sys

import wfdrive
F = wfdrive.FIX
results = []


def rec(case, expected, actual, passed, note=""):
    results.append({"case": case, "expected": expected, "actual": actual, "pass": passed, "note": note})
    print(f"[V1] {case}: {'PASS' if passed else 'FAIL'} — {actual}")


def wf(args, inputs=None, sid="sess-V1", instance=None):
    return wfdrive.run(args, inputs=inputs, sid=sid, instance_id=instance, show=False)


# 平台未安装 → 写操作被拒（新模型：身份只看 hosts 是否在安装的 platforms 里）
inst_path = os.path.join(F, ".wf/install/installation.json")
installed = json.load(open(inst_path, encoding="utf-8"))
saved = list(installed.get("platforms") or [])
installed["platforms"] = []
json.dump(installed, open(inst_path, "w", encoding="utf-8"), ensure_ascii=False)
rc, payload, _ = wf(["enable", "--json"])
rec("未安装平台时 enable", "WF_IDENTITY_UNRESOLVED（installation declares no platforms）",
    f"{(payload or {}).get('code')}", (payload or {}).get("code") == "WF_IDENTITY_UNRESOLVED")
# 只读诊断在未安装平台时仍可运行
rc_ro, ro_payload, _ = wf(["status", "--json"])
rec("未安装平台时只读诊断仍可运行", "WF_OK", (ro_payload or {}).get("code"),
    (ro_payload or {}).get("code") == "WF_OK")

# 已装项目重跑开发态部署：**按来源一致性判定**（安装面向全部平台后没有"追加平台"）。
# 夹具可能由候选发行安装（release_ref=refs/tags/…），此时跨来源重跑必须被拒。
proc = subprocess.run([wfdrive.TOOL_PYTHON,
                       wfdrive.REPO + "/scripts/wf-dev-deploy.py",
                       "--target", F, "--confirm"],
                      capture_output=True, text=True)
installed["platforms"] = saved
json.dump(installed, open(inst_path, "w", encoding="utf-8"), ensure_ascii=False)
_out = (proc.stdout or "") + (proc.stderr or "")
_recorded_ref = str(json.load(open(inst_path, encoding="utf-8")).get("release_ref") or "")
_cross_source = bool(_recorded_ref) and not _recorded_ref.startswith("dev:")
_expected_ok = ("WF_ASSET_DECISION" in _out) if _cross_source else ("WF_OK" in _out)
rec("已装项目重跑按来源判定", "跨来源 → WF_ASSET_DECISION / 同来源 → 幂等 WF_OK",
    f"rc={proc.returncode} ref={_recorded_ref}", _expected_ok)

rc, payload, _ = wf(["enable", "--json"])
rec("平台在册后 enable", "pass WF_OK", (payload or {}).get("code"), rc == 0)

rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "V1 绑定用例",
                     "--template", f"{F}/.wf/templates/task", "--json"])
task_id = (payload or {}).get("facts", {}).get("task_id")
gen = (payload or {}).get("facts", {}).get("generation")
inst = (payload or {}).get("facts", {}).get("instance_id")
rec("task-new 一次完成写权获取+首次绑定+创建", "pass 且回显 generation 与 instance_id",
    f"task={task_id} gen={gen} inst={inst}", rc == 0 and bool(gen) and bool(inst))

rc, payload, _ = wf(["enable", "--json"])
rec("重复调用 enable", "pass（不重复绑定、不新建绑定）", (payload or {}).get("code"), rc == 0)

rc, payload, _ = wf(["status", "--json"], instance=inst)
rec("同一身份+同一实例标识（压缩后恢复）", "position.task_id 指向原任务",
    f"task_id={(payload or {}).get('position', {}).get('task_id')}",
    (payload or {}).get("position", {}).get("task_id") == task_id)

rc, payload, _ = wf(["bind", "--task", task_id, "--json"], instance="0" * 32)
rec("实例标识不符（标识丢失/复制）", "WF_BINDING_MISMATCH（绑定层拒绝，不静默改绑）",
    f"{(payload or {}).get('code')} exit={rc}",
    (payload or {}).get("code") in ("WF_BINDING_MISMATCH", "WF_IDENTITY_UNRESOLVED") and rc != 0)

rc, payload, _ = wf(["task-pause", "--task", task_id, "--reason", "V1 交接", "--json"], {"generation": gen})
rec("暂停当前任务", "pass", (payload or {}).get("code"), rc == 0)
rc, payload, _ = wf(["writer", "release", "--json"], {"generation": gen})
rec("释放写权（合法终态/暂停后）", "pass", (payload or {}).get("code"), rc == 0)

rc, payload, _ = wf(["bind", "--task", task_id, "--json"], sid="sess-B")
rec("新会话按就绪对象 bind 接续", "pass 并回显新代次",
    f"{(payload or {}).get('code')} gen={(payload or {}).get('facts', {}).get('generation')}",
    rc == 0)

before_tasks = sorted(os.listdir(os.path.join(F, ".wf/tasks")))
rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "第二个对象", "--template",
                     f"{F}/.wf/templates/task", "--json"], sid="sess-B")
# 2026-12-04 人裁：当前对象已暂停 → 同会话可直接建第二个对象（旧绑定保留为历史）。
new_task = (payload or {}).get("facts", {}).get("task_id")
after_bind = wf(["status", "--json"], sid="sess-B")[1]
bound_now = ((after_bind or {}).get("facts", {}).get("binding") or {})
rec("同会话可建第二个对象（当前对象已暂停）", "pass、新建任务、绑定转到新任务",
    f"{(payload or {}).get('code')} new={new_task} bound={bound_now.get('object')}",
    rc == 0 and bool(new_task) and new_task != task_id
    and sorted(os.listdir(os.path.join(F, ".wf/tasks"))) != before_tasks
    and (bound_now.get("object") or {}).get("id") == new_task)

json.dump(results, open(wfdrive.temp("p5_v1_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", len(results), "cases")
