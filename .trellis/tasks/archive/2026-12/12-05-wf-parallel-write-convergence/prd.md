# wf 全量收敛：并行写、事实优先门禁与低摩擦通道

## Goal

把阶段 A 认定的**当前**问题一次修完，不把发现留给下一个任务。目标状态：

1. **并行写成立**：项目级单写者退出控制流；锁只保护记录原子写；对象级在途绑定保留为“单一推进者 + 可接管”。
2. **事实优先**：能算但不该阻断的（无关新路径、触碰面重叠、质量对照、抽样提示、prefs）只报事实/给指引；不可逆或高代价的（批准、触碰面、检查锚点、交付集合、审查锚点、归档/提交、删除/外发/扩面/环境规则）才做门禁。
3. **人只做语义决定**：批准/验收/提交/删除/外发/扩面/降级等决定保留；摘要、路径、版本、锚点由入口现算；5 处 draft 往返与逐路径 commit 收敛为单旗标 + 回显确认。
4. **审查保留强度、简化形制**：两异种 reviewer、主会话复核、未关闭 blocking 不归档不变；报告判定前可修正、非核心表单默认 tolerant、多处采纳合成一批。
5. **维护可预览**：升级预览只读；应用才核在途对象、要求人确认、登记维护写者。
6. **身份/执行器/自举降复杂度**：host id 或 session leader + 显式轮换；执行器配置键 + 版本检查；首个普通任务有最小自举出口。

## Background / Evidence

- 规范冲突：charter T2 `:28`、T3 `:41` vs 设计稿 `:5/:169/:175/:185/:205/:288/:676`；charter T1 `:17`、T7 `:125`。
- 写权仍阻断：`cli.py:801-807`、`:830-836`、`:2942`；`install.py:1587-1650`。
- 终态绑定：`tasks.py:2338-2360`；`quick-reference.md:31`；dogfood 会话 2/3/4；`round-history.md:12`。
- bind 非原子：`cli.py:2348` vs `:2364`。
- touch_overlap 死事实：`tasks.py:4266/:4274`。
- 开工锁内验证：`tasks.py:4299/:4451`；`lock.py:110-150`。
- 无关新路径阻断：`scope.py:910-938`；`check.py:2097-2117`。
- 调试阈值急切求值：`cli.py:765-773`；`gates.py:320-336/:402-412`。
- 审查导入不可变：`review.py:4375-4379`；dogfood 第 1 轮 4 次拒收后被迫开第 2 轮。
- 执行器五元组/TTY：`bin/wf.py:159-230/:412-530`。
- 自举硬前置：`tasks.py:4173-4201`。
- 路径双轨：`session-flow.md:104-108`。
- Trellis 其他宿主 unknown：`cli.py:1908-1918`。
- check-log 强制入库：`tasks.py:6733/:6793-6796`。
- 5 处 draft 往返/逐路径 commit：`quick-reference.md:19/24/27`、`task-flow.md:13/27`；dogfood 会话 4 archive 首次失败。
- prefs/抽样/质量对照：`cli.py:5379-5419`、`:3785-3793`、`judgments.py:535-592/:696`。
- 身份 L2/C2/host-map/信封：`session.py:380-560`、`identity_store.py:201-264`、`cli.py:349-420`。
- 历史实测：dogfood 会话 1（bootstrap 29 次 wf 调用）、会话 2（禁写 `.wf/` 后径自普通开发）、会话 4（118 次 wf 调用、8 轮审查、archive 首次失败）；该任务允许改 `.wf/lib`，只作摩擦证据，不作普通业务成本样本。

## Requirements（全量，不推迟）

### A. 规范与写权

- **R1 规范一致**：charter T2/T3、设计稿 §2.1/§4.4/§8.2、索引、场景行同批修订；charter 语义变更提交前由人确认 diff。
- **R2 写权记录诊断化**：`require_held` 对 writer.json 缺失/不可解析/代次不一致合成视图 + warning，不阻断；`status`/`enable` 报 `writer_record` 事实。
- **R3 release 去 WIP 前置**：`writer release` 只清本会话诊断记录；WIP 由 stop/archive/abandon 处理。
- **R4 删除交接/获取仪式**：删除 `writer-handover begin/accept/cancel`、`recovering` 状态、64-hex key 交换、`writer acquire`；`writer release` 保留为清理诊断记录。任务记录的交接留痕改为可选的 `handover_note`（自由文本 + 时间），不构成门禁。
- **R5 身份简化**：保留宿主 id 或 session leader（L1）一种来源；删除 L2 进程祖先链、C2 硬阻断、host-session-map 自愈、信封缓存；`enable --new-session` 保留为显式轮换。
- **R6 终态绑定替换**：`task-new`/`bind` 在当前对象终态（archived/terminal）时与 paused/not_started 同档；旧绑定进 history。
- **R7 bind 原子**：先校验目标，再归档旧绑定，同一锁内写新绑定；目标不存在时旧绑定保持。

