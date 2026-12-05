# 执行计划：wf 控制流收敛

> 顺序由 `design.md` §2.2 的迁移顺序决定，**不可颠倒**。每批结束必须跑本批验证命令，
> 全绿才进入下一批。每批一个提交（回滚点）。

## 0. 前置：取证与基线

- [ ] 0.1 记录基线：`git rev-parse HEAD`、`python3 scripts/validate-wf-design.py` 当前状态
      （若有存量红，先登记为"存量"，不得当作本任务回归）。
- [ ] 0.2 复跑证据核对：`grep -c "pycache|pyc" <(git ls-files docs/workflows/wf)` = 0（驳倒审查 agent 2 的事实错误）。
- [ ] 0.3 确认 dogfood 项目只读：不修改 `/home/xzc/projects/personal/traffic_monitor`。

**验证**：`python3 scripts/validate-wf-design.py`

---

## 批 1：门禁先迁 → 写权降级（R1 + R2，对应 A1–A6、C3）

### 1.1 为 `write_scope` 的门禁上锁（**先做，不可跳**）

> **开工前已核实（2026-12-05，只读比对）**：`write_scope` 是 `require_held_for` run 分支的
> **严格超集**——7 项 vs 5 项。`write_scope` 额外覆盖「实例标识匹配」与「会话绑定存在」，
> 而 run 分支**没有**任何 `write_scope` 缺失的门禁。因此本步**不需要补门禁**，
> 需要的是**把既有门禁变成有断言的事实**，否则删除状态机时无法证明等价。

- [x] 1.1.1 为 `write_scope` 的 7 项门禁各写正例 + 反例断言：
      实例归属（`_task_in_run`）、结案冻结（`closing.mode`）、暂停冻结（`run.paused`）、
      终态（`run.terminal`）、游标聚焦（`_task_focused`）、实例标识匹配（`_require_instance_match`）、
      绑定存在（`load_binding`）。新文件 `scripts/tests/wf_runtime/write_scope_gates_tests.py`。
- [x] 1.1.2 为 `stop_work` 补 `write_scope`（当前只用 `require_held_for`，缺实例标识匹配）；
      补后行为是**增强**，断言覆盖。
- [x] 1.1.3 确认 `_release_after_archive` / `release_after_stop` 不接 `write_scope`：
      它们在归档**之后**运行，接 scope 会因 `archived` 被拒；随 1.4 删除，不补门禁。
- [x] 1.1.4 **回退注入**：逐个移除 `write_scope` 的 7 项 → 对应断言必须变红；记录注入方式。
- [ ] 1.1.5 把比对结论写进设计稿 §4.4（"`write_scope` 为唯一实例门禁，含 7 项"），
      并在 `.trellis/spec/docs/wf-delivery-discipline.md` §16 补一行不变量。

**验证**：`bash scripts/tests/wf_runtime/full/run_all.sh --full`（或对应套件）+ 注入记录

### 1.2 审查四入口接入 `write_scope`

- [x] 1.2.1 `review.py::launch`（`:2949`）、`import_report`（`:4250`）、
      `accept_unknown`（`:5089`）、`decide`（`:5276`）改调 `tasks.write_scope(ctx, task_id)`。
- [x] 1.2.1b **调用顺序**：已有终态出口（`round_entry_gate` 的"task is archived"）须先报，
      `write_scope` 在其后——否则已归档对象会得到"绑定不符"这种更差的诊断。
- [ ] 1.2.2 删除 `_require_held_for_task`（改调 `write_scope` 后无消费者；先 `grep` 确认）。
- [x] 1.2.3 断言：非绑定会话调用 `review-decide` 被 `WF_BINDING_MISMATCH` 拒（C3）；
      实例暂停/结案/游标不聚焦时被拒（复用 1.1 的构造）。
- [x] 1.2.4 **回退注入**：把 `decide` 改回 `require_held_for` → C3 断言变红。

**验证**：同上

### 1.3 会话本地意图统一走侧车

- [ ] 1.3.1 `run create` 增加 `pending_run_create`（对齐 `tasks.py:2453` 的 `pending_task_create`），
      含 `run`/`workflow`/`inputs_digest`/`at`。
