# 设计：wf 控制流真值收敛与减法

> 上游：[prd.md](./prd.md)。执行：[implement.md](./implement.md)。
> 适用闸门：[wf Design Revision Gate](../../../.trellis/spec/docs/wf-design-revision-gate.md)（七项机检 + 索引双向回扫）、[Proposal Self-Review](../../../.trellis/spec/guides/proposal-self-review.md)、[Review-Phase Discipline](../../../.trellis/spec/guides/review-phase-discipline.md)。

## 1. 边界与不变量

**不变量（改动不得破坏）**

1. 一条判据只有一个定义位；其余位置是指针 + 消费动作（design §0、索引表六列）。
2. 机制只核可稳定计算的事实；语义结论由 AI/人给（design §1.1 判据句）。
3. 阻断只作用于受影响对象；缺环境不停摆（design §1.1 默认规则）。
4. 旧记录只读兼容、不回写历史；schema 演进不把缺失解释为通过。
5. 不新增 skill、层级、命令族或人签点；减法优先。
6. 版本号、发行树、tag 由人推进；本任务不碰。
7. 交付路径限定在 `docs/workflows/wf/`、`docs/workflows/wf-framework-{design,mechanism,design.index}.md`、`scripts/validate-wf-design.py`、`scripts/tests/**`、对应 skill/流程文档。

**明确不做**：charter 正文、Trellis 阻断、`.wf-lock`、K6 五类、实例子系统、提交/推送/发布、目标项目 dogfood。

## 2. 设计决定

### D1 §1.1 重构与内容归位（R12）

**问题**：§1.1 同时承载运行时 AI 指引、人签封闭清单、机制作者判据、维护协议；主动触发行约 242 汉字塞入调用权分层/doctor/对象隔离。"核心原则"被机制细节淹没，且多人签条目与 §4/§6 重复。

**方案**（移动定义、保留动作、更新指针）：

| 原内容 | 新位置 | 说明 |
|---|---|---|
| 判据句、检测到变化判据、机制算绑定字段、复审义务、两条护栏、指引就地（不成层）、不成层反例 | **新增 §0.1「修订判据（唯一定义）」** | 这些是"怎么改这套文档/机制"的作者判据，不是运行时指引 |
| 交人判据、需要人签的封闭清单、清单可移出判据、清单性质、已登记例外表 | **新增 §4.6「人签与交人判据（唯一定义）」** | 属于单任务流程的授权边界；与 §4.2 批准、§6.5 最终门禁相邻 |
| 单人长期使用、主动触发（压缩为"人显式调用 + 指针"）、独立持久化、本地完整路径（压缩 + §1.6 指针）、强度如实声明（压缩为 3 句 + §1.5/§6.5 指针）、默认规则/AI 自决面/阻断范围/缺环境、默认不设单写者 | 留在 §1.1 | 这些是 AI 运行时真正要遵守的指引 |

**指针修正（back-scan 清单）**：以下位置现在指向 §1.1 但实际消费的是别处的定义，同批改为正确落点：

- "本地 spec 契约" → §1.6：design §2.2、§3（存量 bootstrap）、§6.3、§1.1 自身。
- "分支边界与只读观测" → §1.6：§4.4、§5.4、§7.1、§8.2 表行。
- "双轴内部审查例外" → §4.6：§4.3。
- "人签清单/清单性质" → §4.6：§1.3、§4.3（降级人签）、§4.2（K6 指针可保留 §6.5）。
- "判据句/复审义务" → §0.1：§1.6（固定流转程序化）。

**契约**：§1.1 保留一段"以下判据的完整定义见 §0.1 / §4.6 / §1.6"的指针句；不得在 §1.1 复制定义句。人签清单的条目、可移出判据与例外表逐条保留（不删规则，只搬家）。

**权衡**：章节号变化会让外部引用（任务记录、旧报告）里的 §1.1 指向不同内容。缓解：所有正文指针同批更新；索引表登记新定义行与消费列；旧任务记录不改写，按历史版本解释。

### D2 机制稿 §11.2 真值（R1）

**现状**：`compute_P` 仍以 `{session_key, specs}` 为期次键（`gates.py:381-387`），显式对象下 `ctx.key()` 是 `task:<id>`；但机制稿把证据写成"完整读取侧车/本次全文读取事实"，并写"换会话或哈希变化必须重读；侧车缺失则重读"（`:1058`、`:1068`）。实现没有侧车（`tasks.py:1450`），也没有"换会话"的机器事件。

