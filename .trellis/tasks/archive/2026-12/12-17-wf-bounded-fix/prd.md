# wf 有边界修正一轮（P1–P9 + 产品裁决呈报）

## Goal

在基线 `HEAD e4d014eb` / 发行 tag `wf-v0.0.85` 上，以「同一事实只有一种正式判定语义」为原则，完成 P1–P9 的有边界修正；2026-12-17 人裁后追加实施 D1（旧版任务/实例兼容退役）与 D4 B（Trellis 迁移退出日常运行时）；D2/D3、D5–D8 保持不变。不升版本、不手改发行树、不新增机制、不做整体架构改写。

## Background

- 源树：`docs/workflows/wf/`；发行树：`docs/workflows/wf-release/`（生成物，不手改）。
- 当前 `HEAD=e4d014ebca65186980e3bc7449fc6926a6332023`，本地 tag `wf-v0.0.85` 存在。
- 已按要求读取 `AGENTS.md`、`.trellis/spec/docs/index.md`、`.trellis/spec/scripts/index.md`、设计稿 §0.1、charter T6/T7、`docs/workflows/wf/README.md`。
- 已核实作者侧消费者：`required_step_specs`（`scripts/wf_release_common.py` 与两条测试）、`support_report`（`scripts/wf-dev-deploy.py` 与测试）、`LockMismatch`（`scripts/wf-dev-deploy.py:370`）。这些不是死代码，不得按死代码处理。
- 硬边界：不删除/弱化固定提交内容身份、提交后真实内容核对、用户独立暂存保护、Check/审查/批准动态有效性重核、业务与记录提交分阶段恢复；不把 glob 固化为开工时已有文件集；不动「执行器整会话固定、失效即停」；不用 AI 指引替代 Check 动态有效性、规则策展版本身份、审查证据可解析性核对；不以代码行数或兼容分支数量设定强制精简比例。
- 发布约束：`README`「目标版本」保持 `0.0.85`；不提交、不推送、不改写历史，除非用户明确要求。

## Requirements

### P1 测试专用逻辑移出目标项目安装资产（高）

- 从 `docs/workflows/wf/payload/bin/repair.py`、`docs/workflows/wf/payload/bin/uninstall.py`（以及同为发行脚本的 `docs/workflows/wf/payload/install.py`）移除 `--nonce`、`--token-parity-check`、`PARITY_PREVIEW`、`token_parity_check` 等测试专用能力；维护脚本只保留真实维护能力。
- 令牌/共享维护块一致性校验改由作者侧工具独立完成，不再要求发行脚本暴露测试旗标。
- 修改依赖测试专用参数的测试（`scripts/tests/wf_runtime/test_preview_fingerprint.py`、`scripts/tests/wf_runtime/test_repair_restore.py`），使其验证真实预览、指纹确认与确认失败行为。
- 发行资产检查从「只查资产路径」升级为「检查内部内容」：作者侧校验必须能发现发行脚本中残留的测试专用旗标/符号，并核对资产内容摘要与清单一致。
- 同步 `docs/workflows/wf/README.md` 与维护流程文档中的 `--verify-token-parity`/`--nonce` 叙述。

### P2 规则摘要判断不一致（中高）

- 统一策展记录的规则变化判定：优先使用 `substantive_digest`（规则实质摘要），仅当旧记录缺少该键时回退整文件 `digest`。
- 开工侧（`tasks.py` 的策展核对）与审查侧（`review.py` 的 `curation_changed`/`assertion_index`）共用同一判定语义，不得出现同一规则仅排版变化时开工/Check 判未变、审查侧判「本任务改过」的分歧。
- 补一条跨阶段一致性测试：同一规则仅排版变化时，开工、Check、审查三处同结论。

### P3 维护预览 JSON 输出异常（中）

