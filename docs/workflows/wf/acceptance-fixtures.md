# wf 验收夹具登记面

> 本文件是设计稿 §8.2 与机制稿 §12.3 在**实现侧**的登记面：把"场景行 → 夹具 → 初态 → 触发 → 预期输出 → 实跑证据"放在一处，供复审逐行核对。
> 只登记**已被实际断言覆盖**的行；未覆盖的行在 §4 单列，不写成"预期应该如此"。
> 维护规则：新增或改动夹具场景时，本表、夹具脚本与 `validation.md` 三处同批更新；预期输出只能抄实际断言，不得按设计意图补写。`validation.md` 是作者仓库 `.trellis/tasks/archive/**` 的历史证据，不随发行包投放；发行产品只带本表与夹具脚本，引用它是为了在作者仓库可回查，不表示目标项目内存在该文件。

## 1. 夹具与构造方式

| 夹具 | 语义（机制稿 §12.3） | 构造脚本 | 备注 |
|---|---|---|---|
| F0 | 全新项目：无 Git / 无基线 | `payload/install.py` 从打包发行树安装（`refs/tags/wf-vX.Y.Z`）；**执行器确认（TTY 元组）与 `confirm-executor` 已于 2026-12-05 退役**，现在只核配置键 + Python>=3.11 | 安装器即夹具构造器；实跑见 `validation.md` §1 |
| F1 | 存量无流程 | 同一安装 + 空仓库初始提交；具体用例脚本 `scripts/tests/wf_runtime/full/f1_init.py`、`f1_ordinary.py` | 初始化任务 → 普通任务闭环 |
| F2 | 存量有其他流程 | `scripts/tests/wf_runtime/full/f2_setup.sh`（无 Trellis 阻断面 + 一条与本任务无交集的外部提交） | 共存、Trellis 迁移门禁、卸载期提交 |
| F1v | F1 的身份能力变体 | 同 F1，`installation.platforms` 置空/恢复（R93 起没有 `capability` 状态） | 会话身份轴，实跑见 §3 |

## 2. 场景行 → 夹具 → 初态 / 触发 / 预期输出

三档取值：`pass` / `blocked`（含原因码）/ `needs_decision`（含原因码）；预期列只写实跑观察到的形态，多条用 `；` 分隔。