### B. 维护与升级

- **R8 升级预览只读**：预览生成三方计划 + 受影响对象 + writer 事实，不要求任务暂停/实例暂停/writer idle；应用才核在途对象、要求人确认、登记维护写者。
- **R9 维护应用不要求 writer idle**：删除 `writer missing`/`writer not idle` 前置；保留“记录不可读/对象状态无法确认”的阻断。

### C. Check/范围

- **R10 `unattributed_new` 降级**：Check 不再因开工后面外新路径抛 `WF_WORKSPACE_UNRESOLVED`；输出 `unattributed_new` 事实 + 指引（扩面/保留/排除），不进交付/指纹/材料/提交。
- **R11 touch_overlap 可用**：扫 `.wf/tasks`，glob 展开为实际路径集合求交；只报事实；展开失败给 `note`。
- **R12 调试阈值懒求值**：只在存在调试事件时求值；非法值给 warning，不阻断无关门禁。
- **R13 开工验证锁外**：验证在 `.wf-lock` 外跑；锁内重核 PRD/批准/触碰面/门禁/工作区后写快照。
- **R14 check-log 入库可选**：默认只记 `log_digest` 与“原文未入库”；finish 决定可显式 `--include-check-logs`。
- **R15 质量对照降为当前任务**：删除归档全量 Jaccard/basis 全文比对；stop 预览只保留当前任务判断计数与依据。

### D. 审查

- **R16 报告判定前可修正**：`review-import` 允许同槽位、同锚点、未判定前的修订，保留 revision history；判定后不可替换。
- **R17 主会话复核形制容错默认**：`--form-tolerant` 成为默认；硬拒只保留覆盖缺口、未关闭 blocking、缺轴、不可解析证据；核心审查强度不变。
- **R18 审查指引同步**：`wf-review-action`/`wf-review`/`wf-continue` 的机制细节收敛到 flow 文档；保留判断与收敛动作；多处采纳合成一批。

### E. CLI 摩擦

- **R19 直接批准/提交通道**：`task-approve --approve --quote`、`archive --commit-delivery --quote`、`task-check --accept <id> --conclusion --reason`；入口现算摘要/路径/版本并回显；保留 `--draft` 兼容复杂场景。
- **R20 spec 批量**：`spec --matched --purpose` 一次登记并读取全部命中规则（逐文件记哈希）；保留 `--file`/`--files`。
- **R21 路径规则统一**：`--out` 回显绝对 `facts.path`；读入接受绝对/cwd 相对；删除 `--review-notes` 特殊解析。
- **R22 语义码**：`task-new` 未结案意图用 `WF_ACTION_PENDING`；`run terminate` 停止请求用 `WF_STOP_REQUESTED`；不再复用 `WF_WRITER_BUSY`。
- **R23 自举出口**：`task-new --bootstrap-exception --quote` 允许在缺基线/配置时创建普通任务，标记 `baseline_exception=true`；`task-start`/Check 要求 PRD 自带验收且不得命中治理面；完整 initialize/bootstrap 仍是推荐路径。
- **R24 Trellis 其他宿主**：`unknown` 只作 warning；`applicable + loaded` 才硬冲突；`applicable + not disabled` 才需人裁。

### F. 执行器与减法

- **R25 执行器简化**：保留 `python_executable` 键 + `--version >= 3.11` 检查；删除确认记录五元组、逐命令 mtime/size 探测、TTY yes；配置非法时报事实并停下，不静默回退。
- **R26 删除 prefs**：删除 `prefs` 命令、`ask_always/ai_decides` 偏好消费与相关文档/测试；判断默认由 AI 自决，封闭清单仍交人。
- **R27 删除抽样提示**：删除 `pilot_sampling_pending` 与 `next`/stop 预览提示；`sampling report` 可作为离线分析保留（若保留，必须不在普通任务路径）。
- **R28 skill 整理**：把 `wf-continue`/`wf-review-action`/`wf-start` 中与 flow 文档重复的机制细节移回 flow 文档，只留判断 + 指针；不新增 skill/层。