- 修复 `repair.py` 记录恢复预览把 `__fresh__` 可调用对象放进 `preview` 字典、导致 `--json` 序列化失败的问题。
- 修复普通预览 `--json` 混入普通文本的问题；JSON 模式只输出一个可解析 JSON 对象，非 JSON 模式保持可读文本。
- 修复前先端到端复现并记录命令与错误；修复后以真实入口回归。

### P4 日常范围检查读历史归档（中）

- `scope.py` 的 `cross_task_conflicts` 只扫描活动区（`iter_tasks(include_archived=False)` 等效口径），不再读入并解析全部归档任务记录后再跳过。
- 保留对被引用归档成员的按需解析（如 `rework_of` 祖先链需要时再 `load_task`）。
- `runs.py` 中已可由 blob 身份判定时提前计算文件摘要的路径一并收敛，避免无消费的计算。
- 改动以真实计时前后对比佐证；不得只凭静态推断宣称收益。

### P5 死常量/死参数/死别名清理（经全域核实）

- 清理：`runs.py` 的 `ROUND`、`_run_id_or_binding` 的 `write` 死参、`_decision_bound_to_run`/`_step_skip_decision` 的 `definition_digest` 死参链；`review.py` 的 `slot_assignment` 的 `launch` 死参、`evidence_identity_problem` 的 `file_digest` 死参、`report_skeleton` 的 `launch` 死参、`launch_preview` 中 `supplied_scope` 死赋值；`install.py` 的 `OBSERVATION_KINDS` 与 `inside()`。
- `lock.py` 的 `LockMismatch` 保留（有 `scripts/wf-dev-deploy.py:370` 消费者），不按死代码处理。
- 同步调用点、测试与文档；删除前仍按全域搜索复核消费者。

### P6 旧写权语义退役收尾

- `write_mark` 收敛为字段级清理：保留 `projection.py` K9 写链核对实际消费的字段（`action_id`），删除无消费者字段；写者同批更新。
- `tasks.require_held_for` 退化为直接表达动作来源（不再以「require」暗示门禁）；按选定命名更新调用点与测试。
- `tasks.bind_task_for_write` 改名并清理旧注释，保留 `write_scope` 承担的实际核验，不改变实例/绑定判定。
- 清除 `_touch_overlap_facts` 等处仍把退役「写权」当门禁的话术；只改措辞与命名，不改 `write_scope` 的实际核验。

### P7 作者侧专用函数投放评估

- 评估 `gates.required_step_specs` 与 `gates.support_report` 是否移出 `payload` 运行时；结论登记进设计稿，并说明定义、写者、消费点、失败出口与正反例。
- 作者工具就地实现或从发行树导入；不得让目标项目运行时依赖作者侧专用能力。
- `repair.py:95-143` 中未被 repair 使用的维护获取/释放/中止副本与构建一致性检查的关系同批裁定；删除死副本后，一致性检查只比较各脚本实际共享的活动块。

### P8 文档退役叙述压缩与指引漂移修正

- 压缩 `session-flow`「旧身份文件」整节、`quick-reference`「退役命令」、`instance-flow` 中 `0.0.82` 令牌叙述、`wf-finish` 的 `legacy_isolated` 段为一句历史指针。
- 修正 `wf-finish/SKILL.md` 第 55 行附近对 `subject` TODO 占位的旧描述：按 `tasks.py` 预填 `finish`/`commit` 条目的现状改写。
- 修正 `check.py` 邻近新旧矛盾注释（命中未策展的阻断口径与后续自动登记口径对齐当前实现）。

### P9 交互减负（不改变判定责任）

- 统一框架自产草稿的落点与路径解析：优先统一到运行态草稿区，以 `facts.path` 回显为权威；不再强推「跨目录必须给绝对路径」。
- 八位预览指纹确认交互降低转录成本，但保留预览绑定：交互终端可直接确认当前预览，非交互仍必须给出正确指纹；应用路径继续在同一锁内重算并比对预览摘要。
- 简化复杂审查的材料生成、校验、导入体验：保留同一套导入校验强度，减少不必要的额外命令与路径猜测；帮助与 skill 同批更新。