| 设计稿 §8.2 场景行 | 夹具 | 初态 | 触发 | 预期输出 | 证据 |
|---|---|---|---|---|---|
| 初始化自举 | F0 | 无 `.wf/`、无 HEAD、无基线/配置 | `task-new(kind=initialize)` → `task-approve` → `task-start` | 无 HEAD 时 `blocked/WF_CAPABILITY_UNAVAILABLE`；授权建 HEAD 后 `pass`；基线/配置/spec 骨架可落盘 | `validation.md` §1（9/9） |
| Git 就绪 | F0 | 仓库无 HEAD | 人执行 `git add .wf .gitignore` 并提交 | `pass`：`git rev-parse HEAD` **退出 0**、`HEAD^{commit}` 可解析，且 `git ls-tree -r HEAD` 的路径只有 `.wf/` 与 `.gitignore`（**已断言提交树只含骨架**）；「README/LICENSE 不卷入」由上述 `ls-tree` 断言覆盖；实现入口不代为 init/add，属人执行动作 | `validation.md` §1、`p5_f0.py:64-71` |
| 无 MCP 全流程 | F1 | 无任何 MCP 服务、无索引 | 初始化任务全链 + spec 新增/更新/改名/合并/删除 | 全链 `pass`，删除未解除依赖时 `needs_decision/WF_SEMANTIC_DECISION` 并给三个出口；解除后 `pass` | `validation.md` §2、§2.1（13/13） |
| 机械修订不重复批准 | F1 | 任务已批准开工，PRD 只改排版 | 登记 `equivalences` 后 Check/Finish | 等价链归一，旧 pass 与回执不失效、不重批 | `validation.md` §13（A2） |
| 机读触碰面 | F1 | 批准 glob 与实际改动混合 | 改同目录另一文件 | 不可证包含即 `WF_SCOPE_UNRESOLVED`；补具体条目后通过 | `validation.md` §23–§25（R7b 等） |
| 执行器三级解析与确认 | F0 | 项目键/全局键/系统 python3 | 构造配置键不可用/版本不足（无确认动作可执行——该机制已退役） | 配置键可用且 Python>=3.11 → `pass`；不可用或版本不足 → `WF_EXECUTOR_UNCONFIRMED`；非法值拒绝（不写 `~/.wf/interpreters.json`） | `repro/executor-project-key-unusable.py`、`repro/executor-approval-chain.py` |
| 日常收工（暂停 + WIP 留痕） | F1 | 有未提交改动的进行中任务（显式 `--task`） | `stop --decision <keep>` | `pass`，任务暂停；WIP 留痕于 handoff；会话写权已退役，没有 release 动作 | `repro/stop-preview-readonly.py`、`repro/snapshot-empty-stop.py` |
| 暂停后换聊天恢复 | F1v | 已暂停的任务 | 另一聊天带 `--task` 继续 | `pass`；不需要绑定/交接，不要求代次 | `p5_v1.py` |
| 拆分的停用分支 | F1 | 一条 active 规则待拆成两条 | `spec-update` 一批：新增两条 + `disable` 旧文件 | `pass` 且 applied=3；旧文件保留、`status=disabled`、索引换新；**先以 `src/calc.py` 正对照命中 combined.md，停用后同一候选不再命中**（候选必须是规则 `paths` 的真实取值） | `validation.md` §16.6 |
| 知识删除与依赖解除 | F1 | spec 被活动任务策展引用 | 直接删除 | `needs_decision/WF_SEMANTIC_DECISION`；记录"已解除依赖"后删除 `pass` | `validation.md` §2.1 |
| 显式对象（无 enable 前置） | F1v | 已部署、`.wf/` 无任何绑定 | `task-new` → 后续命令一律 `--task`；两个聊天各做不同任务 | 全流程 `pass`；不出现串对象；`enable` 只作 doctor，不写 activation；旧绑定/activation 只读、不影响判定 | `p5_v1.py`、`test_explicit_object.py` |
| 无会话身份依赖 | F1v | 旧 `session-bindings`/`activation` 存在且损坏 | 写命令带显式 `--task`；读命令不带 | 写命令正常推进；旧记录只作历史事实、不阻断；读命令列活动任务而不猜对象 | `test_explicit_object.py` |
| 压缩与新聊天 | F1v | 进行中任务 | 压缩后调用、另一聊天带 `--task` 接续 | 压缩不改变任何判定；另一聊天直接按任务记录接续，不需要交接/绑定 | `validation.md` §3、§85（压缩轴部分） |
| 同一对象多聊天并行 | F1 | 两个聊天各自显式 `--task <同一 id>` | 两边先后写入 | 两边都可写；旧 `session-bindings` 只是历史提示；记录写由 `.wf-lock` 串行化；不要求交接/取 key/代次 | `repro/parallel-sessions.py`（同一文件的并发写竞争不在夹具范围，见实现稿「未覆盖轴」） |
| TDD 红绿证据（code 适用） | F2 | TDD 开启且 `tdd_applicability=code` | 同一验证 id 先 `--run-verification` 跑红，再在 Check 跑绿；review-notes 顶层写 `tdd_evidence` | Check pass；缺段/跨验证项/验证定义摘要不符 → `WF_CHECK_FAILED` | `repro/tdd-evidence-identity.py`（跨验证项/docs 适用性）；缺段与定义摘要见 `test_sixth_round_guards.py`、`test_single_verification.py` |
| 所有权中断恢复 | F1 | 归档已提交但进程未报告；随后同一实例文件被另一合法动作推进 | 独立进程重入 `status` / `archive` | `pass` 且报告"归档已持久化"，派生可达提交查证；无重复归档、无重复提交 | `validation.md` §4（V2） |
| 维护写者 | F1 | `repair` 完整应用并留回执、无提交授权 | 不重叠任务开工并归档 → 重叠任务开工 → 人处置维护组 | 不重叠 `pass`；重叠 `blocked/WF_WIP_UNRESOLVED` 并给路径组；处置后 `pass`；writer 整文件未被无授权提交 | `validation.md` §5（V3） |
| 审查与正常完成（charter T4） | F2 | 复杂任务 Check pass，锚点已固定 | `review-launch`（按 CLI 名若干份报告，不声明份数）→ `review-import` → `review-decide` → `finish` | 全链 `pass`；同名同 CLI 双槽位照常判定并在 `facts.advisory` 标 `duplicate_reporter`；审查署名与实施 CLI 相同同样照常判定、只标 `implementer_overlap`（2026-12-08：独立性全部交人判断）；报告自述与槽位声明冲突 ⇒ `blocked`（输入不成立，拒绝且不落 verdict）；改交付后重导旧报告 `blocked/WF_REVIEW_INVALID`；blocking 的 `verified` 关闭只引 `a:`/`j:`/`f:`（报告陈述、验收项、判断记录）⇒ `blocked/WF_REVIEW_INVALID`，`f:` 指向被关闭 finding 自己同样拒绝；改引本次 Check 通过的 `v:` 或交付面内 `p:` ⇒ `pass` | `validation.md` §6（V4）、§92/§93、`r71` 3f/3g、repro `review-input-independence`、`scripts/tests/wf_review/test_review_coverage.py::RepairSideEvidenceTest` |
| 审查回执锚定 | F2 | 已导入报告 | 改一个交付文件后重导 | `blocked/WF_REVIEW_INVALID`（锚点失配） | `validation.md` §6 |
| 审查 CLI 身份确认 | F2 | 声明实施 CLI + 两名 reviewer（报告文件名即身份） | `review-decide` | 审查署名与实施 CLI 相同 → 照常判定、只标 `implementer_overlap`（同一 CLI 的独立会话也是合法审查）；`source-cli` 与槽位声明矛盾 → 拒绝输入、不产生 verdict；人数不足只给 `facts.advisory`（2026-12-08；`validation.md` §92/§93、`r71` 3f/3g；§19 为旧口径的历史记录） | `validation.md` §19 |
| 审查不可用 | F2 | **一个 reviewer CLI 都起不来**（审查环境不可用；只有一个可用 CLI 不算） | `review-launch` → `review-decide --unavailable` | 复杂任务正常归档被拒；异常退出成立；单槽位但报告到了 → 照常判定（只进 `facts.advisory`） | `validation.md` §6、§19 |
| TDD 开关 | F1 | 项目默认关闭、任务未覆盖 | 批准规划 | 取值写入批准记录；未设置按项目默认 | `validation.md` §2 |
| 调试失败计数 / 复盘后再触发 | F1 | 失败事实分处 `check_history`、单次运行与 Execute 期声明 | 合并累计跨阈值；复盘后出现新触发 | 跨阈值只产生 `debug_repeat` 诊断提醒（不阻断归档、不要求裁定）；复盘后新事实须补做 | `test_debug_threshold_lazy`、`test_archive_draft_debug_projection`、`r85_tests`/`r86_tests`（旧 `validation.md` §7 V5 12/12 对应 2026-12-07 前口径） |
| 仓位/共存：共存与重装 | F2 | 其他流程资产 + 无交集外部提交 | wf 恢复推进；再制造相关路径变化 | 无交集可继续；相关变化使旧检查失效并重检 | `validation.md` §16 |
| Trellis 互斥 | F2/独立迁移夹具 | 迁移窗口内 `.trellis/`、精确托管块、平台 `trellis-*`/hook 条目、DSH/SNOW 指令文档等阻断面；历史提及、一次性线索、源资料删除后的窗口关闭态 | `enable`/`status` 只读报告（给 `absorption` 来源/数量与未完成任务忽略清单）；`task-new`/`task-start` 等业务写；`archive --draft`/`stop --preview`/`definition validate`/`run locate`/`review-decide --main-review-draft` 等只读调用；`archive --draft --from-draft` 正式分支 | `enable`/`status` 放行并给 checklist；业务写 `blocked/WF_FLOW_CONFLICT`；install 放行+线索、repair/uninstall 放行、upgrade 不因 Trellis 中断；精确托管块阻断、历史提及不阻断；吸收范围含 spec/已归档或 `status=completed` 的未归档任务与共享 research/workspace journal（task 目录 jsonl 不吸收、journal 不整册搬运），未做完的 Trellis 任务忽略且不新建 Trellis 任务；迁移记录在 `.trellis/spec` 仍在时逐条报告缺项，`acceptance_evidence=true` 才是验收证据，源资料删除后不再重验；窗口关闭后日常不再遍历平台目录，收尾 `status --deep` 覆盖平台/宿主配置（含 `.claude/settings.local.json`）并核对 `clues`；未加载残留与 DSH/SNOW 历史说明只作迁移期线索；删除前 `cleanup` 分类（strip/review/delete） | `test_trellis_gate.py`（含 `AbsorptionFactsTest`）、`test_bootstrap_gate_and_status_next.py`、`cp2_tests.py` A14、`cp5_b12.py` B1 |
| 执行器配置可信 | F0/F1 | 首次使用系统 `python3` | 按配置键解析解释器（无确认动作） | 配置键可用且版本满足 → `pass`；不可用/版本不足 → `blocked/WF_EXECUTOR_UNCONFIRMED`；不写确认记录 | `repro/executor-project-key-unusable.py` |

