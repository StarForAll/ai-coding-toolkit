# wf 单页速查：时刻 → 入口 → 人工动作 → 阻断出口

> 入口脚本是项目内 `.wf/bin/wf.py`（系统 `wf` 只转发同一脚本）；文中 `wf.py` 均指该路径。
> 表中的命令示例只作**定位**，不是用法权威；旗标拼写、字段形状与取值以 `wf help <命令>` 为准（示例与实现不一致时按 help）。

> **技能落点与降级入口（先读）**：`next` 里说的“宿主 skill”（`wf-finish`、`wf-review` 等）落在安装记录
> `.wf/install/installation.json` 的 `roots` 列出的目录（常见 `.agents/skills/`、`.claude/skills/`，按平台取并集）。
> **宿主没有加载这些 skill 时不等价于流程断**：命令面等价入口是 `wf-finish` → `archive`；`wf-review` →
> `review-context`（取材料与报告骨架）+ `review-import`；其余 skill 的判断指引随对应流程文档给。
> **失败/待决时读 `exit` 与 `facts.exits`**（机制稿 §11.1：`next` 承载位置、`exit` 承载失败/待决的出口；
> 码表的 `exit` 只是口径，**本命令的具体恢复动作在 `facts.exits`（该字段缺省时读 `next`）**；`facts.problems` / `facts.missing` 是逐项原因）。
> **提交失败时**：`facts.stage` 指明失败段、`facts.committed` 回显已落地提交，
> 按 `facts.exits` 重入同一命令续做——提交按精确路径幂等，不要另开对象、不要手改记录。
>
> **环境前提（先读）**：`initialize`/`bootstrap` 任务为创建基线/spec 本身，治理面自指不判复杂（以入口 `complexity_proposal` 为准）；**治理面路径命中只作提示**（2026-12-21），范围声明覆盖仍机检，风险和契约是否变化由 AI 判断并在批准决定说明；改对外契约/门禁/记录 schema、验收或审查面变化、范围明显扩张等实质条件按复杂任务；`openapi*`/`*.proto`/`schema.sql`/`migrations/**` 这类**文件名形态只是提示**（看实际 diff 判断是否改调用方契约）。
> **审查独立性是使用要求，不是机制门禁**：复杂任务另开一个独立 reviewer 会话即可（同一 CLI 的新会话也算；换不同 agent/CLI 更好，但不是前置）；人数/署名/是否换会话由使用人把握，只进 `facts.advisory`，不阻断判定。机制只核报告有效性（结构/锚点/摘要/关闭证据/主会话复核）；完整口径见设计稿 §6.5。**不要为找“不同 CLI”反复探测**：当前环境只有一个 CLI 时，用同一 CLI 的新会话继续。
> **报告是辅助输入，不是任务清单**：修复侧先质疑报告的覆盖/证据/因果，再自行复现/定位、按根因收敛到关联面；
> 不打补丁、不引入新问题、不遗留；blocking 的 `verified` 关闭须带自己的执行/产物证据（`v:`/`p:`/`d:`），
> 误报/重分类走 `disputed`；报告陈述、验收项与判断记录不能单独关闭（判断口径见 `wf-repair-loop` 0 节）。
> **实施/修正主体原则（设计稿 §6.5）**：实际实施/修正的 agent 对代码、修法、修复面和自审结论负责；审查报告只作证据/约束，不替你决定修法或填写自审 notes；验证结果是证据不是结论。**审查轮次绑定（A2，2026-12-21）**：发起空新轮（无已导入报告、主会话复核、判定或处置记录）不使旧 pass 失效；新轮一旦有记录证据，旧 pass 不再绑定当前对象（已导入 blocking 仍由全历史 C2 阻断）。
> 只能自审时**照常审**（独立性只作 advisory）；`--unavailable` 只用于一个 reviewer CLI 都起不来，无豁免时暂停/异常归档，不以环境不足降级为轻量。人明确豁免时用 `review-decide --unavailable <声明> --waiver <人签文件>`（`by: human:<来源>`/`at`/`quote`/`source`/`round`，绑定当前 Check）；机器不得自行豁免。可用审查 CLI 仍建议在批准前写入 `plan.review_environment`（只作提示）。
>
> 本页只做**定位与顺序**；判断、旗标拼写、字段形状与示例见 `.wf/workflows/*.md` 与 `wf help <命令>`（**唯一权威**，本页不复述）。
> 调用权与对象见设计稿 §1.3：user-invoked 入口（start/finish/bootstrap/review）只由人调用；
> **写命令一律带显式 `--task <id>`**（实例用 `--run`）；`task-new` 返回新 id。**多会话并行 = 每个会话各自带显式 `--task`**：不同对象各带各的 id；**同一对象也可由多个会话接续处理**（各自带同一个 `--task`，不要求另建对象或拆分工作；同一对象记录写由对象级锁串行化，不同对象可并行；维护/跨对象操作用 `.wf-lock` 排他）。机制不读宿主会话 id，也没有会话锁；对象只由显式参数给出。
> 同一文件、双方都在途不阻断：先归档方提交整文件，后归档方以 `committed_by_other_task` 过 `task.work-satisfied`；只有对方显式 `stop --keep` 登记未处置 WIP 才要求先表态。
> 并行时验证范围是个**权衡**：先跑受影响范围（自己的测试文件、`-k`/显式路径）成本最低，也能避免把对方**当前**的失败算到本任务头上；需要全量回归时，先确认对方改动状态（或等其归档），并把自己测试会导入的共享源码声明为验证输入（`input_refs`）——**若共享源码正被另一会话改**，这次绿可能不可复现，先在该源码未改动的条件下重跑或如实声明。对象只由显式 `--task <id>`/`--run <id>` 给出（绑定文件读取已删除，旧 `session-bindings`
> 目录只是运行态残留），不补默认对象；**不需要先启用**（`status` 已含平台/安装/Git 等事实）；Trellis 只在首次接入（initialize/bootstrap）任务一次性迁移与清理，完成后普通任务不再检测。连续独立短任务直接在同一会话依次选择，不要求编成实例。

