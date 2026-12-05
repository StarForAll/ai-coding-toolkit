# 设计：wf 全量收敛（并行写、事实优先、低摩擦）

## 1. 目标模型

```
业务写入 ──> 对象/批准范围/绑定/记录形制
                │
                ├── .wf-lock：只保护记录读改写（排队，不判所有权）
                ├── writer.json：可选诊断投影（缺失/损坏/代次不一致不阻断）
                ├── session-binding：会话当前对象游标（终态/暂停/未开工可替换）
                └── 审查/归档/删除/外发/扩面/环境规则：不可逆或高代价门禁

其余可计算事实 ──> facts/next 指引（不阻断）
语义决定 ──> 人（批准/验收/提交/删除/外发/扩面/降级/偏离/知识最终处置）
```

四条边界：

1. **锁**：只保护记录文件原子写；等待有界，超时只报事实。业务写入不因锁忙被判 `WF_WRITER_BUSY`。
2. **写权记录**：诊断投影；`require_held` 永不因记录问题抛错；问题进 `facts.writer_record`。
3. **会话绑定**：每会话一个当前对象；同一**在途**对象仍单驱动（`WF_BINDING_MISMATCH` + `--takeover`）；不同对象并行。
4. **维护**：预览只读；应用才核在途对象、要求确认、登记维护写者。

## 2. 分组与逐项契约

### G1 规范同批（R1）

- `charter T2 :28`：`串行写入与跨会话接续` → `单对象推进、记录级原子写与跨会话接续`；括注“多会话可并行写不同对象”。
- `charter T3 :41`：删除`共享工作区同时写入`；不改 B1/B3。
- 设计稿 `:5/:169/:175/:185/:205/:288/:676` 已新口径；补“charter 已同批修订”的指针（若需要）。
- `wf-framework-design.index.md` 回写消费列；`validate-wf-design.py` 绿。
- 机制稿若有“串行写入/写权前置”旧句，按 A 档过时同步；不改判定语义。

### G2 写权/绑定（R2/R3/R4/R6/R7）

**R2 writer 诊断化**

- `cli.Context.writer()`：缺失/不可解析返回 `None`/空记录；新增 `writer_record_facts()`。
- `require_held()`：
  - 缺失/不可解析：合成 `{kind:"session", id:key, generation:None, scope:{object:None,preparation:None}, synthetic:True}`；`facts.writer_record={status:"missing|unreadable"}`。
  - 代次不一致：不抛；合成 holder 视图；`status:"inconsistent"`。
  - 他人持有/维护/交接中间态：沿用合成视图；`status:"other_holder"|"maintenance"`。
- `status`/`enable` facts 增 `writer_record`；`next` 改“记录异常只作诊断”。
- 删除 `resolve_generation`/`sync_session_generation` 的一致性判定？保留侧车但只作诊断；`resolve_generation` 可继续读，但缺失不再抛。

**R3 release 去 WIP**

- `_writer_release` 删除 `ensure_releasable`/`_ensure_run_releasable`；只核本会话是否记录持有者；非持有者仍 `WF_WRITER_BUSY`（不代释放）。
- `stop`/`archive`/`task-abandon` 的 WIP 门禁不动。

**R4 删除交接/acquire**

- 删除 `cli.cmd_writer_handover`、`_handover_begin/_accept/_cancel`、`writer_handover_projection`/`handover_next_text`/`handover_*` helpers。
- 删除 `writer.py` 的 `handover_begin/accept/cancel/recover` 与 `recovering` 状态写入。
- 删除 `writer acquire` 命令与 `_writer_acquire`（若 `release` 仍需要“本会话持有”判定，用记录原值，不需要 acquire）。
- `writer.json` schema：保留 `state: idle|held`；不再产生 `recovering`；旧 `recovering` 记录在 `status` 报 `legacy_handover` 事实，`repair` 可复位。
- 文档/help/session-flow 删交接段；任务记录的 `handoff` 进度字段保留（不是交接协议）。

**R6/R7 终态替换 + bind 原子**

- `tasks.cmd_task_new`：绑定对象为 `task archived` 或 `run terminal` 时，与 `paused/not_started` 同档；`archive_binding` 旧绑定后继续。
- `cli.cmd_bind`：先 `load_task`/`_eligible_run_bind` 校验目标；目标合法后 `archive_binding`；同一 `with _lock` 内写新绑定。目标不存在：`WF_TARGET_MISSING`，旧绑定不动。
- `enable --new-session` 保留；`next`/quick-ref 改“可直接选新对象；需要新身份才轮换”。