## 3. 夹具特有覆盖对照（机制稿 §12.3 的绑定表）

| 夹具 | 机制稿要求的专属场景 | 当前状态 |
|---|---|---|
| F0 | `初始化自举`、`Git 就绪`、`无 MCP 全流程`（至少一次） | 已覆盖（§2） |
| F0 | `准备定义与自举`、`验证分时解析` | **已覆盖（第三轮）**：`definition prepare`/`run *` 由 `scripts/tests/wf_runtime/full/repro/prepare-authorization.py`、`run-create-once.py`、`run-advance-creates-task.py`、`run-advance-after-human-step.py`、`instance-task-phases.py` 断言，并随 `run_all.sh --full --repro both` 实跑；`CURRENT_DELIVERY_ROUND=3` |
| F1 | `extracted 生命周期`、`无 MCP 全流程`、spec 新增/更新/拆分/合并/改名/删除各至少一次正反断言 | 全部覆盖：`extracted`、新增/更新/合并/改名/删除见 `validation.md` §2.1；拆分的「原文件移除」分支见 §16.1（B5），「旧文件停用并保留」分支见 §16.6（2026-11-05 补跑，`p5_spec` 6 条用例，含拆分前 active 正对照） |
| F2 | `共存与重装`、卸载期提交、相关路径外部变更 | 已覆盖（`validation.md` §16） |
| 独立 Trellis 迁移夹具 | `Trellis 互斥`（阻断面/线索面/精确托管块与历史提及/迁移记录与 `acceptance_evidence` 证据窗口/吸收来源（spec/已归档或 `status=completed` 的未归档 research/journal，task 目录 jsonl 不吸收）与未完成任务忽略/只读子命令与草稿分支/正式归档不被草稿旗标放行/窗口关闭后零平台扫描/收尾 `status --deep` 覆盖宿主配置/共享文档历史说明只作线索） | `test_trellis_gate.py`（含 `AbsorptionFactsTest`）、`test_bootstrap_gate_and_status_next.py`、`cp2_tests.py` A14 |

