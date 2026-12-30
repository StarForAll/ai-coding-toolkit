"""decisions.py — `Decision.choice` 取值域的唯一登记处（实现稿 §2.3.11 ①）。

机制稿 §1.1 只规定 `Decision` 的**结构**（`{source, at, subject, object_digest, choice, reason}`），
`choice` 的**取值域按操作分别登记在实现稿 §2.3**。此前这些取值以字面量散落在
`tasks.py` / `check.py` 的七处判断里：既没有单一来源，也就无法回答「新加一个近义词算不算改语义」。

本模块只做两件事：

1. **登记**：`DOMAINS` 逐操作列出**当前已被接受**的写法（首项为规范值）。
   增减任何一项都是语义变更，须先回实现稿同批登记，不能在调用点就地加同义词
   （实现稿 §2.3.11 ①「不得据同义词新增语义分支」）。
2. **判定**：`accepts(operation, choice)` 与 `canonical(operation, choice)`，
   调用点不得再写自己的元组比较。

`plan-q` 的答复不在此表：它的身份由 `subject` 里的编号决定（`plan-q-<n>`），
`choice` 写什么都不改变语义，因此它不是取值域问题。
"""

from __future__ import annotations

import re

# 操作名 → 已登记的写法（首项为规范值）。只登记**当前实现已接受**的写法，不新增。
DOMAINS = {
    # 规划批准（`task-approve`、`baseline-apply` 的批准决定、最终门禁的批准复核）
    "plan_approval": ("approve", "批准"),
    # 机械修订（`task-approve` 的等价链路径——a 组 a-2：不经 task-replan）
    "mechanical_revision": ("机械修订",),
    # 实质规划变更（`task-replan --decision` 的必填取值）
    "replan": ("replan", "重新规划"),
    # 收工/归档选择（`stop` 的选择与 `archive` 的 finish 证据）
    "archive_finish": ("finish", "完成", "pass"),
    # 收工选择（机制稿 §4.3 的 `decision` 四值；机制侧 owns 该域，这里只做机读副本）
    "stop_choice": ("commit", "keep", "reverse", "transfer"),
    # 提交授权（`stop`/`archive`/`task-abandon` 的 `commit_grants`）
    "commit_grant": ("commit",),
    # 提交归属裁决（`task-attribute`）：人签归属决定只接受明确的 attributed
    "task_attribute": ("attributed",),
    # 外部变更「已核对无影响」的结论（人签，或 AI 附 diff/验证证据；见 check._external_checked）
    "external_checked": ("已核对无影响", "核对无影响", "checked", "no-impact"),
    # 验收项结论（Check 的 `acceptance_results[].conclusion` 与人工接受决定）
    "acceptance_conclusion": ("passed", "failed", "pending"),
    # 外来未提交改动的排除（人确认"不属于本任务、保持原样"；路径 + 记录时内容摘要绑定）
    "workspace_exclusion": ("排除外来改动", "exclude-foreign"),
    # 实例创建授权（`run create --authorization`）：人确认"用这个定义版本/输入/步骤适用性创建实例"；
    # 决定里的 `object_digest` 是创建输入的规范摘要（`runs.creation_digest`）
    "create_instance": ("创建实例", "create-instance"),
    # 放弃任务/实例（`task-abandon` 的主决定；`run terminate` 的逐任务放弃复用同一判定）
    "abandon": ("放弃", "abandon"),
    # 步骤契约里的必做动作结果（`task-check --decision`，subject 整词含动作 id）：
    # `done` = 该项已做；`waived` = 经人/审查认定本次不适用（理由写在 reason）
    "action_result": ("done", "完成", "waived", "不适用"),
}


# 2026-12-11（R14）：`prepare_definition` 域随准备记录退役。旧记录可能仍带该 domain，
# 但没有任何入口再按它取域（准备不再需要范围授权）；按零消费者删除，不做兼容别名。


class UnknownDomain(Exception):
    """调用点写了未登记的域：宁可报错，也不静默退化成「任意值都接受」。"""


def domain(operation: str) -> tuple:
    try:
        return DOMAINS[operation]
    except KeyError as exc:
        raise UnknownDomain(operation) from exc


def accepts(operation: str, choice) -> bool:
    return choice in domain(operation)


