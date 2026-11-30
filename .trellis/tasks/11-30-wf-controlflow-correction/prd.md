# PRD：wf 控制流框架修正

## 目标

修掉 `docs/workflows/wf/` 中**已复现**的核心缺陷：返工中断后不可续做、返工决定不核对象、同批重批草稿不可用且拒绝分支崩溃、人工验证草稿给错摘要、缺双轴 notes 仍先跑验证。机制层优先，指引面同步双向核对。

## 范围

- 只改 `docs/workflows/wf/payload/lib/wflib/`、相关 `wf help`、`payload/workflows/*.md`、`skills/*/SKILL.md` 与测试。
- 不改机制稿/设计稿/宪章/码表/记录 schema；不改版本号；不重建 `docs/workflows/wf-release/`；不提交、不归档。
- 不新增 skill、层级、机制开关。新增断言必须能在错误实现上变红。

## 已复现缺陷（当前 0.0.28）

| 编号 | 事实 | 复现 |
|---|---|---|
| A1 | 普通任务返工：动作先标 `done`，暂停/WIP/释放写权在其后；中断后 `suspended=true / paused=false / action=done / writer=held / 无 handoff.wip`，重跑 `task-rework` 被拒（已挂起），`writer release` 被拒，形成死路 | `tmp/repro-a1.py`（注入点：`_finish_task_action` 之后） |
| A2 | `task-rework` 只核 `choice`，不核决定 `subject` 是否含原任务 ID；指向另一任务的决定照常挂起 T | `tmp/repro-a2.py::a2` |
| A3 | 同批 replan 判据只认「按当前 PRD 重算的版本」，不认草稿给出的已批准 `plan_version`；未命中时拒绝分支调用被同名局部变量遮蔽的 `prd_digest()`，退出 70、无 JSON 出口 | `tmp/repro-a2.py::a3` |
| A4 | `task-check --decision-draft` 的 manual 项填全任务 `content_digest`，声明 `content_paths` 时 Check 核分项摘要，首次 Check 必 `not_run` | `tmp/repro-a2.py::a4` |
| A5 | 省略 `--review-notes` 时不提前拒绝，验证命令已执行并留下失败 check，补齐后整轮重跑 | `tmp/repro-a2.py::a5` |

## 非目标 / 人裁项

- 同批 replan「拒绝时是否保留已执行的回 Plan」：设计稿与机制 §5.2 两侧条款冲突，只报事实与人裁。
- 初始化首次基线是否仍需第二次 `baseline-apply` 人签：设计稿/机制稿内部冲突，人裁。
- 五轴复核表单化、轻量知识默认、`wf-bootstrap` user-invoked 无消费点：现有裁/设计立场，登记不修。

## 验收

1. 每条缺陷有可区分断言（repro 或单元测试），错误实现上变红。
2. 现场复走：A1 中断后重跑同一命令能完成交接（单 R、paused、WIP、writer idle、新会话可 bind R）；A3 跟随草稿成功、错误摘要得结构化拒绝且不崩溃。
3. T0 `python3 -m unittest discover -s scripts/tests -t .` 全绿；定向套件全绿。
4. `git diff` 只含本任务改动，无版本号/发行树/文档稿改动。
