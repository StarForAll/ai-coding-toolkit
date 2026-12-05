# wf 控制流可达性审计（2026-12-05）

> 范围：`docs/workflows/wf/` 模块源树全量控制面（协议、运行时库、入口、流程文档、技能）。
> 基线：提交 `e8839b8a`（0.0.37 发行）+ 工作区 64 个已跟踪未提交改动（62 改 + 2 删，用户进行中）。
> 结论只登记、不改实现；删除/接线/改契约均列为待裁项（charter T6.2、T7.3）。

## 0. 结论摘要

**有。** 但分布不平均：主干四段、门禁顺序与 11 条状态迁移没有发现"为组合而组合"的死分支；死逻辑集中在**实现层**——被入口遗弃的 helper、自含脚本里另抄一份后失去消费者的原件、以及失去事实源的门禁分支。

| 类别 | 数量 | 证据强度 |
|---|---|---|
| D 结构不可达：零产品消费者函数 | 34（33 + `_binding_for` 仅测试同名） | AST 全仓调用/引用 + 发行树对照 + 人工核模块 |
| D 结构不可达：门禁分支失去事实源 | 1（`support_report` 桩轮次分支） | 运行验证：`_stub_rounds` 恒空 |
| D 结构不可达：死记录字段 | 1（`successor_id`） | 写者/读者全仓检索 |
| C 无出口：契约要求但无入口 | 2（模板占位双向核对、策展引用统计） | 唯一实现零调用 + 唯一承诺方无其它落点 |
| C 仅测试可达（产品路径不消费） | 10（另有 1 个同名误报计入 F1） | AST：产品 0 调用、测试有调用 |
| 双份判据、语义已分叉 | 2（`blocking_receipts`、`branch_source_check`） | 逐行比对两份实现 |
| 其中随 0.0.37 发行即已死 | 32/34 零消费者函数 | 发行树同口径扫描 |

根因单一：**同一判据有两份实现时，入口用了自含的那份，库内那份就变成死代码**；以及**先写"通用 helper"、后写入口时没回头接线**。这正是"为了逻辑全面而把逻辑都包含进来"的产物。

## 1. 方法与判定口径

五档判定：A 可达 / B 条件可达 / C 无出口 / D 结构不可达 / E 证据不足。举证责任见任务 `design.md`：D 档必须给守卫链与调用方穷举，否则降 E；"测试未覆盖"不构成"不可达"。

检查面：`payload/**/*.py`（32 个模块 + 3 个自含入口）、`payload/protocol/*.json`、`payload/workflows/*.md`、`templates/**`、`skills/**`、`scripts/**`（作者机工具 + 测试）。排除：`docs/workflows/wf-release/**`（生成物，仅作对照）、`tmp/**`、`.wf/**` 部署副本。

调用方穷举方法：对每个函数名，在 payload + scripts + wf-cli 的 AST 中统计 `Call(Name/Attribute)`、作为值加载的 `Name/Attribute`、以及字符串字面量（覆盖 `COMMANDS`/`_task_command("...")` 这类固定分派）。仓库内 `getattr` 的动态目标只有固定名（`runs_mod.<sub>`、`tasks_mod.<name>`）和 `globals().get(handler)`（handler 来自固定表），不存在数据驱动 import；因此"零引用"可判 D。

## 2. 清点结果

| 对象 | 声明量 | 实测 |
|---|---|---|
| 原因码 `codes.json` | 41 | 全部有产生点或结果语义；无"只登记不产生"的孤立错误码 |
| 命令 `cli.COMMANDS` | 48 | 全部有 handler；未注册的 `cmd_*` 为零 |
| required 步骤（流程文档） | 47 | 与 `gates.HANDLERS` 47/47 一一对应 |
| 状态迁移 `states.json` | 11 | 每条都指向已实现命令；`phase=check` 有唯一写者 |
| 顶层函数（payload） | 1234 | 零消费者 33；仅测试可达 11（含 1 个同名误报，净 10） |

## 3. 发现

### F1（D）34 个零产品消费者函数

判定：AST 全仓零调用、零值引用、零字符串分派；其中 33 个连测试都不调用（`_binding_for` 的 1 次"测试调用"是测试文件里的同名局部函数，不是本实现）。