## 3.1 公开入口验收层（usability acceptance）

`scripts/tests/wf_runtime/full/` 是**机制回归**（知道内部形状、允许补齐步骤），因此它不能证明
"普通 agent 只靠部署后的公开命令能把活干完"。这一层由 `scripts/tests/wf_acceptance/` 承担：
真实临时项目 + 部署后的 `.wf/bin/wf.py`，**不 import `wflib`、不写内部记录、不预算摘要、不用
`wfdrive` 的自动补步骤**；人的输入只填 CLI `--draft` 回显的语义字段。

运行：`python3 scripts/tests/wf_acceptance/run.py [--only S07] [--deploy release] [--keep]`。
它不进入 `unittest discover` 默认范围（慢、依赖部署），属人工/候选冻结点验收。

| 设计稿 §8.2 场景行 | 场景 | 断言要点 |
|---|---|---|
| 初始化自举 | `S01` 新项目初始化 | initialize 闭环；每步 `next` 指向下一个真实入口 |
| 存量接入 | `S02` 存量项目接入 | bootstrap 闭环；基线/配置/spec 骨架落盘 |
| 轻量修复 | `S03` 轻量 Bug 修复 | 单行修正全闭环（含 archive 提交） |
| 普通功能 | `S04` 普通功能开发 | 多文件、多验证项；验收项共用验证 |
| 审查与正常完成 | `S05` 复杂功能开发及审查 | complex + 双轴 notes + 外发确认 + 审查轮 pass + 归档 |
| 检查失败后修复 | `S06` Check 失败后修复 | 失败如实判红、不迁移阶段、exit 指向重检 |
| 审查判否与再审查 | `S07` blocking 修复和重新审查 | fail → 修 → 重查 → 新一轮 → `v:` 证据关闭 → pass |
| pass 后采纳建议 | `A01` 案例 A | 采纳后 `review_binding` 成立、下一步指向收工（不再要求 review-launch） |
| 迟到且不可核的证据 | `B01` 案例 B | 同一报告只进 `undecided` 一档，不同时算已覆盖 |
| 状态视图一致 | `C01` 案例 C | 完整视图与 `--short` 同一投影；next 引用的 `repair_scope.<字段>` 存在且两视图同文 |
| 中断与续做 | `S09` 中断及跨会话恢复 | 不靠绑定，靠 `status` 找对象并接着做 |
| 范围扩大 | `S10` 执行期间扩大范围并重新批准 | 面外改动先只作事实；`authorize record choice=expand` 后进交付并提交 |
| 外来改动 | `S11` 无关未提交改动 | 不阻断、不入交付、不被提交、不被删除 |
| 并行对象 | `S12` 多会话并行独立任务 | 互不阻断；各自只提交自己的交付面 |
| 暂停/放弃 | `S13` 暂停、放弃与恢复 | 暂停不丢工作；恢复与放弃的出口都可执行 |
| 知识回流 | `S14` spec 更新及知识回流 | `spec-update` 写入并同步索引；Check 留痕 |
| 实例生命周期 | `S15`、`D01` | 定义 → create → advance → 任务四阶段 → 末步结案 → `run finish`；`status --run` 是实例只读入口 |
| 提交失败重试 | `S16` 归档提交失败及安全重试 | 记录段失败停在可续做态；重入走续做提交、无重复提交 |
| 收工处置 | `S17` 收工处置改动与保留 WIP 恢复 | `stop` 分组 commit/keep → 暂停 → `task-resume` → Check → 归档；keep 只限批准触碰面内；归档草稿如实列出保留草稿，不接手被 `WF_WIP_UNRESOLVED` 拒，明确接手后按**完整提交区间**核对（恰一次提交、HEAD 为暂停期间真实字节、记录组不带它） |
| 规则文件与授权 | `S18` 规则文件与提交授权同口径 | 规则文件在授权内即提交；缺授权被 `WF_WIP_UNRESOLVED` 拒并给出口 |
| 两段式 Check | `S19` 两段式 Check 与成果复用 | `--prepare/--finalize` 不重跑验证（按 `evidence_ref` 同一份运行证据）；缺 `--prepare` 报 `WF_ACTION_INCOMPLETE` |
| 实例控制步骤 | `S20` 实例暂停/恢复/异常终止 | `run pause` 连带冻结当前任务；`run resume` 默认解除；`run terminate` 无授权停在 `persisted=false` 并给补授权出口 |
| 直接验收项 | `S21` 直接验收项与 AI 观察证据 | 含 `verification_ids: []` 的规划批准**不崩**且有预警；Check 接受 `ai:observation` + `observation.paths` |
| 验证输入身份 | `M01`、`M02` | 声明的项目相对输入变化 → 旧 Check 失效、归档被拒；恢复原字节 → 重新成立；prepare 后输入变化 → `--finalize` 报 `WF_CHECK_STALE` |
| 输入声明适用性 | `M03` | 绝对路径 → `WF_PATH_INVALID`；普通任务 `from=input/step/action` → `WF_USAGE_INVALID`（逐条 `from`/`declared`/`fix`）；相对路径正对照可出草稿 |
| 采纳 × 两段式 Check | `M04` | `--prepare --post-pass-adoption` 被 `WF_USAGE_INVALID` 拒并指到定稿；定稿一批生效、C4 成立、归档成功 |
| 实例刚创建 | `M07` | `status --run`/`--short` 的 `next` 为 `run advance`；advance 后为 `task-approve`，短视图回显游标任务 |
| 实例子任务记录组待提交 | `M09` | `status --task`/`--run`/`--short`、`gate --task`/`--run`、`ready`、`run advance` 同一结论（续做归档）；恢复后 `advance` 推进并 `run finish` 结案 |
| 实例子任务 Check 失效 | `M08` | 任务视图与实例视图（含 `--short`）的 `next` 同文指向重跑 `task-check`；恢复后回到位置表收工文案 |
| 实例 `from: input` | `M03B` | 定义声明 path 输入的实例任务：批准可出草稿、输入进入 Check 身份（改它旧 Check 失效、恢复后成立）；创建输入写成数组 → `WF_RECORD_INVALID` + 出口 |
| 业务段/记录段先后失败 | `M11` | 两段的 `stage` 与重入出口可执行；恢复后恰好 2 次提交（业务 + 记录），业务提交不重复 |
| 前序步骤产物作为验证输入 | `F01` | `from: step` → 前序 `delivery` 产物进入检查身份：改它旧 Check 失效、归档被拒、恢复原字节后成立；与 `from=project` 指向同一文件时**失效结果逐项一致** |
| 不可解析的来源引用 | `F02` | 不存在的步骤/动作、自引用、未声明产物在**批准草稿**即 `WF_USAGE_INVALID`（逐条 `reason`/`fix`）；正对照：合法 `from: action` 产物可消费且内容变化让旧 Check 失效 |
| 合法略过与实例产物来源 | `F02B` | 判点答复记 `skipped` 后，`from: step` 按 `skip.downstream` 消费：`replacement` 进入输入身份（改它旧 Check 失效、归档被拒、恢复原字节后成立）；`unused` 不要求替代文件、不阻断 Check；动作级 `waived` 的替代与前序 `step_artifact` 产物同样进入输入身份 |
| `artifact_ref` 输入 | `F03`、`F03B` | `artifact_ref → project` 与 `→ step` 都按其引用对象解析、进入输入身份；字符串值在创建入口被拒；与 `input → path` 等效 |
| 放弃的记录段失败 | `F04` | 两轴四视图同指 `task-abandon`（不是 `archive`）；`archive` 明确拒绝并给原操作出口；只带任务 id 续做；实例按 `run terminate` 处置（已归档对象不接受 `task-replace`，next/出口也不得推荐它） |
| 待提交记录组的发现 | `F05` | 丢弃任务 id 后 `status`/`--short`/`--deep`/`ready` 都给出 `pending_records` 与可执行续做；只带任务 id 即可补齐记录组；期间新任务不被阻断 |
| 实质规划变更 | `M13` | 真跑 `task-replan` 回 Plan → 改 PRD（新触碰路径 + v2 验收）→ 重新批准 → 重新开工 → 归档并提交新路径 |
| 审查在途 + 同内容复检 | `M18` | 同内容 `task-check` 不产生新轮、不报审查失效；换上下文（新进程、只带 `--task`）判定原轮后归档 |
| 完整多步骤业务工作流（§七.6） | `M19` | 同一实例两步：s1 非空验证输入（读 spec 索引）→ s2 复杂任务消费 `from: step` 上游产物 → 首次实施让上游用例失败 → 修 → 外审 + 采纳建议重检 → 两次安全归档 → `run finish` 结案 |
| 终止内部子记录失败 | `G01` | 首次 terminate 在 `abandon.record` 失败；连续第二次失败后父实例若声称持久化，子记录必须在 HEAD；只带任务 id 续做子记录；重入原计划后父/子记录同时入库、`pending_records=[]`、重入不产生新提交；正对照（无故障一次完成）、空实例、多任务实例 |
| 替换切换游标后旧记录失败 | `G02` | `task-replace` 失败后游标已指向继任者：`status` 发现旧任务的 `pending_records` 并给 `task-abandon`；续做后旧记录在 HEAD；继任者只建立一次、旧任务不恢复业务写入 |
| 人工验证决定绑定输入 | `G03` | 声明 `input_refs` 的 manual 验证：输入不变可复用；仅改该输入 → 旧决定重放 `WF_CHECK_FAILED` 并给重出骨架出口；删除输入 → 点名缺失、新旧决定都不能通过、恢复后可完成；无关文件变化不要求重复确认；新决定可完成归档 |
| 提交失败后的索引恢复 | `G04` | 新增未跟踪文件、已跟踪修改、删除、特殊字面文件名、记录目录多文件：提交失败后索引必须回到操作前（只保留无关已暂存文件），工作树内容不变；以真实 `git diff --cached` 回读为准 |
| 已归档对象不被推荐替换 | `G05` | 已异常归档任务的 `task-abandon` 出口、`status --task/--run`、`gate --task/--run`、`run advance` 出口都不得推荐 `task-replace`；`task-replace --preview` 与正式执行同判据拒绝；合法 `run terminate` 真实执行到实例与任务记录都持久化 |
| 历史不可核实与明确未提交 | `G06` | 浅克隆（下界不可达）里记录已在 HEAD：`status`/`gate` 不要求重新归档、`archive` 不报持久化失败、`pending_records=[]`；完整历史副本结论一致 |