### D1 退役旧版任务/实例兼容（人裁 2026-12-17）

- 以当前 schema 为唯一可读写版本；旧任务/实例记录保持原样、不迁移。
- `status`/`inspect` 等只读面可读旧记录并标记 legacy；写路径、审查路径、实例推进路径显式拒绝旧 schema，给出可执行的一次性导出/人工归档出口。
- 删除按 0.0.79–0.0.84 标记的兼容分支；策展记录缺 `substantive_digest` 时不再回退整文件摘要（与 P2 裁决同批）。
- 同批更新设计稿 §5.3/§7.2、机制稿 schema、索引、验收行与 `codes.json` 的 retired 码处置。

### D4 Trellis 迁移退出日常运行时（人裁 2026-12-17，选 B）

- 完整 Trellis 检测/迁移核对移到安装、升级与一次性维护（含 `status --deep`）。
- 日常运行期只保留最小冲突判断：不逐次扫描平台目录、不计算完整迁移清单；命中时给短出口，指向一次性维护。
- 同批更新设计稿 §3、机制稿/实现稿、`session-flow`/`quick-reference`/相关 skill 与验收。

## Out of Scope

- D2/D3 与 D5–D8 产品裁决项：按 2026-12-17 人裁保持不变，本轮不实施。D1 与 D4 B 已获裁决并纳入本轮实施范围。
- 不升版本，不修改 `README`「目标版本」，不手改 `docs/workflows/wf-release/`。
- 不新增机制、不做整体架构改写、不按代码行数/兼容分支数量设定精简比例。
- 不提交、不推送、不改写 git 历史。

## Acceptance Criteria

- [x] AC1（P1）：`payload/bin/repair.py`、`payload/bin/uninstall.py`、`payload/install.py` 不再暴露 `--nonce`/`--token-parity-check`；作者侧一致性校验可独立完成；真实预览/确认测试通过；发行资产内部内容检查能拦截测试专用符号。
- [x] AC2（P2）：开工、Check、审查三处对同一规则「仅排版变化」给出同结论；缺少 `substantive_digest` 的旧记录按整文件摘要回退；跨阶段一致性测试通过。
- [x] AC3（P3）：修复前已复现 `--json` 失败/混文本；修复后 `repair.py` 记录恢复预览与普通预览的 `--json` 均为单一可解析 JSON。
- [x] AC4（P4）：`cross_task_conflicts` 只解析活动区；被引用归档祖先仍按需解析；真实计时前后对比记录在任务证据中；`runs.py` 提前摘要计算已收敛。
- [x] AC5（P5）：列出的死常量/死参数/死别名已清理且全域无残留调用；`LockMismatch` 保留；相关测试与文档通过。
- [x] AC6（P6）：`write_mark` 只保留实际消费字段；`require_held_for`/`bind_task_for_write` 按新语义命名并更新全部调用点与测试；旧「写权」门禁话术清除；`write_scope` 核验未变。
- [x] AC7（P7）：`required_step_specs`/`support_report` 的投放结论已登记设计稿；运行时不再携带作者侧专用函数；`repair.py` 死副本与一致性检查同批收敛。
- [x] AC8（P8）：指定退役叙述已压缩为历史指针；`wf-finish/SKILL.md` 与 `check.py` 注释与当前机制一致。
- [x] AC9（P9）：草稿落点/读取规则统一且 `facts.path` 权威；交互确认降低转录成本且非交互仍绑定预览指纹；复杂审查流程体验简化但导入校验强度不变。
- [x] AC10（验证）：`python3 scripts/validate-wf-docs.py`、`scripts/validate-skills.sh`、`python3 scripts/validate-wf-design.py`、wf 相关全量 `python3 -m unittest`、`python3 scripts/tests/wf_acceptance/run.py`、`python3 scripts/build-wf-release.py --verify`、`python3 scripts/build-wf-release.py --verify-token-parity` 均已运行并如实记录；最终 diff 已复核；未提交未推送。
- [x] AC11（D1）：旧 schema 写/审查/实例推进显式拒绝；只读面标 legacy；P2 摘要回退删除；0.0.79–0.0.84 兼容分支清理；设计稿/机制稿/索引/验收/codes 同批更新。
- [x] AC12（D4 B）：完整 Trellis 迁移检测只在安装/升级/一次性维护；日常运行期只留最小冲突判断；相关文档与测试同步。
- [x] AC13（产品裁决）：D2/D3、D5–D8 按人裁保持不变；D1/D4 已实施。