| # | 位置 | 函数 | 0.0.37 发行树状态 | 说明 |
|---|---|---|---|---|
| 1 | `payload/bin/uninstall.py:333` | `_inside` | 死 | 路径包含判断的旧实现；`paths` 侧已有同义实现 |
| 2 | `payload/install.py:3068` | `_evidence_entry` | 死 | 注释称"与 dev-deploy 同解析"，但 dev-deploy 已无该解析 |
| 3 | `lib/wflib/actions.py:114` | `is_done` | 死 | 动作状态判断；调用点直接用 `state == "done"` |
| 4 | `lib/wflib/actions.py:153` | `reentry_state` | 死 | 四态观察（none/done/persist_pending/resumable/recovering），无消费者 |
| 5-9 | `lib/wflib/assets.py:134,138,142,152,182` | `manifest_assets`、`load_required_steps`、`parse_release`、`git_ref_exists`、`branch_source_check` | 死 | `parse_release` 是抛 `CapabilityUnavailable` 的第三轮桩；其余被 `install.py` 自含实现或 `scope.git` 取代 |
| 10 | `lib/wflib/cli.py:973` | `_binding_for` | 死 | 绑定读取的旧 helper；测试里是另一份局部函数 |
| 11 | `lib/wflib/cli.py:2757` | `_requester_touch_paths` | 发行树有 2 处调用 | 本轮未提交改动移除调用后变死 |
| 12 | `lib/wflib/cli.py:4218` | `_unavailable` | 死 | 能力桩工厂；无命令再使用 → 见 F3 |
| 13-14 | `lib/wflib/config.py:164,193` | `load_global_config`、`project_python_key` | 死 | 全局配置解析在 `bin/wf.py` 内联一份 |
| 15 | `lib/wflib/fingerprint.py:126` | `anchor_rule_version` | 死 | 被 `ctx.rule_version()` 取代 |
| 16 | `lib/wflib/identity_store.py:139` | `routes_of_session` | 死 | 路由反查；调用点内联列表推导 |
| 17 | `lib/wflib/identity_store.py:144` | `sessions_of_root` | 死 | 同上 |
| 18 | `lib/wflib/identity_store.py:302` | `boundary_alive` | 发行树有 1 处调用 | 本轮删除 `lease_state` 后失去唯一调用者 |
| 19 | `lib/wflib/judgments.py:171` | `required_unverified_items` | 死 | 转发 `projection.required_unverified`；调用点直连 |
| 20 | `lib/wflib/paths.py:312` | `sorted_paths` | 死 | 各调用点用 `sorted(set(...))` 就地写 |
| 21-24 | `lib/wflib/records.py:46,213,246,250` | `sorted_unique`、`update_record`、`today_str`、`parse_time` | 死 | 读改写在各入口手写；时间格式化另有 `now_str` |
| 25-26 | `lib/wflib/scope.py:1076,1122` | `attributed_by_other_tasks`、`workspace_groups` | 死 | `workspace_groups` 只是 `classify_candidates` 的转发 |
| 27-28 | `lib/wflib/spec.py:354,1040` | `curation_stats`、`_frontmatter_meta` | 死 | `curation_stats` 见 F6 |
| 29 | `lib/wflib/tasks.py:4562` | `_load_decision_list` | 死 | 决定文件读取被 `decisions` 模块取代 |
| 30-33 | `lib/wflib/templates.py:76,91,95,105` | `marker_uses`、`json_value_marker_violations`、`load_template_json`、`double_check` | 死 | 见 F5 |
| 34 | `lib/wflib/writer.py:527` | `new_holder_id` | 死 | holder id 在内联处用 `uuid` 生成 |

量化：34/1234 = 2.8%；模块内占比最高 `templates.py` 4/6、`assets.py` 5/15、`records.py` 4/22。

### F2（C）10 个"仅测试可达"函数

产品路径零调用，只有测试在调。**测试绿不代表产品在用**：一旦产品侧另有一份实现，测试断言的是"没人走的代码"。

| 位置 | 函数 | 测试调用 | 风险 |
|---|---|---|---|
| `actions.py:118` | `step_done` | 3 | 动作步骤推进由 `actions.*` 其它入口做，测试核的是旁路 |
| `assets.py:147` | `compare` | 8 | 发行比较的自检只在测试里跑 |
| `decisions.py:106` | `subject_tokens` | 3 | 决定 subject 切分；`subject_mentions` 产品侧另有路径 |
| `gates.py:297` | `supported_keys` | 1 | 分派表自检 |
| `identity_store.py:213` | `verify_attachment_identity` | 2 | I5 不变量核对 |
| `lock.py:235` | `verify_holder` | 5 | 锁持有者核对；产品侧可能内联 |
| `projection.py:273` | `chain_head_check` | 1 | K9 链头核对 |
| `protocol.py:308` | `threshold_defaults` | 1 | 配置缺省生成 |
| `tasks.py:407` | `definition_human_ids` | 1 | 定义人签对象 |
| `writer.py:510` | `blocking_receipts` | 4 | 见 F7（与产品逻辑语义不同） |