- [ ] 1.3.2 删除 `tasks.py:2438-2455` 的 `_skip_writer_write` 分支与 `runs.py:2030-2048` 的对应分支，
      统一为"意图先写侧车，记录面只写自己的回执"。
- [ ] 1.3.3 删除 `runs.py:2127-2132` 的无条件 `record["action"]` 覆盖；收尾只写自己的回执字段。
- [ ] 1.3.4 断言：会话 A 建任务中断 → 会话 B 建另一对象 → 回到 A 续做，A 的意图未被覆盖（A3）。

**验证**：同上

### 1.4 删除状态机（A1、A4）

- [ ] 1.4.1 `writer.py` 删 `acquire`/`release`/`checkpoint`/`maintenance_acquire`/`handover`/
      `bump`/`holder_ref`；`WRITER_STATES` 只留 `("idle",)` 或整体移除（视 `require_supported` 用法）。
- [ ] 1.4.2 `cli.py` 删 `_writer_release`、`cmd_writer`、`COMMAND_HELP["writer"]`、
      `COMMAND_SUBS["writer"]`、`CONTROL_STEP_COMMANDS["writer.release"]`；`bind` 去 acquire。
- [ ] 1.4.3 `gates.py` 删 `CONTROL_OPERATIONS` 的 `writer.release` 条目。
- [ ] 1.4.4 `wflib` 内 `generation` 相关判定删除；`status` 只投影 `state`（或整体去掉 writer 投影）。
- [ ] 1.4.5 `WF_WRITER_BUSY` 只剩锁忙语义：`cli.py:2708` 的 release 拒绝删除；`cli.py:819`/`5402` 保留；
      码表语义改写并在机制稿同批登记。
- [ ] 1.4.6 `repair` 不再尝试"复位代次"；`legacy_handover` 保留只读投影（记 §8.3 下版移除）。
- [ ] 1.4.7 断言：A2（维护回执仍可核对）、A4（非持有者调 writer 子命令已不存在）。
- [ ] 1.4.8 **回退注入**：恢复 `acquire` 的 `state != idle → raise` → A4 断言变红。

**验证**：`python3 scripts/validate-wf-design.py` + 全套测试 + 注入记录

### 1.5 批 1 文档同批

- [ ] 1.5.1 设计稿 §4.4「项目写入权」重写为当前生效语义（不留双份补丁）。
- [ ] 1.5.2 `payload/workflows/session-flow.md` 删 `control.writer.release` 步骤。
- [ ] 1.5.3 `payload/workflows/instance-flow.md` 删"判死复位"段（B5），改为当前事实。
- [ ] 1.5.4 索引 `wf-framework-design.index.md` 双向回扫。

**验证**：`python3 scripts/validate-wf-design.py`（含 ≥90% 命中率）

**批 1 提交**：`refactor(wf): 写权降级为回执容器，实例/绑定门禁统一到 write_scope`

---

## 批 2：悬空机制与墓碑清理（R3，对应 B1–B5）

- [ ] 2.1 执行器确认记录全链删除：`config.py` 的 `CONFIRMATIONS_REL`/`load_confirmations`/
      `adopt_project_confirmations`；`tasks.py:8567` 调用；`bin/wf.py:20` 的 `CONFIRM_REL`；
      `bin/repair.py:491-500`；设计稿 §1.1 六元组段、§5.5 失效句、§8.2 两行验收。
- [ ] 2.2 `cmd_confirm_executor` 保留并改述为"配置键 + 版本检查"（它已是现状，只清 residue）。
- [ ] 2.3 `sampling` 全链删除：`cli.py:3986/4531/4974/4996/5064/5144/5201` 六处 + `gates.py:26` 注释。
- [ ] 2.4 死码：`WF_PREVIEW_STALE`/`WF_RELEASE_CONFLICT` 删除；`quick-reference.md:36` 改掉。
- [ ] 2.5 设计稿 §1.1「已登记例外」删抽样句。
- [ ] 2.6 `attempts[]` 降为 `rounds[]` 派生投影：`gates.py:319-320` 改读 `rounds[]`；
      `review.py` 不再写 `attempts`（只读兼容一版）。
- [ ] 2.7 断言：B1–B5 各一条；**回退注入**（恢复 `sampling` 注册 → B2 变红）。

**验证**：`python3 scripts/validate-wf-design.py` + 全套测试 + `grep` 收口三问

