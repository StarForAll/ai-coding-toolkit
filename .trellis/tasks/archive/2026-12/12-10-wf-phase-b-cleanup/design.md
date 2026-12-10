# 设计：wf 控制流阶段 B 清理与结构重写

## 1. 边界与原则

- 只改 `docs/workflows/wf/**`（模块源、payload、skills、workflows、dev-manifest 如涉及）、`docs/workflows/wf-framework-*.md`（设计稿/机制稿/索引）与 `scripts/tests/wf_runtime/**`、`scripts/validate-wf-design.py`、`scripts/validate-wf-docs.py` 的对应断言。
- 不改 `docs/workflows/wf-release/**` 生成树；如 payload 资产清单变化，按 §5 登记链重建发行树（单独提交）。
- 不恢复会话写权/绑定/代次门禁；不新增 skill、层级、调度器、MCP 依赖。
- 设计稿 §1.1 的 AI 指导原则不改写；只重排结构、合并例外、把机制契约移出原则段。
- 机制稿只重写“已退役机制”相关段落；当前生效机制（显式对象、Check、review、spec、runs）的语义不改。

## 2. 关键设计决定

### D1 文档/帮助的“权威面”先修事实

`wf help` 是旗标/字段形状的权威，设计稿是机制契约的权威。阶段 B 先修事实性错误，再改结构，避免在错误事实上重写：

| 对象 | 处理 |
|---|---|
| 设计稿 `bind` | §4.1/§4.4/§8.2 改为显式 `--task`/`--run`；删除“status/ready 回显最近对象” |
| `wf help` 自动身份 | 删除 `envelope` 自动模式出口；`review-context --as` 改为必填；`facts.envelope` 改为“对象由命令行给出” |
| 版本/tag | README §3、设计稿 §1.1 以 `git tag --list 'wf-v*'` 实况重写；删除 0.1.x 历史叙述或移到历史附录 |
| README 计数 | 按实际 `payload/lib/wflib/*.py` 与 `payload/workflows/*.md` 更新 |
| 注释 | `check.py` reuse 注释与代码对齐；`task-new`/`runs.py` 删除 `bind` 注释 |

### D2 旧策展记录 fail-closed

`spec_loaded_fact` 当前对 `substantive_digest` 缺失的旧记录直接 `continue`。改为：

1. 有 `substantive_digest`：按现有实质摘要比较。
2. 无 `substantive_digest`：
   - 当前规则能算实质摘要时，仍比较**整文件 `digest`**；不同即报 `substantive rule changed since curation`（或 `content changed since curation`），不静默放行。
   - 当前规则不能算实质摘要时，按现有整文件 digest 比较。
3. 旧记录不迁移、不批量重写；只在消费时 fail-closed。

这样既不把旧记录误判成“已实质核对”，也不强行升级历史数据。

### D3 `debug_repeat_threshold` 只作提醒

- `task-check` 不再把 `ctx.debug_threshold` 作为 `_apply_debug_inputs` 实参（该参数已注明仅签名兼容）。
- `debug_repeat` 事实统一走 `gates.debug_pending_tolerant`。
- 非法值在 `facts.debug_repeat.unavailable` 中可见；Check 不因它失败。
- `ctx.debug_threshold` 保留给仍需要严格值的内部诊断；但不再从 Check 主路径调用。

### D4 `wip_history` 删除 + 第二次 `stop` 显式覆盖

- 删除 `handoff.wip_history` 的写入与读取（当前无读取）。
- 同一对象已有未处置 `handoff.wip`（`resolved` 为空）时，新 `stop` 的决定条目必须带 `replace_previous=true`；否则 `WF_SEMANTIC_DECISION`，facts 回显上一次 `wip` 的 decision/paths/at。
- 这是对“人签不被静默覆盖”的最小保护，不新增状态或命令。
- 旧记录里的 `wip_history` 只读忽略，不迁移。

### D5 绑定/写权残骸清理

