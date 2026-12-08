# wf 单页速查：时刻 → 入口 → 人工动作 → 阻断出口

> 入口脚本是项目内 `.wf/bin/wf.py`（系统 `wf` 只转发同一脚本）；文中 `wf.py` 均指该路径。
> 表中的命令示例只作**定位**，不是用法权威；旗标拼写、字段形状与取值以 `wf help <命令>` 为准（示例与实现不一致时按 help）。

> **环境前提（先读）**：`initialize`/`bootstrap` 任务为创建基线/spec 本身，治理面自指不判复杂（以入口 `complexity_proposal` 为准）；普通任务触碰治理面、改对外契约/门禁/记录 schema、验收或审查面变化、范围明显扩张时判为复杂任务。
> **审查独立性是使用要求，不是机制门禁**（2026-12-08 人裁）：复杂任务建议换一个**与实施不同的 agent/CLI** 再审一遍，要几份、要不要新开会话或换模型
> 由使用人自觉把握（同一个 agent 换会话/换模型仍算同一审查者）。机制只核**报告有效性**（结构/锚点/摘要/关闭证据/主会话复核）；
> 单一审查者、审查署名与实施 CLI 相同、报告同名、报告没到齐都只进 `facts.advisory`，**不阻断判定**、也不要求人签接受。
> 确实只能自审时走 `review-decide --unavailable` 留痕或暂停/异常归档，不以环境不足降级为轻量。可用审查 CLI 仍建议在批准前写入 `plan.review_environment`（只作提示）。
>
> 本页只做**定位与顺序**；判断、旗标拼写、字段形状与示例见 `.wf/workflows/*.md` 与 `wf help <命令>`（**唯一权威**，本页不复述）。
> 调用权与会话绑定见设计稿 §1.3：user-invoked 入口（start/finish/bootstrap/review）只由人调用；
> **写命令一律带显式 `--task <id>`**（实例用 `--run`）；`task-new` 返回新 id。绑定/旧 `session-bindings` 只是非权威提示，
> 不再补默认对象；`enable` 可选（Trellis/平台/旧 activation 核对），不是写命令前置。连续独立短任务直接在同一会话依次选择，不要求编成实例。
> 压缩或恢复原会话不是新会话；写权只作诊断，不必手工释放。

| 时刻 | 入口（由 `status` 或上一命令回显的 `next` 字段给位置） | 人工动作 / 令牌 | 常见阻断与出口 |
|---|---|---|---|
| 安装后（新项目首次） | 人确认后把框架骨架提交为首个 HEAD（按 `.wf/install/installation.json` 的 assets） | 人给提交授权（AI 不代提交框架资产） | `task-start` 报 `WF_CAPABILITY_UNAVAILABLE {missing:"git HEAD"}` |
| 安装后 | `wf install`（系统命令） | 人执行；解释器由项目/全局 `python_executable` 键 + Python>=3.11 检查（给 `--python` 记 global，否则 system）；不再需要 TTY 确认 | `WF_EXECUTOR_UNCONFIRMED` → 按配置键修正或安装 Python>=3.11 |
| 启用（可选） | `wf enable` | 不是写命令前置；只做 Trellis/平台/旧 activation 核对。写命令带显式 `--task` 即可 | `WF_FLOW_CONFLICT`/`WF_SEMANTIC_DECISION`（只影响 enable） |
| 建对象 | `task-new` / `run create` | 人给创建授权或创建输入；返回 id，后续写命令带 `--task <id>` | `WF_CAPABILITY_UNAVAILABLE`（先 initialize/bootstrap）、`WF_USAGE_INVALID`（缺 --task） |

> 计划漏项：先 `task-replan --draft`（决定绑定当前 PRD 摘要）→ 再改 PRD → 重新 `task-approve`。先改 PRD 再 `task-replan --draft` 也成立（草稿会绑定改后的摘要）；但改完 PRD 后旧草稿的摘要会失配，需按回显重出。