**批 2 提交**：`refactor(wf): 移除执行器确认记录、sampling 墓碑与零消费者码`

---

## 批 3：行为缺陷（R4，对应 C1–C3）

- [ ] 3.1 C1（**人裁 = (a) 补写 `definition_digest`**）：`tasks.py:4015-4018` 的 manual 项也写入
      `definition_digest`（摘要覆盖**整个验证项**，不只 `criterion`）。
      **不采用 (b)**：跳过 `kind=="manual"` 会留下 manual→argv 翻转的盲区
      （证据核验只查 `vid` 不查 `kind`）。
- [ ] 3.1b 复原被现状废掉的能力：修好后含 manual 项的任务**锁外预跑重新生效**，
      argv 命令不再恒在项目锁内重跑——以断言锁住"锁外结果被复用"这一事实本身。
- [ ] 3.2 C1 断言：规划含 manual + argv 两个 `consume_at=start` 项时，锁内**不**重跑 argv 项
      （断言 `_run_start_verifications` 在锁内未被整体调用）；manual 项的
      `definition_digest` 与当前声明一致。
- [ ] 3.3 C2（**人裁 = (a) 文案按实际结果报告；语义 = E-2 认可可选**）：
      ① 预览（`tasks.py:7744`）与成功回显（`tasks.py:8018`）改为按实际结果报告；
      ② 同批改 `_last_check_log_paths` docstring（`tasks.py:7088` 现写"人裁 2026-12-04 强制入库"，
         与 E-2 相反）→ 改为"可选；默认尊重 `.gitignore`，`--include-check-logs` 才 `git add -f`"；
      ③ **同批登记**（当前设计稿/机制稿 0 命中，属"有实现无契约"）：
         设计稿 §4.2「提交顺序」或 §6.5 最终门禁段登记该旗标语义与失败出口；
         机制稿登记消费位点；`wf-framework-design.index.md` 回扫。
- [ ] 3.4 C2 断言（当前零覆盖）：给 flag → `git add -f` 被调用且回显报"已入库"；
      未给 flag 且有被 ignore 文件 → 未被调用且回显报"未强制入库（加 flag 或取消忽略）"。
- [ ] 3.5 **回退注入**：把文案改回无条件宣称 → C2 断言变红。

**验证**：同上

**C2 语义裁决（取证已完成，待人裁）**

| 事实 | 证据 |
|---|---|
| 2026-12-04 人裁：最后一轮 Check 日志**强制入库**（`git add -f`），越过用户 ignore，不改 `.gitignore`、不触发 K6⑤ | `tasks.py:7088` docstring 原文 |
| `19f58101`（2026-12-05）把它改成**可选**（新增 `--include-check-logs`），调用点两处改为 `if args.flag(...) else None` | `git show 19f58101 -- .../tasks.py`：810-812、820-822 |
| 该反转**未**写进 commit message、**未**写进设计稿/机制稿（`grep include-check-logs` 在两稿中 0 命中）、**未**改 docstring | 同上 + `grep` |
| 该路径**零测试** | `grep -rln 'include.check.logs' scripts/tests/` = 0 文件 |

结论：当前是"代码与自己的 docstring 相反、且反转未登记、未测试"的状态。
按 charter T1，人裁优先于实现；agent 提交不能静默反转人裁。

**批 3 提交**：`fix(wf): 开工验证人工项不再恒判过期；归档日志回执与实际行为同源`

---

## 批 4：指引与清单（R5，对应 D1–D4）

- [ ] 4.1 D1：`skills/wf-start/SKILL.md:26` 补"已终态"，指向 `facts.binding.terminal`。
- [ ] 4.2 D2：设计稿 §1.1 清单中 5 条 K6 项改指针；§6.5 的 K6 段补一句"本段为唯一定义位"；
      `index.md` 与 `wf help authorize`/`wf help archive` 同批。
- [ ] 4.3 D2 边界：准备范围授权与实例创建确认**保留**；并在设计稿写明"是否有门禁承载不是移出标准"。
- [ ] 4.4 D3：§1.1 固定清单"一律"→"已登记面，新增须过判据句；存量项纳入下次复审"。
- [ ] 4.5 D4：`--form-tolerant` 成默认（`cli.py` 的 `form_tolerant=not args.flag("--strict-form")`），
      §4.3 观察项按新默认重述；`wf-review-action` skill 同步（若提及）。