**方案**：

1. 步骤表 `task.spec-loaded` 证据列改为："策展条目（path/digest）当前可解析且与锚点记录一致；机制不证明模型读过正文，读取是使用纪律"。
2. P 表行改为：`{session_key, specs:[{path,digest}]}`，说明 `session_key` 只是显式对象派生键（`task:<id>`/`run:<id>`），不是宿主身份，也不承载"换会话"语义。
3. 删除"侧车缺失则重读"与"换会话必须重读"；改为"同一期次按内容哈希复用；规则内容变化产生新期次；上下文压缩后的重读是使用纪律，机制不核"。
4. §0.1 输入摘要同批更新（它已声明侧车退役，但 §11.2 没跟上）。

**不改**：`compute_P` 的键集合（`session_key` 保留，避免一次性全量回执失效）；`task.spec-loaded` 的门禁行为。

### D3 验证子进程环境（R2）

**方案**：在 `check.py` 定义 `VERIFICATION_INJECTED_ENV = ("WF_PROJECT_ROOT", "WF_BOOTSTRAP", "WF_PROJECT")`，验证执行只从环境里移除这三个名字；`tasks.py` 的开工验证复用同一常量/函数（唯一实现）。注释改为"wf 注入的变量不传给被验证程序；项目自己的 `WF_*` 保留"。

**兼容**：若宿主/包装脚本注入同名变量，按"wf 注入"处理（它们本来就是 wf 的转交变量）；其他一律保留。测试：子进程打印环境，断言 `WF_TEST_MODE` 在、三个注入名不在。

### D4 Check 锚点配置键（R3）

**方案**：`CONFIG_ANCHOR_NON_JUDGMENT` 扩为：

```
debug_repeat_threshold, spec_verify_days, spec_output_codepoints, tdd_default,
split_file_hint, split_line_hint, merge_line_hint,
review_file_hint, review_line_hint,
inspection_every_tasks, spec_reclaim_tasks
```

理由：前四个已有先例；后七个的唯一消费是提示（`complexity_hints`）、巡检节奏、回收观察窗口，均不改变任何门禁结论（`tasks.py:4392-4401,11683-11740,9504-9515`）。`verification_timeout_seconds` 仍参与——它改变单条命令的通过/失败（`check.py:768`）。

**设计稿**：把 §4.2"检查有效性"的排除句改写为"只影响提示、节奏、回收观察的键不参与；其余键（含 `verification_timeout_seconds` 与新增键）整份参与"。机制稿 §3.2/§8.1 同批对齐。

**升级代价**：任何 wflib 代码变化都会改变 `control_plane_digest`，在途 Check 一次性失效——这是既有语义（W2-2），不是本决定的额外代价；本决定的效果是**此后**调提醒键不再失效。

### D5 执行期进展落点（R4）

**方案**：

- design §4.2 在 `implement.md` 摘要句后补："执行期进展与偏差写任务记录（judgments/progress）；计划正文是批准快照，改正文按规划变化处理；勾选是唯一例外。"
- `wf-continue`「实施期要自己判的几件事」加一条收敛动作："要记录进展：写 judgments/progress 或只勾选；改正文会改变 plan_version，需 replan/机械修订。"
- `quick-reference` 规划行加一句指针，不复述全文。

**不改**：摘要算法（正文仍全部参与）；机械修订通道。

### D6 速查验证命令指引（R5）

**方案**：把 quick-reference 规划行的"验证命令先在本地手动跑一遍再写进 PRD……缺前提只能回 Plan 重批或先取 expand"改为：

> 规划期只核 argv/cwd 形态与依赖归属：命令要用的文件/目录属于本任务就写进 `touch_paths`（如 `tests/**`），由本任务建立；实际就绪在消费时点核（`consume_at=start` 开工核，`consume_at=check` Check 核）。未就绪给 `WF_VERIFICATION_UNREADY`，出口是补设施 / 回 Plan 收窄（人签）/ 暂停或异常归档。

保留 `tests/__init__.py` 作为"规划时把测试目录纳入触碰面"的例子，不再暗示"必须先跑通"。