# 同义写法 → 规范值。**只登记"同一含义的不同拼写"**：取值语义彼此不同的域（如
# `stop_choice` 的 commit/keep、`acceptance_conclusion` 的 passed/failed）不在此表，`canonical`
# 对它们返回取值本身。此前实现一律返回登记表首项，于是 `failed` → `passed`、`keep` → `commit`：
# 人工验收的失败结论会被当成通过，spec 核实的失败结论也不会进 unresolved（十轮自审查发现）。
ALIAS_GROUPS = {
    "plan_approval": {"批准": "approve"},
    "replan": {"重新规划": "replan"},
    "archive_finish": {"完成": "finish", "pass": "finish"},
    "commit_grant": {},
    "external_checked": {"核对无影响": "已核对无影响", "checked": "已核对无影响",
                         "no-impact": "已核对无影响"},
    "workspace_exclusion": {"exclude-foreign": "排除外来改动"},
    "create_instance": {"create-instance": "创建实例"},
    "action_result": {"完成": "done", "不适用": "waived"},
}


def canonical(operation: str, choice):
    """把已登记的写法归一成规范值；未登记返回 None（调用方据此拒绝并列出可接受值）。

    语义彼此不同的域返回取值本身：`canonical("acceptance_conclusion", "failed") == "failed"`。
    """
    values = domain(operation)
    if choice not in values:
        return None
    return ALIAS_GROUPS.get(operation, {}).get(choice, choice)


SUBJECT_SPLIT = re.compile(r"[\s,，;；、|]+")


def subject_mentions(subject, target):
    """`subject` 是否以**整词**覆盖 `target`（`api` 不覆盖 `api-docs`）。

    整词 = 目标作为连续片段出现，且两侧是分隔符（空白与 `,，;；、|`）或字符串边界。
    多词 id（如 `csv totals`）因此能被忠实转录的决定覆盖——按 token 相等判定时，批准
    通过的 id 永远匹配不到自己生成的草稿（2026-12-01 r2 审查 #13）。数组形态逐元素按
    同一规则核，不要求元素本身是单 token。
    """
    if not isinstance(target, str) or not target:
        return False
    if isinstance(subject, list):
        items = [str(item) for item in subject]
    elif isinstance(subject, str):
        items = [subject]
    else:
        return False
    for item in items:
        start = 0
        while True:
            index = item.find(target, start)
            if index < 0:
                break
            before = item[index - 1] if index > 0 else ""
            after = item[index + len(target)] if index + len(target) < len(item) else ""
            if (not before or SUBJECT_SPLIT.match(before)) and (not after or SUBJECT_SPLIT.match(after)):
                return True
            start = index + 1
    return False


def subject_binds(subject, target):
    """`subject` 是否绑定 `target`（整词，或目标两侧为非标识符字符）。

    任务 id 常被写成 `放弃 <id>`/`finish <id>`，也可能紧邻中文等非 ASCII 标识符字符；
    两侧不能是 `[A-Za-z0-9-]`，避免 `task-1` 误命中 `task-10`。与 `subject_mentions`
    一样接受字符串或字符串数组。
    """
    if subject_mentions(subject, target):
        return True
    if not isinstance(target, str) or not target:
        return False
    if isinstance(subject, list):
        items = [str(item) for item in subject]
    elif isinstance(subject, str):
        items = [subject]
    else:
        return False
    pattern = rf"(?<![A-Za-z0-9-]){re.escape(target)}(?![A-Za-z0-9-])"
    return any(re.search(pattern, str(item or "")) for item in items)


def decision_binds_task(decision, task_id):
    """决定是否绑定**当前操作对象**（唯一实现）：只认结构化 `task` 字段。

    操作对象是决定的对象字段，不是文本：`task` 由草稿/预览入口预填，当前命令的显式对象
    与它不一致（或缺字段）一律不成立。`subject` 是人读的自然语言，可自由引用别的对象，
    不参与对象判定（也不用"文本里出现过当前 id"兜底）。
    """
    if not isinstance(decision, dict):
        return False
    declared = decision.get("task")
    return declared is not None and str(declared) == str(task_id)


def registered() -> dict:
    """只读快照，供 `wf help`/诊断输出与文档核对。"""
    return {key: list(value) for key, value in DOMAINS.items()}