- 删除 `session.save_binding`/`session.archive_binding`（无调用者）。
- 保留 `load_binding`/`binding_owners`：前者为 `task:<id>`/`run:<id>` 合成只读指针，后者用于显示同对象其他会话；docstring 明确“只读历史/合成提示，不是写许可”。
- 删除 `task-new`/`runs.py` 中“由 bind 写入”的注释。
- 不删除 `writer.py` 的维护辅助：安装/升级/repair 仍用维护互斥与回执。

### D6 审查默认最小协议 + 旧协议只读兼容

- `review-context` 默认 `minimal=True`；新增 `--full`（或 `--legacy`）才生成旧五轴骨架。
- `review-import`/`review-decide` 继续接受旧协议报告（只读兼容）。
- `wf-review`/`review-flow`/`quick-reference` 的默认路径改为 minimal；旧协议说明缩到兼容段。
- 这减少 reviewer 第一次调用就落入旧格式的概率。

### D7 `single_reviewer_acceptance` 删除专用命令面

- 删除 `--single-reviewer-acceptance`、`-draft`、`-revoke`、`-quote`、`-source` 及对应 handler/校验/schema 写入。
- 保留 `review_status`/`facts.advisory.single_reviewer`：只读计算本轮是否只有一位审查者。
- 旧任务记录里的 `single_reviewer_acceptances` 只读忽略；`review-status` 如需兼容，可显示 `legacy_single_reviewer_acceptance` 事实，但不产生新写入。
- 这是对 2026-12-08 “可写留痕”入口的撤回，已由人确认。

### D8 `--form-tolerant` 删除

- 从 `cli.py` 的 help、注册表、解析器中删除；保留 `--strict-form`。
- 默认仍容错；不再保留“兼容空操作”旗标。

### D9 `wf-start` 去重

- `wf-start` 只保留：doctor/选对象/普通任务创建/既有任务接续/指向 `instance-flow` 与 `wf help`。
- 定义准备、实例创建、deferred、`--end`、单槽定义 id 等完整步骤只留在 `instance-flow.md`；`wf-start` 给一句“定义与实例见 `instance-flow`”。
- “旧会话兼容/enable 可选”合并为一段，删除三处重复。

### D10 审查独立性只留一处完整论述

- 完整论述保留在设计稿 §6.5。
- `wf-review`、`review-flow`、`quick-reference`、`wf-review-action` 各留一句判断 + 指针；删除重复全文。
- `wf-review` 仍需保留操作上必需的 `--as`、advisory 事实与 `--unavailable` 出口，但不重述“人数/独立性”全段。

### D11 机制稿结构重写

- 新增/保留“当前语义”正文；把以下已退役内容移到文末 `## 13. 历史机制（已退役，不适用）`：
  - `bind`/`session.bind`、`acquire`/`generation`/`holder` 业务写权状态机；
  - `activation`/自动身份/宿主映射；
  - 旧 `debug-ruling` 裁定；
  - 旧审查五轴/材料身份的规范性描述（保留“旧报告只读兼容”一句）。
- 正文中仍被当前机制引用的字段（如 `writer.json` 维护回执、`session-bindings` 只读）保留“当前用途 + 历史来源”一句，不再保留完整旧状态机。
- 顶部退役说明改为指向历史附录，不再用“全文某些段落是历史”的全局注记。

### D12 设计稿 §1.1 拆分

- 新结构：
  - `### 1.1 核心原则`：单人/主动触发/独立持久化/本地完整路径/强度如实声明/默认规则/AI 自决面/判据句/两条护栏/指引就地/交人判据/人签清单/例外表/单写者判断/不成层/读法。
  - `### 1.6 机制契约（定义位）`：执行器解析、命令启动、分支边界与只读观测、固定流转程序化、实现件约束、本地 spec 契约。