| 时刻 | 入口（由 `status` 或上一命令回显的 `next` 字段给位置） | 人工动作 / 确认物 | 常见阻断与出口 |
|---|---|---|---|
| 起点（诊断/选对象） | `wf status` | 不是写命令前置：只读报告平台、安装/Git 与活动任务；Trellis 只在首次接入（initialize/bootstrap）任务一次性迁移/清理，完成后不再检测。写命令带显式 `--task` 即可 | 平台事实；Trellis 迁移/安装等维护动作见文末「不在此页导航的命令」 |
| 建对象 | `task-new` / `run create` | 人给创建授权或创建输入；返回 id，后续写命令带 `--task <id>` | `WF_CAPABILITY_UNAVAILABLE`（先 initialize/bootstrap）、`WF_USAGE_INVALID`（缺 --task） |

> 计划漏项：先 `task-replan --draft`（决定绑定当前 PRD 摘要）→ 再改 PRD → 重新 `task-approve`。先改 PRD 再 `task-replan --draft` 也成立（草稿会绑定改后的摘要）；但改完 PRD 后旧草稿的摘要会失配，需按回显重出。

> **新项目第一次**：仓库只有空提交/空 README（无业务代码、无测试、无既有文档）→ `task-new --kind initialize`；
> 已有业务代码/测试/本地命令 → 人调 `/wf-bootstrap` 走存量接入。判据只这一条，别去逐个猜产物。
> 宿主没有技能通道时，bootstrap 的等价 CLI 入口是 `task-new --kind bootstrap`（仍由人发起）。
> `run terminate` 的记录组随终止决定授权（逐次提交授权已退役，不再要求额外 `choice=commit` 条目）；固定记录组与内容身份逐路径核对；空计划同样适用。旧格式缺内容身份或固定记录组时才列出 `missing_records`/`uncovered`。
> `run terminate --preview` 逐任务列出 `uncommitted`、`commit_contents`、带预览内容身份的 `disposition_draft`（`{preview_digest, contents, changes}`）与 `decision_draft`（**结构化 `task` 已预填**）。内联 `decision_ref` 与独立决定同一契约（必填字段/来源/时间/理由、无 TODO；对象只由结构化 `task` 判定，`subject` 自由表述）。每个放弃任务的去向、内容身份、共享引用在写 `closing` 前全部预检，失败零写入；逐次提交授权已退役，disposition 的 commit 去向即授权提交；`--decision` 只授权**父实例记录组**，子任务业务文件授权写在 `plan[].decision_ref`；同一计划可重入续做。
> 记录组被拒时按 facts 分类处置：`missing_files`（缺件）、`content_problems`（固定快照/定义源/必需产物与记录摘要不符）、
> `index_conflicts`（这些路径上有你自己的独立暂存，工具不覆盖）都**不能靠补授权解决**，要恢复被记录的那份字节或自己处置暂存；
> 只有 `uncovered` 补 `--decision` 后重入。`run finish`/`run terminate` 同口径，且都在写 done 之前拒绝。