### G3 身份（R5）

- `ctx.session()`：
  - 显式信封 > 宿主映射文件（只读） > L1 session leader（`sid` + boot + sid_start）。
  - 删除 L2 `l2_anchor`/`candidates` 的祖先链、kernel/init/SHELLS 跳过。
  - 无 L1：`WF_IDENTITY_UNRESOLVED`，出口“显式信封/新终端”。
- 删除 `maintain_roots`/C2/`_enforce_roots`/`roots` 快照/`conflicting_owners`/`host-session-map` 自愈/信封缓存。
- 保留附件：activation、instance_id、identity_pin（若仍需要）、last_seen；附件只作会话运行态。
- `enable` 不再写 routes/anchors；只写附件；`--new-session` 生成新 key。
- 旧 `anchors.json`/`routes` 记录忽略，`status` 报 `legacy_identity_records` 事实；不迁移（运行态可丢弃）。

### G4 维护/升级（R8/R9）

- `install.py`：
  - `upgrade_preview_facts()`：`three_way_plan` + 活动任务/实例摘要 + writer 快照；不阻断。
  - `upgrade_apply_problems()`：保留“活动任务非暂停/实例非终态 → 需人确认”；删除 writer missing/idle；保留“记录不可读/对象状态无法确认”。
  - 预览分支不取维护写者；应用分支锁内重核 + 登记维护写者。
  - 预览输出 `affected_objects` + `warning: next commands use new code`。
- `wf help upgrade`/quick-ref 同步。

### G5 Check/范围（R10-R15）

- **R10**：`check.py` 的 `new_since_start` 不再 `raise WF_WORKSPACE_UNRESOLVED`；改为 `scope_facts["unattributed_new"]` + `next` 指引；不进入 `delivery_set`；如果 AI 要交付，仍走 `authorize record choice=expand`。
- **R11**：`tasks._touch_overlap_facts` 用 `TASKS_REL`；把双方 `approved_touch_paths` 展开为实际路径集合（`git ls-files` + 未跟踪文件，限流/截断）；交集只作 facts。
- **R12**：`ctx.debug_threshold()` 非法值返回 `None` + warning；`gates.retrospective_triggers` 只在有调试事件时使用阈值；`applicable` 不因非法配置抛错。
- **R13**：`cmd_task_start` 拆“锁外准备（含验证）”与“锁内提交（重核 + 快照）”；验证失败不写快照；锁内发现对象变化 → `WF_CHECK_STALE`/门禁码。
- **R14**：`_commit_paths` 默认不 `force` 最后一轮日志；`archive` 新增 `--include-check-logs`（或 finish 决定字段）；默认记 `check_log_digest` + `persisted=false`。
- **R15**：删除 `quality_comparison` 调用与函数；stop 预览保留当前任务判断计数/依据；`scale`/cumulative 保留。

### G6 审查（R16/R17/R18）

- **R16**：`review-import` 在“本轮未判定”时允许同槽位新 digest：更新 imported 记录，追加 `revisions:[{digest, path, at, reason}]`；判定后拒绝。`review-decide` 用最新 digest；旧 revision 保留。
- **R17**：`validate_main_review` 默认 `form_tolerant=True`；`--form-tolerant` 保留兼容；硬拒：覆盖缺口、未关闭 blocking、缺轴、不可解析证据。`--strict-form` 可选恢复全量。
- **R18**：`wf-review-action`/`wf-review`/`wf-continue` 把与 help/flow 重复的机制细节移回 `review-flow.md`/`task-flow.md`，保留判断与收敛动作；“多条采纳合成一批”保留。

### G7 CLI 摩擦（R19-R24）

- **R19 直接通道**：
  - `task-approve --approve --quote <text>`：入口从当前 PRD 算 `object_digest`/`artifacts`/`plan_version`，写一条 `choice=approve` 决定并走正式批准；回显 computed 字段。`--draft` 仍可用。
  - `archive --commit-delivery --quote <text>`：入口算 `pending_delivery_paths`，写 finish + commit 决定（精确路径由入口填），再走 archive；回显路径。`--draft` 仍可用。
  - `task-check --accept <id> --conclusion passed|failed --reason <text>`：入口构造 manual/direct acceptance 决定；可重复 `--accept`（每次一个 id）或复杂场景用 `--decision`。
  - `plan-answers`：入口比对当前 PRD 的 `prd_digest`，人只填 choice/reason；`--draft` 预填。