### F3（D）`support_report` 的"声明已交付却是桩"分支已无事实源

- 事实源只有一个：`cli._unavailable` 给 handler 打 `wf_delivery_round`（`cli.py:4226`），`gates._stub_rounds` 读它（`gates.py:306`）。
- `_unavailable` 零调用（F1 #12），运行核对：`[k for k,v in cli.COMMANDS.items() if hasattr(v,"wf_delivery_round")] == []`，`gates._stub_rounds(cli.COMMANDS) == {}`。
- 因此 `gates.py:339-345` 的 `stub_round is not None` 分支永不执行；`support_report` 的"桩交付轮次"自检从 0.0.37 起只剩空转。
- 反例尝试：要让该分支成立，必须有一个命令用 `_unavailable` 注册——当前命令表里没有，且无测试构造该形态。

### F4（D）`successor_id` 是死字段

- `tasks.py:26` 列入 `RECORD_KEYS`、`tasks.py:203` 初始化为 `None`、`templates/task/task-record.json:16` 登记。
- 全仓无 `task["successor_id"] = ...`，也无 `.get("successor_id")`；继任者 id 实际写在 `task.action.inputs.successor`（`tasks.py:8804-8816`）。
- 结论：字段永远为 `None`，读者为零。要么真正写入（来源：`task-replace` 的继任者），要么删除登记。

### F5（C）模板占位"双向核对"没有执行者

- `templates.double_check` 的 docstring 承诺"uses 与模板实际占位双向核对，漏登记/悬空即拒"，但它零调用（F1 #30-33）。
- 构建侧 `scripts/wf_release_common.py:283-313` 自己生成 `template_markers.uses`；安装/检查侧在 `check.py:2244`、`tasks.py:7972` 直接扫 `{{WF_REQUIRED:` / `__WF_REQUIRED__`。
- 结果：清单里的 `uses` 没有任何消费者核对，承诺的"漏登记/悬空即拒"不成立。属于"契约有、实现无入口"。

### F6（C）"策展引用统计"只有一份无入口的实现

- 机制稿 §8.5 与设计稿 §6.4 要求周期报告"策展引用统计"；唯一实现是 `spec.curation_stats`（按 `task.curation` 计数、活动+归档）。
- 该函数零调用；全仓无命令、无 skill 指令、无巡检入口产出该报告（检索"策展引用统计/引用统计"在代码与流程文档中均无落点）。
- 结论：义务在，实现是孤儿。要么接线（巡检/`inspect` 报告项），要么按 charter T6.2 撤回义务。

### F7（C）同名判据的两份实现已分叉

| 判据 | 实现 A（产品在用） | 实现 B（零调用/仅测试） | 差异 |
|---|---|---|---|
| 维护回执与请求范围重叠 | `tasks._block_overlapping_maintenance`（`match_path` 逐路径匹配） | `writer.blocking_receipts`（前缀匹配；`paths` 为空即视为重叠） | 空路径与 glob 语义不同，同一输入可给不同结论 |
| 分支文件来源核对 | `install.py:163` 自含副本（注释自称与 wflib 一致） | `assets.branch_source_check` | 两份独立维护，无对照断言 |

这类分叉是"同一判定只有一处实现"（交付纪律 §4）的反面：不是两处都在用，而是**一份在用、一份在腐烂**。

## 4. 已核过但不成立的候选（防止下一轮重复找）

| 候选 | 结论 | 证据 |
|---|---|---|
| `phase=check` 永不发生 | 不成立（B 可达） | 唯一写者 `tasks._reenter_check_from_finish:7843`，由 `baseline-apply`/`spec-update` 在 finish 阶段调用 |
| `task-pause` 的 `not_started` 迁移不可达 | 不成立 | `cmd_task_pause` 只拒 `archived/terminal`，不检查 status |
| `WF_FLOW_CONFLICT` 无产生方 | 不成立（B） | `cli._enable_guards:1911`，需 `applicable and trellis_loaded` |
| 存在字面死代码（`if False`、return 后语句） | 未发现 | AST 扫描全部模块，零命中 |
| required 步骤有"文档有、处理器无" | 不成立 | 47/47 一一对应（`### <id> [required]` vs `gates.HANDLERS`） |
| `next_by_position` 有孤儿键 | 不成立（构造上） | `protocol.py:96-117` 从迁移反推必需键并在资产校验时强制 |
| `STEP_DELIVERY_ROUND` 的"后续轮次只报告"分支不可达 | 不是不可达 | `support_report` 对 `declared_round > current` 走隐式跳过；当前无输入但保留了未来轮次入口 |