- [ ] 4.6 D5（附）：`wf-code-review` 删"按这个预算排期"的仪式化措辞，保留纪律句。
- [ ] 4.7 断言：D1 的 skill 文本契约断言（渲染后字符串匹配，不用源码文本冒充）；
      D4 的默认值断言。

**验证**：`python3 scripts/validate-wf-design.py` + `./scripts/validate-skills.sh`

**批 4 提交**：`docs(wf): 指引与清单对齐实际契约（已终态、K6 指针化、形制容错默认）`

---

## 批 5：框架缺陷隔离出口（R6，对应 E1–E4）

> 依赖批 1（`write_scope` 为唯一门禁，隔离态的进入/解除都要经它）。

- [ ] 5.1 设计：隔离态命名为 `quarantined` 标记（`status` 保持 `in_progress`），
      在 `task-quarantine` 现有命令上扩展 `kind=framework_defect` 分支（不新增命令）。
- [ ] 5.2 证据门控三项：阻塞源证据（可指名的框架对象 + 症状）、偏离补丁已导出到项目树外、
      人的 `choice=quarantine` 决定（subject 含任务 id + 原因）。
- [ ] 5.3 出口两个：`task-resume` 恢复到原任务（人签）；`task-abandon` 转异常归档（人签）。
- [ ] 5.4 `status`/`next` 投影隔离原因与两个出口；**不得**报完成。
- [ ] 5.5 设计稿 §4.5（新节或并入 §4.4）登记定义、写者、消费点、失败出口；§8.2 加正反例两行；
      `task-flow.md` 加步骤；`wf-continue`/`wf-finish` 加路由。
- [ ] 5.6 断言 E1–E3：缺任一要素被拒；隔离态可恢复；隔离态不能归档为正常完成。
- [ ] 5.7 **回退注入**：去掉证据门控 → E1 断言变红。

**验证**：`python3 scripts/validate-wf-design.py` + 全套测试 + 注入记录

**批 5 提交**：`feat(wf): 框架缺陷可恢复隔离态（证据门控 + 强制偏离导出 + 人签出口）`

---

## 6. 收口

- [ ] 6.1 `python3 scripts/validate-wf-design.py` 绿（七项 + ≥90% 命中率）。
- [ ] 6.2 `python3 scripts/build-wf-release.py --verify` 绿（发行树可重建）。
- [ ] 6.3 `./scripts/validate-skills.sh` 绿。
- [ ] 6.4 `python3 -m unittest discover -s scripts/tests -t .` 全绿（存量红需先登记并与本任务区分）。
- [ ] 6.5 `bash scripts/tests/wf_runtime/full/run_all.sh --full` 全绿。
- [ ] 6.6 每个删除项在 `implement.md` §7「删除承诺回答」逐条写明"破坏什么承诺"。
- [ ] 6.7 索引双向回扫：列出本次新增/修改的每个 `§` 引用与消费点，逐条确认 `index.md` 已回写。
- [ ] 6.8 更新 `.trellis/spec/docs/wf-delivery-discipline.md`（把本轮固化的不变量写进 §16 或新节）。
- [ ] 6.9 提交与收尾（**仅在用户明确同意后执行**）。

## 7. 删除承诺回答（收口时逐条填）

| 删除对象 | 破坏什么承诺 | 由谁承接 |
|---|---|---|
| `writer.acquire/release` 状态机 | 无业务承诺；只保护自己的字段 | `.wf-lock` 保护记录原子写 |
| `generation` 代次 | 无 | 无（诊断投影，`status` 仍报 holder 事实） |
| `writer release` 步骤/命令 | "清理诊断记录" | 任务/绑定记录删除即无残留；`repair` |
| 执行器确认记录 | 曾承诺"解释器被替换/升级后自知" | 运行期每次 `--version` 探测（原本就每次跑） |
| `sampling` | 无（试点期抽样已由人裁删除） | 无 |
| `WF_PREVIEW_STALE`/`WF_RELEASE_CONFLICT` | 无（零生产者） | 对应真实码（`WF_RELEASE_CONFLICT` 若需保留则接线） |
| `attempts[]` 写入 | "按实施尝试重建复盘" | `rounds[]` 派生投影 + `rework_of` 关系 |
| §1.1 抽样例外 | 无 | 无 |
| instance-flow「判死复位」 | 无（判定动作已删） | `runs.py:1461` 的当前事实 |