- **R20**：`spec --matched --purpose <text>`：按当前任务批准触碰面匹配 active spec，逐条写 curation + 读全文（逐文件哈希）；无命中时要求 `--none` 或 `--purpose` 说明。
- **R21**：`--out` 回显绝对 `facts.path`；读入接受绝对/cwd 相对；`--review-notes` 不再特殊解析（用 `--out` 的绝对路径）。删除 session-flow 的“二象规则”。
- **R22**：`WF_ACTION_PENDING`（task-new 未结案意图）、`WF_STOP_REQUESTED`（run terminate 停止请求）；码表、help、测试同批。
- **R23**：`task-new --bootstrap-exception --quote <text>`：仅在 `bootstrap_prerequisite` 失败时可用；写 `plan.baseline_exception=true`；`task-start`/Check 要求 PRD 自带验收且 `touch_paths` 不命中治理面。完整 initialize/bootstrap 仍是推荐路径。
- **R24**：`_enable_guards` 的 `unknown`（其他宿主）只 warning；`applicable + loaded` 硬冲突；`applicable + not disabled` 需人裁。

### G8 执行器（R25）

- `bin/wf.py`：
  - 读项目/全局 `python_executable`；绝对/项目相对路径校验；执行 `--version`；要求 `>= 3.11`。
  - 删除 `interpreters.json` 确认记录、size/mtime 五元组、`confirm-executor` TTY、逐命令版本比对、`--version` 探测的“挑选”语义。
  - 配置非法/版本不足：输出 `WF_EXECUTOR_INVALID`（或保留 `WF_EXECUTOR_UNCONFIRMED` 但语义改为“配置不可用”），给“改配置键/回安装”出口；不静默回退系统 python3（未设置时才回退）。
  - `install.py`/`uninstall.py`/`repair.py` 不再调用 `confirm-executor`；安装预览说明“项目/全局键 + 版本检查”。
- `session-flow.md` 执行器段同步；`wf help confirm-executor` 删除或改为说明。

### G9 减法（R26/R27/R15）

- **R26 prefs**：删除 `prefs` 命令、`judgments.load_prefs/set_pref/prefs_path`、`ask_always` 消费、`wf-continue` 偏好段、help、测试。
- **R27 sampling**：删除 `sampling` 命令族、`sampling.py`、`judgments` 的 sampling refs、`cli` 的 `pilot_sampling_pending`、`task-flow` 试点段、help、测试。若保留 `sampling report`，只保留只读统计且不进 `next`；默认全删。
- **R15**：删除 `quality_comparison` 与 stop 预览的归档遍历；保留 `scale`/cumulative。

### G10 指引整理（R18/R28）

- `wf-continue`：保留判断段（交付面/扩面/补测试 vs 改验证/框架改动/与人的限制冲突/并行写冲突）；把 `WF_WORKSPACE_UNRESOLVED` 细节、路径规则、writer 记录细节移回 `task-flow`/`session-flow`；只留一句 + 指针。
- `wf-review-action`：保留“fail 之后谁修/怎么收敛”“pass 之后建议取舍”“处置类型”；把报告/复核字段形状移到 `review-flow`/help。
- `wf-start`：保留启用/选择/定义实例的判断；执行器段收敛为 session-flow 指针。
- 不新增 skill/层；`quick-reference` 仍是登记过的定位表。

### G11 验证

- 每组新增/更新断言；T0 + 定向 suite；设计闸门/doc-refs/skills；手工场景；无提交。

## 3. 数据流与失败出口