### D7 最小审查缺口（R6）

**方案**：

1. `wf-review-action` 步骤 2：删除"只填 verdict 与 blocking 处置也合法"，改为"最小形态也要逐轴给结论（一行 + basis）；留空 = 未覆盖，判定会转 `WF_SEMANTIC_DECISION` 要人签缺口"。
2. `wf-review` 步骤 3：同步一句"留空轴的后果"。
3. `review-decide` 缺口分支：facts 增 `uncovered_axes`（轴名）、`covered_by`（main/各报告）、`next` 点名两条出口；错误码不变（`WF_SEMANTIC_DECISION`）。
4. `--main-review-draft` 的 `next_` 文案改为"逐轴填 pass/fail + basis；留空将需要人签缺口"。
5. **不放宽**判定：未覆盖轴仍不能推出 pass；人签缺口通道不变。

### D8 报告排除面字段（R7）

**方案**：

- 最小报告必填字段收为：`protocol`、`task-id`、`round`、`check-anchor`、`read-scope`、`verdict`、`findings`。
- `excluded-scope` 变为可选：旧报告带它仍导入（忽略内容）；新骨架不生成。
- 删除 `exclusion_gaps` 及两处调用；删除"does not cover sensitive surfaces"错误。
- 保留：`read-scope` 非空、仓库相对、不得与本轮 launch `exclusions` 交叠（`read_scope_launch_problems` 不动）。
- 本轮排除面记在 launch/导入记录里（已有事实），报告不再重复自报。

**兼容**：旧协议/旧报告零改动导入；`wf lint report` 不再报该字段缺失；文档与骨架同批。

**权衡**：失去"reviewer 抄写排除面"的形式声明；换掉的是无法验证的自报字段和一类格式返工。设计 §1.5 已声明不防对抗。

### D9 材料身份 drift（R8）

**方案**：

- import：manifest drift 不再抛 `WF_REVIEW_INVALID`；写入 `entry.materials = {identity, state, drift}`，`unbound` 语义保留。
- decide：删除 `blockers.append("materials_stale")`；`problems` 里同类项降为 facts；判定只按锚点/报告结构/复核/关闭证据。
- `review-context`：drift 时**重建材料**并记 `materials_rebuilt` 事实（材料是派生数据，可确定性重建）；不再要求人删目录/manifest。
- `archive` 前置的 `_materials_stale` 大段提示简化为一行事实；不阻断。
- 保留 `materials_identity` 记录供审计；`--restore` 保留导入兼容，但不影响 verdict。

**权衡**：这是对 2026-12-07 保留面的收窄，理由是 design §1.5 的强度声明与 dogfood 的恢复成本。残余风险：有人改了材料副本后仍可判定——但锚点已保证代码/交付内容未变，报告审的就是那个内容；材料副本被改不会改变代码事实。接受该残余风险。

### D10 死代码与无消费点（R9）

**2026-12-11 逐符号复核后的最终判定**（证据：[d10-verification.md](./research/d10-verification.md)）：

| 符号组 | 复核结果 | 处置 |
|---|---|---|
| `lock.stat_fields/stat_record/proc_state/proc_start` | **活实现**：`acquire → _write_mark → _holder_line → proc_start → proc_state → stat_record → stat_fields`；`_holder_detail` 读回 `holder pid=… start=…` 行服务 `WF_WRITER_BUSY` 诊断 | **保留**（D10 原判"外部零消费=死码"不成立；`wf-delivery-discipline.md` §25/§27 正确） |
| `writer.initial_record/maintenance_acquire/bump/save/release` | `scripts/wf-dev-deploy.py:395/396/400/483-493` 消费；`holder_ref` 由 `writer.maintenance_acquire` 内部消费 | **保留**（AC13 的 grep 含 `scripts`；改该开发脚本超出 design §1 不变量 7 的交付路径） |
| `gates.debug_repeat_triggers` | 桩函数恒返回 `[]`，产品零调用，唯一消费者是 `test_debug_threshold_lazy` | **删除**，测试同步改断言 |
| `fingerprint.touch_paths_digest` | 与 `paths_digest` 同域同实现（`records.H("wf-check-paths-v1", ordered)`），唯一产品消费者 `check.py:393` | **合并**：调用点改用 `paths_digest`，删除重复函数 |
| `decisions.UnknownDomain` | 顶层无专门分支，落通用 `except Exception` → `internal error` + exit 70（`WF_DEBUG` 时 traceback） | **顶层捕获** → `WF_RECORD_INVALID`（reason=unregistered decision domain），类保留 |
| `task.write_mark` | `tasks.py:7632` 取 action head、`projection.py:117-138` 做 K9 写链核对 | **保留**（参与核对，不是"展示事实"） |
| `authorize.original_digest` | `review.py:3071` 作为 `export_decision` 的旧标签回退、`cli.authorize show` 投影 | **保留**（参与外发确认绑定） |
| `waiver.attestation_digest` | `judgments.py:228` 缺它即问题（豁免硬条件）；摘要值本身不回比 | **保留**（存在性参与判定；摘要作审计） |
| 排除声明 `attestation_digest` | 只写入、无读取比对（`scope.py:913` 等） | 保留记录，文本标"审计事实、不复验" |