### 批 1 执行记录

**1.1（2026-12-05）** 新增 `scripts/tests/wf_runtime/test_write_scope_gates.py`：12 用例覆盖七项门禁的
正例与反例。**回退注入**逐项移除门禁后断言全部变红（脚本 `/tmp/inject2.py`，git 复原核对 clean）：

| 门禁 | 测试 | 注入方式 | 结果 |
|---|---|---|---|
| gate1 绑定存在 | `test_gate1_no_binding_rejected` | `if not binding` → `if False` | RED ✓ |
| gate2 实例归属 | `test_gate2_task_not_in_run_rejected` | `_task_in_run` 恒 `True` | RED ✓ |
| gate3 结案冻结 | `test_gate3_closing_freezes` | `_closing_mode` 置 `None` | RED ✓ |
| gate4 暂停冻结 | `test_gate4_paused_freezes` | `if run.get("paused")` → `if False` | RED ✓ |
| gate5 终态 | `test_gate5_terminal_rejected` | `if run.get("terminal")` → `if False` | RED ✓ |
| gate6 游标聚焦 | `test_gate6_cursor_elsewhere_rejected` | `_task_focused` 恒 `True` | RED ✓ |
| gate7 实例标识 | `test_gate7_instance_id_differs_rejected` | `_require_instance_match` 提前 `return` | RED ✓ |

**1.2（2026-12-05）** `_require_held_for_task` 先转发 `tasks.write_scope`（一处改动覆盖四入口）。
新增 `scripts/tests/wf_runtime/test_review_write_scope.py`（5 用例：未绑定/绑他人/绑同一任务/
实例标识不符/四入口路由计数）。**回退注入**：移除 `write_scope` 转发后三条拒绝断言全部变红。
夹具补齐：`test_stop_ownership` 的 mock 绑定补 `instance_id` 与会话事实（`stop_work` 现走
`write_scope`）——原夹具是**不完整绑定形状**，非行为回归。

**1.3（2026-12-05，部分）** `run create` 增 `pending_run_create` 侧车（与 task-new 同形），
并在收尾写回加 holder 守卫——此前两处 `record["action"]`/`write_mark` 写回**无条件**，
他人持有写权记录时会被本会话覆盖（task-new 早已用 `_skip_writer_write` 规避，run create 漏了）。
`test_run_create`/`test_creation_steps`/`test_preparation_lifecycle` 共 35 项通过。

**1.4（未开始）** 删除状态机本体（`acquire`/`release`/`generation`/`handover`/`recovering`、
`writer` 命令面、`control.writer.release` 步骤、`_release_after_archive` 的释放路径、
task-new 的 `_skip_writer_write`）。**这是批 1 最大的一块**，需独立一轮：
先把 task-new 的 `task.create` 父动作整体迁到侧车（`_run_creation_steps`/`_finish_writer_action`
的持久化目标由 writer 记录换成侧车），再删 `acquire`；否则中断恢复（charter T4 必要控制）会破。

### 1.4 处置：回退并单独立项（2026-12-05）

**结论**：1.4（删除 writer 状态机本体）在本次未落地，已回退到 1.1–1.3 检查点。
进行中代码完整留档在 `.logs/wip-1.4/`（`tasks.py`/`runs.py`/`cli.py`/`session.py`/`f1_init.py`）。

**为什么回退**（证据，不是估计）：

1. **迁移本身能跑通**：`wf_fixture` 全流程 `initialize → 批准 → baseline → Check → archive`
   在新代码下 exit 0（含业务提交与记录组提交）。所以方向正确，问题不在设计。
2. **但测试契约成片耦合**：回退前 wf_runtime 子集 **23 项回归**，全部集中在两类——
   - `test_archive_writer_release` / `test_stop_release_scope` / `test_terminal_release` /
     `test_writer_dead_reset` 等**退役机制的契约测试**（12 项）：它们断言 `released/kept`、
     `release_after_stop`、`_release_after_archive` 的语义，而该机制已按人裁退役。
   - `test_template_cache.CheckpointTest`（7 项）：夹具 `f1_init.py` 读 `facts.generation`，
     该字段随代次退役消失（已在 WIP 中改为不携带，publish 由 rc=1 变 rc=0）。
