# wf 单页速查：时刻 → 入口 → 人工动作 → 阻断出口

> 入口脚本是项目内 `.wf/bin/wf.py`（系统 `wf` 只转发同一脚本）；文中 `wf.py` 均指该路径。
> 表中的命令示例只作**定位**，不是用法权威；旗标拼写、字段形状与取值以 `wf help <命令>` 为准（示例与实现不一致时按 help）。

> **环境前提（先读）**：`initialize`/`bootstrap` 任务为创建基线/spec 本身，治理面自指不判复杂（以入口 `complexity_proposal` 为准）；普通任务触碰治理面、改对外契约/门禁/记录 schema、验收或审查面变化、范围明显扩张时判为复杂任务。
> **审查独立性是使用要求，不是机制门禁**：复杂任务建议换一个与实施不同的 agent/CLI；人数/署名/是否换会话由使用人把握，只进 `facts.advisory`，不阻断判定。机制只核报告有效性（结构/锚点/摘要/关闭证据/主会话复核）；完整口径见设计稿 §6.5。
> **报告是辅助输入，不是任务清单**：修复侧先质疑报告的覆盖/证据/因果，再自行复现/定位、按根因收敛到关联面；
> 不打补丁、不引入新问题、不遗留；blocking 的 `verified` 关闭须带自己的执行/产物证据（`v:`/`p:`/`d:`），
> 误报/重分类走 `disputed`；报告陈述、验收项与判断记录不能单独关闭（判断口径见 `wf-repair-loop` 0 节）。
> 只能自审时**照常审**（独立性只作 advisory）；`--unavailable` 只用于一个 reviewer CLI 都起不来，那时暂停/异常归档，不以环境不足降级为轻量。可用审查 CLI 仍建议在批准前写入 `plan.review_environment`（只作提示）。
>
> 本页只做**定位与顺序**；判断、旗标拼写、字段形状与示例见 `.wf/workflows/*.md` 与 `wf help <命令>`（**唯一权威**，本页不复述）。
> 调用权与会话绑定见设计稿 §1.3：user-invoked 入口（start/finish/bootstrap/review）只由人调用；
> **写命令一律带显式 `--task <id>`**（实例用 `--run`）；`task-new` 返回新 id。**多会话并行 = 各自带不同的 `--task`**：机制不读宿主会话 id，也没有会话锁（会话身份就是对象键）。
> 同一文件、双方都在途不阻断：先归档方提交整文件，后归档方以 `committed_by_other_task` 过 `task.work-satisfied`；只有对方显式 `stop --keep` 登记未处置 WIP 才要求先表态。
> 并行时验证命令**只跑自己的测试文件**（`python3 tests/test_x.py`）或给 `-k`/显式路径——共享 `tests/` 目录用 `discover` 会把对方的失败算到本任务头上。**若自己的测试会导入另一会话正在改的共享源码**，把该源码声明为验证输入（`input_refs`），或在该源码未改动的条件下重跑；否则这次绿可能不可复现。绑定/旧 `session-bindings` 只是非权威提示，
> 不再补默认对象；**不需要先启用**（`status` 已含 Trellis 迁移/集成与平台事实；`enable` 只是同一 doctor 的兼容名）；`.trellis/` 或仍在加载 Trellis 的集成存在时业务写命令仍会被前置门禁阻断。连续独立短任务直接在同一会话依次选择，不要求编成实例。
> 压缩或恢复原会话不是新会话；写权只作诊断，不必手工释放。