| 时刻 | 入口 | 人工动作 / 确认物 | 常见阻断与出口 |
|---|---|---|---|
| 规划 | 验证命令只在**规划期核 argv/cwd 形态与依赖归属**：命令要用的文件/目录属于本任务就写进 `touch_paths`（如 `tests/**`，由本任务建立）；实际就绪在**消费时点**核（`consume_at=start` 开工核、`consume_at=check` Check 核）。未就绪给 `WF_VERIFICATION_UNREADY`，出口是补设施 / 回 Plan 收窄（人签）/ 暂停或异常归档。草稿（唯一通道）：`--draft --out .wf/.runtime/drafts/<task-id>/approve.json` → `--from-draft <同一路径>`（`--quote`/`--source` 可选；plan-q 用 `--plan-answers`；仅排版/说明变化可由 AI 记录机械修订等价理由） | 摘要与产物由草稿落盘时绑定（`--draft` 回显的 `object_digest`），不符即拒 | `WF_APPROVAL_MISSING`、`WF_TEMPLATE_INCOMPLETE`、`WF_SEMANTIC_DECISION` |
| 开工 | `task-start` | AI 在授权内推进（规划已由人批准；不需要再叫人敲一次） | `WF_APPROVAL_MISSING`、`WF_WORKSPACE_UNRESOLVED`、`WF_SPEC_INCOMPLETE`（只针对显式 `--none` 与命中冲突、已策展实质变化/元数据坏；未策展只进 facts，Check 自动登记） |
| 初始化/接入任务实施后 | 先开工（`task-start`）再在批准触碰面内**把内容写到目标路径**，然后：`baseline-apply --task <id> --files "<逗号分隔的同一串路径>" --preview --out .wf/.runtime/drafts/<task-id>/baseline.json`（读工作树生成提案，不是让你写 proposal JSON）→ 人填该文件的 `reason`（`source`/`quote` 可选）（**本命令没有 `--from-draft/--quote`**）→ `baseline-apply --task <id> --files "<与预览逐字相同的同一串>" --decision <同一文件>`。内容与提案一致的文件进 `skipped`（与 `unchanged` 同一列表）且不重复写入——本流程是"先写内容再 apply"，所以**首次 apply 的 `written` 为空是幂等结果，不是漏做**（`skipped`/`unchanged` 列出已等于提案的路径） | 人批提案摘要 | `WF_SEMANTIC_DECISION`（**initialize 与 bootstrap 都需先 baseline-apply，Check 才核得到基线与配置**） |
| 实施 | 项目自己的工具。**机制不存进展字段（Check 判工作树与交付面）；判断留痕写 `judgments add`（kind 见 `wf help judgments`）、复杂任务可勾 `implement.md` 复选框；被打断用 `task-pause --reason`**；改正文等于改批准快照（按规划变化处理，见 `wf-continue`「实施期」） | — | 单点扩面 `authorize record`（choice=expand）；规则文件没有单独的确认动作（K6⑤ 与 `authorize record choice=repo_rules` 均已退役）——随本次提交授权覆盖该路径即可 |
| 规则加载 | `spec --file <路径>`；多份 `spec --files`（**多值一律逗号/分号分隔，不接受空格分词**；路径含这些字符时改用 `--files-from <清单文件>`）；命中规则先策展（具体命中由机制登记；**未策展只进 `facts.spec.uncurated`、不阻断**；通配命中在 Check 按实际交付路径判定并自动登记）；读取正文是 AI 指引，不留回执，压缩/换会话后按纪律重读 | — | `WF_SPEC_INCOMPLETE`（截断提示；已策展内容与锚点不符、元数据不可解析对已策展条目阻断；无关条目只提示） |
| 检查 | `gate` 是可选的时点核对，`--due` 取值 before_execute / before_check / before_archive / after_archive，缺省 `before_archive`；人工/直接验收用 `task-check --decision-draft --out <文件>` 生成骨架，人填结论后以 `--decision <文件>` 提交（摘要/锚点由入口填）；批准规划声明 `observation_allowed: true` 的项可由 AI 观察证据（`source=ai:observation` + `observation:{paths,digests}`）代替，未声明仍只接受人签（机读结果加 `--json`：非 JSON 输出把事实拼成一行给人看） **补充**已写的 notes（复杂任务必须有双轴 notes；轻量任务可 `--self-review` 一句或省略；直接验收不替代复杂任务的 notes；验收项挂了验证 id 时由验证结果自动判）；双轴审查推荐**验证先行两段式**：`--prepare` 先跑 argv 验证并存证 → 实施者用 `--review-notes-draft --out notes.json` 取骨架并写自己的双轴结论 → `--finalize --review-notes notes.json`（同一锚点/内容下复用，不重跑；锚点/内容变即重准备）；单段自审先行仍可用 `--review-notes <文件>` 直接现场验证；没 `--prepare` 直接 `--finalize` 会被 `WF_ACTION_INCOMPLETE` 退回。测试通过不等于双轴自审通过，notes 结论与 `basis` 必须由实施者填写，不得由验证退出码、reviewer 报告或机制自动填充/推导（设计稿 §6.5 实施/修正主体原则）；已有成果用 `--reuse <路径>` | 双轴结论由 AI 写；人工验收/直接验收由人给 `--decision`；`--finalize` 同锚点/内容复用，锚点/内容变即重准备 | `WF_CHECK_FAILED/STALE`、`WF_RECORD_INVALID`、`WF_VERIFICATION_UNREADY` |
| 审查（复杂） | `review-launch` → `review-import` → `review-decide` | 人打开独立 reviewer 会话（同一 CLI 新会话即可）；外发确认 `authorize record`（choice=export） | `WF_REVIEW_INVALID/UNAVAILABLE/FAILED` |
| 知识/复盘 | `task-knowledge`（无知识提议时 Check 自动 `no-update`）；复盘由 AI 判断是否值得，需要时 `task-retrospect`（审查 fail 不单独触发） | 知识处置由 AI 在授权内判（可合法 `no-update`，不是人裁判点）；未完成规范/已发生规范变化时不得声明 `no-update`；复盘不阻断归档 | `WF_ACTION_INCOMPLETE`、`WF_RECORD_INVALID` |
| 收工（正常归档） | 草稿形状：`finish` 条目 `{choice,subject,reason,source,object_digest,commit_contents}`——`object_digest` 绑定当前 Check 锚点与确认集合，`commit_contents` 是人预览时确认的逐路径内容身份（两者都由 `archive --draft` 预填，不得省略/置空/手改；缺或失配报 `WF_PREVIEW_STALE`）。**提交集合只看 `commit_contents`**，正式入口按它恢复人当时选中的完整集合（不按执行时工作树重推）；草稿**只输出 finish 条目**，归档决定也只接受 finish 条目（不再有可编辑的 `commit` 条目；显式给出即 `WF_RECORD_INVALID`）。Check 日志默认保存在任务记录目录但由 `.gitignore` 托管段排除（`/.wf/tasks/**/check-logs/`），只留 `log_digest` 且由 `record_ignored` 列出；需要入库时在生成草稿和首次应用都带 `--include-check-logs`。路径：`archive --draft --out .wf/.runtime/drafts/<task-id>/finish.json` → `--from-draft <同一路径>`（`--quote`/`--source` 可选；同路径重出加 `--force`） | 人给 finish 决定（一次确认即授权该固定集合；逐次提交授权已退役）；内容已变的 `preexisting_in_scope` 默认进确认集合，内容未变只作 `preexisting_suggested_entry`。**要改变集合**：先处置归属（与对方/人协调），再重新 `archive --draft`（接手开工前改动加 `--include-preexisting`，同路径加 `--force`）并请人确认 | `WF_WORKSPACE_UNRESOLVED`（这些路径的索引里是你自己的独立暂存：工具不会覆盖它，先提交或 `git restore --staged <path>` 后重入；记录段续做按**文件**核对，归档目录里被暂存的 `prd.md` 同样受保护） |
| 今天先停 | `task-pause`（保存暂停原因与待办） | 人决定休息；未提交改动不影响暂停 | `WF_BINDING_MISMATCH`（对象已结束） |
| 放弃 / 无法完成 | `task-abandon`（异常归档；`--draft` 预填停止决定与**带预览内容身份**的逐项去向骨架 `{preview_digest, contents, changes}`） | 人给"放弃"决定（结构化 `task`，草稿已预填；`subject` 只是人读线索）与每项去向（commit/reverse/transfer/retain，同一实际路径唯一）；把 `disposition_draft` 原样存成文件、只填 action/reason（`contents`/`preview_digest` 不要手改——正式入口只核预览时的身份）；同一路径不得既 commit 又 retain | `WF_SEMANTIC_DECISION`（缺 disposition 预览）、`WF_WORKSPACE_UNRESOLVED`（去向未覆盖或 reverse/transfer 未实际落实）、`WF_COMMIT_NOT_AUTHORIZED`（选了提交但授权未覆盖）、`WF_RECORD_INVALID`（错误对象决定/重复去向/提交与保留冲突）、`WF_PREVIEW_STALE`（授权摘要与当前内容不符） |
| 收工处置改动（提交/移交/返还/保留） | `stop`：一次可给**多个路径组**——每个 `choice=commit` 条目的 `subject` 是提交子集（该条目即处置与内容绑定，不再另设逐次提交授权），`choice=keep` 条目的 `subject` 是保留子集，顺序无关；也可单选 commit/transfer/reverse/keep。形状与示例以 `wf help stop` 为准，`stop --draft` 会预填骨架 | 人给去向与分组决定；keep 需未验证风险与待处置项；两组不得重叠/遗漏；subject 是字面路径，动态路由名含 `[]` 也按字面接受 | `WF_WORKSPACE_UNRESOLVED`（未覆盖/归属/保留范围/反向未完成）、`WF_COMMIT_NOT_AUTHORIZED`（提交授权未覆盖）、`WF_APPROVAL_MISSING`（承接任务未有效批准）、`WF_RECORD_INVALID`（分组重叠/遗漏或转移目标非法）、`WF_USAGE_INVALID`（整任务去向与分组条目混用/缺条目）、`WF_SEMANTIC_DECISION`（旧 WIP 未覆盖/新决定与固定计划冲突）、`WF_PERSISTENCE_FAILED`（提交/记录失败）、`WF_ACTION_INCOMPLETE`（已落地操作待续做）、`WF_PATH_INVALID`、`WF_SCOPE_UNRESOLVED`、`WF_BINDING_MISMATCH`（实例内任务等） |
| 未完成收工就关闭 | 新会话 `status` / `status --short` | 人核对残留并受控恢复：直接 `status`→`task-resume` 接着做（保留 WIP 内容变化只回显 `wip_changed` 事实）；记录损坏时才 `wf repair`（预览+预览指纹）→ 实例先 `run resume`（`run pause` 暂停的任务默认一并恢复），单独暂停的任务才需 `task-resume` | `WF_WORKSPACE_UNRESOLVED`、`WF_HISTORY_UNRESOLVED` |
| 换会话后要回到在途对象 | 直接带 `--task <id>` 继续（`wf ready` 列可接续候选；没有 `bind` 命令，对象由命令行给出）；实例用 `status --run <id>` 看游标与当前任务 | 人选择接续对象 | `WF_TARGET_MISSING`（对象不存在） |
| 对象结束 → 下一对象 | 直接 `task-new`；需要保留进度时用 `task-pause`；写命令带显式 `--task`/`--run` | 人选择下一对象 | `WF_TARGET_MISSING`（对象不存在）、`WF_USAGE_INVALID`（缺 --task） |
| 交接留痕（**可选**，不阻断并行写） | 在任务记录写进度；接收方直接带 `--task <id>` 继续 | 多会话可并行写同一项目；交接只记录进度，不交换 key | `WF_TARGET_MISSING`（对象不存在） |