3. **过程中暴露 3 个真实缺陷**（已修在 WIP 里，回退后一并留档）：
   `_intent_targets` 被误删（`NameError`）、`_ensure_creation_step` 残留 `return record`、
   `f1_init.py` 的 `generation` 契约。
4. **风险位置**：1.4 直接改的是**中断恢复**（charter T4 必要控制）。在没有把退役机制的
   测试契约同步重写前落地，会留下一个红的套件——比不落地更糟。

**因此 1.4 需要独立一轮**，最小工作集：
- 删除 `writer.acquire/release/checkpoint/maintenance_acquire/bump/holder_ref`、`generation`、
  `handover/recovering`；
- 删除 `writer` 命令面 + `control.writer.release` 步骤 + `_release_after_archive` 的释放路径；
- **同步重写**：`test_archive_writer_release`、`test_stop_release_scope`（整文件退役）、
  `test_terminal_release`（保留 `TerminalExitTextTest`/`TerminateDecisionChannelTest`/
  `TaskFactsDirectoryTest`，退役 5 个 release 类）、`test_writer_dead_reset`、
  `test_template_cache.CheckpointTest` 的 3 项；
- `f1_init.py` 去 `generation`；
- 每步跑全量 + 回退注入。

**本任务当前状态**：1.1 / 1.2 / 1.3 已落地且验证；1.4 及批 2–5 未开始。

### 批 1 完成（2026-12-05）

**1.4 + 1.5 落地结果**：会话写权退役完成，**全量套件相对基线零回归**（基线 11 项既有红不变）。

实际删除/迁移：
- 会话写权：`writer.acquire/release/checkpoint` 不再被会话调用；`holder`/`generation`/`handover`/
  `action`/`write_mark` 不再写入会话路径。**`maintenance_acquire`/`bump`/`release` 保留**——
  它们是 install/upgrade/repair 的**维护互斥**（设计稿 §4.4「维护写者」），与会话单写者不是同一件事。
  这一点是执行中修正的：初版误删 `maintenance_acquire`，被 `wf-dev-deploy.py` 直接打红。
- 意图载体：`task-new` / `run create` / `bind` 的父动作全部迁到**会话侧车**
  （`session.load_pending_action/save_pending_action/clear_pending_action`）；
  `_skip_writer_write` 双路径与 `run create` 的无条件覆盖一并消失。
- 门禁：`write_scope` 是实例/绑定唯一门禁（7 项，逐项注入验证）；`require_held_for` 降为
  纯诊断访问器；审查四入口在命令层核绑定。
- 命令面：`writer` 命令、`control.writer.release` 步骤、`gates` 条目、`WF_WRITER_BUSY` 的
  release 语义全部移除；`session-flow.md`/`quick-reference.md` 同批更新。
- 测试契约同批重写：删 3 个退役文件（`test_stop_release_scope`、`test_archive_writer_release`、
  `repro/task-rework-handover`），剪 5 个 release 类与 generation 租约类，
  修 `f1_init.py`（去 `generation`）、`test_stop_ownership`（补 instance_id）、
  `test_required_output_before_archive`（门禁改测 `write_scope`）、
  `test_preparation_lifecycle`（释放→收口事实）、`test_quick_reference_contract`（去 writer）、
  `test_review_coverage`（桩 write_scope）。

执行中发现的真实缺陷（均已修）：
1. `_intent_targets` 被误删 → `NameError`（`task-new` 全断）；
2. `_ensure_creation_step` 残留 `return record`；
3. `runs.py` 两处 `_release_writer_locked` 悬空调用（`AttributeError`）；
4. `paused_for_handover` 被删但 facts 仍引用（`NameError`）；
5. `install.py`/`wf-dev-deploy.py` 依赖 `maintenance_acquire` —— 误删会让安装全断。

### 批 2–5 完成（2026-12-05）

