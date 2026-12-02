# 第六轮外部审查（a/b 两组）的复核与修正

基线：r3 前五轮修正之后的工作树（未提交）。

## 1. 逐条判定

| 条目 | 判断 | 依据 / 处理 |
|---|---|---|
| a.1 换命令接续结案 | **成立（P1）** | `run terminate` 能接 `run finish` 留下的 `persist_pending`，按异常终止规则提交并报 `persisted=true`。已修：`closing.mode` 绑定续做命令（normal→finish、abnormal→terminate），换命令按 `WF_SEMANTIC_DECISION` 拒绝 |
| a.2 最终提交的产物可能是未审字节 | **成立（P1）** | 产物只在 satisfied 时核存在。已修：`step_results[].outputs[].digest` 记录当时字节摘要，`run finish` 收尾重核除存在外还比对摘要，替换后的产物不能作为最终提交 |
| a.3 合法替代在 Check 卡死 | **成立（P1）** | 推进/批准接受 `skip.downstream` 的替代文件，Check 只从原步骤 outputs 解析。已修：新增 `_replacement_path`，`step_output_source_path` 在原产物不可用时解析声明的替代；批准侧改为委托同一解析 |
| a.4 动作依赖不约束完成结果 | **成立（P1）** | `required=false` 的上游动作 pending、下游 done 仍通过。已修：Check 计算最终动作结果，下游 done 引用未 done 的上游动作时列出 `action_dependencies` 并阻断 |
| a.5 单 reviewer 声明被默认槽位打乱 | **成立（P2）** | 默认请求预填两个 slots，`reviewers: 1` 被忽略；且用实施 CLI 是否在 `review_environment` 里告警。已修：默认不预填 slots，数量由 `reviewers` 决定；告警只核声明的 reviewer CLI 是否在名单 |
| a.6 `--short` 与完整视图冲突 | **成立（P2）** | 实例 `--short` 分支未传批准事实。已修：短视图与完整视图用同一 `_is_approved_plan` 与同一投影 |
| a.7 缺件拖到最贵时才挡 | **成立（P2）** | 归档预检把实例产物放在最终门禁与提交授权之后。已修：移到预检最前（产物 → 最终门禁 → 步进 → 授权） |
| a.8 进度勾选触发人签 | **不采纳（设计级）** | `plan_version` 覆盖三件套整文件字节是 §5.3 的批准绑定；把 implement.md 移出批准面或按"进度段"豁免是改变人签边界的语义变更，需人裁定。已登记为建议，不在本轮单方面放宽 |
| b.1 宽 glob 推迟语义文档未同步 | **成立** | 四处登记位仍写无条件推迟。已同步 `task-flow`、机制稿、设计稿 §4.3、`wf-continue`：具体路径已命中即开工前策展/读全，宽 glob 只推迟自己尚未确定的路径 |
| b.2 新分支的第二个出口是死出口 | **成立** | "写明依据后重跑"没有落盘通道。已删掉，改为指向 `task-curate` 的 purpose 写法，或回 Plan 修正触碰面 |

## 2. 本轮改动面

- `runs.py`：`closing.mode` 绑定续做命令；产物摘要记录与收尾比对；`_replacement_path` 提取；
  `step_output_source_path` 解析替代；`_run_artifact_files` 等沿用。
- `tasks.py`：`_prior_step_artifact_path` 委托统一来源解析；归档预检顺序前移。
- `check.py`：`action_dependencies` 核对。
- `review.py`：默认请求不预填 slots；`review_environment` 告警只核 reviewer CLI。
- `cli.py`：实例 `--short` 分支补批准事实。
- 文档：机制稿（结案方式/产物摘要/动作依赖/来源解析/预检顺序/槽位/短视图）、
  `task-flow`、设计稿 §4.3、`wf-continue`。

## 3. 验证

见 `research/verification.md` 的「第六轮」小节。

## 4. 残余

- a.8：`plan_version` 对 implement.md 进度勾选的敏感度，需人裁定是否把进度内容移出批准面。
- 动作级产物被 `from: action` 消费时的"产物存在"核验（第五轮已登记）：本轮只核动作完成状态，
  未记录动作产物的字节/存在。