## Risks / Notes

- 源树改动会使现有 `docs/workflows/wf-release/` 与源树不再逐字节一致；由于版本冻结且 tag `wf-v0.0.85` 已存在，本轮不重建发行树。`--verify` 将如实报告源树领先，属于版本冻结下的预期事实；若要绿色通过需人批准升版/重建。新增的发行资产内部内容检查针对源树与临时构建结果。
- P1/P7 涉及发行脚本与作者工具边界，必须先跑现有基线检查并保留完整 diff。
- P4 收益必须用真实计时证明；不得以静态推断替代。
- P9 交互改动不得降低预览绑定或导入校验强度。
- 每个测试失败按六问处置：保护承诺是否仍存在、输入能否由正式入口产生、断言能否区分正误、验证最终行为还是内部写法、是否要求运行时提供测试专用能力、是否揭示真实回退。

### R1 第三轮审查修正（2026-12-17）

- **纯文档规则**：当前 schema 的纯文档规则（无 check/active clauses）实质摘要为 `None`，是合法值；`None == None` 判未变化。只有缺 `substantive_digest` 键的旧记录按 legacy 拒绝，不回退整文件摘要。
- **D1 闭合**：`verify resolve`、`authorize record`、`judgments add` 接入统一对象写入条件；`write_scope` 拒绝旧 schema 实例；旧前置任务不满足依赖；归档身份缺失不再返回成功；旧步骤结果缺 `result_plan_version`、旧 TDD 字符串形态、Check 路径短号归属不再接受；实例结案不再按旧记录时间推断责任边界；旧记录组身份函数移出投放资产。
- **锁边界**：Check 的范围核对、历史查询、锚点/文件指纹/定稿计算移出项目锁；锁内只读记录、重放状态、核对身份与写入。
- **实例创建身份**：`run create` 增加显式 `--request-id`；同一请求重试返回原在途实例，裸创建即使创建输入相同也新建独立实例；删除按创建输入判重的 `WF_TARGET_COLLISION`。
- **指引**：退出文案不再指向不存在的“导出”命令；补充纯规则、缺失验证输入、测试/fixture 路径授权边界的使用说明。
- **不采纳为产品默认**：`stop --keep` 冲突判据收窄、普通任务 `task.work-satisfied` 门禁删除、观察证据默认分流、复杂审查双轴/五轴合并、`spec-loaded`/`no-update` 自动推导、Trellis 目录判定重裁——这些涉及已裁边界或产品取舍，本轮只保留现状，等待单独裁决。

### R2 第四轮审查修正（2026-12-17）

- **归档/终态冻结**：`write_scope` 统一拒绝已归档/已终态任务记录；`verify resolve`、`authorize record`、`judgments add` 不再能追加记录。补未完成归档记录只走 `archive`/`task-abandon` 的原操作恢复入口。
- **异常归档不参与 spec 删除门禁**：`spec._active_dependencies` 跳过所有已归档/终态任务（正常与异常归档）及旧 schema 记录，历史引用保留作审计。
- **§1.1 运行描述**：移除“必须先 /wf-start”和“单人长期使用”的单会话暗示；明确 `wf-start` 只是对象选择/路由提示，可直接带显式对象调用 CLI。
- **实例创建输出**：删除 `run create` 结果中的合成 `binding` 字段，帮助改为“创建实例并返回实例 id”。
- **D1 收尾**：`closing.objects` 空列表视为合法“无对象”快照；当前终态缺该字段不再回落推断责任，标记 `closing_objects_missing` 且不判完整。
- **不采纳为产品默认**：AI 在同一任务中自动把未预见配套文件加入交付（仍走已批准 `touch_paths` / 人签 `expand`）、复杂任务 Check 双轴与主会话五轴合并（charter T4 与既有审查边界，留待单独裁决）。