| 场景 | 结果 | 失败出口 |
|---|---|---|
| writer.json 缺失/损坏 | 合成视图，继续 | `facts.writer_record.status` |
| 代次不一致 | 合成视图，继续 | `status=inconsistent` |
| release 执行中任务 | 清记录，idle | 非本会话持有 → `WF_WRITER_BUSY` |
| handover/acquire 命令 | 已删除 | `wf help` 不再列出；旧记录 `legacy_handover` |
| 终态 task-new/bind | 替换绑定 | 目标碰撞 → `WF_TARGET_COLLISION` |
| bind 目标不存在 | 旧绑定保留 | `WF_TARGET_MISSING` |
| 升级预览有在途任务 | 计划 + affected_objects | 三方冲突 → `WF_ASSET_DECISION` |
| 升级应用有在途任务 | 需人确认 | `WF_SEMANTIC_DECISION`（若拒绝确认） |
| 面外新路径 | Check 通过 + `unattributed_new` fact | 要交付 → `authorize record expand` |
| touch_overlap 展开失败 | `note=unexpanded` | 不阻断 |
| 调试阈值非法 | warning + 默认阈值 | 不阻断 |
| start 验证期间对象变化 | 锁内拒绝 | `WF_CHECK_STALE` |
| 报告判定前修订 | 接受 + revision | 判定后 → `WF_REVIEW_INVALID` |
| 主会话复核非核心字段缺失 | warning | 核心缺口 → `WF_REVIEW_INVALID` |
| `--approve`/`--commit-delivery`/`--accept` | 入口算字段，回显 | 缺 quote/对象不符 → 原有码 |
| `--bootstrap-exception` | 标记 + 继续 | 治理面命中 → `WF_SCOPE_VIOLATION`/`WF_PATH_INVALID` |
| 执行器配置非法 | 报事实 + 出口 | `WF_EXECUTOR_INVALID`（不静默回退） |

## 4. 兼容与迁移

- **writer.json**：旧 `recovering`/handover 记录按 `legacy_handover` 事实；`repair` 可复位；不再产生新记录。
- **身份**：旧 `anchors.json`/routes/host-session-map/envelopes 忽略；附件仍用于 activation/instance_id；`status` 报旧记录事实。
- **绑定**：终态对象可替换；旧绑定进 history；`enable --new-session` 仍可用。
- **审查**：旧报告无 revision 字段照常；新修订追加；判定后不可替换。
- **执行器**：旧 `interpreters.json` 不再读取；`status` 报 `legacy_executor_record` 事实；不删除用户文件（运行态可丢弃）。
- **CLI**：`--draft`/`--form-tolerant`/`--include-preexisting` 等旧旗标保留兼容；新增 `--approve`/`--commit-delivery`/`--accept`/`--matched`/`--bootstrap-exception`/`--strict-form`；`prefs`/`sampling`/`confirm-executor` 删除。
- **测试**：删除 prefs/sampling/handover/identity L2/C2 的旧断言；改为新行为断言；不留“已知红”。

## 5. 取舍

- **不保留项目级单写者**：`writer.json` 仅诊断；`writer acquire`/handover 删除；锁只保护原子写。
- **保留对象级在途绑定**：同一任务双驱动会覆盖记录/锚点；`WF_BINDING_MISMATCH` + `--takeover` 是可执行恢复。
- **保留审查强度**：两异种 reviewer、主会话复核、未关闭 blocking 不归档不变；只简化形制与报告修订。
- **删除 pilot sampling/prefs/quality**：都是“只被打印/只作测量”的消费；用户要求减少复杂度，保留会继续占用普通路径。
- **执行器只做配置 + 版本**：设计自己声明不证明解释器身份；五元组/TTY 的强度与收益不匹配。
- **bootstrap exception 是窄例外**：有 quote、标记、治理面拒绝；不替代完整 initialize/bootstrap。

## 6. 回滚

按组回退：

| 组 | 文件 | 回滚点 |
|---|---|---|
| G1 | charter/design/index | 文档 diff 单独呈现；未确认不提交 |
| G2 | cli/tasks/writer/session + tests | writer/绑定组测试 |
| G3 | session/identity_store/cli + tests | 身份组测试 |
| G4 | install.py + tests | 升级组测试 |
| G5 | check/scope/gates/tasks + tests | Check 组测试 |
| G6 | review.py + tests | 审查组测试 |
| G7 | cli + help + tests | CLI 组测试 |
| G8 | bin/wf.py + install + tests | 执行器组测试 |
| G9 | cli/judgments/sampling + tests | 减法组测试 |
| G10 | skills/flow docs | 文档检查 |

每组独立测试；一组回归只回退该组，不跨组混回。
