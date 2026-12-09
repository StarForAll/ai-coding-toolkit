# wf 控制流可达性审计（2026-12-05）

> 范围为 `docs/workflows/wf/` 源树的协议、入口、运行时、流程文档与技能，另查作者机工具、系统级 `wf` 转发及测试。
> 原审计基线为 `e8839b8a`（0.0.37）加当时工作区的 64 个已跟踪改动（62 改、2 删）。本次复核基线为 `dbc29b4d`（`wf-v0.0.38`），以 0.0.37 发行树核对历史结论。
> 本文记录审计结论与待裁项。涉及删除、接线或契约调整的处置按 charter T6.2、T7.3 裁定。

## 0. 结论摘要

Plan → Execute → Check → Finish 主干有实际执行路径，`phase=check` 也有真实写入。不可达项涉及入口遗留代码、被上游守卫排除的门禁、无生产者的回执以及指错命令的状态迁移。原审计把 `successor_id` 判成死字段有误，0.0.37 就已有写入和巡检消费者。

| 判定 | 复核结果 |
|---|---|
| D 无可达的产品或测试消费者 | 至少 37 个顶层函数，含 2 个只由不可达函数调用的辅助函数。另有 1 个异常类仅由不可达函数抛出（F1） |
| C 仅测试消费 | 原表校正后 8 个（F2） |
| D 当前不能触发的分支 | 开发态与正式安装自检的能力桩检测、运行时桩异常转换（F3），复评和交接的旧守卫（F9、F10），被适用性筛掉的门禁（F11），无生产者的 `reused` 写入（F12） |
| D 按登记的命令无法完成的迁移 | `suspend`、`archive-abnormal` 各有真实写入入口，迁移表指向了别的命令（F8） |
| C 有契约、缺出口 | 模板占位双向核对、策展引用次数、`skip_basis` 生成与核验、实例引用核实（F5、F6、F12、F13） |
| 双份判据存在差异 | 维护回执的路径语义、分支来源核对的 Git 调用和失败处理（F7） |

## 1. 方法与判定口径

五档判定为 A 可达、B 条件可达、C 无出口、D 结构不可达、E 证据不足。D 要能说明上游守卫、生产者与实际入口。测试未覆盖只能作为复查线索。[原审计设计](../../../../.trellis/tasks/archive/2026-12/12-05-wf-unreachable-flow-audit/design.md)

- 从系统级 `wf`、项目引导层 `bin/wf.py`、`cli.dispatch` 和独立维护入口追踪实际处理器。命令表、步骤表和迁移表分别核查登记、参数或记录守卫、最终状态写入。
- 对 `payload/`、`scripts/`、`wf-cli/` 的已跟踪 Python 文件按函数名初筛调用、值引用与字符串分派，再按模块和调用链复核。单看名字会把同名函数互相计数，也会遗漏子进程的内嵌 Python 和由已不可达函数形成的调用链。记录字段另查直接写入和按固定字段表读取。
- 发行树用于版本对照。复核的 51 个 Python、协议与流程文件在模块源和 0.0.38 发行副本中逐字节一致。现场安装副本、`tmp/` 历史探针及仓库之外的调用者不在取证范围内。

## 2. 清点结果

| 对象 | 数量 | 可据此判断的事实 |
|---|---:|---|
| `codes.json` 原因码 | 41 | 码面计数，分支可达性另查实际产生点 |
| `cli.COMMANDS` | 48 | 均有注册处理器，注册本身无法证明处理器的每种输入都可达 |
| 流程文档 required 步骤 | 47 | ID 与 `gates.HANDLERS` 相同，构建器核对无问题，结果与发行清单一致 |
| `states.json` 迁移条目 | 11 | 登记的命令均存在，两条迁移的实际写者见 F8 |
| `payload/` Python 顶层函数 | 1,234 | 裸名初筛为 33 个零匹配、11 个仅测试名称匹配，校正见 F1、F2 |

## 3. 发现

### F1（D）至少 37 个无可达消费者的顶层函数

裸名初筛的 33 项，加上两个同名误报 `cli._binding_for`、`assets.compare`，逐项归属后为 35 项。再沿不可达函数的调用链确认 `assets.local_branches` 和 `records.merge_unknown`，共 37 项。下表路径相对于 `payload/`，行号以 0.0.38 为准。