## Acceptance Criteria

- [ ] charter/design/index 口径一致，`validate-wf-design.py` 全绿。
- [ ] writer.json 缺失/损坏/代次不一致时业务写入照常；`status` 报事实；执行中任务可 `writer release`。
- [ ] `writer-handover`/`writer acquire` 命令与 `recovering` 状态删除；文档/help/测试无残留。
- [ ] 身份只保留 host id/session leader + 显式轮换；L2/C2/host-map/信封缓存删除；`/wf-start` 不再因第二调用者硬阻断。
- [ ] 终态对象后同终端 `task-new`/`bind` 成功；`bind` 打错 id 不丢旧绑定。
- [ ] 有在途任务时 `wf upgrade` 预览成功并列出受影响对象；应用要求确认；writer idle 不再是前置。
- [ ] 开工后面外新路径只报 `unattributed_new` 事实，不阻断 Check；不进交付/提交。
- [ ] `src/**` 与 `src/auth.py` 的 `touch_overlap` 非空；展开失败有 `note`。
- [ ] 非法 `debug_repeat_threshold` 不阻断无关门禁；只给 warning。
- [ ] 长验证期间另一会话写命令不被 5 秒锁超时打断。
- [ ] 最后一轮 Check 日志默认不入库，只记 digest；`--include-check-logs` 才入库。
- [ ] stop 预览不再遍历全部归档任务；只显示当前任务判断计数。
- [ ] 判定前报告修正被接受并留 revision；判定后替换被拒。
- [ ] 主会话复核非核心字段默认 tolerant；覆盖缺口/未关闭 blocking/缺轴/不可解析证据仍硬拒。
- [ ] `task-approve --approve --quote`、`archive --commit-delivery --quote`、`task-check --accept`、`spec --matched` 可用；入口回显 computed 字段；`--draft` 仍可用。
- [ ] 路径写/读规则统一；`--review-notes` 无特殊解析。
- [ ] `WF_ACTION_PENDING`/`WF_STOP_REQUESTED` 有产生点与出口；`WF_WRITER_BUSY` 不再承载这两类语义。
- [ ] 缺基线时 `--bootstrap-exception --quote` 可建普通任务；治理面命中仍拒。
- [ ] Trellis 其他宿主 unknown 只 warning。
- [ ] 执行器只做配置键 + 版本检查；无 TTY/五元组；非法配置给出口。
- [ ] prefs/抽样提示删除；相关 help/文档/测试无残留。
- [ ] skill 整理后无跨文件机制复制；判断指引仍在原位。
- [ ] T0 + 定向 suite + 设计闸门/doc-refs/skills 全绿；无“已知红”；无未登记字段/码。
- [ ] 工作树可复核；未提交、未推送、未升版本。

## Out of Scope

- 已判定为**旧结论/不成立**的项：`status --short` 缺字段（当前已有）、`.pyc` 被跟踪（当前无）、两轮审查上限（已删除）。
- 降低 charter T4 的审查强度（两异种 reviewer、未关闭 blocking 不归档、必要验证）——保留。
- 引入新 skill/层级、调度器、并行 worktree、跨项目依赖、外部 MCP。
- 提交、推送、版本 bump、重建发行树（除非构建器要求同批重建；若要求，只重建不 bump）。

## Risks / Constraints

- 全量修改面很大；按组实施、每组跑定向测试，最后 T0 + 全量定向；任一组回归只回退该组。
- 删除 handover/acquire、身份 L2/C2、prefs/抽样会触及大量测试与文档；必须同批清理，不能留死代码/死断言。
- `unattributed_new` 降级后，面外交付仍由“交付集合 vs 批准触碰面”拦住；提交入口只提交待交付集合。
- 报告判定前修正必须保留旧 digest 与 revision；判定后仍不可替换，避免审查证据被改写。
- 执行器简化后，非法配置不再有 TTY 修复路径；必须给“改配置键/回安装”的可执行出口。
- `--bootstrap-exception` 是窄例外，必须有 quote、标记与治理面拒绝，不能变成绕过基线的常规通道。
- 改 `scripts/tests/wf_runtime/full/**` 字节前按 §5d 查 `candidate-audit.json`；不能重生成审计时用单元层覆盖并登记。

## Open Questions

（无。所有取舍已在 design.md 固化；charter 具体措辞在提交前由人确认 diff。）