> **失败后的恢复材料**：业务段已落地、只剩记录后置时，`archive --task <id>` 直接消费记录里已持久化的计划/授权（`finish_decision`、`commit_grants`、固定记录组），不需要原临时草稿或决定文件，也不重复业务提交；业务段未落地时下一步会说明需要原归档决定文件（`--decision <原决定>`）或原草稿（`--from-draft <原草稿>`；`--quote`/`--source` 可选）。旧 Check 输入变化后旧决定按 `WF_PREVIEW_STALE` 拒绝，须重检并用新草稿确认；默认被托管忽略的 `check-logs` 新文件不进入固定记录集合，显式 `--include-check-logs` 固定的日志成员若在重试期间变化，固定记录集合不会默默扩大，旧决定按 `WF_RECORD_INVALID` 拒绝并要求重新 `archive --draft` 确认（或恢复原字节）。`task-abandon`/`stop` 的已落地业务段只补记录组时按回显的续做命令重入；实例子记录未闭合按 `children[].resume` 续做。

## 不在此页导航的命令（维护 / 罕见 / 独立流程）

本页只导航**日常闭环**。以下命令与流程不在这张表里，按 `wf help <命令>` 与对应流程文档发现（命令本身没有删除，只是不在「时刻 → 入口」表里占位）：