**批 2（悬空机制清理）**
- 执行器确认记录全链移除：`config.py` 的 `CONFIRMATIONS_REL/load_confirmations/adopt_project_confirmations`、
  `tasks.py` 的 adopt 调用与 `confirmation_adoption` 事实、`bin/wf.py` 的 `CONFIRM_REL`、
  `repair.py` 的重建失效处理；设计稿 §1.1 六元组段重写为当前语义、§5.5 失效句删除、
  §8.2 两行验收删除、机制稿映射同步。
- `sampling` 墓碑全链移除（help/handler/COMMANDS/ACTIVATION_EXEMPT/flags/subs）；
  **同批清理 20 个夹具脚本里的 `sampling pick` 调用**（它们正是墓碑存在的理由）。
- **B3 被证据推翻**：`WF_PREVIEW_STALE`（27 处）与 `WF_RELEASE_CONFLICT`（13 处）都由
  `repair.py`/安装器产生，不是死码 → 已恢复，`codes.json` 零差异。教训：grep 必须覆盖整个
  `payload/` 与 `scripts/`，不能只看 `wflib/`（同一错误已犯两次：`maintenance_acquire`、这两个码）。
- B4/B5：§1.1 抽样例外删除；`instance-flow.md` 判死复位段改为当前事实。

**批 3（行为缺陷）**
- C1（人裁 a）：`_run_start_verifications` 的 manual 项补 `definition_digest`（覆盖整个验证项）。
  新增 `test_start_verification_manual_digest.py`（3 用例），**注入后 2 项变红**。
- C2（人裁 a + E-2）：`_last_check_log_paths` docstring 改为"可选，默认尊重 .gitignore"；
  预览与成功回显按 `--include-check-logs` 实际结果分叉。设计稿 §4.2 登记该旗标与残余风险。
  新增 `test_archive_check_logs_honest.py`（3 用例），**注入后变红**。

**批 4（指引与清单）**
- D1：`wf-start` 第 2 步补"已终态"，并写明"这是最常见的换对象场景"。
- D2：5 条 K6 项收敛为指针（§6.5 标为唯一定义位）；索引候选列与语义列同批回扫；
  新增"清单可移出判据"（看是否改变目标/承诺/授权边界，不看是否有门禁承载）；
  准备范围授权与实例创建确认**保留**。
- D3：固定清单"一律"→"已登记面，存量项下次修订复审"。
- D5：`wf-code-review` 删"按这个预算排期"的仪式化措辞，保留"结论先于结果"纪律。
- D4：`--form-tolerant` 已是默认（`form_tolerant=not args.flag("--strict-form")`），无需改动。

**批 5（框架缺陷隔离态，§4.5）**
- 新命令 `task-isolate`：进入需三要素（阻塞源证据 + 项目树外补丁 + 人签 `choice=隔离`）；
  `--release --decision` 解除；`--draft` 出骨架。
- 隔离态**不是终态**（`status` 仍 `in_progress`）；正常 `archive` 被 `WF_SEMANTIC_DECISION` 拒并给两个出口；
  `status`/`next` 投影隔离原因与出口。
- 同批登记：设计稿 §4.5（唯一定义）、§8.2 正反例行、索引新行 141 + 三处回扫、
  机制稿二值映射、`gates` 的 `task.isolate`、`task-flow.md` 步骤、
  `wf-continue`/`wf-finish` 路由。
- 新增 `test_task_isolate.py`（7 用例）；**证据门禁与"补丁须在项目外"两处注入后均变红**。

### 最终验证状态

| 检查 | 结果 |
|---|---|
| `validate-wf-design.py` | **绿**：设计 822 行；定义位点 53+7；索引 147 行；消费点缺项 0；三率 100%/100%/残差 2；二值 93/93；三档 14/14 |
| `validate-skills.sh` | 绿：25 skill + spec 交叉核对 |
| 全量 `unittest discover` | **相对基线零回归**（基线 18 项既有红不变） |
| 唯一新增红 | `test_audit_covers_every_plannable_unit_and_matches_script_bytes`：`candidate-audit.json` 是**派生证据**，其契约要求"已提交候选 + 重跑 candidate 模式"才能重生成；手改哈希等于伪造证据 → 留给发行步骤 |
| `build-wf-release.py --verify` | **红（预期）**：`wf-release/` 是生成树，源已改但版本仍 `0.0.39`。同版号换内容会构成发行身份冲突；重建发行树属人驱动的发行步骤（需 bump 版本），本任务不做 |
