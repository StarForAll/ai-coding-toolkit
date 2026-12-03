# wf 单页速查：时刻 → 入口 → 人工动作 → 阻断出口

> **环境前提（先读）**：复杂任务（触碰治理面、改对外契约/门禁/记录 schema、验收或审查面变化、范围明显扩张）
> 默认需要两个与实施 CLI 不同、彼此也不同的审查 CLI；环境不足时按 §6.5 走单 reviewer + 人签残余风险，
> 或暂停/异常归档，不以环境不足降级为轻量。本机可用的审查 CLI 在批准前写入 `plan.review_environment`。
>
> 本页只做**定位与顺序**；判断、旗标拼写、字段形状与示例以 `.wf/workflows/*.md` 和 `wf help <命令>` 为准。
> 调用权与会话绑定见设计稿 §1.3：user-invoked 入口（start/finish/bootstrap/review）只由人调用；同一会话身份不换对象，
> 换对象走 `enable --new-session` 或新终端。连续独立短任务优先声明为一个用户工作流实例（定义内顺序步骤），
> 把换会话成本降到实例边界；换会话/短实例的上下文重载成本要如实提示。压缩或恢复原会话**不是新会话**；
> 原会话仍可查看原对象结果，但不能承接下一对象——对象结束要先处理工作区并释放写入权，再由新会话 `wf-start` 选下一对象。

| 时刻 | 入口（由 `status`/`next` 给位置） | 人工动作 / 令牌 | 常见阻断与出口 |
|---|---|---|---|
| 安装后 | `wf install`（系统命令） | 人执行；安装入口当面确认解释器（给 `--python` 记 global，否则 system）；之后变更解释器或系统 python 升级（版本/大小/mtime 变）才需 `confirm-executor`（TTY） | `WF_EXECUTOR_UNCONFIRMED` → 人在终端确认解释器 |
| 启用 | `wf enable` | 人调用 `wf-start`；换对象 `enable --new-session` | `WF_IDENTITY_UNRESOLVED`、`WF_WRITER_BUSY` |
| 建对象 | `task-new` / `run create` | 人给创建授权或创建输入 | `WF_CAPABILITY_UNAVAILABLE`（先 initialize/bootstrap）、`WF_BINDING_MISMATCH` |
| 规划 | `task-approve --draft --out .wf/.runtime/approve.json` → `--from-draft .wf/.runtime/approve.json --quote <原话> --source human:<来源>`（或 `--decision`）；有 `plan-q-<n>` 时加 `--plan-answers <文件>`；纯规范化等价用 `--normalize-equivalent` | 人批准（`object_digest`/`artifacts` 由草稿固定；plan-q 可一轮批量作答且绑定 `prd_digest`；复杂分级与审查环境同批） | `WF_APPROVAL_MISSING`、`WF_SEMANTIC_DECISION` |
| 开工 | `task-start` | 人调用（或授权内） | `WF_APPROVAL_MISSING`、`WF_WORKSPACE_UNRESOLVED`、`WF_SPEC_INCOMPLETE` |
| 实施 | 项目自己的工具 | — | 单点扩面 `authorize record`（choice=expand）；规则文件 K6⑤ 先取得人同意 |
| 规则加载 | `spec --file <路径>`；多份 `spec --files`；命中规则先 `task-curate` | — | `WF_SPEC_INCOMPLETE`（截断条目须逐份读全） |
| 检查 | `task-check --review-notes-draft --out notes.json`（notes 放任务目录） → 改结论 → 可选 `task-check --prepare`（先跑 argv 验证）→ `task-check --finalize --review-notes notes.json`；已有成果用 `--reuse .wf/.runtime/reuse.json` | 双轴结论由 AI 写；人工验收/直接验收由人给 `--decision`；`--finalize` 同锚点/内容复用，锚点/内容变即重准备 | `WF_CHECK_FAILED/STALE`、`WF_RECORD_INVALID`、`WF_VERIFICATION_UNREADY` |
| 审查（复杂） | `review-launch` → `review-import` → `review-decide` | 人打开 reviewer 会话；外发确认 `authorize record`（choice=export）；单 reviewer 需人签接受 | `WF_REVIEW_INVALID/UNAVAILABLE/FAILED` |
| 知识/复盘 | `task-knowledge`（轻量无提议时 Check 自动 `no-update`）；有触发事实才 `task-retrospect` | 知识处置由人判；复盘结论覆盖触发集合 | `WF_ACTION_INCOMPLETE`、`WF_SEMANTIC_DECISION` |
| 收工（正常归档） | `wf-finish`（人调用）→ `archive --draft --out .wf/.runtime/finish.json` → `--from-draft .wf/.runtime/finish.json --quote <原话> --source human:<来源>`（或 `--decision`） | 人给 finish + 逐路径 commit 授权；删除/规则确认走 K6；`preexisting_in_scope` 默认只作 `preexisting_suggested_entry`，**不**纳入提交；要接手加 `--include-preexisting` 或把建议条目加入 commits | `WF_COMMIT_NOT_AUTHORIZED`、`WF_DELETE_NOT_AUTHORIZED`、`WF_REPO_RULES_NOT_AUTHORIZED` |
| 日常收工（保留/转移） | `stop`（一个去向：commit/transfer/reverse/keep） | 人给去向决定；keep 需未验证风险与待处置项 | `WF_WIP_UNRESOLVED`、`WF_COMMIT_NOT_AUTHORIZED` |
| 未完成收工就关闭 | 新会话 `status` / `status --short` | 人核对残留并受控恢复：`writer acquire` 的存活探测会机械复位已死持有者；判活/不可判才走 `wf repair`（预览+令牌）→ 实例先 `run resume` → `task-resume` | `WF_WRITER_BUSY`、`WF_WORKSPACE_UNRESOLVED`、`WF_HISTORY_UNRESOLVED` |
| 对象结束 → 下一对象 | 处理工作区并释放写入权 → 新会话 `wf-start`（自动模式可 `enable --new-session`；或新终端） | 人选择下一对象；旧绑定保留为历史；压缩/恢复原会话不是新会话 | `WF_BINDING_MISMATCH`（未换会话就建新对象） |
| 交接 | 发起方先 `task-pause` 再 `writer-handover begin` → `accept` | 接收方 key + 人签决定；不要先 release；接收方先 `status --short` 核对 `handover_for_me` | `WF_USAGE_INVALID`（key typo）、`WF_BINDING_MISMATCH`、`WF_WRITER_BUSY` |
| 实例 | `run advance` / `run finish` / `run terminate` | 人判步骤答复；终止处置计划 | `WF_HISTORY_UNRESOLVED`、`WF_OUTPUT_MISSING`、`WF_SEMANTIC_DECISION` |
| 维护 | `wf upgrade` / `wf repair` / `wf uninstall` | 人执行确认令牌；`repair` 需人确认 | `WF_RELEASE_CONFLICT`、`WF_PERSISTENCE_FAILED` |

> 草稿落点：决定草稿（approve/finish/stop/authorize/judgments/plan-answers/reuse）放 `.wf/.runtime/`，不入库、不进报告面；`--review-notes` 必须放任务目录（Check 读取并在记录中绑定摘要）。`--out` 两种落点都合法，但按此分工。
