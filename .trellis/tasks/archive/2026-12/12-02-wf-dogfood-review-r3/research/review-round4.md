# 第四轮外部审查（a/b 两组）的复核与修正

基线：r3 前三轮修正之后的工作树（未提交）。

## 1. 逐条判定

| 条目 | 判定 | 依据 / 处理 |
|---|---|---|
| a.1 §4.2 内容指纹未同步 | **成立** | 设计稿「内容指纹（唯一定义）」的检查对象清单没有 step_artifact，排除清单又写着"实例游标/执行结果"，读者会归错侧。已把「实例步骤声明的 `step_artifact` 产物（按实例专属落点解析）」写进检查对象，并把排除项限定为"实例游标与执行记录本身（不含声明产物）" |
| a.2 两处注释写反 | **成立** | `check.content_paths` 与 `runs.task_step_artifact_paths` 的注释都说"不纳入内容指纹…不会失效"，而代码正是纳入。已改为"纳入指纹后，产物在 Check 之后被替换会让旧 Check 失效" |
| b.1 审查材料看不到实例产物 | **成立（高）** | `content_paths` 已含产物，但材料 diff 仍只取 `delivery_set`，且读面校验把 `.wf/` 一律挡掉。已把声明产物加入 `readable_scope.artifacts`（入口按任务记录算出、不接受请求注入），允许 reviewer 只读核对；不自动外发正文，材料三类不变 |
| b.2 prior_step 不消费验证协议 | **成立（高）** | 运行时只核文件存在。已在推进时要求上游产物带 `wf-verifications:v1` 并声明该验证；批准时若产物已可解析，再核其 invocation/cwd 与计划一致 |
| b.3 `run finish` 无草稿入口 | **成立（中）** | 新增 `run finish --draft`：只读列出记录组（记录 + 快照 + 已落盘声明产物）与 commit 骨架，不落盘不取锁；技能与 instance-flow 指引同批改为"先 draft 再授权" |
| b.4 产物目录整体入提交组 | **成立（中）** | `_run_artifact_files` 改为只收定义声明过的 `step_artifact` 落点，不再递归整棵目录；调试/临时文件不随记录组提交 |
| b.5 `{input: name}` 不展开 | **成立（中）** | `step_contract` 按实例输入解析成真实路径（`step_artifact` 仍走实例落点）；解不出才保留声明并标未解析。`status.task.step_outputs` 因此显示实际要写的路径 |
| b.6 可选动作强制人判 | **不采纳** | §5.8 明确"可略项…人确认原因、产物及下游影响后记录'已略过'"，是具体规则；§1.1 的自主是"在既有授权内"，不包括替代人签。若要让 AI 自行决定可选动作，属改变人签边界的语义变更，需人裁定（可另立候选），不在本轮静默放宽 |

## 2. 本轮改动面

- `runs.py`：`task_step_artifact_paths` 注释修正；`_require_upstream_outputs` 核 prior_step 协议块；
  `step_contract` 展开 `{input}`；`_run_artifact_files` 只收声明落点；`run finish --draft`。
- `tasks.py`：`step_verification_problems` 增加 `ctx/task` 参数与 prior_step 块比对。
- `review.py`：`readable_scope.artifacts`（默认生成与判定侧放行）、`materials_only` 判定纳入该键。
- `check.py`：`content_paths` 注释修正。
- `cli.py`：`--draft` 注册与帮助、`--preview` 出口保留 terminate 指针。
- `workflows/instance-flow.md`、`skills/wf-continue`、`skills/wf-review`：记录组与可读面指引。
- 设计稿 §4.2/§5.8/§6.5，机制稿 §2.4/§7.1/§7.3/§9.1。

## 3. 过程发现

- `run finish --draft` 初版把局部列表命名为 `records`，遮蔽同模块的 `records`，使所有非 draft 的 finish 报
  `UnboundLocalError`。单测未覆盖该路径，repro（green）当场抓住；已改名并复跑通过。
- `run finish --preview` 的既有出口文案被改到不含 `run terminate --preview`，被 `test_cli_exit_accuracy`
  抓住；已保留原指针并补上 draft。

## 4. 已知残余

- b.6 属人签边界的设计选择，未改；建议由人裁定是否允许"无下游影响的可选动作由 AI 记录 waived"。
- `test_w3_session_identity` 既有失败仍在（基线同失败）。