- **安装 / 升级 / 受控修复 / 卸载**：系统级 `wf install`、`wf upgrade`、`wf repair`、`wf uninstall`（`repair`/`uninstall` 另有项目内自含入口）；步骤与预览指纹见 `maintenance-flow.md` 与 `wf help install`/`wf help upgrade`。安装前置：HEAD 只需**存在**（空提交即可推进，不是门禁）；框架骨架**建议**由人按安装清单提交为首个 HEAD（AI 不代提交框架资产），不提交也能开工。
- **Trellis 迁移**：只在 `initialize`/`bootstrap` 首次接入任务完成一次（吸收有效 spec/研究记录/经验并清理 `.trellis/` 与仍在加载 Trellis 的集成）；迁移完成后普通任务不再检测，也不阻断业务写。
- **实例（definition / run）**：`run create` / `run advance` / `run finish` / `run terminate` 与定义校验见 `instance-flow.md` 与 `wf help run`。

> 草稿落点：框架自产草稿统一放 `.wf/.runtime/drafts/<task-id>/`（按对象隔离、不入库、不进报告面；以 `--out` 回显的 `facts.path` 为准）；`--review-notes` 可直接用裸文件名或 `--review-notes-draft --out` 回显的 `facts.path` 读取。
> **路径解析**：`--out` 写到哪由回显 `facts.path` 给出；**裸文件名统一落草稿区**，带目录的相对路径按 cwd（`.wf/` 前缀按项目根）。读入同样：任务上下文的裸文件名先草稿区、再任务目录、再 cwd；带目录按 cwd；实例/定义命令无任务目录，裸文件名按 cwd。**落在 `.wf/tasks/<非当前任务目录>` 的目标直接 `WF_PATH_INVALID`**——别自己拼目录名，用 `--out` 回显。完整规则只在 `session-flow` 的「草稿/输入的路径解析」一节。