### R3 第五轮审查修正（2026-12-18）

- **触碰面相交提示**：字面路径直接比较，不再依赖全仓扫描；通配展开超 8000 上限时保留已可确定的字面相交并标 `unexpanded`。
- **旁系任务记录损坏**：`touch_overlap` 对旁系任务记录读取失败只列 `unreadable` 事实，不阻断当前任务开工/检查。
- **实例写旧 schema 任务**：实例暂停/恢复/保留/终止在写当前任务前校验 schema；旧 schema 任务一律只读拒绝，不因实例操作被改写。
- **Git 历史读取失败**：`scope.commits_since` 读取失败返回 `None`，`external_changes` 报 `unreachable`，不再伪装成“无提交”。
- **纯文档 spec Check 锚点**：`spec_versions` 与策展/审查共用 `rule_digest`，纯文档规则为 `None`，不再回退整文件摘要；纯文档的排版/正文变化不再单独改变 Check 锚点。
- **指引澄清**：`session-flow` 明确入口输出只决定工作流状态/门禁，不替代技术方案、诊断与工具选择；`task-flow` 把读取正文标为 AI 指引而非机制回执。
- **不采纳为产品默认**：观察证据默认免 `observation_allowed`、归档授权草稿的 source/reason 去重、归档授权跨次复用、临时探索越界与交付越界拆开、复杂审查最低成本合并、`.trellis/` 强阻断放宽——这些涉及授权/产品边界，留待单独裁决。

### R4 第六轮审查修正（2026-12-18）

- **通配相交提示对称漏报**：当前任务展开成功、另一个任务展开失败时，不再直接返回空相交；保留可直接比较的字面相交，并把无法展开的旁系任务列入 `unexpanded` 事实（`note=unexpanded`）。
- **旧 schema 专用分支**：审查建议彻底删除旧 schema 识别/只读展示分支、按当前格式统一报无效。这与 D1 人裁（旧记录只读 legacy、不迁移）冲突，本轮不自动改；若人决定取消 legacy 只读展示，需另批并同步移除相关展示/测试。

### R5 第七轮审查修正（2026-12-18）

- **发行清单 record_versions**：`scripts/wf_release_common.py` 的 `compatibility.record_versions` 改为当前实际 schema：`task`/`run` 为 `{read:[2], write:2}`，`installation`/`config`/`spec` 为 `{read:[1], write:1}`；删除已退役的 `binding`/`preparation`/`writer` 类型。机制稿与实现稿同步。
- **旧 schema 分支**：审查再次建议彻底删除旧 schema 识别/只读展示；仍与 D1 人裁冲突，不自动改，等待单独产品决定。

### R6 第八轮审查修正（2026-12-18）

- **record_versions 语义澄清**：`read` 只声明可正常进入读写/审查/推进流程的版本；`status`/`inspect` 对旧 schema 的只读 legacy 诊断不是兼容支持，不计入 `read`。机制稿/实现稿同步，避免 `read=[2]` 与 legacy 只读展示被误读为矛盾。
- **旧 review 回退审计**：`finding_id or id` 是当前最小主会话复核输入的可选键；`review.py` 的 `not checks` 分支对应当前“尚无主会话复核”的记录状态，不是 task/run schema 兼容；旧五轴/旧协议兼容已在更早批次删除。未发现必须按旧 task/run schema 删除的 review 回退。
- **旧 schema 识别/只读展示**：仍按 D1 人裁保留；彻底删除需要单独产品决定。