| 时刻 | 入口（由 `status` 或上一命令回显的 `next` 字段给位置） | 人工动作 / 令牌 | 常见阻断与出口 |
|---|---|---|---|
| 安装后（新项目首次） | HEAD 只需**存在**（空提交即可推进，不是门禁）；框架骨架**建议**由人按 `.wf/install/installation.json` 的 assets 提交为首个 HEAD | 人给提交授权（AI 不代提交框架资产）；不提交也能开工 | 仓库连 HEAD 都没有时 `task-start` 报 `WF_CAPABILITY_UNAVAILABLE {missing:"git HEAD"}` |
| 安装后 | `wf install`（系统命令） | 人执行；解释器由项目/全局 `python_executable` 键 + Python>=3.11 检查（给 `--python` 记 global，否则 system）；不再需要 TTY 确认 | `WF_EXECUTOR_UNCONFIRMED` → 按配置键修正或安装 Python>=3.11 |
| 诊断（可选） | `wf status`（`wf enable` 是它的 doctor 兼容名） | 不是写命令前置；只读报告 Trellis 迁移/集成状态、平台。写命令带显式 `--task` 即可 | 平台事实；Trellis 迁移见下一行 |
| Trellis 迁移未完成 | 在 `.trellis/spec` 仍在时按 `status` 的 checklist 先看 `facts.absorption`（`status --short` 省略），吸收 spec、已完成/共享 research 结论与 workspace 经验（jsonl 不吸收，journal 不整册搬运），写迁移记录并核 `acceptance_evidence=true`，再卸载 Trellis；未做完的 Trellis 任务直接忽略，不新建 Trellis 任务；清理后用 `status --deep` 核 `trellis.present=false` 并核对 `clues`（DSH/SNOW 历史说明、平台/宿主残留）；删除前按 `cleanup` 分类：`strip` 只剥内容、`review` 先备份/核引用、`delete` 只对 Trellis 专属文件且确认无其他 agent 使用 | `install` 允许并打印线索；`repair`/`uninstall` 放行；`spec`/`status`、只读子命令（`definition validate`/`run locate`/`judgments show`/`authorize show`）与草稿/预览分支（含 `review-decide --*-draft`）放行；`archive --draft --from-draft`/`--commit-delivery` 仍按正式归档阻断；`upgrade` 不因 Trellis 中断 | 业务写命令 `WF_FLOW_CONFLICT`（`.trellis/` 或仍在加载 Trellis 的集成清除后解除；精确托管块阻断、历史提及不阻断；源资料删除后不再重验，窗口关闭后不再遍历平台目录） |
| 建对象 | `task-new` / `run create` | 人给创建授权或创建输入；返回 id，后续写命令带 `--task <id>` | `WF_CAPABILITY_UNAVAILABLE`（先 initialize/bootstrap）、`WF_USAGE_INVALID`（缺 --task） |

> 计划漏项：先 `task-replan --draft`（决定绑定当前 PRD 摘要）→ 再改 PRD → 重新 `task-approve`。先改 PRD 再 `task-replan --draft` 也成立（草稿会绑定改后的摘要）；但改完 PRD 后旧草稿的摘要会失配，需按回显重出。

> **新项目第一次**：仓库只有空提交/空 README（无业务代码、无测试、无既有文档）→ `task-new --kind initialize`；
> 已有业务代码/测试/本地命令 → 人调 `/wf-bootstrap` 走存量接入。判据只这一条，别去逐个猜产物。