`--deploy release` 用人发起版本 bump 后重建的发行根（`docs/workflows/wf-release/install.py --source`）
安装到临时项目：0.0.68 上 23 个既有场景全绿；新增的严格断言与 S21 在 0.0.68 上**按预期红**
（直接验收项的批准崩溃、归档后报告被误报为证据丢失），是验收层区分力的证据。

2026-12-13 复验（0.0.74 → 0.0.75）：源码树 dev 部署 **33/33 全绿**；0.0.75 发布后
`--deploy release` **33/33 全绿**（0.0.74 上同一批场景是 4 绿/4 红，见下）；`--deploy release` 跑
`S03,S05,M01,M02,M03,M04,M07,M09` 的结果是 **4 绿 / 4 红**——M03/M04/M07/M09 在已发布 0.0.74 上
按预期红（P01–P04 的真实缺陷），M01/M02 与两条既有场景绿（对照成立）。同一批新场景在**撤回修复的源码树**上
也按预期红，构成"修复前必红、修复后必绿"的双向证据。矩阵见
[acceptance-matrix](./analysis/acceptance-matrix.md)。

2026-12-13（F01–F05 轮）复验：源码树 dev 部署 **43/43 全绿**（新增 `F01`/`F02`/`F02B`/`F03`/`F03B`/
`F04`/`F05`/`M13`/`M18`/`M19`，并扩展 `A01`/`S10`/`S14`/`S17`/`S19` 覆盖 M05/M14/M15/M16/M17；
`F02B` 把 `from: step` 的"合法略过 + 替代/不使用"从 mock 级证据升到公开入口组合证据）；
`--deploy release`（0.0.76 对照组）跑 `F01`/`F02`/`F02B`/`F03`/`F03B`/`F04`/`F05` 全部 **红**（exit 1），
`M13`/`M18` 两边都绿（它们是覆盖缺口场景，不是缺陷复现）。组合矩阵、证据等级（E1–E4）、
F01–F05 的复现链与修复后结果见 [acceptance-matrix](./analysis/acceptance-matrix.md) §5–§6。