| # | 位置 | 函数 | 0.0.37 消费情况 | 说明 |
|---|---|---|---|---|
| 1 | `bin/uninstall.py:333` | `_inside` | 无 | 旧路径包含判断 |
| 2 | `install.py:3068` | `_evidence_entry` | 无 | 开发态部署也未消费这份解析 |
| 3–4 | `lib/wflib/actions.py:114,153` | `is_done`、`reentry_state` | 无 | 动作状态判断与重入投影 |
| 5–9 | `lib/wflib/assets.py:134,138,142,152,182` | `manifest_assets`、`load_required_steps`、`parse_release`、`git_ref_exists`、`branch_source_check` | 无 | `parse_release` 是能力桩，分支来源核对由安装器自含实现承接 |
| 10 | `lib/wflib/cli.py:973` | `_binding_for` | 无 | 测试调用的是 [同名局部函数](../../../../scripts/tests/wf_runtime/full/r87_tests.py#L51) |
| 11 | `lib/wflib/cli.py:2757` | `_requester_touch_paths` | 有两处调用 | 0.0.38 已无调用 |
| 12 | `lib/wflib/cli.py:4218` | `_unavailable` | 无 | 命令桩工厂，见 F3 |
| 13–14 | `lib/wflib/config.py:164,193` | `load_global_config`、`project_python_key` | 无 | 全局配置由 `bin/wf.py` 处理 |
| 15 | `lib/wflib/fingerprint.py:126` | `anchor_rule_version` | 无 | 产品入口经 `ctx.rule_version()` 取值 |
| 16–17 | `lib/wflib/identity_store.py:139,144` | `routes_of_session`、`sessions_of_root` | 无 | 反查在调用点内联 |
| 18 | `lib/wflib/identity_store.py:302` | `boundary_alive` | 由 `lease_state` 调用 | 0.0.38 删除 `lease_state` 后失去唯一调用者 |
| 19 | `lib/wflib/judgments.py:171` | `required_unverified_items` | 无 | 产品直接调用 `projection.required_unverified` |
| 20 | `lib/wflib/paths.py:312` | `sorted_paths` | 无 | 调用点就地去重、排序 |
| 21–24 | `lib/wflib/records.py:46,213,246,250` | `sorted_unique`、`update_record`、`today_str`、`parse_time` | 无 | 记录更新和时间处理走其他路径 |
| 25–26 | `lib/wflib/scope.py:1076,1122` | `attributed_by_other_tasks`、`workspace_groups` | 无 | 后者只转发 `classify_candidates` |
| 27–28 | `lib/wflib/spec.py:354,1040` | `curation_stats`、`_frontmatter_meta` | 无 | 引用统计见 F6 |
| 29 | `lib/wflib/tasks.py:4562` | `_load_decision_list` | 无 | 决定读取走现有入口 |
| 30–33 | `lib/wflib/templates.py:76,91,95,105` | `marker_uses`、`json_value_marker_violations`、`load_template_json`、`double_check` | 无 | 占位契约见 F5 |
| 34 | `lib/wflib/writer.py:527` | `new_holder_id` | 无 | 调用点就地生成 UUID |
| 35 | `lib/wflib/assets.py:147` | `compare` | 无 | 该函数总是抛 `CapabilityUnavailable`。8 个测试名称命中均指向 [host_snapshot.compare](../../../../scripts/tests/wf_runtime/full/host_snapshot.py#L103) |
| 36 | `lib/wflib/assets.py:166` | `local_branches` | 只由不可达的 `assets.branch_source_check` 调用 | 安装器调用自己的 `local_branches` |
| 37 | `lib/wflib/records.py:203` | `merge_unknown` | 只由不可达的 `records.update_record` 调用 | 唯一调用在 `update_record` 内，独立入口未找到。[调用点](../payload/lib/wflib/records.py#L220) |

原表 34 项里有 32 项在 0.0.37 发行树中已无消费者，#11 和 #18 的调用在其后移除。0.0.38 已确认的 37 项约占顶层函数的 3.0%，其中 `templates.py` 为 4/6，`assets.py` 为 7/15，`records.py` 为 5/22。

同类的 `templates.TemplateError` 在模块导入时定义，唯一抛出点在 #32 `load_template_json` 内，未找到捕获或其他引用。它的异常用途不可达，按异常类单独登记。[类定义](../payload/lib/wflib/templates.py#L20) · [唯一抛出点](../payload/lib/wflib/templates.py#L102)

### F2（C）8 个仅测试消费的函数

原表的 `assets.compare` 移入 F1。正式安装器的 [runtime_support](../payload/install.py#L633) 在子进程运行内嵌 Python，实际调用了 `gates.supported_keys()`，所以也从本表移除。仅测试消费可用于直接核实小函数行为。产品另有自己的判据时，这种测试无法覆盖产品入口。

| 位置（`payload/lib/wflib/` 下） | 函数 | 测试调用 | 对象 |
|---|---|---:|---|
| `actions.py:118` | `step_done` | 3 | 动作步骤推进 |
| `decisions.py:106` | `subject_tokens` | 3 | 决定 subject 切分 |
| `identity_store.py:213` | `verify_attachment_identity` | 2 | 附件身份核对 |
| `lock.py:235` | `verify_holder` | 5 | 锁持有者核对 |
| `projection.py:273` | `chain_head_check` | 1 | 链头核对 |
| `protocol.py:308` | `threshold_defaults` | 1 | 阈值缺省值 |
| `tasks.py:407` | `definition_human_ids` | 1 | 定义人签对象 |
| `writer.py:510` | `blocking_receipts` | 4 | 维护回执与请求范围重叠，见 F7 |

### F3（D）能力桩的两处自检和运行时异常转换均无可达事实源

- `cli._unavailable` 是生产代码里唯一给命令处理器写 `wf_delivery_round` 的入口，当前无调用。开发态 `support_report` 从 `cli.COMMANDS` 取属性，经 `_stub_rounds` 得到空字典；正式安装器也通过内嵌 Python 读同一张表，实测导出的 `stub_rounds` 为空。[能力桩工厂](../payload/lib/wflib/cli.py#L4218) · [开发态判定](../payload/lib/wflib/gates.py#L301) · [正式安装判定](../payload/install.py#L815)
- `cli.main()` 包围 `dispatch()` 的 `except assets.CapabilityUnavailable` 也无可达抛出点。该异常的三处 `raise` 位于 `assets.parse_release`、`assets.compare` 和 `cli._unavailable` 返回的处理器内，所属入口均不可达。其他直接产生 `WF_CAPABILITY_UNAVAILABLE` 的路径仍成立，例如缺少 `writer.json` 时抛出的 `CliError`。[资产桩](../payload/lib/wflib/assets.py#L142) · [工厂内抛出](../payload/lib/wflib/cli.py#L4222) · [异常转换](../payload/lib/wflib/cli.py#L6360) · [独立产生点](../payload/lib/wflib/cli.py#L805)
- 0.0.37 已有测试向复制的命令表注入带 `wf_delivery_round` 的合成桩，0.0.38 保留该断言。真命令表无桩，合成输入可以覆盖检测分支。[合成桩测试](../../../../scripts/tests/wf_runtime/full/cp3_tests.py#L226)
- 0.0.38 的顶层交付轮次为 3，步骤轮次全部 ≤ 3。合成更晚轮次只会跳过「已交付却是桩」这一项；两处实现都没有独立的后续轮次报告。缺失或非法轮次的拒绝仍有入口。[轮次配置](../payload/lib/wflib/gates.py#L131) · [开发态轮次守卫](../payload/lib/wflib/gates.py#L322) · [正式发行清单](../../wf-release/wf-release.json)

### F4（B）`successor_id` 在替换与巡检中可达

原报告的 D 判定撤销。0.0.37 就在旧任务上写入 `task["successor_id"]`，0.0.38 仍由 `task-replace` 写入，随后落盘并复用放弃路径归档。中断续做另从 `action.inputs.successor` 取稳定 ID，两处字段各有用途。[替换续做](../payload/lib/wflib/tasks.py#L8792) · [替换写入](../payload/lib/wflib/tasks.py#L8883)

`wf inspect` 经归档引用汇总遍历 `TASK_REF_FIELDS`，用 `task.get(field)` 读取 `successor_id`。内存探针验证了继任者存在时可通过，缺失时会报 `field=successor_id` 的悬空引用。替换回归场景也明确断言落盘值。[巡检入口](../payload/lib/wflib/tasks.py#L9820) · [字段表与读取点](../payload/lib/wflib/tasks.py#L10286) · [替换回归断言](../../../../scripts/tests/wf_runtime/full/repro/task-replace.py#L109)

### F5（C）模板占位双向核对缺执行入口

构建器从模板生成 `template_markers.uses`，运行时与安装器都把它纳入规则摘要。批准、开工或基线检查也有独立的占位检查。机制稿 §10.2 还要求自检双向核对清单声明与文件中的实际位点，逐项拒绝漏登记、悬空和重复位置，当前缺少执行此契约的入口。0.0.38 清单有 23 个不重复的位点，正常清单成立本身无法证明拒绝路径已交付。[契约](../../wf-framework-mechanism.md#L900) · [构建生成](../../../../scripts/wf_release_common.py#L283) · [正式安装摘要](../payload/install.py#L81)

`templates.double_check` 无消费者，且仅用两个集合比较 Markdown 标记。集合会抹掉重复位置，JSON pointer、`format_id` 与资产归属也超出该函数的核对范围。[旧核对函数](../payload/lib/wflib/templates.py#L105)

### F6（C）策展引用次数缺巡检出口

机制稿 §8.5 与设计稿 §6.4 要求从活动与归档任务的 `task.curation` 重建「策展引用统计」，历史已解除的选用仍计入引用。`spec.curation_stats` 有按任务去重计数的实现，目前无消费者。`inspect` 的治理面已读取活动引用和近期正常归档窗口，输出回收候选与路径漂移，缺少从活动与全部归档任务产出的逐 spec 引用次数。[统计契约](../../wf-framework-mechanism.md#L705) · [计数函数](../payload/lib/wflib/spec.py#L354) · [现有巡检输出](../payload/lib/wflib/tasks.py#L10163)

### F7 两份判据的行为差异

| 判据 | 实际产品路径 | 旁路及差异 |
|---|---|---|
| 维护回执与请求范围重叠 | `task-start` 经 `tasks._block_overlapping_maintenance` 用 `match_path` 逐路径核对 | `writer.blocking_receipts` 做前缀匹配，空路径也视为重叠。内存探针中，请求 `pkg/**`、回执路径 `pkg/a.md` 时，产品阻断，旧函数返回空。[开工判据](../payload/lib/wflib/tasks.py#L4007) · [旧函数](../payload/lib/wflib/writer.py#L510) |
| 分支文件来源核对 | 安装与升级用 `install.py::branch_source_findings`，Git 调用加 `-c safe.directory=*` | 无消费者的 `assets.branch_source_check` 不加该选项，并捕获启动 Git 的 `OSError`。普通工作树上的判据等价性未做全量对照。[安装器](../payload/install.py#L151) · [库实现](../payload/lib/wflib/assets.py#L166) |

### F8（D）两条迁移登记指错真实写入入口

| 迁移 | 登记的命令 | 实际守卫与写者 |
|---|---|---|
| `suspend` | `task-reassess` | `task-rework` 建返工任务后给原任务写 `suspended=True`；`task-reassess` 在条件不齐时返回等待，满足时写 `False`。[挂起写入](../payload/lib/wflib/tasks.py#L9287) · [复评](../payload/lib/wflib/tasks.py#L8573) |
| `archive-abnormal` | `archive` | 新归档路径要求 `in_progress/finish`，并写 `terminal=normal`。异常终态由 `task-abandon`、`task-replace` 或 `run terminate` 复用 `_apply_abandon` 写入；`archive` 的已归档重入路径处理已存在终态。[正常归档](../payload/lib/wflib/tasks.py#L7582) · [异常写入](../payload/lib/wflib/tasks.py#L6533) · [实例终止](../payload/lib/wflib/runs.py#L4607) |

两种状态都能由产品生成。按 [states.json](../payload/protocol/states.json#L261) 所登记的命令执行对应迁移不可达。[现有状态图测试](../../../../scripts/tests/wf_protocol/test_invariants.py#L51) 遍历的是声明图，未把登记边与处理器实际写入比对。

### F9（D）复评的「未持写权只报告」分支恒假

`task-reassess` 读取写权诊断后直接赋值 `mine, holder = True, None`，紧接着判断 `if not mine`。其中的 `pending_reassessment` 输出在该入口无法产生。锁内对返工归档、前置满足等条件的复核仍会走到等待分支。[复评守卫](../payload/lib/wflib/tasks.py#L8553) · [条件等待](../payload/lib/wflib/tasks.py#L8582)

`cmd_task_reassess` 和 `reassess_write_right` 的 docstring、机制稿 §6.2 及实现稿仍保留「未持权只报告待复评」的旧描述。当前会话流程已采用「写权只作诊断」，实际入口继续核对绑定及复评条件。[命令 docstring](../payload/lib/wflib/tasks.py#L8532) · [辅助函数 docstring](../payload/lib/wflib/tasks.py#L8477) · [机制稿](../../wf-framework-mechanism.md#L507) · [实现稿](../../wf-framework-implementation.md#L557) · [会话流程](../payload/workflows/session-flow.md#L65)

### F10（D）交接接收方 key 的三处拒绝不可达

`writer-handover begin` 在读取决定文件之前已核验 `receiver` 形态。后续一处把 `_problem` 设为 `None` 再判断，另外两处分别在重声明和首次交接路径用同一个纯形态校验函数核对同一值。三处拒绝均无触发输入。附件、绑定和锁内状态核对仍分别消费各自的事实。注释称已删除的 `--allow-unverified-receiver` 仍在参数表中，也确实被附件和绑定守卫读取。[前置校验](../payload/lib/wflib/cli.py#L3126) · [恒假分支](../payload/lib/wflib/cli.py#L3186) · [重声明](../payload/lib/wflib/cli.py#L3226) · [首次交接](../payload/lib/wflib/cli.py#L3285) · [参数表](../payload/lib/wflib/cli.py#L6076)

### F11（D）审查和 TDD 的两个兜底路径已被适用性筛选排除

`gates.evaluate` 先走 `applicable()`，只有 `complex` 才选入 `task.review-passed`，只有计划要求 TDD 才选入 `task.tdd-verified`。其余产品对 `verify_step` 的直接调用只核 `task.plan-approved`。因此 `verify_step` 内部检查轻量降级证据的分支，以及 TDD 步骤内计划未要求 TDD 时的兜底，当前产品入口均不会执行。内存探针复现了直接调用 `verify_step` 会拒绝轻量降级证据缺失，而正式求值的适用集合排除了该步骤。批准入口另有实际的降级证据校验。已批准以文档或调查验证代替红绿的 TDD 分支仍有场景。[适用集合](../payload/lib/wflib/gates.py#L453) · [步骤判据](../payload/lib/wflib/gates.py#L842) · [批准入口](../payload/lib/wflib/tasks.py#L3704)

### F12（D/C）required 步骤回执的复用写入与依据核验缺口

- **写入（D）。** `gates.write_receipt()` 只有收到 `reused_from` 才写 `result=reused`。6 处产品调用均未传 `reused_from` 或 `skip_basis`，实际只写 `completed` 和 `skip_basis=null`。[回执写入](../payload/lib/wflib/gates.py#L576) · [开工调用](../payload/lib/wflib/tasks.py#L4496)
- **依据核验（C）。** 机制稿 §11.2 要求查询找到可核的原 `completed` 回执后给出候选 `skip_basis`，并以 `completed_ref`、`checked_outputs`、`gate_result` 记录依据。机制稿 §9.3 的归档前门禁要求这份依据和当前 gate 均可核。实际 `receipt_state` 按期次、适用的规则版本及结果筛选，优先选 `completed`。如果选中 `reused` 且当前 `verify_step` 通过，即使回执缺少 `skip_basis` 也会报告 `reused`。查询未产出候选依据，最终门禁也未核对三项字段。[复用查询契约](../../wf-framework-mechanism.md#L1057) · [依据字段](../../wf-framework-mechanism.md#L1061) · [最终门禁契约](../../wf-framework-mechanism.md#L854) · [回执选择](../payload/lib/wflib/gates.py#L546) · [步骤求值](../payload/lib/wflib/gates.py#L969) · [最终门禁实现](../payload/lib/wflib/gates.py#L1212)
- **覆盖边界。** 现有测试只检查出现的 `reused` 行是否有 `completed_ref`，没有 `reused` 行时也能通过。本项仅涉及 required 步骤回执，Check 和审查有各自的复用逻辑。[现有断言](../../../../scripts/tests/wf_runtime/full/cp1_tests.py#L115)

### F13（C）实例引用巡检仍使用第二轮占位输出

`run advance` 已为实例任务写入 `run_id`，实例终止后保留任务时也会写 `independent_resume`，运行时可以加载实例记录。巡检见到这类字段却直接归为 `unknown`，固定输出「第二轮才有实例表」，未加载被引用的记录。内存探针中，有效引用和悬空引用均得到同一结果。该分支会触发，缺的是核实引用后报告结果的路径。[归档引用契约](../../wf-framework-mechanism.md#L717) · [实例任务写入](../payload/lib/wflib/runs.py#L3352) · [终止保留写入](../payload/lib/wflib/runs.py#L4631) · [实例读取](../payload/lib/wflib/runs.py#L119) · [巡检占位](../payload/lib/wflib/tasks.py#L10286)

## 4. 已核对的可达路径和判定边界

| 候选 | 复核结果 |
|---|---|
| `phase=check` 永不出现 | B。Finish 中 `baseline-apply` 或 `spec-update` 使旧 Check 失效时经 [`_reenter_check_from_finish`](../payload/lib/wflib/tasks.py#L7828) 写入。 |
| 未开工任务无法暂停 | B。[`task-pause`](../payload/lib/wflib/tasks.py#L4755) 拒绝归档或已终态对象，符合绑定前置的未开工任务仍可暂停。 |
| `WF_FLOW_CONFLICT` 无产生点 | B。[启用守卫](../payload/lib/wflib/cli.py#L1893) 在当前宿主配置适用且已确认加载 Trellis 指令时产生该码。 |
| required 步骤有文档无登记处理器 | 当前 47 个 ID 全量匹配。可达性须进一步核对适用性、守卫与写者，见 F8、F11–F12。 |
| `next_by_position` 有孤儿键 | 当前 7 个键都对应合法位置或会话、归档出口。[`States._validate`](../payload/lib/wflib/protocol.py#L96) 只检查必需键存在，内存加入任意额外位置键仍可通过。 |
| `task.archived` 核验完全不可达 | B。独立任务绑定调用 `gate --due after_archive`，已归档时 [`evaluate_cli`](../payload/lib/wflib/gates.py#L1096) 会提前返回；实例游标仍指向已归档任务时可进入任务门禁求值。正常 `archive` 另行执行 [持久化后置查证](../payload/lib/wflib/tasks.py#L7692)。 |
| 字面上没有 `if False`，所以没有恒假分支 | F9、F10 有局部变量赋定值后恒假的反例。 |

### 脱敏协议的说明性元数据

`redaction.json` 的 `layers` 说明 `committed`、`runtime`、`record_digest` 三层。在运行时、系统 CLI、作者工具及测试中均未找到对该键的读取。加载器校验 `direction` 和 `rules` 后返回整个对象，文档生成器也只读取这两项。现有证据支持将 `layers` 记为说明性元数据，尚无以该键驱动控制行为的契约。文件整体进入资产哈希和发行规则摘要，所以修改这一键会改变重建后的摘要。[协议声明](../payload/protocol/redaction.json#L5) · [加载器](../payload/lib/wflib/protocol.py#L217) · [文档生成器](../../../../scripts/wf-protocol-docs.py#L130) · [资产哈希](../../../../scripts/wf_release_common.py#L128) · [规则摘要](../payload/lib/wflib/assets.py#L61)

## 5. 待裁项

| 组 | 可选处置 | 验收关注点 |
|---|---|---|
| F1、F2、F7 | 按实际消费者核对孤儿函数与测试旁路，保留已上线的安装、开工判据 | 按入口验证 Git 分支来源与回执路径匹配，覆盖 glob、空集合、异常及停止原因 |
| F3 | 明确未来发行是否还允许能力桩。保留时给出真实注册场景，撤回时处理两处自检、运行时桩异常转换和相应契约 | 开发态与正式安装对已交付、后续和非法轮次口径一致。其他 `WF_CAPABILITY_UNAVAILABLE` 场景仍有原出口 |
| F5、F6、F13 | 接通仍有效的契约，或经裁定修改契约 | 占位覆盖漏登记、悬空、重复和 JSON 位点；引用统计覆盖活动、归档与已解除引用；实例巡检区分有效、悬空及不可核实 |
| F8 | 对齐迁移登记与实际入口 | 从公开入口断言 `suspended` 与 `terminal` 的真实写入，状态图自检与入口行为分别核对 |
| F9、F10、F11 | 核对当前守卫与出口后收敛不可达分支，并校准复评的实现说明和契约描述 | 保留复评等待、交接重核、批准降级校验与 TDD 替代验证的真实场景 |
| F12 | 明确 once 步骤回执的复用写入与依据核验契约，同时评估旧记录的读取兼容性 | 保留复用时，实际推进写出可追溯到原 `completed` 的 `reused`，查询给出候选依据，最终门禁核对依据与当前 gate |

F4 从清理候选中移除，`task-replace` 和巡检均依赖 `successor_id`。

2026-12-05 人裁：F1（除 F5/F6 相关实现）、F2、F3、F7–F12 已按 §9 处置；F5、F6、F13 保留待裁。

## 6. 验证范围

- 0.0.38 复核运行了 19 个协议和状态契约测试，均通过；另有内存探针复核能力桩、悬空引用、维护回执差异、适用性与归档后查询分流。
- 此结论基于可穷举的入口、调用链与守卫。未做全量分支覆盖、符号执行、全量回归或真实宿主部署；暂无证据的分支不据此判死。

## 7. 复现

以下命令从仓库根运行。原扫描器的 `main()` 写出扫描产物，且硬编码的根目录层级已随归档失效。下面直接加载 `scan()`，显式传入仓库跟踪的 Python 路径。0.0.38 基线输出应为 `1234 33 11`，这是裸函数名初筛，符号归属以 F1、F2 的逐项复核为准。[归档扫描器](../../../../.trellis/tasks/archive/2026-12/12-05-wf-unreachable-flow-audit/research/audit/deadscan.py) · [原扫描产物](../../../../.trellis/tasks/archive/2026-12/12-05-wf-unreachable-flow-audit/research/audit/scan/dead-functions.json)

```bash
/softwares/python/bin/python3 -B - <<'PY'
import ast
from pathlib import Path
import runpy
import subprocess

payload = Path("docs/workflows/wf/payload")
audit = Path(".trellis/tasks/archive/2026-12/12-05-wf-unreachable-flow-audit/research/audit")
scan = runpy.run_path(str(audit / "deadscan.py"))["scan"]
tracked = subprocess.check_output(
    ["git", "ls-files", "-z", str(payload), "scripts", "docs/workflows/wf-cli"],
    text=True,
).split("\0")
paths = [Path(path) for path in tracked if path.endswith(".py")]
tests = [path for path in paths if path.is_relative_to("scripts/tests")]
prod_calls, prod_loads, prod_strings = scan([path for path in paths if path not in tests])
test_calls, _, _ = scan(tests)
definitions = [
    node.name
    for path in paths if path.is_relative_to(payload)
    for node in ast.parse(path.read_text(encoding="utf-8")).body
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
]
unmatched = [
    name for name in definitions
    if not (prod_calls[name] or prod_loads[name] or prod_strings[name])
]
test_only = sum(bool(test_calls[name]) for name in unmatched)
print(len(definitions), len(unmatched) - test_only, test_only)
PY

# F4 的写者与动态字段表。历史版本用 git grep 校验，避免把原误判归为新版本差异。
rg -n 'successor_id|TASK_REF_FIELDS|task.get\(field\)' docs/workflows/wf/payload/lib/wflib/tasks.py
git grep -n -e 'task\["successor_id"\] =' -e 'TASK_REF_FIELDS =' e8839b8a -- docs/workflows/wf-release

# F1、F3、F12 的传递调用、异常引用与回执依据。
git grep -n -w -e merge_unknown -e TemplateError -e CapabilityUnavailable -e skip_basis -- docs/workflows/wf/payload docs/workflows/wf-cli scripts

# F8 的迁移登记与实际状态写入。
rg -n '"id": "(suspend|archive-abnormal)"' docs/workflows/wf/payload/protocol/states.json
rg -n 'task\["(suspended|terminal)"\] =' docs/workflows/wf/payload/lib/wflib/tasks.py

# F9–F13 的守卫、判定入口与调用点。
rg -n 'mine, holder = True|_problem = None|handover_receiver_key_problem\(|verify_step\(|write_receipt\(|reused_from=|SECOND_ROUND_REF_FIELDS' docs/workflows/wf/payload/lib/wflib
```

能力桩检测、悬空引用与位置表校验用以下只读探针复现。预期为 `{}`、`passed`、`failed`、`unknown`、`accepted`。

```bash
PYTHONPATH=docs/workflows/wf/payload/lib /softwares/python/bin/python3 -B - <<'PY'
import json
from pathlib import Path

from wflib import cli, gates, protocol, tasks

print(gates._stub_rounds(cli.COMMANDS))
old = ("T", {"id": "T", "successor_id": "S"})
successor = ("S", {"id": "S"})
print(tasks._archive_reference_summary(".", [old, successor])["status"])
print(tasks._archive_reference_summary(".", [old])["status"])
print(tasks._archive_reference_summary(".", [("T", {"id": "T", "run_id": "R"})])["status"])

states = json.loads(Path("docs/workflows/wf/payload/protocol/states.json").read_text())
states["next_by_position"]["orphan/unused"] = "accepted"
print(protocol.States(states).next_by_position["orphan/unused"])
PY
```

## 8. 对后续实现的约束

按 [交付纪律第 15 节](../../../../.trellis/spec/docs/wf-delivery-discipline.md#15-按真实场景收敛分支写不出场景就不加2026-12-05) 记录新增逻辑的触发者、前置事实、触发动作和预期出口。原条文引用的审计统计是历史快照，当前裁定以本文复核结果及源码为准。必要控制按 charter T4 处理。收口时逐项核对消费者、生产者和重复判据，涉及删除或契约变更时说明会改变哪项既有承诺。

## 9. 本轮处置（2026-12-05 人裁）

人裁范围：**全量收敛**——删除零消费者实现、撤回能力桩与交付轮次机制、删除无生产者的回执复用写/读路径、修正迁移登记、收敛不可达分支；F5、F6、F13 属“契约存在但缺出口”，本轮不改实现、不接线，保持待裁。以下“破坏的承诺”按 charter T6.2 记录。

| Finding | 处置 | 破坏的承诺 / 影响 | 证据位置 |
|---|---|---|---|
| F1 | 删除 32 个零消费者函数；`spec.curation_stats` 与 `templates` 的 4 个函数 + `TemplateError` 保留（属 F5/F6 契约实现） | 删除对象均无产品消费者；保留项的契约缺口仍按 F5/F6 待裁 | `payload/lib/wflib/*.py`、`payload/install.py`、`payload/bin/uninstall.py` |
| F2 | 删除 8 个仅测试函数；`threshold_defaults` 的投影等值断言改为就地计算，r75/r76 的锁探针改用 `holder_mark` + `proc_state`，r59 的重复判据断言删除 | 移除 `lock.verify_holder` 诊断包装（产品判死走 `writer.probe_holder`）；不保留只为死函数存在的断言 | `scripts/tests/**`、`full/units.json` |
| F3 | **撤回**：删 `cli._unavailable`、`wf_delivery_round`、`gates._stub_rounds` 与两处自检、`cli.main` 的 `CapabilityUnavailable` 转换、清单顶层与步骤 `delivery_round` | 发行清单 schema 去掉 `delivery_round`（进入 `rules_digest` 的字段集变小，下一发行由人发起版本时生效）；`WF_CAPABILITY_UNAVAILABLE` 只保留真实能力缺失出口 | `payload/lib/wflib/{gates,cli,assets}.py`、`payload/install.py`、`scripts/wf_release_common.py` |
| F7 | `assets.branch_source_check`/`local_branches`、`writer.blocking_receipts` 删除；安装器分支来源核对与 `tasks._block_overlapping_maintenance` 保留为唯一产品判据 | 无（此前是零产品调用的第二份判据） | 同上 |
| F8 | `states.json`：`suspend.action=task-rework`（notes 记 `task-reassess` 只清挂起）、`archive-abnormal.action=task-abandon`（notes 记 replace/terminal 复用） | 无运行时行为变化；只让登记写者与真实写者一致 | `payload/protocol/states.json` |
| F9 | 删 `reassess_write_right` 与 `mine/holder` 恒假分支；命令 docstring、机制稿 §6.2、实现稿 §6.4 ③ 改为“写权只作诊断，锁内核条件” | 撤回“未持权只报告待复评”；条件不齐的 `waiting` 出口保留 | `payload/lib/wflib/tasks.py`、上位稿 |
| F10 | 删三处重复接收者 key 形态校验与 `_problem=None` 恒假分支；修正过期注释与缺参数名的出口；补 `--allow-unverified-receiver` 的 `help` 条目 | 无（该参数仍被附件与绑定守卫读取；此前 `help` 缺条目导致 flag 不可发现） | `payload/lib/wflib/cli.py` |
| F11 | 删 `verify_step` 的“非 complex 降级证据”段与 TDD“计划未要求”兜底返回；批准侧降级校验与文档性 TDD 出口保留 | 无（两分支本就被 `applicable()` 排除） | `payload/lib/wflib/gates.py` |
| F12 | 删除 `reused` 第二条目与 `skip_basis` 的写/读路径（`write_receipt`/`receipt_state`/`evaluate`/过期判定）；机制稿 §11.2、§9.3 改 completed-only | 撤回“once 回执可写第二条复用条目”的承诺；`once` 重入“只核后置、不重复执行”的行为不变。旧记录里的 `skip_basis` 键无消费者，不迁移、不新增兜底 | `payload/lib/wflib/gates.py`、上位稿、`full/cp1_tests.py` |
| F4 | 不改（审计已撤销 D 判定） | — | — |
| F5、F6、F13 | 待裁：实现与契约原样保留 | 契约仍缺执行/巡检出口 | 见 §5 |

### 2026-12-09 处置（F5 / F6 / F13 与放弃的锁边界）

按用户要求修复 F5、F6、F13，并同批修掉 `revisions-mechanism.md` 登记的 P2（`task-abandon` 锁内提交）。
不改判定字段、原因码与发行版本；三处契约都在**原定位置**接通，同一判据的第二份实现删除。

| Finding | 处置 | 破坏的承诺 / 影响 | 证据位置 |
|---|---|---|---|
| F5 | `template_markers.uses` ↔ 发行模板实际位点的双向核对接进发行校验（安装/升级共用的 `verify_assets`）：漏登记、悬空、重复声明、重复位置、selector/format 失配、模板不在 assets、模板不可读一律拒绝；删除零消费者的运行时弱实现 `marker_uses`/`double_check`/`json_value_marker_violations`/`load_template_json`/`TemplateError` | 发行清单与模板不一致时安装/升级在写入前 `WF_RELEASE_CONFLICT`；不再保留会抹掉"重复位置"与 JSON pointer 的集合比较判据 | `payload/install.py::template_marker_problems`、`payload/lib/wflib/templates.py`、`test_template_marker_manifest.py` |
| F6 | 巡检输出"策展引用统计"：`spec.curation_stats` 用同一次遍历的活动+归档记录按任务去重计数（历史已解除仍计入），读不出的记录让统计标 `statistic_complete=false` | 知识治理报告新增一项事实；不新增判定字段、不阻断任务 | `payload/lib/wflib/{spec,tasks}.py`、`test_inspect_references.py` |
| F13 | 巡检按一次遍历建立 task/run/binding 视图：`run_id`、`independent_resume.termination_action`、历史绑定的 `object` 都按已落盘记录核对；读不出→unknown，视图完整且确实找不到才 dangling；`instance_id` 明确按会话本地标识处理，不当引用 | `archive_references` 不再对实例任务恒为 unknown；只剩真实悬空才 failed | `payload/lib/wflib/tasks.py::_reference_view/_dangling_archive_refs`、`test_inspect_references.py` |
| P2 | 放弃的两处 git 提交（WIP 去向、放弃记录组）改经 `lock.outside` 在锁外执行；回锁后重读任务记录并按 revision 判定未被改写；`task-abandon`/`task-replace`/`run terminate` 同一实现 | 提交期间不再持有项目锁（pre-commit hook 不再把并发写拖成 `WF_WRITER_BUSY`）；机制稿 §4.1 的锁边界由实现补齐 | `payload/lib/wflib/{lock,tasks,runs}.py`、`test_abandon_lock_window.py` |

### 2026-12-09 复核补修（并发终止与巡检/打包缺口）

独立复核发现上一条处置引入了一个并发窗口，并指出三处仍可复现的缺漏。逐条核实成立后按原契约补修，
不新增原因码、不新增记录字段：

| 问题 | 处置 | 影响 | 证据位置 |
|---|---|---|---|
| 并发 terminate 可写出矛盾终态（P1） | 入口在应用任务前核"在途结案"：已有 `closing` 时只接受同一份 task→处置映射（中断续做），另一份计划 `WF_ACTION_INCOMPLETE` 零写入；每次锁外提交回锁后重读实例记录，只认自己写下的 `(closing.at, action.id)`，被改写/接管即停；`run finish` 对称地拒绝覆盖在途异常终止（首次结案方式优先） | 同一实例不会被两份终止计划分别写成"实例 keep / 任务 abnormal"；同计划重入照常 | `payload/lib/wflib/runs.py::_closing_conflict/_abnormal_closing_block/_reload_terminate_run`、`test_terminate_closing_guard.py` |
| 巡检漏反向实例映射与 `history/` 绑定（P2） | 实例侧 `task_map`/`sequence_changes` 的任务引用按同一视图核对；绑定视图同时读 `.wf/session-bindings/` 与 `history/`（设计稿 §5.3「周期巡检覆盖历史绑定及引用」） | 映射指向不存在任务、历史绑定指向不存在实例不再报 passed | `payload/lib/wflib/tasks.py::_instance_mapping_refs/_binding_record_view`、`test_inspect_references.py` |
| 坏记录导致内部错误或误报完整（P2） | 绑定 `object` 非对象、run `action` 非对象、引用非字符串都按 unknown 报告；合法 JSON `null` 的任务记录进 `unreadable`（不再被当成空记录跳过）；`inspect` 的 id 归组不因不可哈希值抛错 | 巡检与归档提示不再抛 `AttributeError`；策展统计对坏记录标 `statistic_complete=false` | 同上、`test_inspect_references.py` |
| 模板错误通过打包、到安装才拒（P2） | `build-wf-release.py::build()` 调 `verify_template_markers`，复用安装器的 `template_marker_problems` 在**复制资产前**核源树（与发行字节逐字相同）；坏清单在清单落盘前 `BuildError`，不留半套发行树 | 重复位置/漏登记/悬空在发行前失败，不等到目标项目安装 | `scripts/build-wf-release.py`、`test_build_template_gate.py` |