**不改**：`lock`/`writer` 语义与记录 schema；`write_mark`/`original_digest`/`waiver.attestation_digest` 的判定角色。删除前仍按 §15 第 5 条逐符号 grep，产品路径（含 `scripts`）有命中即保留。

### D11 维护预览确认（R10）

**方案**：三份自含脚本（`install.py`、`bin/repair.py`、`bin/uninstall.py`）在预览后接受 `--preview-digest <8位十六进制>`；未给时保持交互输入（人用终端）。两者都要求摘要等于本次预览指纹，绑定"所批即所应用"。

**文档**：机制稿 §10.3 从"128 位 nonce/终端令牌"改为"预览指纹 + `--preview-digest` 或终端输入"；maintenance-flow 与 design §7.3 的 purge 口径同批；删除"安装也要令牌"的矛盾句。

**测试**：`--verify-token-parity` 用固定 nonce 比对三份脚本的四步输出；新增 flag 路径的单测。

### D12 验证未就绪出口（R11）

**方案**：`WF_VERIFICATION_UNREADY` 的 facts/next 统一为三条并列出口：

1. 补真实来源/设施后重跑（开工/Check/归档）；
2. 回 Plan 收窄验收口径并重新批准（人签，`task-replan` + `task-approve`）；
3. 暂停等待环境，或按 §5.6 异常归档。

三处产生点（开工 `tasks.py:4520`、Check `check.py:2682`、归档 `tasks.py:9273`）共用同一文案函数，避免三份漂移。

### D13 控制步骤标题与重复断言（R13）

- `review-flow.md`、`instance-flow.md` 的 `## required 步骤` 改为 `## 控制步骤（scope=control，不进 gate）`，与 `control-flow.md`/design §4.1 一致。
- 去重：四项断言各留一个完整论述位——"报告是辅助输入"→`wf-repair-loop` §0（现有完整论述），其余一句 + 指针；"独立性只进 advisory"→design §6.5，其余指针；"写命令带 `--task`"→`wf-continue`「工作习惯」，其余指针；"fail 后重跑 Check 再开新轮"→`wf-review-action`「fail 之后」，`review-flow` 留一句 + 指针。
- 不删信息：被压缩的位置保留判断句 + 指针，完整论述仍在唯一位置。

### D14 准备记录（B5）

**方案**：删除 `definition prepare` 命令与 `.wf/preparations/<id>.json` 写入；`definition validate` 成为唯一定义校验入口。

- `wf-start` 第 4 步：把"重跑 `definition prepare --id` 记录校验结果"改为"重跑 `definition validate` 看 problems"。
- `instance-flow`/`session-flow`/design §3/§5.7/机制稿 §7.2 的"准备记录/准备通道"改为"定义校验通道（无记录）"。
- `runs.py`：删除 prepare 记录函数与 `--end`；`run finish` 的记录组不再读 preparation。
- `protocol/project_data.json` 与 `scope.py` 的 `.wf/preparations/` 声明保留为 **legacy**（旧目录存在时不误报为外来、不写、不参与门禁）；文本标注。
- 测试 `test_preparation_lifecycle.py` 删除或改为"旧目录忽略、validate 可用"。

**权衡**：失去"准备进度/中断接续"审计；定义草稿本来就是文件，`run create` 会静态校验，准备记录没有改变任何动作。旧目录保留只读，不建墓碑。