2026-12-13（G01–G06 / T01 轮，基线 0.0.77）：源码树 dev 部署 **49/49 全绿**（新增 `G01`–`G06`；
`S17` 按 T01 改写为"keep 与最终接手分别表达 + 完整提交区间核对"）。`--deploy release`（0.0.77
对照组）跑 `G01`/`G03`/`G04`/`G05`/`G06` 全部 **红**（exit 1），证明验收层对已发布版本仍有区分力；
`G02` 在 0.0.77 上的失败形态是 `task-abandon` 被 `WF_BINDING_MISMATCH` 拒（复现时已单独记录）。
复现链、修复点、独立 Git 证据与未覆盖边界见 [acceptance-matrix](./analysis/acceptance-matrix.md) §6.1。

2026-12-14（H01–H06 轮，基线 0.0.78）：源码树 dev 部署 **55/55 全绿**（新增 `H01`–`H06`：移动前中断的
合法续做、被替换旧任务的实例完成条件、终止失败的六入口一致、终态实例记录组的跨会话发现、用户定义源
的记录组、替换关系的下一步）。`--deploy release`（0.0.78 对照组）跑 `H01`–`H06` **6/6 红**（exit 1），
失败断言就是各自的业务缺陷（原文见矩阵 §6.2）。同批修掉 `--representative` 的两个测试层缺陷：
`repro/groups.json` 的 `identity` 组引用了信封身份退役时删除的 `envelope-cache-and-short`（选择阶段
`SELECT-ERROR`，repro bundle 从未产出）；`repro/baseline-apply-generated.py` 的 `source` 断言仍要求
骨架已是 `human:<来源>`（与 2026-12-13 人签占位统一冲突）。复现链与独立 Git 证据见
[acceptance-matrix](./analysis/acceptance-matrix.md) §6.2。