## 5. 待裁项（只登记，不落实现）

| 组 | 建议 | 破坏什么承诺 | 影响面 |
|---|---|---|---|
| F1 组 A：`install/_evidence_entry`、`uninstall/_inside`、`assets.*`(5)、`config.*`(2) | 删除 | 无（均被自含实现取代；`parse_release` 从未被调用） | payload 5 个文件；无行为变化 |
| F1 组 B：`actions.*`、`records.*`(4)、`paths.sorted_paths`、`scope.workspace_groups`、`spec._frontmatter_meta`、`judgments.required_unverified_items`、`identity_store.routes_of_session/sessions_of_root`、`fingerprint.anchor_rule_version`、`tasks._load_decision_list`、`writer.new_holder_id`、`cli._binding_for` | 删除或接线 | 无（调用点已有等价实现）；删除前逐条比对等价性 | 12 个模块；建议分批 |
| F1 组 C：`cli._requester_touch_paths`、`identity_store.boundary_alive` | 随本轮未提交改动一并清理，或恢复调用 | 取决于用户的在途改动 | 当前工作区 |
| F5 `templates.*`(4) | 接线到构建自检，或删除并在机制稿撤回"双向核对" | 若撤：模板占位的"漏登记/悬空即拒"承诺消失 | 构建链 + 机制稿 §2.3/§10.2 |
| F6 `spec.curation_stats` | 接线到巡检报告，或按 T6.2 撤回统计义务 | 若撤：机制稿 §8.5 的"策展引用统计"报告 | 机制稿 + 巡检入口 |
| F7 `blocking_receipts` / `branch_source_check` | 收敛为一份（产品侧），保留测试覆盖真实入口 | 若保留两份：判定分叉会随修改扩大 | `tasks.py` 或 `writer.py` 二选一 |
| F4 `successor_id` | 删除字段，或让 `task-replace` 真正写入 | 无（当前读者为零） | 记录 schema + 模板 |
| F3 `support_report` 桩轮次自检 | 删除整段，或恢复"能力桩"命令注册 | 若删：安装自检不再声称能抓"声明已交付却是桩" | `gates.py` + 安装自检输出 |

## 6. 边界与未覆盖

- 未做行级覆盖率与符号执行：**分支级 D 只判到"守卫链可穷举"的项**（F3 为本轮唯一一条）。其余未发现 ≠ 不存在；要升级为全量判定需加覆盖率插桩（`coverage.py` 或 `sys.settrace`）并接受"未覆盖 ≠ 不可达"的噪声。
- 未审 `docs/workflows/wf-release/**`（生成物）与 `tmp/**`（历史探针），仅用发行树做"是否随版已死"的对照。
- 未运行全量回归：本轮不改实现；且工作区 `__pycache__` 会触发交付纪律 §4c 的假失败。
- 工作区与本轮基线不同步（64 个已跟踪未提交改动），F1 组 C 的 2 项由该改动引入，报告中已单列，不与已发行事实混算。

## 7. 复现

```bash
# 顶层函数零消费者 / 仅测试可达（输出 scan/dead-functions.json）
python3 .trellis/tasks/12-05-wf-unreachable-flow-audit/research/audit/deadscan.py

# F3：桩轮次事实源为空
python3 - <<'PY'
import sys; sys.path.insert(0, "docs/workflows/wf/payload/lib")
from wflib import cli, gates
print(gates._stub_rounds(cli.COMMANDS))
PY

# F4：successor_id 只有登记与初始化
grep -rn 'successor_id' docs/workflows/wf/payload | grep -v '\.pyc'
```

输出：`.trellis/tasks/12-05-wf-unreachable-flow-audit/research/audit/scan/dead-functions.json`。
行号以本报告基线为准；源码改动后允许漂移，判定结论按函数名与调用关系复核。

## 8. 对后续实现的约束

见 `.trellis/spec/docs/wf-delivery-discipline.md` §15：新增分支/字段/码/命令前写"场景四元组"；必要控制（charter T4）不受该条约束；零产品消费者、零生产者、双份实现三件事在收口时必须回答。