### D15 索引与机检同步（R15）

**索引**：

- 新增行：`修订判据 · §0.1`、`人签与交人判据 · §4.6`；更新因搬家而改变落点的行（指令分工、会话启用、调用权分层、本地 spec 契约、项目写入权等）。
- 退役消费短语逐行修正：`（换会话重读）`（第 4 行）、`（当前会话重读）`（第 41 行）、`（侧车）`（第 86、92 行）、`（bind）`（第 133 行）、`槽位声明`（第 85 行）。改为当前语义（策展/哈希、对象键、历史绑定只读、报告文件名为身份）。
- 每改一条定义，按闸门第 8 条列"新增跨节 § 引用"清单并回写被消费行的词面与语义两列。

**`validate-wf-design.py` 新增检查**（并输出自报）：

1. `§11.2 退役句`：该节不得含"完整读取侧车""换会话或哈希变化必须重读""侧车缺失则重读"。
2. `§1.1 所有权`：§1.1 不得含"需要人签的封闭清单"；§1.1 必须含"§4.6"指针；"判据句"定义不得在 §1.1（应在 §0.1）。
3. `索引退役短语`：索引全文不得含上述五个退役消费短语。

**不改**：七项既有检查与 90% 阈值；不降低阈值。新增检查并入输出摘要（闸门第 2 条：机检自报覆盖）。

**测试**：`scripts/tests/test_validate_wf_design.py` 增加三个注入用例（fixture 文本触发/不触发）。

## 3. 兼容与迁移

| 对象 | 处置 |
|---|---|
| 旧审查报告（含 `excluded-scope`） | 仍可导入；字段忽略 |
| 旧材料目录/manifest | drift 只作事实；context 可重建；不要求人工删 |
| 旧 `.wf/preparations/` | 只读忽略；不写、不进门禁；不迁移 |
| 旧 writer 记录（state/generation/...） | 继续只读兼容；新代码不写 |
| 旧任务记录/回执 | 不改写；`write_mark`/摘要字段按"展示事实"解释 |
| 在途 Check | 升级后一次性失效（`control_plane_digest` 既有语义）；重跑即可 |
| 旧报告 `materials.identity` | 保留记录；不再阻断判定 |
| `definition prepare` 用户肌肉记忆 | `wf help` 与文档指向 `definition validate`；命令移除后按 `WF_USAGE_INVALID` 给出口 |

## 4. 风险与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| §1.1 搬家丢规则 | 高（核心契约） | 映射表逐条保留；index 消费者回写；读回全文核对 |
| 索引 141 行漏改 | 中 | `grep` 退役短语 + 新增机检 + 人工枚举清单 |
| 维护三脚本分叉 | 中 | token parity 测试 + 三处同批 diff 核对 |
| 删除 prepare 破坏 run finish | 中 | 先删读取/写入点，跑 `test_run_*`；保留 legacy 目录声明 |
| 删死代码误删产品路径 | 中 | 逐符号 grep（排除 tests）；`test_import` 全量 |
| drift 降级放过被改材料 | 低 | 锚点仍硬；设计明文登记残余风险 |
| 配置键排除被误解为"配置不重要" | 低 | 设计稿写清判据与例外（只有提示/节奏/回收） |

**回滚形状**：不提交；每批改动前 `git diff > /tmp/<batch>.patch`，需要回退时 `git apply -R` 该补丁并核对 `git diff` 为空。最高风险批（D11/D14）单独成批，批后先跑目标测试再进下一批。

## 5. Key Decisions（随本规划请你审）

| # | 决定 | 推荐 | 取舍 |
|---|---|---|---|
| K1 | R7 报告排除面 | **移除必填，保留可选导入** | 保留则继续有格式返工，但 reviewer 多一条自述 |
| K2 | R8 drift | **降为事实，context 自动重建** | 保留阻断则恢复路径复杂，但多一道防篡改 |
| K3 | R14 准备记录 | **删除命令与记录** | 保留则多一个无消费者的记录类型 |
| K4 | R9 记录字段 | **只删零消费者函数；字段标注"展示事实"** | 全删字段会改记录 schema，风险高、收益低 |
| K5 | R10 预览确认 | **`--preview-digest` 或终端输入二者其一** | 仅 flag 更简，但人手操作要多抄一个值 |
