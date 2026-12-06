# wf 0.0.43 事实修正与单写者收敛

## Goal

在不新增 skill/层级的前提下，修正 wf 当前会制造“正确操作被误判为越权”的事实错误，并把
“对象绑定”从写权限降为默认指针；同时删除没有门禁消费者的临时机制与死代码，使多会话
各做各的任务时不再被单写者语义打断。

## 最终语义（当前实现）

### 1. 绑定是指针，不是写权限

- `write_scope` 对普通任务只要求任务存在；显式 `--task` 不依赖当前绑定。
- 同一对象可被多个会话绑定；`bind` 不再要求 `--takeover`/`--quote`，旧绑定留档。
- `task-new` 可在在途对象上直接换对象，回显 `rebound_from`。
- 记录并发由 `.wf-lock` 串行化；业务写入不再被 owner/代次阻断。
- 实例任务仍按 run 的 closing/paused/terminal/cursor 核验执行顺序，但保留任务
  （`independent_resume`）可独立续做。

### 2. 提交身份与绑定

- `_commit_paths` 捕获本次 `git commit` 的完整 SHA，用该 SHA 回读，不再用 `HEAD`。
- 直连通道必须给 seen 值：
  - `archive --commit-delivery --seen-paths`
  - `task-approve --approve --seen-digest`
  - `task-check --accept --seen-digest --seen-plan-version`
- `--seen-paths` 与所有 `choice=commit` 条目的路径并集比较。
- 归档 finish 决定必须绑定当前 task：草稿写入 `task` 字段；跨任务决定拒绝。

### 3. 归档与 preexisting

- `entry_snapshot.preexisting_uncommitted/preexisting_digests` 在重入/重规划时沿用首次快照，
  不把本任务已写修复洗成 preexisting。
- 归档不再因 `preexisting_in_scope` 未接手而 `WF_SEMANTIC_DECISION` 阻断。
- 提交口径按内容分两档：
  - **内容已变**（含本任务修复）：默认进 `commits`；文件粒度不可拆，人的原改动一并提交，
    草稿/收工指引/设计稿必须说明。
  - **内容未变**：默认只作 `preexisting_suggested_entry`；显式 `--include-preexisting`
    或加入 `commits` 才纳入。
- 归档草稿输出 `touch_overlap`/`shared_paths`；重叠只作事实，提交前可见。
- 归档重试只提交归档记录组；业务提交只发生在首轮，不用旧授权提交后续同路径改动。

### 4. 删除的机制

- `task-quarantine`：命令、handler、control 步骤、help/流程文档一并删除；
  `unattributed_new`/`ignored_foreign` 只作事实。
- `task-isolate`：独立隔离状态删除；框架缺陷改为“暂停 + 登记阻塞证据/去向 + 回源修复”。
  旧 `isolated` 字段只作 `legacy_isolated` 事实，不阻断。
- `archive --accept-overlap`：人签门禁删除，保留 `touch_overlap` 事实。
- writer 会话状态机：删除 acquire/checkpoint/handover 等不可达函数；维护入口仍保留
  `bump`/`maintenance_acquire`/`release` 兼容壳，只记录维护持有，不参与业务判定。
- `status`/`enable` 不再输出 writer state/holder/generation 判定面；保留 `writer_record` 回执。

### 5. 控制标记与复核

- `control.*` 标题不再标 `[required]`；`task.*` 门禁步骤仍 required。
- 主会话复核的 form-only 问题带 `tier="form"`；`form_tolerant` 按 tier 降级，不再按英文
  reason 前缀。

### 6. 实例路径

- `definition prepare` 不因会话已有绑定拒绝；准备范围仍由独立人签授权限定。
- `enable --new-session` 不再因在途对象拒绝；保留 unknown/persist_pending 完整性前置。
- `run create`：
  - 绑定普通任务可创建实例，指针移到新 run。
  - 同一创建输入已在途实例拒绝重复；不同定义/输入允许创建。
  - 中断后同一意图按原 `run.create` 侧车续做；不同意图清掉旧侧车后新建。
- `iter_runs()` 对单条坏记录返回 `(None, path)`；普通任务归属反查不被无关坏记录阻断。
- `run create` 判重同时比较定义 digest 与输入 digest。

## Acceptance Criteria

- [ ] A1：两进程顺序提交回归——A 提交后 B 提交，A 的回读只含 A 的路径，`head` 是 A 的 SHA。
- [ ] A2：两条 commit 条目的归档草稿，`--seen-paths` 传并集通过；传子集拒绝。
- [ ] A3：直连 approve/accept/commit-delivery 缺 seen 值分别给指定原因码与 draft 出口。
- [ ] A4：同一对象两个会话各自 `bind`，不再要求 `--takeover --quote`；两边 `task-start`
      都能通过绑定面；记录锁仍串行化写入。
- [ ] A5：同会话在途对象下 `task-new` 成功，`rebound_from` 指向旧对象。
- [ ] A6：`task-quarantine`/`task-isolate` 不再存在；旧 isolated 字段只作事实。
- [ ] A7：两个任务都声明 `src/**`、各改不同文件时，归档不再要 `--accept-overlap`；
      回显仍有 `touch_overlap` 事实。
- [ ] A8：`writer.py` 无会话写权状态机；维护兼容函数保留且不参与业务判定；
      `status --json` 不依赖 writer state。
- [ ] A9：`task-flow.md`/`session-flow.md` 的 control 标题无 `[required]`；gate 步骤仍 required。
- [ ] A10：主会话复核的 form-only 问题按 `tier` 降级；改 reason 文案不改变降级结果。
- [ ] A11：`task-isolate` 无 `--patch` 可进入的旧行为已删除；框架缺陷走 pause + 证据。
- [ ] A12：归档重试只提交记录组；业务提交不重放。
- [ ] A13：`definition prepare` 不因绑定拒绝；`enable --new-session` 在途可轮换；
      `run create` 判重按定义+输入；坏实例记录不阻断普通任务。
- [ ] A14：T0 单测、全量 runner、`validate-wf-design.py`、`check-doc-refs.py`、
      `validate-skills.sh` 通过；发行树核验按仓库既有约定执行（未重建则如实报告）。

## Constraints

- 不提交、不推送、不改写历史；提交收尾等待用户明确同意。
- 不做与本次范围无关的重构；保留用户未提交工作。
- 旧记录兼容：缺少 `writer.state`、缺少 `instance_id`、含旧 `isolated` 字段的记录不得导致
  入口崩溃；按事实降级并给出出口。
- 不新增原因码；删除入口时同步 help/流程/skill，避免“文档有、实现无”。
- 每个删除项必须有替代事实/出口；每个门禁放宽必须有“真实冲突仍被挡”的反例。

## 明确未做（独立重构/需人裁）

- stop / task-abandon / run terminate 的 Git 提交仍在项目锁内。
- `run advance/pause/finish` 显式 `--run` 仍要求绑定；`run create` 已放开。
- `scope-expanded` 补测试仍可能提议复杂；只补了 `tests/**` 与 `plan.downgrade` 指引。
- debug 失败次数门禁、材料身份 5 态、双 reviewer charter 承诺未改。
- `WF_BINDING_MISMATCH` 码名语义漂移未迁移；新增“对象已结束”码需一次人裁。
- `session.adjudicate`、`lock.holder_mark` 仍由测试消费；在替代覆盖前不删除。
- 直连/draft 双通道未合并。
- 发行树未重建、版本未 bump。
