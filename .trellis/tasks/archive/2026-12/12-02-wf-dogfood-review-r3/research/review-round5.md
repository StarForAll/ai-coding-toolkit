# 第五轮外部审查（a/b 两组）的复核与修正

基线：r3 前四轮修正之后的工作树（未提交）。

## 1. 逐条判定

| 条目 | 判定 | 依据 / 处理 |
|---|---|---|
| a.1 项目数据声明表与设计稿 §7.1 错位 | **成立** | `protocol/project_data.json` 缺 `.wf/workflow-runs/`、`.wf/preparations/`，而设计稿 §7.1 已把它们列为项目数据；实际靠 `_is_control_record` 硬编码兜底。已补声明表，并在设计稿 §4.2 固定职责授权里登记「实例步骤产物」这一类 |
| a.2 `run finish` 授权指引没跟上记录组扩容 | **成立** | `instance-flow` 的 `control.run.finish`、`run finish` 帮助仍写“实例记录与快照”。已改为“记录 + 定义快照 + 已落盘声明产物”，并指向 `run finish --draft` 取全路径 |
| a.3 `wf-review` 可读面枚举过期 | **不成立（已修）** | 第四轮已把 `readable_scope.artifacts` 写进步骤 2 的补读枚举（当前第 29 行）。该条按旧版本报告，无需再改 |
| b.1 跨步骤验证缺少同一份来源判定 | **成立（高）** | 推进核 `wf-verifications:v1`、批准在可解析时核 invocation/cwd，但 Check 只重读 `project_file`、不重读 `step_output`。已在 Check 的 `step_output` 分支重读上游产物并核声明 id/调用/目录；新增 `runs.step_output_source_path` 供两侧共用 |
| b.2 中断恢复可能把缺产物实例报成已持久化 | **成立（高）** | 重入按“此刻还在磁盘上的文件”重算提交组。已改为首次结束把记录组固定进 `closing.record_group`，重入按同一组核对；文件消失或存在但未授权都算缺件。首次未授权、提交失败回退两条路径也会先固定该组 |
| b.3 可略动作的人判与结果可矛盾 / 动作产物不随契约 | **成立（高）** | ①人答 `no` 仍可 waived：约定 `skip.decision_point` 第一个选项为“允许略过”，答复非该选项时 `waived` 不成立（机制稿 §7.1 同批登记）；②动作 `inputs`/`outputs` 已随契约落盘。**残余**：动作级产物被后续动作 `from: action` 消费时，运行时仍不核产物存在——需要给动作结果记录 outputs，属独立改动，本轮未做 |
| b.4 显式空 `readable_scope` 被默认值放大 | **成立（高）** | 深合并逐键下沉保留 `business_code: ["**"]`，发起又重塞实例产物。已把 `readable_scope`/`exclusions` 改为整键替换；显式给 scope 时只保留其与声明产物的交集，不再自动展开 |
| b.5 实例接续时 `status.next` 不稳 | **成立（P2）** | 实例分支丢了 `approved`，并把所有 `terminal` 当只读。已修：暂停→`run resume`；`persist_pending`→`finish` 续做（带 `--draft`）；已批准任务与普通任务同一 `approved` 口径；`facts.run` 增 `action_state` |
| b.6 宽 glob 把已确定命中的 spec 推到 Check | **成立（P2）** | `spec_read_state` 只要有通配就整体 `deferred`。已改为分别计算具体路径命中：具体路径已命中规则即要求开工前策展/读取，宽 glob 只推迟它自己尚未确定的路径 |

## 2. §1.1 判断

- 「默认规则、正面授权」：准确，保留。
- 「判据句、固定流转程序化」：方向准确，补了适用面限定（只对已承诺且有消费点的结果程序化；语义决定只核形制与执行）。
- 「指令分工、指引就地」：原则准确；本轮未再删 skill 路由表（它写的是“读完后判断什么”，不是状态机），但修了 help 两处漂移（`run create` 的 `skip_basis` 不存在、`run finish --draft` 的 commit 骨架缺决定必填字段）。
- 「什么交人、封闭清单」：补了 `judgments` 的 `ask_always` 作为既有扩展；“人给决定 / 人亲自调用 / AI 转录”三层原文已有，保留。

## 3. 未改项

- 动作级产物的下游消费核验（见 b.3 残余）。
- 复杂任务审查组合可用性的提前呈现、连续小任务的会话轮换成本：属体验/流程观察，未在本轮改机制。

## 4. 验证

见 `research/verification.md` 的「第五轮」小节。