- 所有 `§1.1 执行器解析`/`§1.1 命令启动`/`§1.1 分支边界`/`§1.1 固定流转程序化`/`§1.1 本地 spec 契约` 引用改为 `§1.6 ...`。
- 三处“已登记例外”合并为一张表：触发、消费点、失效条件、首次登记日期。
- 更新 `wf-framework-design.index.md` 的定义/消费列与 `validate-wf-design.py` 的章节/指针/覆盖率断言。

## 3. 数据流与契约

- 文档/帮助改动不改变运行期记录 schema；`wip_history` 删除是字段移除，旧记录保留但不再读取；`replace_previous` 是决定条目的可选布尔，旧决定缺省为 false。
- 旧策展记录不迁移；消费时 fail-closed。
- `review-context` 默认 minimal 只改变生成骨架，不改变报告协议；旧报告导入路径不变。
- `single_reviewer_acceptance` 删除后，旧记录不参与判定；advisory 由现有 `review_independence_advisory` 计算。
- 机制稿/设计稿拆分不改变命令/字段，只改变定义位与引用；索引/检查器同批更新。

## 4. 兼容与迁移

- 旧项目：旧 `session-bindings`、旧 `wip_history`、旧 `single_reviewer_acceptances`、旧五轴报告均只读兼容；不批量改写。
- 旧任务接续：旧策展记录可能因整文件 digest 变化被要求重新策展；这是 fail-closed 的预期，不是迁移错误。
- 发行树：若只改文档/skill/help 而不改 payload 资产，可能不需要重建发行树；若改 payload（`tasks.py`/`review.py`/`cli.py`/`session.py`/`check.py`）则必须重建发行树并按 §5 登记链提交。
- 版本号：本任务不主动 bump；由人按 README 目标版本流程决定。

## 5. 风险与回退

| 风险 | 处理 |
|---|---|
| 旧策展 fail-closed 让旧任务多一次重新策展 | 只对“规则实质/整文件变化”触发；未变化的旧记录不受影响；在 facts 中给明确出口 |
| `single_reviewer_acceptance` 删除后旧记录不可写 | 旧记录只读；advisory 仍可见；如人需要留痕，用 `judgments` |
| `wip_history` 删除 + `replace_previous` 改变第二次 stop | 只在已有未处置 `handoff.wip` 时触发；旧任务没有该字段时行为不变；给 facts 回显上一次去向 |
| 机制稿/§1.1 拆分导致引用断裂 | 同批更新索引与 `validate-wf-design.py`；按 revision gate 第 8 条做反向回扫清单 |
| `review-context` 默认 minimal 改变 reviewer 习惯 | 旧协议仍可 `--full`；旧报告仍可导入；skill/quick-reference 同批改默认路径 |

## 6. 验证设计

- 单元/行为：
  - `scripts/tests/wf_runtime/test_debug_threshold_lazy.py` 增加命令级用例：非法键不阻断 `task-check`。
  - 新增/扩展 curation 测试：旧记录无 `substantive_digest` + 规则变化 → 阻断/要求重新策展。
  - `test_help_contract`/`DeadValueTest` 扩展：`--form-tolerant` 不再出现；`review-context --as` 帮助与实现同源；envelope 文案不再提自动身份。
  - review 默认 minimal：`review-context` 不带 `--minimal` 生成 minimal 骨架；`--full` 生成旧骨架；旧报告仍可导入。
  - `wip_history`/`replace_previous`：第二次 `stop` 无 `replace_previous` → `WF_SEMANTIC_DECISION`；带 true → 覆盖并留痕。
  - `single_reviewer_acceptance`：旧记录只读；advisory 仍显示；新命令面不存在。
- 文档/结构：
  - `python3 scripts/validate-wf-design.py` 七项检查 + 覆盖率。
  - `python3 scripts/validate-wf-docs.py`、`./scripts/validate-skills.sh`。
  - `python3 scripts/build-wf-release.py --verify`（若 payload/发行树变化）。
  - `scripts/tests/wf_runtime/full/run_all.sh --full`（按 §4c 先清 pyc）。
- 收尾：`git diff` 复核；确认没有把 R6 人裁项混入；提交收尾单独征得人同意。