| 时刻 | 入口 | 人工动作 / 令牌 | 常见阻断与出口 |
|---|---|---|---|
| 规划 | 直批（**仅轻量**）：`task-approve --approve --quote <原话> --source human:<来源> --seen-digest <人看过的 PRD 摘要>`（缺摘要改走 draft）；复杂任务用下面的草稿路径（design/implement 须在草稿落盘时绑定）；或草稿：`--draft --out .wf/.runtime/drafts/<task-id>/approve.json` → `--from-draft <同一路径> --quote <原话> --source human:<来源>`（plan-q 用 `--plan-answers`；文档规范化差异加 `--normalize-equivalent`） | 人给批准原话；`--seen-digest` 绑定人看到的 PRD，不符即拒；复杂任务的 design/implement 用草稿路径绑定 | `WF_APPROVAL_MISSING`、`WF_TEMPLATE_INCOMPLETE`、`WF_SEMANTIC_DECISION` |
| 开工 | `task-start` | 人调用（或授权内） | `WF_APPROVAL_MISSING`、`WF_WORKSPACE_UNRESOLVED`、`WF_SPEC_INCOMPLETE` |
| 初始化任务实施后 | `baseline-apply --files … --preview` → 人签摘要 → `--decision`（Check 的前置） | 人批提案摘要 | `WF_SEMANTIC_DECISION`（initialize 需先 baseline-apply） |
| 实施 | 项目自己的工具 | — | 单点扩面 `authorize record`（choice=expand）；规则文件 K6⑤ 先取得人同意 |
| 规则加载 | `spec --file <路径>`；多份 `spec --files`；命中规则先读全（具体命中由机制登记策展；通配命中在 Check 按实际交付路径判定，读全即登记、未读全才 `task-curate`） | — | `WF_SPEC_INCOMPLETE`（截断条目须逐份读全） |
| 检查 | 人工/直接验收用 `task-check --accept <id> --conclusion <passed/failed> --reason <依据> --source human:<来源> --seen-digest <人看过的交付摘要> --seen-plan-version <批准版本>`（缺一项改走 decision-draft） **补充**已写的 notes（复杂任务必须有双轴 notes；轻量任务可 `--self-review` 一句或省略；`--accept` 不替代复杂任务的 notes）；双轴审查仍用 `--review-notes-draft --out notes.json` → 改结论 → **单段**：`task-check --review-notes notes.json`（直接进 finish）；**两段式**（同一锚点/内容下不重跑验证）：先 `task-check --prepare`（跑 argv 验证并存证）再 `--finalize --review-notes notes.json`——没 `--prepare` 直接 `--finalize` 会被 `WF_ACTION_INCOMPLETE` 退回；已有成果用 `--reuse <路径>` | 双轴结论由 AI 写；人工验收/直接验收由人给 `--decision`；`--finalize` 同锚点/内容复用，锚点/内容变即重准备 | `WF_CHECK_FAILED/STALE`、`WF_RECORD_INVALID`、`WF_VERIFICATION_UNREADY` |
| 审查（复杂） | `review-launch` → `review-import` → `review-decide` | 人打开 reviewer 会话（建议换一个不同的 agent/CLI）；外发确认 `authorize record`（choice=export） | `WF_REVIEW_INVALID/UNAVAILABLE/FAILED` |
| 知识/复盘 | `task-knowledge`（轻量无提议时 Check 自动 `no-update`）；有触发事实才 `task-retrospect` | 知识处置由人判；复盘结论覆盖触发集合 | `WF_ACTION_INCOMPLETE`、`WF_SEMANTIC_DECISION` |
| 收工（正常归档） | 直收工：`archive --commit-delivery --quote <原话> --source human:<来源> --seen-paths <人看过的路径>`（缺路径改走 draft）；或草稿：`archive --draft --out .wf/.runtime/drafts/<task-id>/finish.json` → `--from-draft <同一路径> --quote <原话> --source human:<来源>` | 人给 finish + commit 授权；直收工仍走 K6（删除/规则确认缺失即拒）；`--seen-paths` 绑定人看到的交付集合；内容已变的 `preexisting_in_scope` 默认进 commits（含本任务修复；文件粒度不可拆，人的原改动一并提交，授权里说明）；内容未变只作 `preexisting_suggested_entry`，要接手加 `--include-preexisting` 或加入 commits | `WF_COMMIT_NOT_AUTHORIZED`、`WF_DELETE_NOT_AUTHORIZED`、`WF_REPO_RULES_NOT_AUTHORIZED` |
| 今天先停 | `task-pause`（保存暂停原因与待办） | 人决定休息；未提交改动不影响暂停 | `WF_BINDING_MISMATCH`（对象已结束） |
| 收工处置改动（提交/移交/返还/保留） | `stop`（一个去向：commit/transfer/reverse/keep） | 人给去向决定；keep 需未验证风险与待处置项 | `WF_WIP_UNRESOLVED`、`WF_COMMIT_NOT_AUTHORIZED` |
| 未完成收工就关闭 | 新会话 `status` / `status --short` | 人核对残留并受控恢复：直接 `status`→`task-resume` 接着做（会话写权已退役，没有可释放的记录）；记录损坏时才 `wf repair`（预览+令牌）→ 实例先 `run resume` → `task-resume` | `WF_WORKSPACE_UNRESOLVED`、`WF_HISTORY_UNRESOLVED` |
| 换会话后要回到在途对象 | `bind --task <id>`（绑定只是指针；旧绑定留档） | 人选择接续对象 | `WF_TARGET_MISSING`（对象不存在） |
| 对象结束 → 下一对象 | 直接 `task-new`；需要保留进度时用 `task-pause`；写命令带显式 `--task`/`--run` | 人选择下一对象；写权不是前置，无需先释放 | `WF_TARGET_MISSING`（对象不存在）、`WF_USAGE_INVALID`（缺 --task） |
| 交接留痕（**可选**，不阻断并行写） | 在任务记录写进度；接收方直接 `bind --task <id>` | 多会话可并行写同一项目；交接不是写权转移，不交换 key | `WF_TARGET_MISSING`（对象不存在） |
| 实例 | `run advance` / `run finish` / `run terminate` | 人判步骤答复；终止处置计划 | `WF_HISTORY_UNRESOLVED`、`WF_OUTPUT_MISSING`、`WF_SEMANTIC_DECISION` |
| 维护 | `wf upgrade` / `wf repair` / `wf uninstall` | 人执行确认令牌；`repair` 需人确认 | `WF_RELEASE_CONFLICT`、`WF_PERSISTENCE_FAILED` |

> 草稿落点：决定草稿（approve/finish/stop/authorize/judgments/plan-answers/reuse）放 `.wf/.runtime/drafts/<task-id>/`（按对象隔离，不入库、不进报告面；以 `--out` 回显的 `facts.path` 为准）；`--review-notes` 建议放任务目录（读取先按任务目录、再按 cwd；放错目录会作为外来路径出现在报告面）。`--out` 两种落点都合法，但按此分工。
> **路径解析**：`--out` 写到哪由回显 `facts.path` 给出（`.wf/` 前缀按项目根、其余按任务目录），读入按 cwd（`--review-notes` 先任务目录）；完整规则只在 `session-flow` 的「草稿/输入的路径解析」一节，跨目录时两端给同一个绝对路径。
