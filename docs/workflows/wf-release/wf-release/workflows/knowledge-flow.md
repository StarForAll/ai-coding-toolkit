# 知识流程（knowledge-flow）

> 本地 spec 的准入、策展、读取、变更与统计。默认路径不依赖外部 MCP、索引服务或知识图谱；
> 全部操作在项目内以文件与只读 Git 事实完成。

## 门禁（required，定义在 `gates.py`）

- `task.spec-loaded`（required · repeatable，due=before_execute）：批准触碰面命中的规则必须**策展**；读取正文是 AI 的判断指引（`uncurated` 只作事实，不阻断）；
  只有已策展文件的当前内容与锚点记录不符、或**命中本任务/已策展**的元数据不可解析才阻断（`WF_SPEC_INCOMPLETE`）；
  **预算截断不是门禁失败**：入口返回 `facts.truncated` 并提示"依赖前逐个 `--file` 读全"，截断只说明这次没装入全部正文，不写成"已完整读取"，也不据此判 pass；
  元数据不可解析开工只提示（`facts.spec_unparsed`），Check 对命中本任务或已策展条目阻断（无关条目只提示），
  `spec --matched` 只对 `matches=true` 的元数据坏条目拒绝；无关条目列 `facts.unparsed` 警告。
  **非法 glob 按条失效**：只作 `path_warnings`，合法路径继续生效，不阻断本任务。
- `task.knowledge-disposed`（required · once，due=before_archive）：收工前必须有知识处置；
  无知识提议时入口自动写 `no-update`（已登记例外）。

## 控制记录（control，缺了不阻断写入）

### control.spec.update [record · repeatable]

- 时点：知识变更动作结束
- enforcement: `wflib/spec.py::apply_changes`（`wflib/tasks.py::cmd_spec_update` 调用）
- 动作：按任务内已记录的变更成组写 spec 文件、元数据与索引；改名同步活动引用，删除前逐项解除依赖。删除/合并/降级/语义冲突才由人裁决，普通新增/更新按批准范围执行。
- 出口：活动依赖未解除 → `WF_SEMANTIC_DECISION`（先解除/推迟/指定替代）；路径非法 → `WF_PATH_INVALID`。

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