**未覆盖（本层仍缺）**：Trellis 迁移/共存、维护写者（repair/upgrade/uninstall）、真实压缩后接续、
多宿主并行写同一文件仍只在机制回归层覆盖；本层不测宿主 hook 注入。

## 4. 未覆盖清单（不得当作已通过）

| 项 | 归属 | 出口 |
|---|---|---|
| F0 的 `准备定义与自举`、`验证分时解析` | 第三轮已交付 | 已由 §3 的 run repro 覆盖，不再是未覆盖项 |
| 真实压缩的"绑定仍可读"增量观察 | 环境触发 | 下一次真实压缩后按 `d1-compaction-checkpoint.md` §1 补记 |
| 与旧模块共存/迁移路径 | 不适用范围 | 旧内嵌模块 2026-10-28 退役，无迁移路径；见设计稿 §3 共存策略 |
| 执行器确认记录的集合语义与失效传播（多 clone/移动/venv/purge/repair） | **已退役**（2026-12-05 确认记录移除） | 运行期每次入口重新探测配置键与 `--version`，不再有确认记录可失效；不再登记为夹具场景 |
| spec 多文件预算降级阶梯（缩小策展→退索引→短提醒→汇总、截断标记可见） | 设计稿 §6.2；`spec --files` + `batch_load_with_budget` | 已交付（2026-11-29 人裁 B）；单测 `test_spec_budget.py`，截断条目不记完整读取 |
| 读取留痕完整性的负例（截断条目标记 `complete=false`） | 单文件读取恒 `complete=true` | **延至第三轮，该轮交付后核**（与 budget 一并，见 `pending-decisions.md` §6）；当前负例不可构造 |
| 历史锚点不可达（**轮次：首轮适用**） | 构造：任务开工后 `git commit --amend` 重写基线 | **已覆盖**（`repro/history-anchor-unreachable.py`，2026-11-06 人裁后补）：负例 `WF_HISTORY_UNRESOLVED` 带三出口，正例 `git reset --soft` 恢复可达后重检通过；双模可证伪 |
| 未提交记录存在性的负例（**轮次：首轮适用**） | 构造：提交任务记录后从工作树删除该文件 | **已覆盖**（`repro/record-missing-in-worktree.py`，2026-11-06 人裁后补）：`task-check` 报 `WF_RECORD_INVALID`（JSON 带出口）、`inspect` 列 `broken_task_dirs`、恢复文件后正常；双模可证伪 |