| 时刻 | 入口 | 人工动作 / 令牌 | 常见阻断与出口 |
|---|---|---|---|
| 规划 | **验证命令先在本地手动跑一遍再写进 PRD**（argv 里的前提最容易漏：`python -m unittest discover -s tests` 需要 `tests/__init__.py`；缺前提只能回 Plan 重批或先取 `authorize record` 扩面）。直批（**仅轻量**）：`task-approve --approve --quote <原话> --source human:<来源> --seen-digest <人看过的 PRD 摘要>`（缺摘要改走 draft；批准会自动移除未使用的 `design.md`/`implement.md` 模板占位，回显 `removed_template_placeholders`；旗标/字段形状见 `wf help task-approve`）；复杂任务用下面的草稿路径（design/implement 须在草稿落盘时绑定）；或草稿：`--draft --out .wf/.runtime/drafts/<task-id>/approve.json` → `--from-draft <同一路径> --quote <原话> --source human:<来源>`（plan-q 用 `--plan-answers`；文档规范化差异加 `--normalize-equivalent`） | 人给批准原话；`--seen-digest` 绑定人看到的 PRD（把它当成"PRD 的 sha256"也可以：**带 `sha256:` 前缀**、取 `--draft` 回显的 `object_digest` 原样传最稳），不符即拒；复杂任务的 design/implement 用草稿路径绑定 | `WF_APPROVAL_MISSING`、`WF_TEMPLATE_INCOMPLETE`、`WF_SEMANTIC_DECISION` |
| 开工 | `task-start` | AI 在授权内推进（规划已由人批准；不需要再叫人敲一次） | `WF_APPROVAL_MISSING`、`WF_WORKSPACE_UNRESOLVED`、`WF_SPEC_INCOMPLETE`（只针对显式 `--none` 与命中冲突、已策展实质变化/元数据坏；未策展只进 facts，Check 自动登记） |
| 初始化任务实施后 | 先开工（`task-start`）再在批准触碰面内**把内容写到目标路径**，然后 `baseline-apply --files … --preview --out …`（读工作树生成提案，不是让你写 proposal JSON；入口不再补 `project_id`）→ 人签摘要 → `--decision`；内容与提案一致的文件只报 `unchanged` | 人批提案摘要 | `WF_SEMANTIC_DECISION`（initialize 需先 baseline-apply） |
| 实施 | 项目自己的工具 | — | 单点扩面 `authorize record`（choice=expand）；规则文件 K6⑤ 先取得人同意（开工 facts 的 `repo_rules_hits` 已提前点名，不要等归档才发现） |
| 规则加载 | `spec --file <路径>`；多份 `spec --files`（**多值一律逗号/分号分隔，不接受空格分词**；路径含这些字符时改用 `--files-from <清单文件>`）；命中规则先策展（具体命中由机制登记；**未策展只进 `facts.spec.uncurated`、不阻断**；通配命中在 Check 按实际交付路径判定并自动登记）；读取正文是 AI 指引，不留回执，压缩/换会话后按纪律重读 | — | `WF_SPEC_INCOMPLETE`（截断提示；已策展内容与锚点不符、元数据不可解析对已策展条目阻断；无关条目只提示） |
| 检查 | `gate` 是可选的时点核对，`--due` 取值 before_execute / before_check / before_archive / after_archive，缺省 `before_archive`；人工/直接验收默认用 `task-check --accept <id> --conclusion <passed/failed> --reason <依据> --source human:<来源> --seen-digest <人看过的交付摘要> --seen-plan-version <批准版本>`（缺一项改走 decision-draft）；批准规划声明 `observation_allowed: true` 的项可由 AI 观察证据（`source=ai:observation` + `observation:{paths,digests}`）代替，未声明仍只接受人签（机读结果加 `--json`：非 JSON 输出把事实拼成一行给人看） **补充**已写的 notes（复杂任务必须有双轴 notes；轻量任务可 `--self-review` 一句或省略；`--accept` 不替代复杂任务的 notes；验收项挂了验证 id 时由验证结果自动判、不需要 `--accept`）；双轴审查仍用 `--review-notes-draft --out notes.json` → 改结论 → **单段**：`task-check --review-notes <回显的绝对路径>`（直接进 finish）；**两段式**（同一锚点/内容下不重跑验证）：先 `task-check --prepare`（跑 argv 验证并存证）再 `--finalize --review-notes notes.json`——没 `--prepare` 直接 `--finalize` 会被 `WF_ACTION_INCOMPLETE` 退回；已有成果用 `--reuse <路径>` | 双轴结论由 AI 写；人工验收/直接验收由人给 `--decision`；`--finalize` 同锚点/内容复用，锚点/内容变即重准备 | `WF_CHECK_FAILED/STALE`、`WF_RECORD_INVALID`、`WF_VERIFICATION_UNREADY` |
| 审查（复杂） | `review-launch` → `review-import` → `review-decide` | 人打开 reviewer 会话（建议换一个不同的 agent/CLI）；外发确认 `authorize record`（choice=export） | `WF_REVIEW_INVALID/UNAVAILABLE/FAILED` |
| 知识/复盘 | `task-knowledge`（无知识提议时 Check 自动 `no-update`）；有返工才 `task-retrospect`（审查 fail 不单独触发） | 知识处置由 AI 在授权内判（可合法 `no-update`，不是人裁判点）；复盘结论要覆盖返工触发集合 | `WF_ACTION_INCOMPLETE`、`WF_SEMANTIC_DECISION` |
| 收工（正常归档） | 草稿形状：`draft[]` 里 `finish` 条目 `{choice,subject,reason,source,object_digest:""}`、`commit` 条目 `subject` 是**路径数组**（`object_digest` 留空是口径，不是漏填）。Check 日志默认不入库（`record_ignored` 会列出；要全量保留加 `--include-check-logs`，或由人取消忽略）。直收工：`archive --commit-delivery --quote <原话> --source human:<来源> --seen-paths <人看过的路径>`（缺路径改走 draft）；或草稿：`archive --draft --out .wf/.runtime/drafts/<task-id>/finish.json` → `--from-draft <同一路径> --quote <原话> --source human:<来源>` | 人给 finish + commit 授权；直收工仍走 K6（删除/规则确认缺失即拒）；`--seen-paths` 绑定人看到的交付集合；内容已变的 `preexisting_in_scope` 默认进 commits（含本任务修复；文件粒度不可拆，人的原改动一并提交，授权里说明）；内容未变只作 `preexisting_suggested_entry`，要接手加 `--include-preexisting` 或加入 commits | `WF_COMMIT_NOT_AUTHORIZED`、`WF_DELETE_NOT_AUTHORIZED`、`WF_REPO_RULES_NOT_AUTHORIZED` |
| 今天先停 | `task-pause`（保存暂停原因与待办） | 人决定休息；未提交改动不影响暂停 | `WF_BINDING_MISMATCH`（对象已结束） |
| 收工处置改动（提交/移交/返还/保留） | `stop`：一次可给**多个路径组**——第一条 `choice=commit` 的 `subject` 是提交子集，后续 `choice=keep` 条目是保留子集，`choice=commit` 条目仍是提交授权；也可单选 commit/transfer/reverse/keep。形状与示例以 `wf help stop` 为准，`stop --draft` 会预填骨架 | 人给去向与分组决定；keep 需未验证风险与待处置项；两组不得重叠/遗漏；subject 是字面路径，动态路由名含 `[]` 也按字面接受 | `WF_WIP_UNRESOLVED`、`WF_COMMIT_NOT_AUTHORIZED`、`WF_SEMANTIC_DECISION`（分组重叠/遗漏或旧 WIP 未覆盖） |
| 未完成收工就关闭 | 新会话 `status` / `status --short` | 人核对残留并受控恢复：直接 `status`→`task-resume` 接着做（会话写权已退役，没有可释放的记录）；记录损坏时才 `wf repair`（预览+令牌）→ 实例先 `run resume` → `task-resume` | `WF_WORKSPACE_UNRESOLVED`、`WF_HISTORY_UNRESOLVED` |
| 换会话后要回到在途对象 | 直接带 `--task <id>` 继续（`wf ready` 列可接续候选；没有 `bind` 命令，对象由命令行给出） | 人选择接续对象 | `WF_TARGET_MISSING`（对象不存在） |
| 对象结束 → 下一对象 | 直接 `task-new`；需要保留进度时用 `task-pause`；写命令带显式 `--task`/`--run` | 人选择下一对象；写权不是前置，无需先释放 | `WF_TARGET_MISSING`（对象不存在）、`WF_USAGE_INVALID`（缺 --task） |
| 交接留痕（**可选**，不阻断并行写） | 在任务记录写进度；接收方直接带 `--task <id>` 继续 | 多会话可并行写同一项目；交接不是写权转移，不交换 key | `WF_TARGET_MISSING`（对象不存在） |
| 实例 | `run advance` / `run finish` / `run terminate` | 人判步骤答复；终止处置计划 | `WF_HISTORY_UNRESOLVED`、`WF_OUTPUT_MISSING`、`WF_SEMANTIC_DECISION` |
| 维护 | `wf upgrade` / `wf repair` / `wf uninstall` | 人执行确认令牌；`repair` 需人确认 | `WF_RELEASE_CONFLICT`、`WF_PERSISTENCE_FAILED` |

> 草稿落点：决定草稿（approve/finish/stop/authorize/judgments/plan-answers/reuse）放 `.wf/.runtime/drafts/<task-id>/`（按对象隔离，不入库、不进报告面；以 `--out` 回显的 `facts.path` 为准）；`--review-notes` 用 `--review-notes-draft --out` 回显的绝对路径读取（任务目录不是隐式解析根；放错目录会作为外来路径出现在报告面）。`--out` 两种落点都合法，但按此分工。
> **路径解析**：`--out` 写到哪由回显 `facts.path` 给出；**裸文件名按任务目录**，带目录的相对路径按 cwd（`.wf/` 前缀按项目根）。读入同样：任务上下文的裸文件名先任务目录、再 cwd；带目录按 cwd；实例/定义命令无任务目录，裸文件名按 cwd。**落在 `.wf/tasks/<非当前任务目录>` 的目标直接 `WF_PATH_INVALID`**——别自己拼目录名，用 `--out` 回显。完整规则只在 `session-flow` 的「草稿/输入的路径解析」一节。
