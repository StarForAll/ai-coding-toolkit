# 知识流程（knowledge-flow）

> 本地 spec 的准入、策展、读取、变更与统计。默认路径不依赖外部 MCP、索引服务或知识图谱；
> 全部操作在项目内以文件与只读 Git 事实完成。

## 门禁（required，定义在 `gates.py`）

- `task.spec-loaded`（required · repeatable，due=before_execute）：批准触碰面命中的规则必须**策展**；读取正文是 AI 的判断指引（`uncurated` 只作事实，不阻断）；
  只有已策展文件的当前内容与锚点记录不符、或**命中本任务/已策展**的元数据不可解析才阻断（`WF_SPEC_INCOMPLETE`）；
  **预算截断不是门禁失败**：入口返回 `facts.truncated` 并提示"依赖前逐个 `--file` 读全"，截断只说明这次没装入全部正文，不写成"已完整读取"，也不据此判 pass；
  元数据不可解析对命中本任务或已策展条目阻断（开工与 Check 共用同一规则有效性判据；无关条目只提示），
  `spec --matched` 只对 `matches=true` 的元数据坏条目拒绝；无关条目列 `facts.unparsed` 警告。
  **非法 glob 按条失效**：只作 `path_warnings`，合法路径继续生效，不阻断本任务。
- `task.knowledge-disposed`（required · once，due=before_archive）：收工前必须有知识处置；
  无知识提议时入口自动写 `no-update`（已登记例外）。

## 核实与巡检提示

- `wf status --task <id>` 的完整视图列当前规则的到期和未核实事实。项目总览 `wf status` 提示何时值得巡检。
- 人按需运行 `wf inspect` 查看策展引用统计和回收候选，并判断何时核实、回收或更新。提示不改变规则内容锚点、依赖保护或归档结论。

## 控制记录（control，缺了不阻断写入）

### control.spec.update [record · repeatable]

- 时点：知识变更动作结束
- enforcement: `wflib/spec.py::apply_change_plan`（`wflib/tasks.py::cmd_spec_update` 调用）
- 动作：按任务内已记录的变更成组写 spec 文件、元数据与索引；update/merge/rename/delete/disable 的 `before_digests` 是起草时读到的旧文件身份（来自 `spec --file` 的 digest），与动作开始时机制取得的执行前像分开核对；`reference_dispositions` 只解除本次 `old_paths` 所列规则的依赖。首个业务写入前完成结构/目标/依赖/处置范围预检，并把固定步骤、目标、前像与预期后像保存在本任务的规范局部恢复状态（不占用任务级 `pending_operation`）。部分失败后同一变更文件可续做：已完成步骤/目标按预期后像跳过，剩余目标继续，未知或冲突内容保留现场交人处置；同批共享结构文件合并同步，其他任务合法推进的独立变化可受控合并。局部恢复状态允许诊断、暂停、恢复、停止与独立 Check，但存在时 `status`/`ready`/`gate`/`task-check` 必须显示未完成责任且不得宣称可直接收工；归档预览显示该计划，正式归档前须先沿回执恢复计划。若原归档业务已入库，按同一变更文件续做、重跑 Check，再确认新的归档草稿。显式与自动 `no-update` 都不得掩盖未完成或已发生的规范变更；规范操作成功后登记 `knowledge_activity`（含本次实际写入路径 `written_paths`，只有确实同步过的结构文件才归本任务）。
- 出口：活动依赖未解除 → `WF_SEMANTIC_DECISION`（先解除/推迟/指定替代）；无关规则处置 → `WF_RECORD_INVALID`；起草依据缺失/不匹配或写入中断 → 拒绝静默覆盖并保留现场；路径非法 → `WF_PATH_INVALID`。

### control.task.curate [record · repeatable]

- 时点：策展写入动作结束
- enforcement: `wflib/tasks.py::cmd_task_curate`
- 动作：把选定 spec 的路径、摘要、用途与时间写入任务策展清单；Plan 选、执行中补。
- 出口：文件缺失 → `WF_PATH_INVALID`；清单缺失不等于零引用，须显式写入空数组。

### control.task.knowledge-dispose [record · repeatable]

- 时点：知识处置动作结束
- enforcement: `wflib/tasks.py::cmd_task_knowledge`
- 动作：记录 `no-update` 或 `updated` 及具体变更；「无更新」也是实际处置。
- 出口：缺处置记录 → `WF_ACTION_INCOMPLETE`（gate 要求补 `task-knowledge`；不是需人裁决）；不得以空建议冒充规则。
