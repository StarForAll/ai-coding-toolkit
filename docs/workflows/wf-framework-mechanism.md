---
doc: wf 独立框架机制设计
scope: 记录 schema、判定编码、状态机、持久化与恢复算法、交付及验收映射
audience: 框架实现者与机制审查者
status: 首版机制设计已人工审查通过（2026-11-02）；不构成实现验收
baseline: 2026-11-01 人工确认的框架设计及 charter
---

# wf 独立框架机制设计

## 0. 效力与阅读方式

本文件遵循 [wf 框架基调与边界](./wf-framework-charter.md)（charter）及 [wf 框架设计](./wf-framework-design.md)（设计稿）。charter 定义目标与边界，设计稿定义行为与验收，本文件将这些行为编码为记录、状态机和算法。冲突按 charter T1 与设计稿 §1.5 交人裁决，本文件不自行改变上位规则。本文是 authoring 文档，不进入目标项目发行清单。

下文“设计稿 §x.y”与“本文 §x.y”分别指两份文档；charter 使用 T 编号。上位规则的定义位置由 [定义索引](./wf-framework-design.index.md) 定位，借鉴边界见 [来源说明](./wf-framework-design.sources.md)。旧 `workflow-design.md`、`workflow-implementation.md` 与旧依赖机制说明属于 Trellis 内嵌模块，不是本框架的存储或命令规范。

本文给出 schema 与算法的唯一编码位置；实现方案负责模块拆分、完整目录布局、CLI 参数和发行物组装。设计稿已确定的路径和委托本文确定的发行清单定位保留在本文。文中“操作名”是机制标识，不自动新增公开子命令或 skill。
> **当前语义优先**：spec 读取侧车、`debug-ruling`、`bind`、activation、持久会话绑定、会话身份、项目写入权记录与 `writer.json` 均已退役；正文只保留当前语义（对象由显式 `--task`/`--run` 给出，维护回执只读 `.wf/install/maintenance.jsonl`），旧状态机见作者侧[修订记录](./wf/analysis/revisions-mechanism.md#退役机制存档原机制稿-13)。当前行为以设计稿 §6.2、设计稿 §6.5、`payload/workflows/*.md` 与 `wf help` 为准。


### 0.1 输入版本与验证边界

输入为 2026-11-01 的工作树定稿版本及 2026-11-02 用户明确批准的首次基线语义修订；此后每次人裁对设计稿/charter/本文的修订均同批更新下表摘要。逐轮修订叙事（人裁内容、同批改动的文件与句子、修订理由）已迁至 [analysis/revisions-mechanism.md](./wf/analysis/revisions-mechanism.md)（2026-11-29 人裁授权迁出：历史修订理由不堆入产品规则——设计稿 §0 维护协议）；迁出不改任何判定、字段、门禁与原因码，修订效力由本节摘要表与正文现行文本承载。

| 文件 | SHA-256 |
|---|---|
| wf-framework-design.md | 326b8bb839c15149d787c4840998aa995b1794a8f866f8f1bd0bc6e763c8ac7d |
| wf-framework-charter.md | b8037fe3f071ab2d50cac5ef906d263be9d40dc0a2214e5efb7974cb2d576f94 |
| wf-framework-design.index.md | f147d104d35701bc0d53338297f964830ae6d59b3df147285443a24f6d864ee2 |
| wf-framework-design.sources.md | 47484498fc23c6292c394fa1b4a7fa0b9eac5a9ca5c9aeb739916b1c16e4a25b |

这些摘要只绑定审查输入，不是目标项目字段，也不要求把文档自身哈希写回自身。上位文件变化后按改变的句子及其中每个义务子句，分别核对输入、写入时点、记录载体、消费者与失败出口，并在任务修订记录列出对应关系，再评估本稿有效性；不以同一主题的一处说明代替整句义务落实。

本文的算法、格式和缺省值已于 2026-11-02 经人工审查通过，作为后续实现方案的机制基线。结构检查和原语探针不替代设计稿 §8.2 的三夹具、故障注入、宿主核实及 dogfood；实际运行结果由实现阶段记录。

### 0.2 机制登记约定

本文各 schema 表是字段定义登记，各状态/算法节登记写者、消费者和失败出口，本文 §12 将其映射到设计稿验收场景与交付轮次。每个枚举及结构只在所属 schema 一处定义合法域，其他章节引用其定义，不另设同名取值表；新增字段必须同时出现在所属 schema 与一个真实消费算法中；仅为展示方便的派生值不落成第二事实源。只读摘要不成为新的生命周期记录。

authoring 机检统一使用 `scripts/validate-wf-design.py`：保留上位七项检查和阈值，同时检查本稿带所有者的章节引用、本文 §12.2 与本文 §12.3 和设计稿 §8.2 的场景名双向对应，以及本文 §0.1 四份输入的实际字节摘要。摘要不符时先核条款影响，再更新本稿及摘要；机检不自动刷新摘要来消除失败，也不以场景名全覆盖证明语义正确。

下表只是修订重点追踪表，列出已确认易漏的判定域，不是全量字段清单，也不证明表外没有遗漏。字段合法域、写者与消费关系以所属 schema 和算法为准；本次变更的字段和上位义务须在任务修订记录逐项列出并反查，机检只核其中可机械判断的关系。上位修改按句/义务子句核对，范围内复审还须从“至少包含/全部/必须”逐项展开，不能仅沿表中主题阅读。修订与复审的固定反查动作：对每个 schema 表的键名核对「该键有消费者与失败出口」，新增键须同批出现在所属 schema 与一个真实消费算法中（登记纪律的既有条款），逐键反查作为复审的固定步骤而非依赖发现驱动追加。authoring 机检的四项扩展项——①按 schema 表生成字段登记并逐键核对写者/消费者/失败出口；②码表档位与固定处理器映射表一致；③表间引用的悬空检查；④本文 §12.2 与本文 §12.3 的场景断言与设计稿 §8.2 同源核对（含字段名级匹配键的逐键定义检查）——尚未实现，须逐项落地；落地前，同类「一处已改另一处未同步」缺陷由上述固定反查动作与人工复审兜底，不降低本稿对自身的登记纪律要求。新增或改写涉及路径模式的判定（glob 匹配、前缀、包含、交集）时，须同批给出形状穷举与正反例——至少覆盖纯字面、纯通配、字面-通配-字面、通配开头四种形状，不以一次推演代替。上位正文里未进入清单或场景行的散句义务（例如「全部在范围内才执行检查」「结束时确认对象未变」），须在本文落成具名步骤、判定算法或固定出口之一，不能只靠逐项对应复审兜底。判定文句还须写明遍历的对象集合、量词绑定在哪个对象上、每个分支的输入取自哪份全集——存在量词不得脱离被遍历对象。

| 判定域或上位完整性义务 | 定义/生产 | 必须反查的消费与失败出口 |
|---|---|---|
| required id/mode/applies/due、P、回执 | 本文 §11.2、§11.3 的固定分派/投影；发行声明、入口结果 | 开工/Check/Finish 按声明算缺项；未知键或缺证据拒绝 |
| PRD 验收/验证 id 与人判 | 本文 §2.3 的批准块 | 本文 §3.5 按规划全集核 commands/acceptance_results，缺项不 pass |
| independent_resume | 本文 §1.3、§7.4 的实例终止写者 | 本文 §6.1、§4.2、§2.3 的候选/取得/开工/启动核验，非法直接 task 绑定拒绝 |
| 规则版本、支持版本、模板使用位点 | 本文 §10.2 的发行 schema/摘要/模板登记 | 安装/升级自检和本文 §11.2、§3.5，未知/悬空/失配阻断相关判断 |
| 路由输出四要素（设计稿 §4.1） | 本文 §11.1 的 position/next/tier/exit | 所有路由出口含实际位置、下一步、结论、出口；未知位置明示，不省字段 |
| 巡检四类对象（设计稿 §5.4） | 本文 §8.5 的一次遍历与四类断言 | 归档引用/终态/id/知识各出结果，不能以知识报告替代全巡检 |
| 首次基线与上位裁决 | 设计稿 §4.2（2026-11-02 人裁）；本文 §2.3 | 外部变更核对从首次基线，锚点失效交人，不以工程理由覆盖上位 |
| Plan 期人判问答（execution.human_decisions 的 plan-q id） | 本文 §1.3、§2.3 | 固定格式（`plan-q-<n>：` 起始行+推荐答案）提取问题全集并由批准声明承载；开工核验（全集均有对应 Decision 且当前有效批准存在，仅按 plan-q id 判定）、task.plan-approved 证据（含 human_decisions 覆盖核对）、WF_SEMANTIC_DECISION |
| 复盘触发事实（只有 rework）与检查历史（check_history） | 本文 §8.1（重复失败计数/阈值提醒已于 2026-12-21 退役）、本文 §11.2（触发集合派生重建）、本文 §1.3（check_history 字段与失败计数口径定义）、本文 §3.5（check_history 保存协议） | 归档前 retrospective-done 证据核对：触发集合为按本文 §11.2 派生的视图（只有返工机械可判；审查轮次 fail 由 finding/处置/重检记录，不单独触发复盘；重复调试的合并累计/阈值提醒已退役（2026-12-21），不再产生 `debug_repeat` 事实；`debug-ruling` 已退役，历史见作者侧修订记录），触发事实不可重建时给待核对出口，不倒推为无触发 |
| 检查锚点（check_anchor）与回执内容/规则分类 | 本文 §3.2（唯一编码：`check_anchor=H("wf-check-anchor-v1", C({plan_version, entry_snapshot_digest, touch_paths_digest, paths_digest, content_digest, acceptance_digest, spec_versions, baseline_digest, config_digest, workflow_snapshot_digest, control_plane_digest, verification_inputs_digest}))`，plan_version/acceptance_digest 经本文 §1.3 的等价链归一；`touch_paths_digest=H("wf-check-paths-v1", C(批准 touch_paths 集合))` 与 `paths_digest=H("wf-check-paths-v1", C(实际触碰路径集合))` 分别表达「批准触碰面」与「同一触碰路径集合」；`control_plane_digest=H("wf-control-plane-v1", C({path: {digest, cause, reason}}))` 为 vendor 脏路径集合的内容指纹（常开键，v 桶空时为空集合哈希）；`verification_inputs_digest=H("wf-verification-inputs-v1", C({path: {digest, cause, reason}}))` 为验证声明本地输入的内容指纹（常开键，无输入时为空集合哈希）；check 记录单列保存 `paths_digest` 与 `content_digest`）、本文 §11.2（内容/规则两类回执的可核判据分类、匹配键与期次公式） | 本文 §3.5 检查记录 anchor、本文 §9.1 审查 check-anchor、本文 §11.2 回执 P 按本文 §3.2 取值；回执选择规则类按 id/rule_version/occurrence、内容类按 id/occurrence（不因发行规则字节变化失配）；机械修订经等价链归一不重复批准（本文 §1.3）；键值缺失即未满足，不以 null 摘要补齐 |
| 哈希域输入结构（`wf-plan-v1`、`wf-action-v1`、`wf-action-inputs-v1`、`wf-effective-rules-v2`、`wf-judgment-rules-v1`） | 本文 §1.1 的哈希域登记表与本文 §10.2 的定义 | plan.version 进等价链/回执、action.id 幂等、inputs_digest 与 effective_rule_version 匹配；新增域名未登记输入键不得生成 |
| 写入标记（write_mark） | 本文 §1.2 的 `write_mark`（只记最后动作 id） | 恢复核对、审计与 K9 写链核对；只作比对与审计，不作授权；命令/写入前 HEAD/变更摘要由 `action` 记录承载 |
| 治理面机读块（设计稿 §3、设计稿 §4.3 条件①、设计稿 §4.2 范围闸门、设计稿 §6.5 门禁 1） | 本文 §3.4 | 条件①三态（witnessed/disjoint/prefix-unexcluded/unavailable）、声明判定与非法条目处理；不可用按 unknown/待核，不静默当无治理面 |
| Check 范围核对（设计稿 §4.2 Check 段、设计稿 §4.2 范围闸门） | 本文 §3.5 | 候选集合（未提交全集 ∪ 已提交触碰路径）、范围分类 a–f、外部变更核对与治理面声明核对、`WF_SCOPE_VIOLATION`/`WF_SCOPE_UNRESOLVED`/`WF_WORKSPACE_UNRESOLVED`/`WF_SEMANTIC_DECISION` 出口；门禁 1 与审查发起的前置事实 |

## 1. 通用编码与记录结构

### 1.1 基本类型

目标脚本最低 Python 版本为 3.11（与本文 §10.2 发行声明的 `python_min` 同一事实，不另设第二值）；只使用标准库。首版锁支持范围为 Linux、本机普通文件系统、单仓库工作树，需通过本文 §4 的能力检查。其他系统或远程/同步文件系统未列为支持，不以无锁退化补位。后续扩展支持范围须给出等效锁与恢复验收，不改变单机边界。

| 类型 | 编码与合法性 | 消费方式 |
|---|---|---|
| `Id` | 小写 UUID4 的 32 位十六进制；任务 id 为 `YYYY-<uuid>`，年份取创建时 UTC 年；其他 id 不加年份 | 创建/改名的目录防撞按本文 §5.2；id 不因改名/移动改变 |
| `ObjectKey` | `task:<id>`、`run:<id>` 或 `project`；由显式对象直接合成，不含宿主身份、平台或实例标识 | 侧车文件名与记录事实定位；不是默认指针、不是写许可；记录里沿用旧字段名 `session_key` 的值即本键 |
| `Time` | UTC 的 `YYYY-MM-DDTHH:MM:SS.ffffffZ`；核实日期单用 `YYYY-MM-DD` | 展示、归档排序、周期计算；归档目录的 `YYYY-MM` 取 `archived_at` 的 UTC 月（与 Id 年份同为 UTC）；不据时间改变对象归属 |
| `Digest` | `sha256:` 加 64 位小写十六进制 | 内容等同性检测，不作批准或身份认证 |
| `GitOid` | Git 实际返回的完整对象 id；不固定为 40 位 | 只读可达性与归属检查；缺 HEAD 的安装标记可为 null |
| `RepoPath` | 仓库相对、以 `/` 分段的 Unicode 路径，区分大小写，保留 Unicode 原码点 | 本文 §3 统一安全判定；不作 shell 字符串插值 |
| `Decision` | 通用必需键 `{at, subject, choice, reason}`（`source`/`quote` 为可选来源留痕，不再必填；2026-12-21 产品裁决）；`object_digest` 按命令语义（批准类必填且必须等于当前 PRD 摘要，archive/stop 仅要求字段存在）；归属决定记录 `source/at/subject/reason`；`object_digest` 由 `read_prd_bytes` 一次读取给出（解析文本 + 磁盘原始字节摘要，草稿预填、正式批准、机械修订、replan、开工快照同一读数，CRLF 不产生第二个摘要），批准类**值必填且必须等于当前 PRD 摘要**（缺/不符即 `WF_APPROVAL_MISSING`）；`subject` 是次级绑定，批准类必须写明任务 id——摘要只绑内容，两份字节相同的 PRD 靠它区分任务；批准类决定**必须带** `artifacts`（`{路径: 摘要}`，草稿的 approve 与机械修订两个条目都按当时**适用**产物预填（light 仅 prd，complex 含 design/implement）；核当前值且**必须覆盖当前产物集**——声明后产物被改、被删、或**新出现**都算人没看过，一律 `WF_APPROVAL_MISSING`；0.0.1 起必填，此前版本的决定重导按缺失被拒、按 `expected_artifacts` 补即可）；批准类决定可另带 `plan` 块 `{complexity, tdd, downgrade{reason,evidence}, contract_changes, review_environment, …}`——人名下的方案级取值，键集合由入口的注册表 `HUMAN_PLAN_KEYS` 解释（已登记键的写者/消费者/出口：`contract_changes: bool` 由 task-approve 写、复杂度条件②消费、冲突 `WF_SEMANTIC_DECISION`；`review_environment: string[]` 由 task-approve 写、复杂任务 warning 与 review-launch 核对消费、缺失不阻断）；未登记的键**原样保留**并列入 `plan.unconfirmed_keys`（2026-11-07 增补，charter T7 同批口径） | 入口记录人的决定；脚本核对象/版本与取值合法性，不判断答复真伪；请求 inputs 中的同名取值只作提议 |
| `ObjectRef` | `{kind, id}`；kind 为 task/run/installation/config/spec | 定位唯一记录；不是授权可写范围 |

`C(x)` 为 UTF-8 编码的规范 JSON：键按 Unicode 顺序排序，分隔符为 `,`、`:`，不转义非 ASCII，不加末尾换行。已知数字字段均为整数（布尔不算整数）；哈希输入中无浮点数。集合型数组先按元素规范 JSON 的 UTF-8 字节序排序去重（另在所属 schema 声明排序键的从其声明，如本文 §10.2），顺序步骤数组保留顺序。文件字节哈希直接取原始字节，不规范化换行。`H(domain, payload)` 返回 `sha256:` 加 `SHA256(UTF8(domain) + 零字节 + payload)` 的十六进制值；SessionKey 单独取表中哈希的无前缀十六进制，适合作文件名。

**结构逐键定义硬规则**：任何作为哈希输入、匹配键或清单成员的结构，必须在所属 schema 处逐键给出名称与取值域（本表 C/H、本文 §11.2 的 P 与本文 §3.2 的 check_anchor 均为该规则的实例）；新增 `H("wf-…"` 哈希域时，域名必须同时有对应的逐键定义段，authoring 机检核对该对应关系。散文式列举（“某某等组成某结构”）不构成定义。

**哈希域输入结构登记（逐键定义）**：下表登记本稿在别处以公式引用、但未在同一处逐键给出输入的哈希域；其余域名（`wf-check-anchor-v1`、`wf-step-occurrence-v1`、`wf-rules-v1`、`wf-content-v1`、`wf-check-paths-v1`、`wf-acceptance-v1`、`wf-maintenance-op-v1`）的输入结构已在各自定义处逐键给出，不在此重复。`wf-judgment-rules-v1` 的输入结构在本文 §10.2 与 `wf-rules-v1` 并列定义。

| 域名 | 输入键（逐键取值域） | 排序、去重与运算 |
|---|---|---|
| `wf-plan-v1` | `artifact_digests`：`[{path, digest}]`，path 为 RepoPath、digest 为 Digest；含 PRD 整文件与适用的 design/implement，不含带本 version 的控制记录。`plan_block`：本文 §2.3 PRD 块的四个键原值。`complexity`：light/complex。`complexity_reasons`：**仅条件条目** `[{condition, value, fact}]`，condition 取 governance/contract/acceptance/scope，value 取 true/false/unknown，fact 为非空文本；降级条目属批准后追加事实，不进本域。提示档（`value=hint`，见本文 §1.3 的 plan.complexity_hints）同样不进本域——它不改变分级，也不该让版本随提示措辞漂移。`tdd`：布尔 | `artifact_digests` 按 path 的 UTF-8 字节序去重排序；`complexity_reasons` 按 condition 固定顺序 governance→contract→acceptance→scope 排列，同 condition 只取一条 |
| `wf-action-v1` | `owner_ref`：本文 §1.2 的 owner 结构。`base_revision`：非负整数。`kind`：本文 §11.3 的固定操作名。`normalized_inputs`：`[{name, value}]`，name 为该操作在本文声明处给出的输入键，value 按本节类型规范化（集合按本节排序规则，Decision 按本文 §1.1 结构）。`approval_ref`：Decision 引用或 null | `normalized_inputs` 按 name 的 UTF-8 字节序去重排序；未在声明处给出输入键的操作不得生成 action |
| `wf-action-inputs-v1` | `normalized_inputs`：同上表行 | 取 `H("wf-action-inputs-v1", C(normalized_inputs))`，即 action 的 `inputs_digest`；与 `action.id` 共用同一份输入编码，不另立第三份 |
| `wf-effective-rules-v2` | `judgment_digest`：Digest。`installed_assets`：判定面已安装资产的 `[{root_ref, target_relative, kind, executable, exists, digest}]`，root_ref 为安装登记的逻辑根标识，target_relative 为相对路径，kind 为资产类型，digest 在被投放资产缺失时为 null；不含 workflow/skill 指导文档 | `installed_assets` 只取判断面资产，先按 root_ref、再按 target_relative 的 UTF-8 字节序排序，同键去重 |

记录以 UTF-8 JSON 对象存储，读取拒绝重复键、NaN/Infinity 和语法损坏。未知字段保留原值，整记录写回只修改本操作拥有的键。**任务/实例当前 schema 为 `schema_version=2`，是唯一可读写版本**；非当前 schema 在业务入口拒绝，在升级预览报告且阻断应用。ready/status/gate 等决策视图如实报告无效输入。已归档或已终态的任务记录只读：追加记录入口（verify resolve/authorize record/judgments add 等）一律拒绝；补未完成归档记录只走 archive/task-abandon 的原操作恢复入口。未知枚举值仅阻断依赖其语义的操作；诊断与保留数据卸载仍可达。缺字段不自动补批准、pass、空引用或终态。

### 1.2 公共字段与写入标记

任务、实例和安装登记的可变 JSON 记录均有下列包络；项目配置与 spec 使用各自 schema，不强加任务状态字段。

| 字段 | 类型/初值 | 写者、消费与失败 |
|---|---|---|
| `schema_version` | 正整数；任务/实例当前 2，其余记录类型按各自版本 | 入口创建；任务/实例只读写 2，不提供旧版本兼容分支 |
| `id` | Id 或固定对象键（安装登记为固定键） | 创建后稳定；引用/幂等定位，碰撞拒绝 |
| `revision` | 非负整数，初值 0 | 每次有效记录更新加一；并发候选使用旧 revision 比较 |
| `created_at`、`updated_at` | Time | 入口写；排序与诊断，不承担授权 |
| `write_mark` | null 或 `{action_id}` | 入口在同次写入登记最后一个动作 id；K9 写链核对（投影 `audit_chain`）与归档提交 trailer 读取 `action_id`，只作比对与审计、不授权；旧记录中的多余字段不读取；null 只用于尚未完成创建的受控窗口 |
| `action` | null 或本文 §5.1 的动作描述 | 只保存当前/最近控制动作；恢复读取，完成后的业务状态仍由所属记录负责 |

每个动作的 `owner` 为 `{kind: session/maintenance, id, scope_ref}`：会话类 id 取对象键（`task:<id>`/`run:<id>`），维护类 id 取维护操作标识；scope_ref 为该动作的授权范围引用——会话类为显式对象 id，维护类为本次维护操作标识或预览摘要定位；例如会话类 owner 取值 `{kind: session, id: <object-key>, scope_ref: <task-id>}`，维护类取值 `{kind: maintenance, id: <维护操作标识>, scope_ref: <预览登记的维护操作标识>}`。首次安装还没有 HEAD 时只使用安装操作 id；不提前伪造项目身份。更新未知字段时必须原样保留；例如仅暂停任务仍保存未知的附加元数据，这不算依赖该元数据作判定。

### 1.3 任务记录

每任务唯一记录加其 PRD/design/implement 内容文件构成任务产物；目标目录布局交实现方案，稳定 id 查找覆盖活动与 `archive/{YYYY-MM}/`。引用不会绑定可变目录名。

| 字段组 | 类型与约束 | 写者/主要消费者 |
|---|---|---|
| `title`、`kind` | 非空名称；kind 为 ordinary/initialize/bootstrap | 创建入口；路由、自举；名称可变而 id 不变 |
| `status`、`phase` | not_started/in_progress/archived；plan/execute/check/finish | 通用状态入口；本文 §2 |
| `paused`、`suspended` | 布尔，初值 false | 暂停/复评入口；执行候选与正常完成 |
| `terminal`、`archived_at` | null 或 normal/abnormal；null 或 Time | 归档入口；依赖、统计、恢复 |
| `prerequisites` | 去重 task id 数组，显式空允许 | 建任务/建删边/返工入口；唯一前置集合 |
| `rework_of`、`successor_id` | task id 或 null | 返工/替换入口；反向集合及继承检查 |
| `run_id`、`independent_resume` | run id 或 null；null 或 `{decision, termination_action}` | 实例创建/终止入口；归属与保留任务恢复 |
| `plan` | `{version, artifacts, touch_paths, acceptance_digest, acceptance_ids, verifications, complexity, complexity_reasons, complexity_hints, tdd, contract_changes, review_environment, approval, confirmed_source, human_inputs, unconfirmed_keys, equivalences}`；`confirmed_source` 取 `decision`/`inputs`/`proposed`（`proposed` = 决定与 inputs 都未给值、取机器提议；三者都合法，未由决定承载时只作可见提示，不阻断批准），`human_inputs` 保存决定 `plan` 块原值，`unconfirmed_keys` 列出未登记的人判键（2026-11-07 增补） | continue 从本文 §2.3 的 PRD 块提取并记录批准快照；开工、范围、检查/审查 |
| `entry_snapshot` | null 或本文 §2.3 的开工核对快照 | 首次开工/再入 Execute 由入口保存；范围/检查/Finish 消费，批准时不写 |
| `baseline_head` | GitOid 或 null | 首次开工固定，按 2026-11-02 人裁同步的设计稿 §4.2；恢复与外部提交扫描 |
| `attribution` | `{decisions: [{commit, decision, source, at, subject, reason}], inherited: [{source_task, commits, paths, decision}]}` | 归属/替换入口；本文 §3.3 |
| `check` | null 或本文 §3.5 的当前检查记录 | Check 入口；Finish、审查锚点等当前锚点核对 |
| `check_history` | 按 check.id 保存的历次检查记录数组，显式空与缺失不同 | Check 入口在写入新结果前移入旧记录（含 failed/not_run/中断及带 invalidation 的失效 pass 的完整历史）；复盘触发计数、检查历史消费从该字段读取 |
| `execution` | `{required_steps, actions, human_decisions, workspace_exclusions}`，初值均为空数组 | 通用入口记录任务内实际步骤/动作结果、人答复与外来改动排除；required 门禁、实例推进、复盘计数/机械检测与范围分类消费 |
| `reviews` | `{last_round, launches, imported, dispositions, result, rounds, main_reviews, unknown_acceptances, post_pass_adoptions}` | 审查发起/导入/决策/采纳入口；本文 §9；`rounds[]` 是 append-only 的逐轮判定（历史 fail 由此重建）；空新轮证据按 imported/main_reviews/rounds/dispositions/unknown_acceptances 判断 |
| `curation` | `[{path, digest, substantive_digest, purpose, selected_at, released}]`；显式空与缺失不同 | 策展入口；加载/统计/依赖解除。规则变化判定只认 `substantive_digest`（规则实质摘要）；纯文档规则无 check/active clauses 时该值为 `None`，属当前 schema 合法值；缺该键才按旧记录拒绝重新策展，不再回退整文件 `digest`；开工、Check、审查三处共用同一判定 |
| `curation_declared_none` | null 或 `{at, purpose, auto?}` | `task-curate --none` 声明本任务无适用规则；Check 据此放行 spec-loaded（与 curation 显式空不同）。**任务级默认（2026-11-30 人裁 A）**：开工入口对所有任务按与 Check 相同的 `spec.match` 重算批准触碰面，无命中时自动写该记录（`auto: true`，purpose 标明自动），有命中不写；**具体路径命中由机制登记为策展事实**（`curation` 条目带 `auto: true`，purpose 标明自动推导，`facts.curation_matched` 可见），AI 读取正文作判断（不写回执）——读后判断"不适用"可经 `task-curate --spec ... --purpose ...` 覆写；通配命中推迟到 Check：按实际交付路径收敛后，命中的规则由机制登记策展；未策展只作事实。**不得覆盖命中**：机制按已批准触碰面算出命中的 active 规则时，该声明不成立时，Check 的覆盖核对把它计入 `missing_curation` 并以 `WF_SPEC_INCOMPLETE` 逐条列出规则名；`task-start` facts 直接带 `spec.matched`；**具体路径命中时开工只列事实**（`--none` 不能覆盖具体命中；策展由机制登记，不再要求另跑 `task-curate`），纯通配命中仍只推迟到 Check；命中集同时进 start/Check facts 与 `WF_CHECK_STALE.changed_specs`（终审 P2-4）。replan/同批 replan 会清除该声明（触碰面变化后旧声明不成立）。批准触碰面含通配段时，**只有"含通配段且具体路径无命中"才不自动记 none、不阻塞**（`facts.deferred=wildcard`，由 Check 按实际交付路径判定）；触碰面列表中的具体路径（不含通配段的条目）已命中规则时，开工只列事实、Check 自动登记（显式 `--none` 冲突才阻断；宽 glob 只推迟它自己尚未确定的路径） |
| `baseline_apply` | null 或 `{at, proposal_digest, files, digests, approved_at, last: {proposal_digest, files, digests, approved_at}, full_approval?: {proposal_digest, files, digests, approved_at}, written, skipped}` | `baseline-apply` 应用后记录：`files/digests/approved_at` 为**累计**已人批覆盖集（后续单文件更新与诊断用）；`last` 为最近一次提案；`full_approval` 是最近一次同时覆盖基线/配置的完整提案身份（后续单文件更新不覆盖它）。**首次完整批准按 `full_approval` 判定**（缺该字段的旧记录需重新完整批准，不回退 `last`）：必须由同一份提案同时覆盖基线/配置；分开签的两份单文件提案只累计，不构成首次完整批准；重入幂等与中断恢复核对 |
| `knowledge`、`retrospective` | null 或 `{decision, changes, evidence}`；null 或 `{required, evidence, conclusion}` | 知识处置/复盘入口；最终门禁。`knowledge` 的写者：`task-knowledge`（人/AI 决定）；无提议时 `task-check` 可写自动 `no-update`（`default=no-proposals`，所有任务），`spec-update` 写 `knowledge_activity` 后清除该自动记录并要求重新处置；已有 activity 时 `--no-update` 被写入入口与 `task.knowledge-disposed` 门禁拒绝（不得同时声称无更新与实际变更）。`task-knowledge --decision updated` 在无 `--changes` 时从 `knowledge_activity` 派生变更集合 |
| `knowledge_activity` | null 或 `[{at, operation, changes, written_paths}]` | `spec-update` 入口写实际知识变更事实与本次实际写入路径（`written_paths` 含变更目标及确实同步过的结构文件；缺该字段不按 `changes` 反推、不认领共享结构文件）；任务级知识默认的消费者——有该记录时不得自动记 `no-update`（仍由 `task-knowledge` 处置）。action/write_mark 会被后续入口覆盖，不能承载此判断 |
| `spec_update_pending` | null 或 `{schema, operation: "spec.update", action, plan}` | `spec-update` 入口保存局部恢复计划；续做读取、成功后清除。它不占用任务级 `pending_operation`；允许诊断、暂停、恢复、停止与独立 Check，但存在该计划时 `status`/`ready`/`gate`/`task-check` 必须显示未完成责任且不得宣称可直接收工；归档预览显示该计划，正式 `archive` 前必须先完成；`scope` 与 `knowledge_default` 消费其目标/未完成事实 |
| `pending_operation` | null 或 `{schema: 1, operation, action, plan}` | 未完成业务操作（archive/stop/task.abandon/task.replace）的唯一持久恢复意图载体：写于首个不可逆副作用前；`plan.segments` 持有固定业务/记录文件集合与内容身份，已直接证明的提交偏离另写 `segments.<段>.violation`（`{commit, changed, extra, authorized, expected, reason}`），由 `commit_violation_facts` 投影消费、写入口核当前 HEAD 已处置后清除，动作快照与 `task.action` 指向同源事实。内层放弃归档 T 时清理该字段并保留同一动作于 `task.action`；记录组续做与结清判据见本文 §5.3、本文 §6.3、本文 §6.4。普通动作覆盖 `task.action` 时仍可从本字段恢复原操作；`task.replace` 未落地期间 `run terminate` 对包含未落地替换的计划条目拒绝，普通任务 `stop` 与 T/S 的 `archive`/`task-abandon` 同拒（`WF_ACTION_INCOMPLETE` → `task-replace --task <T>`；实例内 `stop` 仍按实例语义拒绝），不得清除或覆盖该字段 |
| `handoff` | `{pending, wip}` | `pending` 由 `task-pause --reason` 写（暂停原因与阻塞点，恢复入口读）；`wip` 由 `stop --keep`/`run pause` 写，范围分类与接续消费。`run pause --decision` 的 keep 决定必须绑定本实例（subject 含 run id 或 `object_digest=run:<id>`）；再次暂停有实际范围内 WIP 时按本次实际清单刷新记录，并在回执 `facts.wip` 给出结果，无新 WIP 时保留已有记录。2026-12-07 起其余叙述字段（`goal`/`decisions`/`progress`/`next`/`ruled_out`/`verification_refs`）已删除——没有写者也没有消费者；执行进展不落字段（Check 判工作树与交付面），旧记录里的这些字段原样保留但不读 |
| `disposition` | null 或 `{kind, decision, changes, targets, pending}` | 替换/放弃入口；异常退出与后继引用 |
| `commit_grants`、`finish_decision` | Decision 数组（subject 包含明确路径/目的）；null 或 Decision | 入口记载；**归档决定不再接受显式 `commit` 条目**（提交集合由 `finish_decision.commit_contents` 承载，记录里的 `commit_grants` 只作续做回放）；逐次提交授权已退役（主决定绑定路径与内容身份即授权提交） |
| `archive_record_files`、`archive_record_task_digest`、`record_violation` | null 或 `{记录相对路径: mode:blob}`；`sha256:<64 hex>` 或 null；null 或 `{commit, head, changed, extra, paths, authorized, expected, record, baseline, reason, operation, stage, recorded_at}` | 归档/放弃在记录组提交前写入 `archive_record_files`/`archive_record_task_digest` 并随记录组提交；`archive_record_task_digest` 覆盖除自身、`record_violation` 与 `revision`/`updated_at` 外的全部主记录字段，读取侧独立核对（不依赖来源是否能被证明）；已入 HEAD 的主记录缺摘要、摘要无效或不匹配均判 `violation`。记录段提交消息带 `wf-task-record-parent: <commit sha>`（不写入 task.json，续做不改变已固定记录字节）与 `wf-task-record: <mode:blob>`（固定提交前主记录完整内容身份；缺失回退内容摘要 + 规范序列化）。`_task_record_scope_evidence` 以“新增记录文件 + 记录 done + 父树含已批准交付（无交付时用父标记）”定位候选；只有已持久化的 `record_violation` 或当前 HEAD 主记录摘要不符才判 `violation`；历史整合（squash/merge/rebase/autosquash）、候选不唯一、浅历史边界或内容偏离但无持久事实时判 `insufficient`，只报来源不可证明。首次记录段 changed/extra 检出时把事实写入 `record_violation`（含 `record` 与 extra 路径的父树 `baseline`）并提交为 `wf: record violation` 事实提交（跨重入/克隆可核对；提交消息/前置 hook 拒绝时保留本地事实并如实报告 `record_violation_persisted=false` 与恢复出口，不绕过项目规则），由 `commit_violation_facts`/`archive_persisted`/`settlement_facts`/`pending_record_tasks` 消费；`_violation_pending_paths` 按当前 HEAD 的路径内容与 `baseline` 判处置（恢复提交之后另一任务的合法提交不复活；原提交不可达但记录仍在 HEAD 时以新增记录文件提交为锚点；只有原提交被回退且记录不在 HEAD 才视为已处置）；普通归档与放弃共用同一处置关闭逻辑：任务重入确认处置后提交 `wf: clear record violation` 清除提交关闭 `record_violation`，使处置结论在正常 squash 后仍成立；清除提交自身出现 `changed/extra` 或索引同步失败时保留事实并按违规阻断，清除提交的违规持久化为 `record_violation`，不把清除报告成成功；清除提交已落地但真实索引同步失败时，普通归档与放弃都按清除后的最新结算结果返回 `WF_PERSISTENCE_FAILED`/未完成（保留提交身份、受影响路径与恢复出口），解锁后重入修复索引；清除提交被项目规则/前置 hook 拒绝时，HEAD 仍带已处置 `record_violation` 的记录为 `clearance_pending`，普通归档、放弃与父实例都不报告完成，`status`/`ready` 指出待关闭原因与原操作重入命令，修正项目提交条件后重入只关闭一次；父实例在子任务清除待办完成前不提交父结案记录组，避免结案快照冻结旧子记录字节；普通归档与放弃续做都先核固定记录组与主记录摘要，工作树被改写即 `WF_RECORD_INVALID`，`record_reconfirm` 由人确认当前内容后重绑摘要；日常 `status`/`ready` 直接读该事实，不逐个回查归档历史 |

**当前 schema 必填字段（无旧回退，2026-12-30）**：`plan.approved_version`（缺时不回退 `plan.version`，批准不成立）、`acceptance_results[].acceptance_id`（缺时不回退 `id`，记录无效）、`record_group.completeness`（缺时不回退 `wanted`）、`check.anchor.parts`（缺时不回退 check 顶层 `parts`）、`definition.workflow_id`（缺时不回退 `run.workflow_id`）；缺字段按当前记录/schema 无效处理，不静默补猜。

`plan.version` 的取值与提取顺序统一在本文 §2.3 定义。`artifacts` 保存路径、摘要和任务内可读快照引用；仅存哈希不能恢复批准内容。`complexity` 取 light/complex，`complexity_reasons` 逐项保存设计稿 §4.3 四个分级条件的 true/false/unknown/hint 和事实（条件①治理面路径命中只作 hint，判定输入为本文 §3.4 的治理面机读块）；其余条件任一 true 或 unknown 提出 complex，由人确认；`hint` 只作提示（随草稿与批准 facts 呈现、记入 `complexity_hints`，不改变分级、不要求降级理由）。降级时该字段追加降级条目 `{downgrade: true, reason, evidence}`——reason 为人给的降级理由，evidence 为缩范围/拆分/降低契约影响的事实依据，与重新分级同批人批（对齐设计稿 §4.3“降级由人留理由，且只在任务本身确实变轻时成立”）。文件数/行数只作提醒。`tdd` 为布尔，取任务覆盖值或项目缺省并与分级同批批准。`approval` 初值 null，记录 Decision。`equivalences` 保存 `{old_version, new_version, reason, source}` 的机械修订衔接，每条衔接以 Decision 承载（subject 记新旧版本与两端摘要，choice 固定为“机械修订”，reason 记依据、source 记来源），构成**等价链**：入口核当前 plan.version 可沿链回溯到既有批准版本、每条衔接有有效 Decision 且两端规范化 touch_paths 与验收摘要相等，即机械同义成立；锚点归一与回执复用核该 Decision 当前有效（未被后续修订作废），脚本仍不判语义、只核“有 Decision 且链完整”。等价链同时被 check_anchor（本文 §3.2 的 plan_version/acceptance_digest 经链归一）与本文 §11.2 的内容类回执 P（plan_version 归一，见该节）消费——经等价链归一的旧 completed 回执仍可复用，语义变化仍须重新人批准，脚本只能核衔接留痕（对齐设计稿 §4.2“只修排版……不重复问人”）。复杂任务三件套均参与版本，轻量只需 PRD。

`curation.released` 为 null 或 `{decision, old_path, old_digest, replacement}`。解除保留历史选用事实，但从当前依赖集合排除；它不是把引用条目删除。已归档任务不常规更新。`reviews` 的初始值为轮号 0、空数组及 null 结果；其 schema 在本文 §9 细化。

execution.required_steps 保存本文 §11.2 定义的执行回执，字段为 `{id, rule_version, mode, occurrence, result, completed_at, checked_at, evidence_refs}`；它只记录执行事实，不决定应执行的步骤集合。execution.actions 每项为 `{id, result, result_plan_version, output_refs, verification_refs, decision_refs}`，result 为 pending/done/waived；`result_plan_version` 记录该结果落盘时绑定的当前规划版本。动作 `required=false` 必须声明 `skip`；`waived` 一律要求 `skip`（不再只看 required），动作结果与当前 `plan_version` 不一致时按 pending 处理并给重下决定的出口（r3 R3）；当前 schema 必须带 `result_plan_version`；缺失按 pending（`result_plan_version_missing`），不再按无 replan 推断。execution.debug_declarations 已退役（2026-12-12，R3）；重复失败计数/阈值提醒（`debug_repeat`/`debug_repeat_threshold`）也已于 2026-12-21 整体退役，入口不再接受 `debug_declaration`、不再读取阈值配置或产出 `debug_repeat` facts。旧记录里的该字段原样保留但不读（历史形状见作者侧修订记录）。human_decisions 为任务内判定记录的 Decision 数组，id 来源为两类：工作流定义的 human_points id（人判）、普通任务 Plan 期自编号 `plan-q-<n>`（人作答）。Check 准备段按同一对象/版本绑定消费 `execution.human_decisions` 里已落盘的人判答复（2026-12-02 五轮审查 a6：重检/恢复会话不要求重交；换规划或对象绑定不符时不消费）；本次传入的步骤动作结果/人判答复与已落盘的人判答复共用规划绑定判据：`plan_version` 对比等价链归一后的当前版本，`object_digest` 对比当前批准决定的对象摘要，至少一项可核且非空绑定均须匹配；否则该决定不消费、不作为新答复落盘；普通任务的待决问题在 PRD 正文以 `plan-q-<n>：` 起始行的固定格式编号（n 为任务内正整数，唯一、不重复；允许跳号——删掉已解决的问题后不必重排），同行或紧邻行附推荐答案；批准/开工入口按该固定模式提取问题全集——排除面与本文 §2.3、§10.2 的模板标记纪律同类：代码围栏内与 Markdown 引用块（`>` 起始行）内的 plan-q 行不计入提取，对 plan-q 格式本身的讨论、示例同样不计入（讨论这些标记的普通正文不是模板使用位点），人在一轮内批量作答后逐项写入对应 Decision，结构复用本文 §1.1；plan-q 不设 pending 记录态，未答的问题不存在对应 Decision。写者为批准/开工入口；消费者为开工核对（按固定格式提取的问题全集每项均有对应 Decision）与本文 §11.2 的 task.plan-approved 证据核对，编号重复（唯一性被破坏）的失败出口为 WF_SEMANTIC_DECISION；跳号不是问题（2026-12-12，R5）；重复失败计数与阈值提醒（`debug_repeat`）已于 2026-12-21 产品裁决退役：由 AI 直接看失败轨迹判断根因与是否复盘；`debug-ruling` 裁定/倍数与人工声明链均已退役，旧记录不参与判定、原样保留，历史形状见作者侧修订记录。入口不再读取旧声明字段，也不核 dedupe_refs。人批准规划的 Decision 即“问题集为空或已全部作答”的人判声明：该声明覆盖 PRD 实际存在的问题（含固定格式提取的遗漏面），机器不把“提取结果为空”倒推为无疑问，语义保证在人批准声明，尾部漏提的残余风险由该声明承载。它们是脚本写的判定记录；`implement.md` 的进度勾选只是执行顺序推进，不能替代这些记录（执行进展本身不落字段：Check 判的是工作树与交付面）。execution.workspace_exclusions 为未提交改动的排除记录，每项为 `{path, exists, digest, reason, by, at, owner_task, source, quote, attestation_digest, recorded_at}`，撤回记录为 `{path, released:{by, at, reason, quote, attestation_digest, at_recorded}}`（同路径顶替旧记录，不进 applied）（quote 只存遮罩+截断后的摘要，attestation_digest 固定人的确认原文以便事后核对）：path 为具体路径（不接受 glob），exists/digest 为**记录时**的内容摘要，同人确认按乙口径保存；写者为 `task-start`/`task-check` 的 `--workspace-exclusion` 消费点（路径必须未提交且本任务未提交过——c 档（面外外来）或 e 档里未提交、未归属本任务提交的路径（并行会话的同面改动）；d 档（他任务已登记未处置 WIP）只在声明写明 `owner_task` 且等于登记方时接受，与登记先后无关；摘要不符即整批拒绝、零写入），同路径同摘要重入不重复写入；消费者为本文 §3.5 的范围分类（摘要仍匹配者进 x 档）。**归属证据延长**：声明带 `owner_task` 且该任务未归档/未终态、其批准触碰面仍覆盖该路径时，内容变化只作提示（`excluded_content_changed`）、仍进 x；他任务 `handoff.wip.paths` 登记的恰是该 owner 时，该路径按已确认外来处理（`excluded_owner_claim`）、不进 d 档；不指定 owner 或归属任务结束/不再覆盖时内容变化即失效、路径回到交付/外来面；人改判归属时以 `action=release` 撤回（`exclusion_states` 的 `released` 可见，路径回到交付面，重新排除以新记录顶替）；该记录不构成提交授权、不进入交付/指纹/材料。execution.verification_runs 为单次验证运行身份的记录数组（2026-11-27 十一轮收敛项引入，2026-12-01 补登记——此前只在 task-flow 一句提及，未进本 schema 表），每项为 `{verification_id, verification_digest, content_digest, session_key, head, invocation, cwd, exit_code, status, started_at, ended_at, log, evidence_ref, at}`（`content_digest`/`session_key`/`head` 记录运行时的内容、会话与**运行前** HEAD 事实，供审计、check 命令身份核对与外部提交证据的祖先判定；**不用于跨调用复用**——输入面无法由锚点覆盖，2026-12-02 二次审查 a2）：verification_id 为其声明的验证 id；verification_digest 绑定本次运行的验证定义（红绿证据须同验证定义，换命令的新绿运行不得借旧红背书）；invocation/cwd/exit_code/status/log/evidence_ref 为运行事实与证据引用；写者为 `task-check --run-verification <id>`（只跑一条、只记运行身份，不产 Check 结论、不动锚点，与 `--decision/--review-notes` 互斥）；消费者为本文 §2.3 的 TDD 证据核对（提供 `tdd_evidence` 时核红/绿引用；红证据池并入本字段，TDD 不新为留痕提前跑整轮 Check）、check 命令身份核对与审计（不作 Check 的正式证据）；失败出口为验证 id 不在批准 plan 时的 WF_SEMANTIC_DECISION、当前无有效批准时的 WF_APPROVAL_MISSING 与定义摘要失配时的拒绝。verify.resolve 的窄化/人工核验记录同样按本节义务登记（2026-12-01 补）：`unverified`/`resolved` 决定写入任务记录的 verification 状态（`unverified_resolutions` 投影），写者为 `verify resolve`（`--by human:<来源>` 与 `--quote` 必须由人给），消费者为 final 门禁的 `required_unverified`（存在未核实的 required 项时归档被 WF_SEMANTIC_DECISION 阻断）与 `task-check` 的准备段（未核实项如实上抛）；这些记录不改变 Check 结论本身，只落档。judgments 为判断条目数组（2026-12-01 第八轮盲审补登记——此前实现与 skills 均已消费而本表未登记，同 verification_runs 漏登记同族），每项为 `{id, kind, decision, basis, outcome, evidence_refs, at, by, escalated_question, supersedes, backfill, waived_by, finding, resolved_by}`，字段形状与取值域见本文 §9.4「judgment 记录字段」；写者为 `judgments add`（追加不改写，更正用 supersedes 指向旧条目；判定记录动作、不进入 CONTROL_OPERATIONS/required_steps/发行清单）；消费者为 task-check 的 vendor_judgments 投影（`框架改动` 去向确认）与收工预览的判断清单（judgments show）。用户动作所需字段由当前批准规划/固定工作流快照解释；普通任务没有用户动作时 actions 为空。 两段式 Check 与复用（2026-12-03 登记）：`execution.check_prepared = {anchor, content_digest, commands, at}`，写者为 `task-check --prepare`，消费者为 `task-check --finalize`（同一锚点/内容下复用，定稿后清除）；`execution.reuse = {paths, digests, reason, by, at}`，写者为 `task-check --reuse`，消费者为 `task.work-satisfied`（路径须在批准触碰面内、当前存在且摘要匹配，Check 仍按验收/验证逐条核）；AI 观察证据路径写 `execution.observation_paths`（`task-check` 从决定收集，只作决定证据与审计，**不进入锚点**——两段式定稿时才出现，纳入锚点会让 `--prepare` 后必 stale）；manual/直接验收的 AI 观察决定用 `source=ai:observation` + `observation:{paths,digests}`（路径须在项目内、存在且摘要匹配），但仅当该验证/验收项显式声明 `observation_allowed: true` 时可用；未声明仍只接受 human。用户动作的 skipped 与框架 once 步骤的有效成果复用是两种语义，不能互换。

### 1.4 对象键、侧车与维护回执

| 记录 | 关键字段 | 生命周期与写者 |
|---|---|---|
| `.wf/session-bindings/`（历史） | 旧版本曾写 `identity`/`instance_id`/`object`/`bound_at` | **2026-12-12 退役：不读、不巡检、不修复、不迁移**；目录若存在只作运行态残留，不参与定位/判定/门禁 |
| 准备记录（历史） | 旧文件可能带 `session_key`、`scope_paths`、`authorization`、`definition_refs`、`validation`、`progress`、`wip`、`ended_at` | **2026-12-11 退役：不再写入、不迁移、不参与门禁**；旧目录/文件不读（定义校验只走 `definition validate`，只读文件） |
| `.wf/writer.json`（历史） | 旧版本曾写维护结果与写权状态 | **2026-12-12 退役：安装不再创建、不读不写**；文件若残留只作运行态残留 |
| `.wf/.runtime/maintenance.json` | `{schema_version, operation, kind, preview_digest, head_before, scope, started_at}` | 维护标记（运行态、可丢弃）：取得后唯一持有事实；成功后删除；2026-12-21 简化后标记存在即 pending，由人续做原命令或 repair 清理；不再有 pid/boot_id/status 四态 |
| `.wf/.runtime/objects/<object-key>.json` | 对象侧车：`pending_action`、`stop_request` | 可丢弃提示；丢失不推断对象、不阻断读命令；不承载宿主身份 |

**显式对象协议（2026-12-12 收敛）**：写命令一律显式带 `--task <id>`（实例推进显式 `--run <id>`；定义校验/编辑只读文件、不建记录，实例创建意图按 `creation_digest`（显式 `--request-id` 再加请求身份）隔离，不需要信封或绑定）；读命令可带 `--task`，不带时列出活动任务与全局事实。入口不再解析请求信封、不再读宿主映射/OS 锚点、不读 `WF_HOST_ENVELOPE`、不消费 `activation`；`--envelope <file>`/stdin 只承载 `inputs`；`review-context` 的署名只认 `--as`，没有信封回退；`status` 给 doctor 事实（平台/安装/Git；存在 `.trellis/` 时另给只读线索），不再有 `enable` 入口；没有 `bind` 命令。幂等由任务记录里的请求身份/action id 与报告标识 `(task, round, agent)` 承担，`.wf-lock` 只保护记录文件原子写。

**维护回执单一事实源**：维护回执只追加到 `.wf/install/maintenance.jsonl`（append-only，按操作 id 去重）。单项字段为 `{operation, kind, preview_digest, head_before, changes, receipt_git_state, result}`：head_before 固定为本次维护第一次写入前的 HEAD，changes 包含精确路径、前后指纹、索引/HEAD 差异；result 为 applied_pending_commit/persisted；不再有 disposition/承接对象。完整结案的确认与移出当前集合按本文 §4.5 执行，历史由 Git 保留；新操作不能覆盖未结项。回执不作为自身路径的递归哈希输入。

准备授权不复用任务批准；不再有会话身份、instance_id 或绑定前置。对象由显式 `--task`/`--run` 决定，侧车丢失不影响判定；入口不从活动任务猜对象。

### 1.5 实例与终止数据

`.wf/workflow-runs/<run-id>.json` 保存包络及下列字段；完整快照固定在设计稿规定的 `definition.md`，解析结构可从快照重建。

| 字段 | 内容 | 消费 |
|---|---|---|
| `definition` | `{workflow_id, content_version, format_version, snapshot_path, digest}` | 每次推进验证固定版本，源定义修改不改它 |
| `inputs`、`creation_decision` | 实际输入值或引用、人的版本/输入/展开规则确认 | 静态/消费时校验；输入引用不存秘密值 |
| `creation_request` | `{request_id, request_digest}`；裸创建为 null | 只有显式 `--request-id` 才按请求身份做建成后的幂等扫描；不与创建输入摘要混用 |
| `cursor`、`step_results` | cursor 为 null 或 `{step_id, task_id}`（人判步骤 task_id=null）；按步骤 id 保存决策、产物引用、略过/满足/未执行结果 | 通用推进；不复制任务 status/Check |
| `task_map` | 步骤 id → `{task_id, predecessors, superseded_ids}` | 幂等创建与继任者定位，最终状态查 task |
| `sequence_changes` | `[{kind, step_id, source_task, task_id, resume_task, decision, superseded_ids}]`；kind 为 rework/replace，`superseded_ids` 记录被替换的原任务 id（去重追加） | 定义步骤内的受控任务插入/继任路由，不修改原定义快照 |
| `pending`、`paused` | 当前失败/待决事实或 null；布尔。`paused` 可伴随 `paused_reason {reason, at, session_key, step}`（暂停事实，供展示）与 `resumed {at, session_key, decision?}`（最近一次解除暂停的事实，供展示） | 停在当前步骤，不自动终止；**判定只读 `paused` 布尔**，`paused_reason`/`resumed` 不参与任何判定 |
| `closing` | null 或 `{mode, decision, task_dispositions, plan, initial_plan?, initial_decision?, redecisions?, next_step, at, pending?}`。`at` 为关闭意图时点；`pending` 仅在批量处置软停时出现（`{task, code, facts}`）；`plan` 是首次异常终止固定的逐任务计划身份（任务→处置/决定/逐路径去向及摘要）；`initial_plan`/`initial_decision`/`redecisions` 只在未落地任务经显式新决定时保留原事实，不覆盖首次计划 | 批量退出检查点，不是另一任务生命周期；**判定读 `mode` 与 `plan`**；`decision`/`task_dispositions`/`at`/`pending`/`next_step` 供留痕、展示与重入定位；异常终止缺 `plan` 不按旧字段猜计划，交 `inspect` 核对 |
| `terminal`、`ended_at` | null 或 normal/abnormal；null 或 Time | 终态摘要、历史读取与释放 |

step_results 的 kind 只取 satisfied/skipped/not_executed；尚未完成的步骤没有这类结果，pending 记录等待。`skipped` 结果可带 `decision_point`（被消费的判点 id）与 `decision_source`（`creation`=复用创建表态，`decision`=判点答复），供审计与跨会话核对；旧记录缺这两个字段按 legacy 拒绝，不迁移。任务步骤只存 task 引用和本次消费摘要，不抄 task 的批准/检查。返工时 cursor.step_id 保留原定义步骤，cursor.task_id 可定位 sequence_changes 明确登记的 R；task_map 仍保存该步骤的正式任务/继任者，不被临时 R 覆盖。实例异常终止时的任务处置为历史快照；保留任务后续状态仍查 task。

## 2. 入口与单任务状态机

### 2.1 调用与操作归属

| skill/入口 | 机制操作 | 共同校验之外的前置 |
|---|---|---|
| 人调用 start | 只读状态、定义校验、创建任务/实例 | 只读平台/安装/Git 状态；Trellis 只读线索（不迁移/不清理/不阻断）；显式对象/创建身份决定目标 |
| 人调用 bootstrap | 存量项目接入规划与基线初建 | 已启用、当前接入任务；开工仍核批准 |
| continue | 批准、开工、Check、暂停/恢复/收工、定位（run.locate）、归属裁决（task.attribute）、策展记录（task.curate）、复盘记录（task.retrospect）、基线提案、边/返工/替换/放弃、实例推进/暂停/终止、审查记录、定义编辑与校验（definition.validate） | 显式对象（`--task`/`--run`）；没有绑定/写权/代次这类前置 |
| spec-update | 知识编辑/索引同步与处置记录；**三段同批同步**：`index.md`、`pre-dev-checklist.md`、`quality-checklist.md` 的 `## spec 指针` 段——add 追加、rename 重写标签与路径、delete 移除（2026-11-07 增补，设计稿 §6.1） | **知识面是固定职责**（2026-12-11 R8）：`.wf/spec/**`、`.wf/out-of-scope/**` 不需要写进批准触碰面——「学到了什么」无法在 Plan 期预告；范围由知识通道自己的校验承担（可写类别 `paths.write_target_allowed`、项目边界、引用冲突、结构/元数据、三段同步）。非知识面目标仍要批准触碰面或 `expand`。任务归属只认**本任务实际写过的路径**（`knowledge_activity` 的 `written_paths` 中确实同步过的目标与结构文件；缺该字段不按 changes 反推、不认领共享结构文件；`scope._spec_update_paths` 唯一实现）——别人的知识改动不被认领。**与 Check 的声明门禁一致**：这些固定职责路径不构成"未声明的治理面改动"（`scope.declaration_violations(fixed_duty=…)`），否则基线把 `.wf/spec/**` 声明为治理面时，"spec-update 能写、task-check 却报 `WF_SCOPE_UNRESOLVED`"会让固定职责形同虚设。删除/合并等按既有人工裁决 |
| 人调用 finish | 最终门禁、正常归档、必要实例同步 | 人了解结果与未核实项，且本文 §9.3 前置通过 |
| 人直调维护 | 安装、upgrade、repair、uninstall | 预览/确认及本文 §4、§10；不以对象提示授权维护 |
| 只读查询 | 状态/视图、`wf spec --file <path>` | 不设写权前置；只读不写任何回执（spec 读取侧车已退役，见本文 §8.3） |

启用是当前会话中的人调用事实，记录和缓存不能机器证明。`status` 给只读平台/安装/Git 事实；Trellis 只作只读线索，不再有 `enable` 入口，不写 activation、不做写前置；skill 核实际人调用上下文，但不把旧绑定或对象提示当启用。已结束对象只返回结果；为下一对象工作不需要新会话身份。只读查询不需要写权，也不写任何读取回执或判定字段。

start 先按显式对象（`--task`/`--run`）或 `ready` 候选确定本次对象——不设绑定提示或写权记录；再核本文 §6.1 的实例/独立接续资格；只加载当前对象、相关活动记录和判定需要的历史引用。对象由显式 `--task`/`--run` 或创建身份确定；对象记录已知应有而缺失时结合 Git 历史和引用诊断。活动区仍需扫描候选、DAG 和未处置 WIP；旧会话绑定不读、不巡检、不解析。已结束实例只读终态摘要及本次需要的来源，保留任务独立接续不重跑旧实例步骤。

Trellis 只作只读线索：不设硬阻断，不迁移、不清理；已有 `.trellis/` 的项目可创建并完成普通任务。`status` 在 `.trellis/` 存在时投影 `facts.trellis`（`present`/`artifacts`/`clues`），`install` 不检测也不打印线索；不自动删除或改写用户 Trellis 数据，不要求安装 Trellis CLI。

### 2.2 合法状态与迁移

status 的编码对应未开工、执行中、已归档；phase 对应 Plan/Execute/Check/Finish。初始为 not_started/plan，terminal=null。暂停与挂起可并存；执行候选精确等于 `status=in_progress AND NOT paused AND NOT suspended`。候选数不再受限（多会话并行合法），只把候选列表作为事实投影。

| 动作 | 源状态 | 前置与目标 | 失败出口 |
|---|---|---|---|
| 批准规划 | not_started/plan 或 in_progress/plan | 人批准当前版本、复杂度/TDD；Plan 期人判问题全集按本文 §1.3 由人一轮内作答，只写 plan 与对应 execution.human_decisions，不改变开工事实 | 版本不符重新呈现规划 |
| 首次开工 | not_started/plan | 本文 §2.3 → in_progress/execute，固定 baseline_head 并保存 entry_snapshot | 留在 Plan，指出缺前置 |
| 再入 Execute | in_progress/plan | 重新批准与开工条件成立；保存当前批准对应的新 entry_snapshot，保留原 baseline_head/提交归属 | 原批准不适用则待人确认 |
| Check | in_progress/execute 或 check | 对象稳定（按本文 §3.2 扫描前后比对）、范围合法（按本文 §3.5 的 Check 范围核对通过，含治理面声明核对）；范围核对通过才执行验证与双轴，写结果后 pass 进入 finish | 确定性越界 → `WF_SCOPE_VIOLATION` 回 Plan；归属存疑/外部改动 → `WF_SCOPE_UNRESOLVED`/`WF_WORKSPACE_UNRESOLVED` 交人裁决；检查失败**不迁移阶段**：常规 Check 在 execute 中执行，失败后留在当前阶段修复并重跑；finish 中变更使旧检查失效后的受控重检留在 check（不设 check→execute 的独立迁移） |
| Finish 中变更 | in_progress/finish | 对象/规范变化使旧结果失效，回 check 受控重检 | 不沿用旧 pass |
| 实质规划变更 | 未归档任务 | phase=plan；原批准/检查留历史但当前无效，status 不回未开工 | 人澄清并重批 |
| 暂停/恢复 | 未归档任务 | 人决定；恢复核显式对象、真实 WIP、候选和前置 | 不清挂起，待决则不推进 |
| 挂起/清除 | 未归档任务 | 返工/复评按本文 §6；不重写 phase/status | 保留阻塞事实 |
| 实例暂停/恢复 | 未结束实例 | 人决定。暂停保存原因与当前步骤，并把当前步骤的任务标 `paused`（否则它仍是执行候选，别的会话能接着干）；**恢复只清实例 `paused` 并记录依据**（可选决定须绑定本次暂停的时点），**不恢复任务、不动 cursor、不推进** —— 任务是否恢复是另一个决定 | 任务保持暂停；待决则不推进 |
| 正常归档 | in_progress/finish | 本文 §9.3 及授权提交成立（提交入口按实际待交付集合 `pending_delivery_paths` 提交，不按授权 glob 原样展开——授权覆盖是必要条件，不是提交清单；2026-12-02 五轮审查 a1）→ archived、normal | 未获 finish 调用/提交许可则等待 |
| 异常归档 | 任一未归档任务 | 放弃/替换决定与图/改动处置成立 → archived、abnormal | 只阻断结案，业务停止决定仍有效 |

archived 必须有 terminal/archived_at，且无未决暂停/挂起；异常退出将取消等待作为历史处置后清标记，不假称等待已满足。归档记录通常只读；repair 是记录修复，不是重开旧业务任务。T 挂起而 R 执行不构成多个执行候选。

### 2.3 规划输入、批准与开工

PRD 是规划内容来源：正文写目标、范围、方案说明与不做项；唯一 `<!-- wf-plan:v1 -->` 标记后的紧邻 `json` 围栏保存下表机读块。该块按本文 §1.1 的 JSON 规则解析，不同时接受另一套 frontmatter 字段。任务记录 plan 是入口保存的版本快照，不是供人另行编辑的第二份规划。块缺失、重复、非法或与正文意图有已知冲突时，批准/开工均停止；前者报结构错误，意图未决交人裁决。

| PRD 块字段 | 类型与来源 | 批准时写入 |
|---|---|---|
| `schema_version` | 正整数 1 | 记录格式版本随 artifacts 快照保留 |
| `touch_paths` | 仓库相对 glob 数组；调查可显式为空，缺字段不等于空 | 全部通过本文 §3.1 后保存 plan.touch_paths |
| `acceptance` | 非空 `{id, statement, verification_ids, requires_tdd_evidence?}` 数组；id 唯一，statement 非空，引用已声明验证 id；`requires_tdd_evidence` 为可选布尔，仅 `true` 且 `verification_ids` 非空时表示该验收项把 TDD 红绿证据纳入必要验收（Check/归档逐项要求可采信证据覆盖其验证 id 之一，缺失/不可采信阻断；多条验收不能合并为一次命中）；**人签对象 id（空 `verification_ids` 的直接验收、manual 验证，含实例步骤的 `human_points` 与 `actions`）不得与另一人签对象 id 互相包含**，且**一份决定在消费时只能恰好命中一个对象**——`subject` 可同时提到两个互不包含的 id，命中多个时该决定不给任何一方作证据（批准入口按同一 id 集合拒绝包含关系，Check 对遗留计划 fail-closed 并给回 Plan 出口；消费侧按 `check._decision_binds` 判单对象绑定） | `acceptance_digest=H("wf-acceptance-v1", C(acceptance))` |
| `verifications` | `{id, invocation, cwd, input_refs, required, consume_at}` 数组；id 唯一，required 为布尔，consume_at 为 start/check/finish | 原样形成 plan.verifications；检查结果另存 check.commands |

invocation 取 `{kind: argv, argv: [字符串…]}` 或 `{kind: manual, criterion: 非空验收说明}`。前者是固定参数数组，不作输入插值或 shell 求值；项目既有脚本可作为获批 argv 调用。cwd 为 `.` 或项目内安全路径；input_refs 的全部引用类型、允许场景及秘密引用规则统一见本文 §7.1，普通任务只使用其中标明适用普通任务的类型。manual 供文档等人工可观察验收，其实际人判进入检查证据，不伪造 exit_code。开工时必须立即可运行的检查由 consume_at=start 指定；新测试设施可在规划中给出确定的未来路径/调用并标 check，消费前仍须核实。验收项允许 verification_ids 为空，但须由本任务 check.acceptance_results 中的实际人判证据覆盖，不能从空数组推出验收通过。

**批准入口的承载形态（2026-12-12 收敛；2026-12-21 修订）**：`task-approve` 只接受决定文件（`--decision`/`--from-draft`，可含 replan 与机械修订条目）。摘要与产物由 `--draft --out` 生成的骨架写入，正式入口只消费/核对；手写决定缺 `object_digest`/`artifacts` 即 `WF_APPROVAL_MISSING`。`source`/`quote` 改为可选来源留痕；机械修订可由 AI 记录理由（`source=ai:*` 或留痕）并衔接快照。不再有 `--approve`/`--seen-digest` 直批通道；K6 删除/规则确认照常生效。`archive` 的提交授权经 `--draft --out` 生成**只含 finish 条目**的草稿后以 `--from-draft` 提交，或手写 `--decision`（入口仍核对；显式 `commit` 条目已退役，给出即 `WF_RECORD_INVALID`）；不再有 `--commit-delivery`/`--seen-paths`。`task-check` 的人工验收经 `--decision-draft`/`--decision` 提交；不再有 `--accept`/`--seen-digest`/`--seen-plan-version`。这些通道都由入口填摘要、路径与锚点，判定仍走原正式入口。

批准入口先读取 PRD 块和所需规划文件，核 schema、唯一 id、全部 glob、验收引用与验证声明，再提出复杂度/TDD 并交人同批确认（`task-approve --draft` 输出 `complexity_proposal` 与生效 `tdd`，并把机检问题摊成 `facts.repairs` 的逐项修复清单 `{where, got, expect, fix}` 供签字前一次改干净；approve 条目的 `plan` 骨架同时写 `complexity` 与草稿展示的生效 `tdd`（绑定人看到的取值，项目默认之后变化不会把同一草稿批准成另一值），复杂提议时同时报 design/implement 缺口；`--draft` 可带 `--complexity light|complex` 按人的目标分级生成骨架（机器提议仍单列供对照），否则"重跑草稿"只会逐字复现同一份 light 骨架；正式批准在决定与 inputs 都没有 complexity 时把 `confirmed_source` 记 `proposed` 并给出可见提示）。分级来源由决定 `plan`、请求 `inputs` 或机器提议承载，并按来源可见；复杂分级未写入决定时只提示、不阻断批准；轻量分级在没有 true/unknown 条件时按机器提议成立并记 `proposed`（`hint` 不改变分级）。条件③ 的**全部可算变化**都以 hint 呈现并记录 `structural`/`acceptance_changed`/`verifications_changed`（id 改名并同步引用、新增条目、验收措辞、验证定义都参与比较；只改命令不因验收未变而漏报），机制不把结构差异直接当风险变化；重新批准时按新批准面收回不再命中的自动策展条目（`facts.curation_auto_pruned` 可见；通配面不可证时不收回）；TDD 只由决定 `plan.tdd` 或项目/发行缺省取值；请求 `inputs.tdd` 只作提议、**不生效**（模型不得自行开启 TDD），缺省取值给出"未由人确认"的提示（设计稿 §4.3、设计稿 §4.4）。`plan.version=H("wf-plan-v1", C({artifact_digests, plan_block, complexity, complexity_reasons, tdd}))`（五个键的逐键取值、排序与降级条目的排除见本文 §1.1 的哈希域登记表），artifact_digests 包含 PRD 整文件及适用的 design/implement，且不包含带有本 version 的控制记录。确认时重读输入；发生变化就返回重新核对，不保存过时批准。批准成功保存可读快照、提取值和 Decision。普通任务 Plan 期的 grilling 类待决问题由规划材料按本文 §1.3 的固定格式承载：每个待决问题编号 `plan-q-<n>` 并附推荐答案，措辞使“是”即接受推荐项；人一轮内批量作答后，由批准/开工入口将答复写入 execution.human_decisions（对齐设计稿 §4.3 grilling 行的完成信号），未答的问题不写入 Decision。首次开工和回 Plan 后再入 Execute 都重新提取当前 PRD，与当前有效批准逐项核对后保存 entry_snapshot，再迁移阶段；只有首次开工同时固定 baseline_head。批准入口不能提前替代开工时点的这次核对。

PRD 改动不会自动扩充 plan.touch_paths；plan 被手改也不能反向授权 PRD。两侧不一致时，机械修订可经 equivalences 衔接并由入口重取同义快照；影响范围、验收、调用或取舍的变化回 Plan 重批。在此之前执行以最近有效批准为边界，但不允许带失配继续开工、Check 或 Finish。

开工按顺序核对：显式对象及本文 §6.1 接续资格 → 记录可解释及无未恢复动作 → 工作区归属与执行候选事实 → 本节规划提取/批准与模板标记 → touch_paths 安全、交付面准入（框架资产拒绝）及语义未决 → 无未决范围问题（按本文 §1.3 固定格式提取的问题全集均有对应 Decision 且当前有效批准存在；提取不可靠或存在未答项 → WF_SEMANTIC_DECISION）→ 依赖、暂停/挂起 → 基线/配置 → Git HEAD → 本节 verification.resolve(start) 及立即基本核验 → 本文 §11.2 的适用开工前步骤全部满足。每项失败返回本文 §11 的局部原因和出口，不先写业务文件。

**验证分时消费（verification.resolve）**：输入为当前批准 plan.verifications、工作流的具名来源声明（若有）和时点 point，point 唯一取 start/check/finish。先按 verification_id 关联、核来源结构/版本与当前批准调用一致（`existing_project` 的落点验证 `invocation/cwd` 必须与项目声明文件里的同 id 条目逐项一致——同名不等于同一检查，2026-12-02 盲审 #8；定义声明的验证在 Plan 里不得改成 `required: false`），再解析 cwd、输入及真实脚本/文件/设施，输出逐项 ready/blocked/needs_decision、具体缺失事实和来源哈希。批准与 Check 共用同一 `verification_identity_problems` 判据（consume_at、required、existing_project 的 invocation **与 cwd**）；`cwd` 与 `argv` 一起构成「同一条检查」——同一条 `./verify` 在不同包目录里跑的是两个检查，只比 argv 会让另一个包的绿灯替代目标包。Check 另核文件存在/声明块/同名 id 等文件面事实（r3 R4/R4b）。它是只读固定处理器，不写检查结果、不执行业务验证；不以“定义可解析”替代真实就绪。

- start：首次/再入 Execute 的 task.transition 必须对 consume_at=start 项调用处理器，缺失任一前置不得迁移；**输入存在性只在消费时点核**（`consume_at=check` 的输入在开工时文件可能正是本任务要产出的，开工不得因它缺失阻断；开工只核 `start` 项的目录/不可读这类消费前可修复的问题），可选且未被验收引用的项不进入开工门禁；**manual 项在 start 不执行、不阻断**（它没有 argv，语义是「人给结论」）：动作内记一条 `{verification_id, kind: manual, status: human_required, criterion}` 事实，真正的人判证据在 Check 阶段按 manual 规则要求 `decision`（2026-11-23 五轮复审 b-3：此前 start 无条件走命令通道，使合法声明必然报 `WF_VERIFICATION_UNREADY`）；argv 项记 `{verification_id, kind: argv, exit_code}`；批准 PRD 指定的立即基本核验也须实际执行并取证，证据引用纳入本次迁移 action 的步骤后置。check/finish 项可保持待解析而不阻断自举自身；依赖参数仍取既有发行缺省。
- check：task.check 对全部批准必要验证及被验收引用的项核实际就绪，再实际执行并写 check.commands/acceptance_results；**执行前核该验证声明的本地输入**（缺失/目录/不可读写进 `command.input_problems`，该命令按未通过计入结果与验收项，脚本退回默认样本的 exit 0 不构成对本次交付的通过）。consume_at=finish 只延后最后重核的时点，不豁免必要业务验证在 Check 中通过；缺就绪/结果不明就不能 pass。只有与验收无关、明确非必需的声明可留 not_run 并显示原因。
- finish：task.archive 在改归档终态前，对 consume_at=finish 及当前 Check 依赖的来源/输入再核版本与就绪，比较检查锚点。缺失、变化或此时新增必要检查就回 Check（涉及规划实质变化先回 Plan），不得在归档提交后补必要验证或把此处理器的 ready 当测试 pass。

调用结果由承载动作的 steps 后置和 evidence_refs 引用，重入重核真实来源，不建第二份命令注册库；普通只读查询可调用该处理器作诊断，不能写 action 或伪造检查通过。该算法只管理验证来源/就绪，实际执行的命令结果继续唯一保存在对应 Check 与任务验证证据中。

entry_snapshot 结构为 `{plan_version, approval_ref, prd_digest, touch_paths, head_at_entry, entered_at, preexisting_uncommitted}`：plan_version 是本次有效规划版本，approval_ref 定位实际人批准或已登记的机械修订衔接，prd_digest 为开工时重读 PRD 的字节摘要；touch_paths 从该批准版本的 PRD 重提取并规范化，顺序去重后保存；head_at_entry/entered_at 记录本次观察的 HEAD/Time；`preexisting_uncommitted` 为开工时刻的未提交路径全集（工作树与索引相对 HEAD 的并集，排序）、`preexisting_digests` 为同一集合逐路径的内容状态（`records.file_digest_state` 的摘要，或 `missing`/`unreadable` 归因）；写者均为开工入口（同一 action 内与快照一起写入），消费者是范围分类的「开工后新出现」判定（本文 §3.5 的 `new_since_start`：路径不在集合内，或集合内但摘要与开工时不同）与开工事实 `preexisting_in_scope`；字段缺失或非法时 fail-closed——该任务的 c 路径全部按"开工后新出现"处理，不静默当作无关外来放行。摘要只覆盖开工时刻已脏的路径，不给洁净路径建历史摘要。本次迁移动作由 task.action 与 write_mark.action_id 对应，不在快照内嵌自身 action.id，避免幂等键输入自指。入口在同一 action 内完成快照写入与 Execute 迁移，中断按原前后像恢复，不出现进入 Execute 却无对应快照的合法态。再入以新快照替换当前 entry_snapshot，旧快照由原规划快照、动作与 Git 保留，不改变首次 baseline_head；再入前先按上一快照复核 `new_since_start` 并处置，未处置的面外改动不得被新快照洗成既有状态。

在 Execute/Check/Finish，批准范围取 entry_snapshot.touch_paths，不能只取后来可变的 plan.touch_paths；同时必须核当前规划有效性。若只是机械修订衔接，原 entry_snapshot 保持开工事实，核 equivalences 的完整版本链及两端规范化 touch_paths 相等后可继续；范围变化或无法核同义时回 Plan 重批并再入，不能自动改开工快照。本文 §3.2 和本文 §3.5 的检查锚点包括 entry_snapshot 的规范 JSON 摘要与当前有效 plan.version，门禁 1 核二者对应关系。未开工时 entry_snapshot=null；已开工而缺失/冲突时走恢复，不从当前规划倒填过去的开工事实。

baseline_head 仅首次从 not_started 进入 Execute 时固定；in_progress 回 Plan 后再次进入 Execute 保留原值。这避免遗漏重新规划期间的外部变化。扫描区间始终从首次基线到当前 HEAD，先用 Git 路径过滤仅呈现与当前范围/触碰集合相关的未归属提交；任务归属仍只取 trailer/人裁和继承记录，区间增长不追认授权。缺失/不可达的原基线走锚点核对，不用当前 HEAD 静默替换。

初始化/接入只豁免活基线/项目配置已经存在；参数取同版发行骨架，已批准 PRD 给可立即执行的基本检查。自行建立的测试设施在建成后参加 Check，不作为自身事前前置。工作流实例可先创建规划，但无基线时首个任务步骤必须 initialize/bootstrap；前置人判步骤不能改交付。接入仍需人实际调用 bootstrap。

模板占位集合首版为 `{{WF_REQUIRED:<field>}}` 和 JSON 已知必填字段中的字符串 `__WF_REQUIRED__`；每份模板登记哪些字段/段落必填。校验只检查模板声明的待填位置，不因业务说明讨论 TODO 或字符串示例而误拒；新版本模板标记随发行一起版本化。规划必填还核非空和类型，删除标记留下空值不能通过。

## 3. 路径、归属与检查对象

### 3.1 路径安全与 glob

仓库相对的交付、spec、工作流引用与 touch_paths 先按设计稿 §6.1 的拒绝条件检查：绝对路径、`..` 段、反斜杠、控制字符非法；空路径不是可写文件。执行器配置和显式投放根使用各自的路径规则，不套此相对路径限制。分隔符规范为 `/`，消去 `.` 与重复分隔符，不改大小写或 Unicode 正规形。glob 按路径段匹配：`*`、`?`、`[...]` 使用标准库 fnmatch 的段内语义；整段 `**` 匹配零或多段；其他字符按字面，不因作用域标记或非 ASCII 被拒。普通 `*` 不跨 `/`，不隐式排除点文件。未闭合 `[` 按字面匹配，不临时新增形状 allow-list。

匹配前解析字面前缀，命中后解析现有路径各段；不存在目标取最近存在祖先的真实位置加剩余字面段。自仓库根向下核涉及祖先的 `.git` 目录或 gitfile，根自身 `.git` 合法，遇嵌套根停止，不读取其中内容。符号链接的目录目标须仍在同一仓库边界；文件内容指纹使用链接本身的目标字符串，不跟随读外部内容。坏链/无法确定边界只阻断相关操作，删除旧路径可用原提交的文件类型/路径事实核范围，但不把历史内容作为当前指纹。

项目控制面 `.wf/` 内写入落点须能确定为本项目数据/资产，不通过符号链接把写入引出项目边界。宿主 skill 根一律落在目标项目内，不设项目外投放根（2026-11-05 人裁）；项目内根同样不允许借其内部符号链接转写未授权位置——声明根的投放不等于允许从项目内符号链接越界。

touch_paths 任一非法条目拒绝批准/开工；**交付面准入**：`.wf/` 下除 `protocol/project_data.json` 声明的项目数据外、以及安装记录登记的投放目标（各平台 skill 副本、框架脚本等）都不是任务交付路径，按 `WF_PATH_INVALID` 拒绝并给「`wf upgrade --export-deviations` → 源仓库修复发版 → 升级回项目」出口；判据以字面前缀与安装目标匹配，纯通配起始的模式不在此判定（其 vendor 命中仍由 Check 的交付集合排除）。spec.paths 非法项逐条失效并可见报告，整个 metadata 解析不可靠时该文件不可路由。无合法 paths 的 spec 仍可由索引/策展显式加载。语法命中而范围意图存疑输出需人裁决，不自动扩大 glob。

### 3.2 内容指纹

单项为 `{path, exists, kind, executable, digest}`：kind 为 file/symlink/deleted；file.digest 是文件原始字节哈希，symlink.digest 是链接目标字节哈希，deleted 的 exists=false、digest=null、executable=false。可执行位按任一执行位存在编码为 true；目录不是交付文件项，展开其实际文件，涉及未支持类型（设备、套接字等）报告不能核验。

**task.check 的固定步骤顺序**：① 范围核对（候选路径分类、外部变更核对与治理面声明核对，见本节末）→ ② 消费本文 §2.3 的 verification.resolve(check) → ③ 按批准验证实际执行并写 commands/acceptance_results（**不复用** `execution.verification_runs` 的历史运行：该记录只覆盖交付内容/验证定义/锚点，命令实际读取的输入不在锚点内，复用会把"输入已变、现在会失败"的验证判成通过；`--run-verification` 只作红证据与取证，Check 一律现场重跑——2026-12-02 二次审查 a2） → ④ 可选内部自审（普通/复杂任务的 notes 都可省略、不阻断；复杂任务的外部审查在 Check 后单独进行）→ ⑤ 写 check 结果与指纹。范围核对不通过时不执行 ②–⑤、不产生可 pass 的 check，也不得发起审查（本文 §9.1 的发起前置依赖有效 Check）。双轴结论与 `tdd_evidence` 的**输入文件**在③之前解析：先核共同绑定（`check_anchor`/`content_digest` 形状及与本次 Check 一致），缺失/不可读/共同绑定失配时整份 notes（含 TDD 证据）不采用，按 facts 补齐或重新取骨架或省略重跑；共同绑定有效时双轴按可选自审核形制——缺轴记 `mode=not_required`、TDD 证据仍进定稿，显式给出的轴仍须合法结论（2026-12-10），仅轴字段不合法只记 `review_notes_problem` 事实、双轴不采用但不丢弃绑定有效的 `tdd_evidence`；均不阻断 Check（必需 TDD 证据因此缺失时按 TDD 判据阻断）。自审结论 `pass`/`fail`/`undecided` 都只作记录事实、不进入 Check 通过判据，依据须为实际依据（空或骨架 TODO 占位按输入问题、双轴不采用）；**复杂任务推荐验证先行两段式（D-B，2026-12-21）：`--prepare` 取得批准验证证据 → 实施者自审写双轴 notes（`--review-notes-draft` 只预填锚点/内容摘要）→ `--finalize --review-notes` 定稿；单段自审先行（调用前写好 notes 再由单段 Check 现场验证）同样合法**。验证结果是证据，不是自审结论：测试通过不等于双轴自审通过，`standard`/`requirement` 结论与 `basis` 由实施者填写，机制、验证退出码和外部审查报告都不自动填充或推导（设计稿 §6.5「实施/修正主体原则」）。④在验证结果到齐后复核形制并写入⑤，锁外执行期间输入变化即 `WF_CHECK_STALE`。notes 必须带 `check_anchor`（`--review-notes-draft` 预填，同时带 `content_digest`）：准备段把两者与本次 Check 的锚点/内容摘要比对，不一致 → `review_notes_problem` 事实、notes 不采用（按骨架重写后重跑；不写自审可省略），不阻断 Check——修复、replan 换验收或 spec 更新后沿用旧 notes 都不被接受，结论始终对应本次证据（2026-12-02 盲审 #4/#5）。Check 对象为设计稿 §4.2 的触碰路径与规则输入并集；每项标用途 delivery/spec/baseline/config/workflow_snapshot，集合按路径去重排序。其他受控任务或**未归属外部提交**触及本任务批准触碰面的路径也并入内容域（不进交付/提交面）——首次 Check 审过它之后，同路径再被外部提交修改，旧 Check 必须失效（不能只纳受控任务提交）。**实例任务的 Check 对象另含该步骤声明的 `step_artifact`**（按实例专属落点解析）：产物是这一步验收过的内容，不纳入指纹则 Check 之后替换产物不会让旧 Check 失效（r3 后续审查 b.1）。保存 `paths_digest=H("wf-check-paths-v1", C(paths))`（paths 为本次 Check 对象的实际触碰路径集合，去重排序）与 `content_digest=H("wf-content-v1", C(items))`（items 为本节指纹项）；检查锚点是本节唯一编码的独立哈希域 `check_anchor=H("wf-check-anchor-v1", C({plan_version, entry_snapshot_digest, touch_paths_digest, paths_digest, content_digest, acceptance_digest, spec_versions, baseline_digest, config_digest, workflow_snapshot_digest, control_plane_digest, verification_inputs_digest}))`，键集合逐键对应检查事实来源：plan_version 为当前有效批准的 plan.version（经等价链归一：当前 plan.version 可沿本文 §1.3 的 equivalences 完整版本链归一到既有批准版本时，取归一后的 plan_version——机械修订不改变锚点，语义变化回 Plan 重批后版本链断开、锚点随之变化）；entry_snapshot_digest 为本文 §2.3 entry_snapshot 的规范 JSON 摘要；`touch_paths_digest` 为当前有效批准（经等价链归一）的规范化 touch_paths 集合哈希，表达设计稿 §4.2 的「批准触碰面」，机械修订下不变；`paths_digest` 为上述实际触碰路径集合哈希，表达同一节的「同一触碰路径集合」，实际路径增删即改变；`content_digest` 为指纹哈希；acceptance_digest 为本文 §2.3 定义的验收摘要（经同一等价链归一）；spec_versions 为当前命中/策展 spec 的 {path, digest} 排序集合；baseline_digest 与 config_digest 为当前项目基线、有效项目配置的指纹；`config_digest=H("wf-config-anchor-v1", C(配置去掉不参与判定的键))`——`spec_verify_days`（提醒口径）、`spec_output_codepoints`（spec 读取/输出预算）与 `tdd_default`（规划时解析为 `plan.tdd`，Check 只读 `plan.tdd`）不参与 Check 判定，故不进锚点（已退役的 `debug_repeat_threshold` 不再有旧键豁免，按普通未知键处理并参与锚点）（其余键逐键参与，新增键默认参与；配置读不出时退回文件字节摘要），2026-12-07/2026-12-10 修订 D2 的窄例外；workflow_snapshot_digest 为影响本次执行的工作流定义快照哈希（无实例上下文时为 null），计算为 `workflow_snapshot_digest=H("wf-workflow-snapshot-v1", C({run, definition_digest, snapshot_digest}))`——run 为实例 id，definition_digest 取实例记录 `definition.digest`，snapshot_digest 取实例记录 `definition.snapshot_path`（缺省 `.wf/workflow-runs/<run>/definition.md`）的当前字节摘要；实例任务缺记录或快照不可读时输出 `WF_RECORD_INVALID`，不折成 null；`verification_inputs_digest`（2026-12-02 R3，常开键）为**必须执行的验证项**所声明本地输入的内容指纹 `verification_inputs_digest=H("wf-verification-inputs-v1", C({path: {digest, cause, reason}}))`——收 `input_refs` 中**所有解析成立的项目内真实文件**：`from: project` 的项目相对路径；实例 `from: input` 且定义声明为 path/artifact_ref 的取值（`artifact_ref` 的值本身是引用对象，按 project/step 递归解析，不与 `path` 共用"必须是字符串"的假设，2026-12-13 F03）；实例 `from: step` / `from: action` 按本文 §7.1 统一消费规则解析到的前序步骤/本任务前序动作产物文件。同一份真实文件不论用哪种合法引用描述（`from: project` 与 `from: step` 指向同一路径、`input → path` 与 `input → artifact_ref`），都得到同一条输入身份与同一个失效结果（2026-12-13 F01）。`secret_ref` 不读取、不记录、不进摘要。**解析语义只有一份**（`check.resolve_input_ref`）：批准期用同一函数拒绝不可消费的声明——绝对路径/`..`/`~`/反斜杠/空值按 `WF_PATH_INVALID`、普通任务使用 `from=input/step/action` 按 `WF_USAGE_INVALID`（事实逐条给 `from`/`declared`/`fix`）；实例任务在批准期另核声明面——引用的步骤/动作是否存在、是否**严格早于**消费方、该步骤/动作是否声明了该产物（`WF_USAGE_INVALID`，自引用与后续步骤同样拒绝，2026-12-13 F02），真实结果（步骤 `satisfied` / 动作 `done`，或合法略过且为该消费方声明了 `replacement`/`unused`——两者都是合法分支）与文件现状在消费时核（`WF_DEPENDENCY_UNMET` 只留给"既未正常完成、也无已确认映射"）；执行期就绪核对与锚点身份用同一函数解析，解析不成立的条目在就绪核对里作为该验证的问题报出（该验证不通过），不再出现「批准时接受、执行时读取、锚点时静默跳过」（2026-12-13 P01——此前批准/锚点/开工三处各写一份解析语义）；逐路径经 `file_digest_state` 三态归因、cause/reason 原样入摘要，无声明输入时为空集合常量哈希，该键恒非 None；它不并入 `content_paths`（不污染交付集合、审查材料与人工验收的 `content_paths` 语义）；`control_plane_digest`（2026-11-22 三轮 W2-2，常开键）为 vendor 脏路径集合（本文 §3.5 候选分类 v 桶，唯一来源 `classify_candidates`）的内容指纹 `control_plane_digest=H("wf-control-plane-v1", C({path: {digest, cause, reason}}))`——逐路径经 `file_digest_state` 三态归因、cause/reason 原样入摘要（读取归因是锚点事实，不折 None），v 桶空时为空集合的常量哈希、非空时随 vendor 内容变化；该键**恒非 None**，不进锚点缺项例外清单。伴随呈现键 `control_plane_paths`（2026-11-22 五轮审查增）只保存 v 桶路径集合快照，**不进 check_anchor 白名单、不参与哈希**——digest 失配时 drift 输出并排给出路径清单，"变了什么"可归因。Check 流程把已算分类传入锚点计算（`anchor_parts` 的 `classified` 参数，与 `delivery_set` 同型）；只读调用面（judgments show / archive --draft / stop --preview 等锚点计算）缺省自行分类——只读面每次多一轮分类扫描的成本如实可见，不静默省略。分类的归因口径：`classify_candidates` 的契约错误（入口快照问题，`WF_RECORD_INVALID` 等）原样传播、不改写归因；仅非契约异常归因为 `WF_SCOPE_UNRESOLVED`（reason=control-plane classification failed），不折成缺锚点输入的 `WF_APPROVAL_MISSING` 误归因。**一次性失效声明（W2-2）**：新增锚点输入使既有 Check 一次性全量失效——升级到含本键的版本后旧 pass 不再有效，需重跑 Check（`WF_CHECK_STALE` 既有语义，不新增阻断码）。路径用途标注是呈现标注，不进入锚点输入。当前存在状态一律来自工作树，HEAD/暂存区状态另列，不代替内容。

扫描开始/结束比较路径集合和指纹，文件读取前后比较可观测元数据；检测到变化重取或报对象变化。相同元数据下的对抗替换不在防护承诺内；测试期间已知环境/依赖变化即使未体现路径差异仍使相关检查失效。

### 3.3 提交归属与未提交路径

读取本任务 baseline_head 至当前 HEAD 的可达提交和明确登记的继承提交；提交 trailer `wf-task: <id>` 或当前会话按证据的归属裁决（source=ai:* 可自决；证据冲突或改变承诺才人签）是任务归属依据。一个提交同时出现冲突 id/裁决即交人核对。按 Git 路径差异读取增删和改名两端；不依赖 rename 相似度把旧端漏掉。归属裁决仅指向未归档任务，继承路径保存原来源引用，不给原提交改 trailer。

当前未提交路径从工作树与索引相对 HEAD 的并集取得，包括未跟踪的拟交付文件；明确忽略的缓存不计，已批准交付被 ignore 遮住则报告需处理，而非强制暂存。每条先核是否为固定职责控制记录或未结维护组，再核当前 entry_snapshot.touch_paths，并按本文 §2.3 核当前规划与开工快照的对应关系；交叉认领或语义存疑需人裁决；Check 期按本文 §3.5 的 Check 范围核对处理未提交路径全集与本任务已提交触碰路径。未开工任务只能按批准规划预览拟触碰范围，不能凭预览取得交付写入权限。命中宽 glob 不能覆盖原有外来改动归属，开工时的逐路径边界事实优先保留。

最终触碰集合＝本任务标记提交路径 ∪ 归属裁决路径 ∪ 替换继承路径 ∪ 当前明确归属路径。未归属提交与范围无交集则不阻断；有交集按外部变化核对影响，确属遗漏才由人裁决归属。baseline 不可达时按历史锚点核对处理，不改为扫描全部历史追认。

### 3.4 规划与基线变更

规划的机械修订建立版本衔接记录，**AI 可记录等价理由并继续**（`source=ai:*` 或可选留痕），不再要求人签；实质变更清当前批准适用性并回 Plan。基线/项目配置提案包含旧指纹、目标内容及批准引用，入口核对象/范围后以 baseline.apply 在当前 task.action 固定活文件的前后像和批准引用，按本文 §5 成组应用/记录中断；更新内容后重新检查。**提案内容来自工作树草稿**（`--files` 从工作树读内容），人批准的是 `proposal_digest`；应用时内容已一致则回显 `written=[]`/`skipped`，这是幂等核对而不是“先批准后写入”的写入门。人已批准的基线变更不再被旧基线的同一条规则反向否决；其他权限与安全边界照常核验。**应用前核正文不含模板占位**（`{{WF_REQUIRED:...}}`）：占位基线是空壳，不是已核实知识，`baseline-apply` 与 Check 同判据拒绝（设计稿 §3「骨架示例是模板」）。

初始化的 `python_executable` 首次写入须在批准 PRD/基线提案逐项列键和值；骨架不提供该键的示例值作为实际配置。原项目键失效或删除走原配置通道/repair，不通过换低优先级执行器掩盖配置失效。

**治理面机读块（唯一定义）**：基线文件内以唯一标记 `<!-- wf-governance:v1 -->` 加紧邻 `json` 块登记治理面，块内容为 `{paths: [仓库相对 glob…], reason, decided_by, decided_at}`：paths 复用本文 §3.1 的安全路径与 glob 语法并逐条独立生效，其余三项记人审定理由、审定者与时间。写者：初始化/bootstrap 在首次落盘基线时按已批准 PRD 生成初版（无治理面时写 paths 为空的块，不省略块），此后只随 `baseline.apply` 的人审提案成组变更（对齐设计稿 §3 的「由人审定」），不靠手改块改变判定；块缺失、不可解析或全部条目失效时治理面记为**不可用**，不当作「无治理面」。判定与出口按下述三项，其他章节只引用、不重定义：

1. **复杂度条件①**（设计稿 §4.3）：以当前批准 plan.touch_paths 与 paths 按下述固定顺序判定，结果与依据写入 plan.complexity_reasons 的 `fact`——a) **见证**：取当前工作树中匹配治理面条目的实际路径（按本文 §3.1 有界解析；2026-12-01 订正：实现自 2026-11-05 起对字面/通配两种治理条目统一走一次全树只读枚举——字面前缀定位分支与通配枚举的行为等价故被合并，本句旧文"只遍历命中位置、通配段才全树枚举"与实现漂移，按实现订正。全树枚举为只读 git ls-files/os.walk，单人单仓规模可接受；大仓延迟作为 dogfood 观察项登记），任一同时被 touch_paths 条目匹配即记 `hint`（2026-12-21 产品裁决：只作提示），fact 记 `witnessed` 及见证路径；b) 无见证且全部模式组合可证不相交（任一侧是**纯字面路径**时直接按匹配判定；两侧都含通配时按本文 §8.5 的完整字面前缀规则），记 `false`，fact 记 `disjoint`；c) 无见证且不能排除重叠，记 `hint`，fact 记 `prefix-unexcluded`；d) 治理面不可用（**初始化/接入任务例外**：`bootstrap-not-applicable`，按可用事实分级，不强行按 complex），记 `unknown`，fact 记 `governance-unavailable`。治理面条件只产生 `hint`、不单独提出 complex；其余条件任一 `true`/`unknown` 提出 complex，由人复核并记录来源/理由，不以人签阻断批准。**`unknown` 只表示输入不可用，不表示「无法排除重叠」**。
2. **声明判定（范围闸门、Check 期与最终门禁 1 共用；Check 期执行点见本文 §3.5 的治理面声明核对）**：对每条实际落入治理面条目 g 的交付路径 r，须在当前批准 entry_snapshot.touch_paths（经等价链归一；开工后它与批准 PRD 的 touch_paths 同一批准面）中存在条目 p，使「p 匹配 r（字符串相等优先、否则 glob；文件名可含 `[` 等字符）且 p ⊆ g 可证」成立——存在量词绑定在这条被核路径上，不能由任意一条落在 g 之下的窄条目代为满足。**可证包含（唯一定义）**：把 p、g 按 `/` 分段，枚举 g 的通配段 `**` 跨 0 至剩余段数的全部对齐；每种对齐下要求 p 的字面段被 g 的对应段模式接受、p 的段内通配段与所对齐的 g 段逐字符相同或该 g 段为 `**`、p 的 `**` 段须与 g 段同为 `**`，且全部段对齐完毕。存在一种这样的对齐即为可证包含；无法证明时按未声明处理（宁交人裁决，不擅自放行）。由此 `src/**` 不构成对 `src/api/**` 的声明，`config/**` 不构成对 `config/**/schema.json` 的声明，`src/api/**` 也不构成对治理面文件 `src/api/contract.ts` 的声明；PRD 正文叙述同样不构成声明。未声明即阻断并交人裁决（`WF_SCOPE_UNRESOLVED`），出口是回 Plan 在 touch_paths 补出可证包含的条目并重新批准。本判定只作用于**实际**落入治理面的路径，不因宽 glob 的覆盖面扩大，因此不改变不触碰治理面任务的确认次数。
3. **非法与不可用**：非法条目按本文 §3.1 逐条失效并可见报告，其余条目继续生效；全部条目失效或块不可解析时治理面不可用——条件①按第 1 项 d) 记 `unknown` 并按 complex 提出，声明判定输出 `WF_SEMANTIC_DECISION` 待核、不判 pass，Check 期按本文 §3.5 的治理面声明核对执行（该项不通过时不继续执行验证步骤），待块修复或人确认后重核，不静默当作无治理面。

基线文件名与块落点由实现方案固定，块以标记唯一定位，不按标题文字猜测。

### 3.5 Check 记录与有效性

check 结构为 `{id, anchor, paths_digest, content_digest, started_at, ended_at, result, commands, acceptance_results, internal_review, tdd_evidence, invalidation}`。anchor 为 `{check_anchor, rule_version, parts}`：check_anchor 按本文 §3.2 的定义计算（哈希域名与键集合见该处，覆盖批准/entry_snapshot/触碰面/验收、触碰路径集合与指纹、相关 spec/基线/有效配置、影响执行的定义快照与 vendor 控制面指纹），rule_version 为本次检查所用的框架规则兼容标识、取本文 §10.2 的 effective_rule_version；`parts` 为本次锚点各输入的取值快照（与 check_anchor 同源写入，只作"失配时列出差异"的第二端）。旧记录缺 `parts`（null）时差异不可得，输出 `diff_unavailable` 并只报失配事实，不得用当前工作树反推旧值。本文 §11.2 回执 P 中的 check_anchor 指 anchor 的内容哈希部分。`paths_digest` 与 `content_digest` 为本次检查对象集合与指纹的摘要，与 check.anchor 的对应输入同源写入，单列保存以支持审查锚点核对、复盘与人工核对（设计稿 §4.2 要求 Check 保存内容指纹）。两者不参与新鲜度判定：新鲜度一律按本文 §3.2 重算 check_anchor 后与 check.anchor 比较，不一致即 `WF_CHECK_STALE`（旧结果失效、重检或重审，旧记录按原样作为当时证据保留），不得以当前工作树的重算值反判旧记录非法；`WF_RECORD_INVALID` 只用于 check 记录语法/必需字段不可解析。合法内容变化只使旧结果失效，不升级为结构修复。commands 每项包含 `{verification_id, invocation, cwd, input_refs, required, started_at, ended_at, exit_code, status, summary, evidence_ref, log_digest, log_bytes, log_truncated}`；输入引用不复制凭据，日志摘要按秘密边界脱敏。`evidence_ref` 指向的日志保存**完整遮罩输出**（不只最后一行摘要）；单次日志上限取机制常量（头 64 KiB + 尾 192 KiB），超出时保留头尾并写入 `[wf-log-truncated kept=<n> dropped=<n> total=<n>]`，记录内仍只保留 summary 与日志摘要——截断必须可见，复核不依赖人是否另存了终端输出。

status 取 running/passed/failed/not_run/not_applicable；未结束的命令记 running 且 ended_at=null。必要项只有实际结束且成功才可判 passed；not_applicable 要有与批准验收对应的理由，不作为用无关测试补位的通道。internal_review 为可选自审输入：省略不阻断；给了轴就核其形制（结论取 pass/fail/undecided、依据须为实际依据，空或 TODO 占位拒绝），结论不进入 Check 通过判据；两轴不齐或轴字段不合法只记 `review_notes_problem` 事实、不阻断，共同绑定有效的 `tdd_evidence` 仍进 Check 定稿；共同锚点/内容摘要缺失或失配时整份 notes（含 TDD 证据）不采用。result 取 pass/fail，尚无完整结果则 null。

commands.verification_id 必须命中本次 plan.verifications 的唯一 id，invocation/cwd/input_refs/required 与批准项一致；每次 Check 对每个声明至多保存一个最终结果，调试重试过程用 evidence_ref 引用，不能用其他命令同名顶替；单次 Check 内的调试重试不产生多条 check_history failed 条目（每声明只存最终结果，重试到绿的形态不进入本文 §8.1 的机械检测口径，由 Execute 期声明兜底承载）。必要集合从批准规划计算，不能从实际结果里标 required 的子集反推。缺失必要结果、未知 id、重复最终结果或调用失配均不能 pass。argv 项 passed 须 ended_at 非空且 exit_code=0；manual 项 exit_code=null，须有同对象的人决定证据（决定须绑定经本文 §1.3 等价链归一的规划版本或批准对象摘要，以及当前 `content_digest`）；人工验证项声明了本地 `input_refs` 时，决定还须绑定 `inputs_digest=H("wf-manual-verification-inputs-v1", C({path: {digest, cause}}))`（`--decision-draft` 按当前声明输入预填）：声明输入变化或缺失后旧决定不能重新证明通过，无关输入变化不触发重复确认；未声明本地输入时为 null；声明输入缺失按 `input_problems` 阻断该项；批准的不适用项以理由与适用依据记录，不伪装执行成功。

acceptance_results 每项为 `{acceptance_id, verification_ids, decision, conclusion, evidence_refs}`，逐项覆盖当前批准 acceptance，不能遗漏或添加未知 id。verification_ids 与规划声明一致且其必要结果通过；列表为空时 decision 必须是针对该 acceptance_id、**经本文 §1.3 等价链归一**的规划版本（或批准对象摘要）、当前 check.anchor 与**当前 `content_digest`**（= status 的 `delivery.content_digest`；status 的全任务摘要与分项摘要取同一内容域——交付集合 + 谱系受验路径）的实际人判 Decision，证据直接存于本项，不借内部自审结论补位。conclusion 取 passed/failed/pending；任一 failed/pending 或所需证据缺失使 Check 非 pass。该验收人判不替代最后人调用 finish，未改变业务验收也不凭空增加独立 reviewer。

只有批准规划的验收项显式声明 `requires_tdd_evidence: true` 时，tdd_evidence 才是必要验收（必须由已采信条目逐项覆盖每条此类验收项引用的验证 id 之一，未覆盖/无已采信证据阻断 Check）；只选择 TDD 策略（`plan.tdd=true`）或未声明该验收要求时可选，提供时仍核引用。数组逐条采信：已采信条目写入 `check.tdd_evidence`，不可采信条目记 `rejected`（索引与原因）事实，原因与状态随 `tdd_evidence_problem`/`tdd_evidence_status` 落盘；必需验收已覆盖时附带的无效/有效可选条目不否决 Check，未覆盖仍阻断。保存数组 `[{assertion, red_command_ref, red_reason, green_command_ref, properties}, ...]`（每条覆盖一个验证项，可多条；无旧单对象格式兼容），核确有针对同一行为的红/绿运行，红不是环境启动失败，properties 分别说明可红、确定性、快速、可无人执行的依据（必须是四键对象；空串/TODO 占位拒绝——2026-12-02 五轮审查 b-A1/C3）。关闭时为 null；文档/调查按设计稿 §4.3 以独立可观察产物验证，记录适用性，不人为造失败命令。它不替代必要验证或内部双轴审查。已采信且绑定当前 Check/交付的 internal_review 两轴结论（含 `fail`/`undecided` 与 basis）在 task-check 成功 facts、status/ready/gate（含 gate --run 的当前任务视图）与 archive --draft 摘要展示；仅在当前锚点仍等于该 Check 锚点时投影为当前结论（Check 后交付/规划/spec/配置变更未重检时不展示旧结论）；未采用/过期/形状错误/缺依据的 notes 只在 `review_notes_problem`，不冒充有效结论，该展示不进入通过判据。

**未提交验证输入的事实面**：`verification_inputs_commit_state` 按 `verification_input_paths`（**已声明**的 `input_refs` 与观察证据）逐个判断是否随提交走：在 `git status` 未提交集合里，或**不在 HEAD 里**（被 `.gitignore` 忽略的本地 fixture 也在此列；工作树与 HEAD 都没有的按输入缺失归因，不算提交缺口）；排除本任务记录目录与框架自有资产（不是交付提交面）；`not_committed` 再按本任务提交授权覆盖（`uncovered_commit_paths`）取差；不在工作树的已声明输入进 `missing`（验证可能回退默认样本或跳过用例而仍绿，是否支撑验收由 AI 判断）。未声明的输入（导入模块、被忽略 fixture）不在覆盖面——空列表不构成“交付提交可独立复现”的证明；`archive`（`--from-draft`/`--decision`）的成功回执同样带这份事实。消费者：`task-check` 的 facts（`verification_inputs` 与 note）与 `archive --draft` 的 `verification_inputs`/`next`——只报事实与出口，不阻断 Check 或归档；读取失败如实报 `unavailable`，不折成空集。

保存协议与计算有效性：Check 入口在同一次原子动作内、写入新 check 结果前，将旧 check 记录移入 task.check_history（按 check.id 定位，不删不改历史条目），failed/not_run/中断的记录与带 invalidation 的失效 pass 一并完整保留。当前锚点核对仍用 check；重复调试计数只从 check_history 的 failed 最终结果条目与 execution.verification_runs 的 failed 运行求和——该计数只服务本文 §8.1 的诊断提醒，不产生复盘触发。计算有效性为：当前 anchor 与检查保存值一致，当前规范覆盖/命中规则有效性成立（Check 后新增的损坏命中规则即使未进旧锚点也阻断复用，`C1_check_valid=false`，与规范门禁同判据），逐项必要检查通过（内部双轴为可选自审，结论与依据只作记录事实、不参与通过判据），且无已知外部影响或未决项。失效的旧 pass 保留原结果并给 invalidation 的事实，派生有效性为 false，历史证据留在 check_history；不删除历史结果或把文件还在当有效。框架规则集改变须核兼容声明，影响门禁的项重跑。修复后的验证形成新 check.id，旧记录已按上述协议入 check_history，旧审查不自动沿用。check_history 是任务记录自身字段，不新增独立生命周期账本，周期巡检/统计不单独消费它。

**Check 范围核对（唯一定义）**：核对由三部分构成：候选路径分类、外部变更核对与治理面核对；结果都随 check 记录保存。治理面核对核每条实际落入治理面的交付路径有可证包含的批准条目（`declaration_violations`，仍阻断未声明路径）；**实际交付命中治理面只作提示（`governance_actual`）**，不再强迫 plan 非 complex 的任务回 Plan 重批 complex（2026-12-21 产品裁决：风险/契约是否变化由 AI 判断；项目明确规则要求审查时才强制）。**其他受控 wf 任务的提交不是外部提交**：带 `wf-task: <其他任务>` trailer 且触及本任务触碰面的提交只进 `other_task_commits` 事实，不要求逐条 `diff_digest`/验证/人签；无 trailer 的外部提交仍按原核对。归档提交前另核另一个在途任务是否也把**同一路径**列为待交付；字面路径直接比较、通配展开超阈值时标 `unexpanded`（已可确定的字面相交仍回显），旁系记录损坏只列 `unreadable` 事实；结果只作 `touch_overlap` 事实回显，不阻断归档，归属由 AI/人按事实判断。同一文件、双方都在途且均无未处置 `stop --keep` 登记时，先归档方提交整文件、后归档方以 `committed_by_other_task` 过 `task.work-satisfied`（事实含提交与路径），不因文件相交阻断任何一方；只有对方显式登记未处置 WIP（`handoff.wip`）才要求先表态。

**候选路径分类**：候选路径集合＝本文 §3.3 ¶2 的当前未提交路径全集（工作树与索引相对 HEAD 的并集，含未跟踪拟交付文件，扣除明确忽略项）∪ 本任务标记提交、归属裁决与继承所得的已提交触碰路径（含改名两端与删除路径）；批准面＝当前批准 entry_snapshot.touch_paths。最终触碰集合（本文 §3.3）是本集合中归属本任务的部分，归属仍按本文 §3.3 判定。逐路径按下述顺序分类（先命中者生效、每条路径恰好落入一类；次序与本文 §3.3 的既有核对一致——先判归属与特殊组，再判是否落在批准面内，不能用 glob 命中代替归属判定）：a) 属未结维护组（本文 §4.5 登记的精确路径组）→ 保留：不阻塞、不纳入本任务提交组、不得被本任务重分类，提交与其他处置按本文 §4.5；b) 属固定职责控制记录（成员范围见设计稿 §4.2 工作区边界段：本任务的规划/控制记录、其他在途任务的 `.wf/tasks/<dir>/` 记录（该目录 task.json 可解析出任务 id）、当前实例/绑定/写权记录及本次依赖动作的关联控制记录；分类口径见本文 §4.4）→ 不阻塞，单列为待提交控制组；其他任务的记录只归该任务提交，不进入本任务交付面；c) 不属于本任务、且不与批准触碰面相交的未提交改动（含其他任务与外来改动）按**开工快照**分两面：**开工前已存在**（∈ `entry_snapshot.preexisting_uncommitted`）→ 默认忽略（2026-12-02 人裁）：不阻断开工/Check，作为 `ignored_foreign` 事实报告，不进入交付面、内容指纹、审查材料与提交面；**开工后新出现**（∉ 该集合，含旧记录缺字段的 fail-closed）→ 不能证明与任务无关，Check 只把它作为 `unattributed_new` 事实回显（2026-12-05 收敛：不阻断、不判陈旧），要交付须扩面（自己的活）或人签排除/实际处置（别人的活）。只有人明确要求处置时才把声明落成**摘要绑定的排除记录**（`task.execution.workspace_exclusions`：路径、记录时的 exists 与内容摘要、理由与人的确认），分类时只把摘要仍匹配的路径移入 x 档；x 档同样不进交付面、内容指纹、审查材料与提交面，也不解除换对象/实例下一任务/升级的工作区边界；被排除路径内容一变即失配、回到 c 档（仍按"忽略"处理，报告可见；排除不是永久豁免）。排除声明只接受具体路径（不接受 glob），声明人须按乙口径给出 `by=human:<来源>`/`at`/`quote`/`source`；路径不在 c 档时整批拒绝、零写入。**执行期间新出现的路径不属于本项**：Check 定稿段与准备段按同一 `new_since_start` 判据复核（含开工前已存在、但检查期间内容变化的面外路径），命中只作 `unattributed_new_during_check` 事实并回显（不判陈旧）；再入开工前先按上一快照复核 `new_since_start` 并处置（不得靠重拍快照洗成既有状态）；归档不另设阻断（无关外来按设计稿 §4.2 默认忽略，提交入口只提交本任务待交付集合，不捎带；2026-12-02 六轮审查 b2 的边界）；d) 归属语义存疑 → `WF_SCOPE_UNRESOLVED` 交人裁决（阻断）；e) 归属本任务（标记提交、归属裁决、替换继承或当前明确归属）且命中批准触碰面 → 范围内；触碰面匹配按**条目是否为真实路径**分流：条目存在（或是当前候选路径之一，覆盖删除路径）时按字面只命中它自己（文件名可含 `[`/`*`，如 `app/items/[id]/page.tsx` 不会顺带命中 `i`/`d`），否则按 glob（2026-12-10 复核）；f) 归属本任务但不在批准触碰面（已提交或未提交，含改名新端与旧端、删除路径）→ 确定性越界，输出 `WF_SCOPE_VIOLATION` 阻断，出口是回 Plan 扩范围或经人确认必要变更后重新批准，不自动扩 glob、不追认提交。

**适用范围（初始化/接入任务的分类豁免，2026-11-29 登记）**：候选路径分类只在普通任务（kind=ordinary）的开工/Check 执行。初始化/接入任务（kind=initialize/bootstrap）不做候选路径分类：它们的对象就是清点、接管既有工作区，逐条归桶会把待清点的存量改动全部当作外来或越界，自举无法开始。代偿边界是这些任务的自身产出按设计稿第 3 章限于 `.wf/` 控制记录、项目配置与 spec 骨架（及经人批准的 baseline.apply 提案），不把未提交业务改动纳入交付面；交付面仍按各自 PRD 与批准提案核对。入口对这两个 kind 的 `--workspace-exclusion` 显式拒绝（该任务类型没有 c 档消费点），不静默丢弃。

**首轮实现覆盖（2026-11-05 第二次复审后修正）**：首轮候选集为「未提交路径 ∪ 本任务归属路径」，归属判定为「归属标记/裁决 ∪ 命中批准触碰面」。由此：①未提交且命中批准面 → e 档（设计稿 §4.2 明定）；②归属但不在批准面 → f 档；③**未归属的候选必然未提交 → c 档**。因此 **d 档在首轮不可达**（候选集构造使「未归属 ⇒ 未提交」恒成立）。已提交的外部提交**不进候选集**，由外部变更核对另行处理（本文 §3.3），所以既不落 d，也不因命中 glob 就自动算作本任务范围。早前两版说明（「d 恒空、存疑并入 f、不会误放行」与「d 会产生、外部提交落 e」）均与实现不符，一并撤回。
**d 档的实际语义（2026-11-12 人裁乙，第二轮接入）**：路径**命中批准触碰面**、却被**另一个活动任务**以 `handoff.wip.paths` 显式登记为未处置 WIP 时归 d（**返工谱系例外**：当前任务 R 的 `rework_of` 来源 T 的登记由 R 承接，不算争抢——见本文 §6.2） —— 依据为本文 §3.3「交叉认领或语义存疑需人裁决」与设计稿 §4.2「显式归属优先于 glob 重叠」：宽 glob 命中不覆盖另一任务的显式登记。判定实现只有一处（`scope.cross_task_conflicts`，批准触碰面由调用方传入、只推导一次），`check` 不再另算一遍。**归属证据一致的例外**：该路径有人签排除且其 `owner_task` 正是登记方时进 x（`excluded_owner_claim`），不再要求本任务处置对方 WIP（2026-12-07）——人已确认的归属不因对方保存 WIP 被推翻。
**「已提交但归属不可解析」不在 d 的范围**：这类路径按本节候选集定义根本不进候选集（既非未提交全集、也非归属本任务的已提交路径），仍走本文 §3.3 的外部变更核对；若将来要把它纳入分类，须先改本节的候选集定义，属另一变更，不在 d 档的接入范围内。

**外部变更核对**（针对提交，不参与上述路径分类）：从任务基线到当前 HEAD 中触及批准触碰面却没有本任务归属的提交，按本文 §3.3 的外部变更处置核对内容影响——Check facts 给出每条 `commit`/`paths`/`subject`/`diff_digest`，AI 在 standard/regression 轴判断影响；无影响时通过，影响范围或验收时回 Plan；影响既有检查时按内容指纹重检后再核。**2026-12-11 起不再把逐提交的人签/AI 证据作为 Check 前置**；归属不明、验收/契约变化或证据冲突才交人。「已核对无影响」仍可由人签或 AI 附证据留痕（可选；设计稿 §4.2）：两种来源都须带当前 `plan_version`（或批准对象摘要）——replan 换验收后旧结论不沿用；都按完整提交号精确匹配（与本文 §5.4 的归属裁决同口径，短前缀不再单独放行）；一份决定只核一个提交——subject 同时列多个提交号时该决定对每个提交都不生效（2026-12-02 五轮审查 b3）。`source=human:<来源>` 直接生效；`source=ai:<来源>` 还须同时满足：决定带 `commit`（40 位全长）且与待核提交相等、`diff_digest` 等于该提交补丁的摘要（`git show --format= --no-color --patch --no-ext-diff --no-textconv --root <commit>` 的 sha256）、`evidence_refs` 至少一条 `v:<id>` 且该运行在提交之后、当前内容摘要上通过、运行记录的 `verification_digest` 等于当前批准验证定义的摘要、运行记录中**运行前**的 `head` 已包含该提交（`git merge-base --is-ancestor`）（同名 id 的旧定义/伪造运行不算证据）——任一不满足则本条不生效，facts 记 `ai_evidence_problems`，出口补证据或改由人签；证据互相冲突时交人。运行与提交影响的**相关性**（这项验证是否真的覆盖该提交改变的行为）由 AI 在 reason 里给出、机制不判语义——机制只核定义/内容/时间/补丁身份。运行记录的 `content_digest` 是**全任务交付摘要**（`object_content_digest`，`--run-verification` 的落盘口径），AI 证据按同一域比对；`_verification_content_digest` 的分项摘要只用于 manual/验收结论的绑定，不是运行记录的字段。同一 `v:<id>` 在提交之后、当前内容与定义上存在多条可比较运行时，只取**最新一条**：最新为 failed/not_run 时旧 pass 不再作为证据，出口是重跑取得新的通过运行，或交人（r3 R2）。可比较还包含**锚点**：运行记录的 `check_anchor` 与当前锚点不同，说明项目配置/spec/规划等规则输入已变，该运行证明的是另一套规则下的通过，不作为证据；`post_commit_runs` 的草稿候选与正式判定共用这一筛选，两者给出同一份证据资格（r3 后续审查 a.5）。

**治理面声明核对**（本文 §3.4 第 2 项在 Check 期的执行点）：对候选路径分类中落入 e 类的路径逐条核——命中治理面条目 g 时，须存在当前批准 entry_snapshot.touch_paths（经等价链归一）条目 p 同时匹配该路径且 p ⊆ g（可证包含定义见本文 §3.4 第 2 项）；满足则通过，否则输出 `WF_SCOPE_UNRESOLVED`（回 Plan 补声明并重新批准）；治理面不可用（本文 §3.4 第 3 项）时记待核并输出 `WF_SEMANTIC_DECISION`。b 类固定职责控制记录与 a 类未结维护组不适用本核对（其写入由各自授权覆盖），f 类已按越界阻断。**命中治理面本身只作提示，不再单独触发复杂任务重批**。

**通过条件**：全部候选路径落入 a、b、e、外部变更核对无待决项、且治理面声明核对通过时，才继续后续检查步骤；任一路径落入 f 时阻断本次 Check；c 只作 `ignored_foreign`/`unattributed_new` 事实（不阻断）；d 交人裁决；外部变更核对有待决项、治理面未声明或不可用时阻断并给出口（治理面未声明或不可用时不执行后续验证步骤、不判 pass）。检查结束前重算一次本核对，路径、分类、外部变更结论或治理面声明结论变化即本次检查不判 pass。核对结果、分类明细、外部变更结论与治理面声明结论随 check 记录保存，供最终门禁 1、审查锚点与交接复核。

**规范计划与归档恢复**：归档取得任务锁后、固定提交计划前再次检查 `spec_update_pending`，锁外提交后也检查。两份计划同时存在时，只有原业务段已证实落地或固定集合为空，才允许重放原规范变更文件。成功后原业务提交继续作为 Git 事实；清理本地归档意图及旧收工授权，按规范变化重新 Check，登记知识处置，再确认当前归档草稿。未落地的非空计划、未知历史或违规先走只读核对。其他任务级操作仍优先沿原入口收尾。

## 4. 写入权、互斥与工作区

### 4.1 锁原语

互斥只用操作系统 `flock`（标准库 `fcntl.flock`；非阻塞尝试加超时重试）。锁分两层：

- **项目级锁 `.wf-lock`**：位于项目根（`.wf/` 之外），带固定标记；维护操作（install/upgrade/repair/uninstall）取**排他锁**，普通单对象写命令取**共享锁**。维护排他保护运行时资产替换不被并发命令加载；`run finish`/`run terminate` 改为按排序取得 `run:<id>` + 该 run 引用的任务锁，不同 run/任务互不阻塞；`run advance` 取 `run:<id>`（必要时 `task-init`），`run pause`/`run resume` 取 `run:<id>` + 当前任务；`_run_pause_resume_lock` 在加锁后重读实例核对 cursor 未变，最多尝试 8 次，游标连续变化时不退回项目排他锁，明确报 `WF_WRITER_BUSY`（出口：`status --run <id>` 定位后重试或等待并发写入结束）。
- **对象与共享资源锁**：普通写命令按显式对象取 `task:<id>`、`run:<id>` 等 scope；普通 `task-new` 按请求键取 `create:<key>`，initialize/bootstrap 另取 `task-init`（只串行自举创建，不阻塞普通创建）；`run create` 取 `run-create:<key>`。多个 scope 按字典序取锁，避免死锁；锁文件在运行态 `.wf/.runtime/locks/<sha256(scope)>.lock`（gitignore，只创建不随正常维护删除）。不同 scope 互不等待，同一 scope 串行化记录读改写；锁只保护控制记录读改写与目录移动，不是写者权限。所有 wf 管理的 Git 提交另取共享 `git-index` scope，串行化同一仓库索引的暂存与提交，避免不相交任务并发写 `.git/index`；该 scope 不锁任务对象，不阻止独立调查、实现或记录操作。共享写入面用协调 scope：`spec` 只串行 `spec-update` 等真正写共享 spec 文件/结构文件的操作；`baseline` 串行 `baseline-apply` 的基线/配置写入；`deps` 串行依赖图写入（`dep` 等）。`task-approve`/`task-start`/`task-check`/`task-curate` 只取任务锁，不取全局 `spec` 锁；读取 spec 不需要全局排他锁。协调 scope 在同一 `acquire` 内按字典序先于 task/run 获取。

获取顺序固定为：先取 `.wf-lock`（维护/全局取排他，对象操作取共享），再取对象锁；两者都核设备/inode、普通文件与项目内真实落点，并核维护标记事实（标记存在只作提示、只阻断维护/资产替换写入）。项目级锁文件只写固定标记（空文件或恰为固定标记的前缀可在持锁时补写）；**不保留旧格式兼容**：旧 holder 行/其他内容一律不视为锁对象，按 repair 出口拒绝并保留原字节，不再写入或探测 pid/start（E1，2026-12-21；2026-12-22 删除旧格式识别）。对象锁文件是运行态派生，可丢弃重建；`.wf-lock` 是跨维护保持的稳定 inode，正常维护与默认卸载只创建/保留不删除。

未知项目锁内容交由独立 repair 预览；确认后在原 inode 上备份并重建。正常维护与默认卸载都保留 `.wf-lock`。锁对象只承载文件互斥及固定标记。

锁等待采用 monotonic 计时，首版固定上限 5 秒，每 50 毫秒非阻塞重试；超时只返回锁占用与等待时长，不探测持锁者，不写项目数据或抢锁。进程异常退出由内核自动释放 `flock`，残留锁文件不阻断下次获取；持锁后再次核 pathname 与 fd 的设备/inode 一致及标记可识别；不一致停止本次写入，给人核对锁文件被替换/删除的出口。运行期不支持网络文件系统、外部同步复制或不具备本地锁语义的挂载；安装/能力自检声明实际文件系统，无法确认时需人核实，不默认为支持。

锁内事务限定为控制记录读改写、预检、维护受控应用与归档的**记录读写/目录移动**；归档的业务提交与记录组提交是 git 子进程（可能含 hook/签名），释放业务对象锁后进入 `git-index` scope，真实 Git 事务仍按 Git 自身索引锁执行；提交违规后的失败事实先在记录锁内落盘并固定内容，再经同一锁外提交入口入库；收工（stop）的提交同边界——锁内只做分类/授权/记录上限校验，提交在释放当前对象锁与项目共享锁后执行、回锁后核对象/记录 revision 并按同一 scope 集合重新取得锁；`outside()` 必须按原 scope 集合回锁，不得在锁外继续使用旧记录快照；业务编写、长时间测试与等人答复不长期持 OS 锁。开工验证（`consume_at=start` 的 argv 验证）在对象锁外执行（2026-12-05 收敛），`verification_timeout_seconds` 仍作上界（超时=failed）；挂起需终止进程后重入，`status`/`gate`/`inspect` 不取锁仍可读。Check 的验证按三段式在锁外执行。不设写权/代次，长操作不需要写者授权。直接工具写入仍受纪律限制，文件锁不会拦截所有编辑器。

### 4.2 维护互斥与旧记录处理

业务写入不核写权、代次或持有者（这三者均不存在）。普通任务由显式 `--task` 选择；实例任务由 `run` 游标/状态约束（本文 §7.3）。对象级锁保护同一对象记录原子读改写，共享资源/多记录事务按协调 scope 保护；维护资产替换与跨对象操作以项目级 `.wf-lock` 排他，普通对象操作共享持有 `.wf-lock`（本文 §4.1）。

只读子命令与只读草稿/预览分支照常执行；普通任务写入口也不被维护标记全局阻断（标记只作提示，并只阻断维护/资产替换相关写）。维护入口（install/upgrade/repair/uninstall）使用 `.wf/.runtime/maintenance.json` 标记与 `.wf-lock` 做维护互斥；标记只分 normal/pending/corrupt，不做 pid/boot_id 存活探测；同 kind 重跑即显式续做，崩溃后可重跑原命令或由人清理标记，不把 repair 作为唯一出口。成功后追加 `.wf/install/maintenance.jsonl` 回执。旧 `.wf/writer.json` 不读、不写、不迁移。

旧 `acquire`/`checkpoint`/`release`/`handover`/`recover` 状态机已退役，历史记录见作者侧修订记录。

### 4.3 同对象 WIP 与收工

wip 记录 `{decision, object, task_id, step_id, paths, risks, pending, resolved}`。paths 每项含本文 §3.2 指纹、索引状态、相对 HEAD 的差异及归属依据；不保存文件内容副本。普通任务的 object 为自身，实例另必须绑定当前 task/step。人选择保留后由入口记录并暂停/保存进度，再 release。

start/接续只从活动任务读取 unresolved WIP：同对象可核真实指纹后恢复，变化时重新核对归属/范围——同对象指同一任务，或同一实例的当前任务及其返工谱系（2026-11-27 人裁口径乙：聚焦＋谱系）；其他对象和实例下一任务按自身范围核对归属（返工谱系例外见本文 §6.2），普通升级按本文 §10.4 核 WIP 交集。原 WIP 已提交或反向修正完成后，由入口核对并写 resolved 依据；仅删说明或给一句“已处理”不解除限制。

同一对象已有未处置 `handoff.wip` 时，新的 `stop` 决定须显式 `replace_previous=true`；否则 `WF_SEMANTIC_DECISION`，facts 回显上一次去向。收工决定为 commit/keep/reverse/transfer；**每条只按自身 `choice`+`subject` 解释**：`commit` 的 `subject` 是提交授权、`keep` 的 `subject` 是保留子集，`reverse`/`transfer` 是整任务去向且不与 commit/keep 条目混用；重叠仍拒。commit 还需提交授权且成功，reverse 需实际完成且在授权内，transfer 需具名对象与实际承接。无归属、跨任务混杂或外来改动不能纳入 keep 例外（实现：`stop --keep` 的 subject 必须在本任务 e 桶内，否则拒绝并给 commit/transfer/reverse/人处置出口；e 桶里开工前已存在、归属未确认的路径按设计稿 §4.2作为事实上抛，**keep 不因此设门禁**——2026-11-27 人裁：keep 不设门禁）。同一归属口径约束 `stop --commit`：人签 grant 只能覆盖本任务 e 桶路径，不得借提交把 d/c 档一并入库。`stop --reverse` **不套**该归属门禁——撤销后路径已不在任何桶（e 桶为空），只核“反向修正已实际完成”（`dirty` 判据）；撤销只删不改，不产生捎带风险。`transfer` 的 `resolved.evidence.transferred_to` 是**归属事实**：该路径归属承接方，后续任务按归属处理；不设写权门禁。**链式 transfer 以 `resolved.at` 最近一次为准**（同一路径再次 transfer 时归属收敛到链尾，不按任务目录名顺序，归档旧记录不覆盖较新承接方）（人裁：归属承接方）。直接关闭 CLI 未完成这些动作时，按 `stop` 的记录与提交边界重入；没有写权记录需要占用。

首次执行提交时，`stop` 核对 `commit` 条目中的字面路径和 `object_digest`。草稿按路径展示 Git 模式及 blob 身份，删除记为不存在，摘要覆盖操作、任务和本条提交内容。收到 `WF_PREVIEW_STALE` 后重取草稿并重新授权。已落盘的固定提交计划沿原计划续做。

### 4.4 工作区分类算法

每次开工、换任务及维护前，将当前路径差异分为：当前交付组、当前固定职责控制组、已登记关联控制组、未结维护组、同对象保留 WIP、运行态、外来/未知。分类依据为批准范围、write_mark、动作目标、维护回执与 WIP 记录；不按 `.wf/` 前缀一概豁免。

运行态忽略仅适用于本文 §10.1、§10.2 登记的 `.gitignore` 精确托管段，控制组可待提交但必须可解释。换对象/实例下一任务不再要求处置其他对象的 WIP；同对象 WIP 例外仅用于本文 §4.3（同对象含实例当前任务与返工谱系）。任何路径多组冲突先输出需人裁决，保留全部内容，不自动 stash、清理或捎带。已知删除路径也是差异，不从分类中消失。

**跨对象保留 WIP 不再阻断（2026-12-04 人裁，撤回 2026-12-03 的窄例外）**：多会话并行、各推进不同对象是常态，`task-new`/`task-approve`/`task-start`/`wf repair`/`run create` 都**不再**按其他对象的保留 WIP 阻断；本任务仍按自己的批准触碰面与交付集合核对。其他对象的保留 WIP 只作为状态事实（`wip_blockers` 的只读视图与报告）保留，不参与门禁。

### 4.5 维护变更与回执

**可达提交查证**：给定区间下界（该次操作登记的写入前 HEAD）与该次操作登记的结构，历史查找覆盖下界..当前 HEAD 中触及该操作登记精确路径组的提交，候选按拓扑逆序逐个核对完整树状态；某个可达提交同时包含登记的回执/终态与完整路径组登记状态，即证明该次操作已持久化。之后的差异按当前任务/外部变更归属处理，不倒算为该次操作未持久化；不扫描操作之前的历史，也不以“近 N 次”截断后推断已完成。下界不可达、旧格式缺该界限、历史查询失败或没有完整依据时标待核对，走本文 §5.4 的锚点核对出口，不扩大为全库猜测。日常 `status` 的 `vendor_dirty` 只读 journal 与当前 HEAD/工作树事实，不执行本查证；完整持久化核对由维护/Check/巡检入口承担。

维护 journal 承载尚需核实或处置的维护结果；Git 保存已结历史。upgrade/repair 完整应用后登记精确变化及 head_before。结果可核但无提交授权时记 applied_pending_commit，报告并结束维护；提交失败但结果可核也走待提交，结果不明保持维护标记 pending（不自动当空闲）。每次读取先比较 HEAD 中的该操作回执和完整路径组终态，再核工作树/索引差异：全部一致即可派生 persisted，读取本身不再写回执。

若路径已被后续合法工作修改，按本节开头的可达提交查证派生：区间下界取该操作登记的 head_before，登记结构为该操作回执与完整路径组登记终态；查证成立即证明该次维护已持久化，后续同组路径差异按当前归属处理，不要求工作树当前与登记终态完全一致。

已完成反向修正时，原回执按当前路径状态派生 `reverted`；结案证明是 HEAD 回到变更前状态，不能仅凭文件内容碰巧相等。未结、冲突或仍被未完成 action 使用的回执始终完整保留。

**处置类型已收敛**：维护变更的去向由 Git 提交或反向修正本身表达，不再维护第二套人工处置状态机（commit/reverse/transfer/uninstall 四类已删除）。回执只保留 `persisted`/`applied_pending_commit` 两档派生状态，全部由只读事实探针核验；字段齐但事实核不过按待处理报告。

已结回执在下一次实际维护操作的预览中可列为收敛对象：逐项核对上述可达提交、完整处置事实，且相关路径当前无未处理工作树/索引差异，然后由维护入口移出当前集合；不在回执内永久累加一行摘要。该维护 action 记操作 id、原回执摘要与证据提交，移除前像已经在 Git 中，历史仍可追溯。收敛须在原有授权范围内，不能为清理回执单独滥用 repair 或新增入口。没有收敛授权时保留回执并报告，不限制未结项数量来换取性能；因长期未提交而积累的真实待处理项仍须人处置。

回执只追加 journal；旧 writer 的 `maintenance_results` 不读、不合并。未结项不阻断无交集任务开工；维护回执的提交授权只覆盖回执内容对应的路径组。

回执不包含自身哈希，receipt_git_state 只记录观察到的 HEAD/索引存在性等事实；比较历史回执只取本操作的字段。移除已结回执的维护提交不把自身 SHA 写回自身；提交后只读核验，中断按本文 §5 重入。关联任务正常归档只要求本任务交付及归档组已持久化，合法待提交的共享控制记录按设计稿 §4.2 单列；这不授权提交维护组。

维护路径与新任务计划重叠时，先核人选择的独立提交或已完成反向修正；完成后才能从旧维护待处理组解除。归属协商交人，不另设承接状态机。操作后实际状态与回执不符输出需人裁决。

## 5. 持久化与恢复协议

### 5.1 内嵌动作描述与幂等键

本文 §11.3 中会写控制状态的具名动作，不论单记录还是跨记录，都在现有主记录的 action 字段先登记意图，不另建事务账本。单记录 task.transition 同样有 action.id；若阶段迁移只是已登记 task.archive/run.advance 等动作的内部步骤，则纳入该父 action 的 targets/steps 和后置核验，不递归建立第二个 action。纯查询/只读断言按本文 §11.3 直接返回结果，不写 action。主记录选择：维护用 `.wf/.runtime/maintenance.json` 标记与 append-only journal；实例首次创建与普通任务创建意图用按对象/请求隔离的对象侧车；普通任务动作和归档用 task；已有实例推进/批量终止用 run（定义校验是只读动作，不写主记录也不建准备记录）。主记录在动作中途保持不变，不把进度复制/迁移到新记录；关联目标只记录 action.id 作为写入来源。一个未完成动作占有其目标控制字段，后续冲突动作先恢复，不并行覆盖意图。

主记录的具体归属：baseline.apply、spec.update、task.curate、task.knowledge-dispose、task.retrospect、task.check、task.judge、review.launch、review.import、review.decide 与 task.attribute 均使用发起且获批的当前 task；spec.update 的其他任务引用同步是该主动作的窄目标，不在目标任务另开嵌套动作。初始化配置生成也走 baseline.apply，由同一初始化 task 负责；普通任务创建由 task.create 动作承载：未结案意图按 `kind+title+template+request-id` 的**内容身份**分键，中断后用同一条命令重试续做同一任务（显式请求与裸调用同规则）；**建成之后**才只有显式 `--request-id` 幂等，裸调用重跑新建，实例内创建由原 run.advance 的固定步骤承载。挂起复评使用当前任务作为 task.reassess 主记录；维护修复/安装/退出用 `.wf/.runtime/maintenance.json` 标记与 append-only journal，损坏标记按本文 §10.5 的既定例外处理，不为该例外伪造记录。

所有单记录控制写入也采用意图、原子替换、write_mark 和后置核验，不另造较弱协议。多个动作组合时由一个父 action 固定全部 targets/steps，内部操作按对应固定处理器核后置，不覆盖尚未结束的主 action；不得为了完成同一动作在同一记录递归另开 action。spec/基线的编辑仍可由 AI 在授权内起草，实际已编辑内容作为当前前像/候选，入口的原子恢复承诺覆盖其正式成组应用和关联控制记录，不伪称拦截编辑器的每次键入。

| action 字段 | 类型/用途 |
|---|---|
| `id` | `H("wf-action-v1", C({owner_ref, base_revision, kind, normalized_inputs, approval_ref}))`（逐键取值与排序见本文 §1.1 的哈希域登记表）；owner_ref 为本文 §1.2 所定义 owner 结构的规范 JSON；相同请求重入复用该值 |
| `kind`、`scope`、`decision_refs` | 固定机制操作名、精确对象/路径、人的有效授权引用 |
| `base_revision`、`head_before` | 意图写入前主记录 revision 与可核对 HEAD |
| `inputs_digest`、`targets` | 输入摘要；每目标的定位、预期 revision/受控字段前像、目标字段后像、创建/移动的源目的地 |
| `steps`、`next_step` | 固定有序步骤标识及已核实进度；每步有后置断言 |
| `state` | prepared/applying/persist_pending/done；字段全名为 `action.state`，与 task.phase 无关；done 表示目标后置成立、与 Git 提交无关，persist_pending 仅限含固定提交步骤的动作（终态语义见本节下文） |
| `result` | null 或 `{summary, failure}`；失败时 failure 记原因，恢复保留先前已成立事实（2026-12-03：原 `control_assertion` 无消费者，已删除，见本文 §11.3） |

哈希输入中的 normalized_inputs 包括预先生成并已保存的所有新 id、路径、版本和决策；首次失败重入从意图取这些值，不另生成 id。动作完成后相同参数的新操作使用新的 base_revision，得到新 id；重试必须明确引用旧 action.id。唯一例外是 `task.replace` 的未落地同意图重签：同一逻辑替换在同一 `pending_operation` 意图下仅更新确认决定时沿用首次登记的 `action.id` 作操作主体标识（保留同一 S id 与链头引用，`inputs_digest` 同步为当前 `inputs` 摘要，`head_before` 对齐重签时 HEAD），首次登记的 `id` 仍按上式生成。重复消费任务步骤以 run/step 的既有 task_map 为首要定位，不拿新动作 id 建第二任务。

targets 的前后像仅包含本操作拥有的控制字段及必要创建内容；写时从当前原始记录合并，保留未知与非本操作字段。自身 action/revision/write_mark 不放入自身循环哈希；是否为本次写由 action.id 与确定的目标 revision/受控字段联合核验。该数据只是恢复当前动作所需意图，不复制另一个对象长期生命周期。

**action 终态语义**：done 表示该动作的目标后置成立，与 Git 提交无关——未提交状态不构成后续冲突动作的前置，也不使已完成动作回到未完成，门禁核记录内容而非提交状态（对齐设计稿 §4.2 工作区边界）。persist_pending 仅用于提交本身是该动作固定步骤的动作：task.archive、run.terminate 与 run.finish；此类动作在授权提交完成前保持 persist_pending，其整体后置含该提交步骤，提交后按本文 §5.3、§7.4 的持久化后置派生完成。维护动作不用 action.state 表达待提交：其结果由 maintenance_results 的 result（applied_pending_commit）承载，按本文 §4.5 的可达提交查证派生 persisted。

### 5.2 候选校验、落盘与重入四态

1. 持锁核维护标记，读取所有涉及记录及路径真实状态；构造完整候选图/终态/映射。
2. 按下述目录核对规则检查所有新 id、目标文件、归档目录、实例快照位置和改名目的地无碰撞；校验候选 DAG、来源、批准范围及写入权限。任一不成立则尚不写意图或状态。同批 replan 的失效段是已核的人决定：其后的新批准校验失败时保留回 Plan，错误 facts 以 `replan_applied`/`phase`/`recovery` 报告，重入只补批准。
3. 将意图写入主记录后，按固定步骤逐个更新目标；每步先验证前像或识别同动作后像，再原子写与读回，最后推进 next_step。外部文件被改变而不再匹配前后像时停下，不覆盖。
4. 全部业务/控制后置成立后按授权持久化；恢复只补未完步骤，不撤销已提交事实。完成动作保留摘要，再允许下一动作替换当前 action。

| 重入观察 | 处理 |
|---|---|
| 意图存在，目标仍为预期前像 | 执行该步骤 |
| 目标为同 action.id 的预期后像，游标尚未推进 | 只补游标/后置核验 |
| 整体后置成立 | 返回已完成（done），不再产生任务/归档/提交；含固定提交步骤的动作（task.archive、run.terminate、run.finish）在提交完成前保持 persist_pending，其整体后置含该提交步骤 |
| 意图、目标或提交事实不明/冲突 | 保留原动作状态并报告待核对事实；经 repair/人裁，不盲重放 |

任务目录名固定以完整 task id 起首，后面可接名称 slug；这是定位约束，活动根的具体布局仍由实现方案确定。创建/改名在锁内枚举活动任务目录和 archive/{YYYY-MM}/ 的直接任务目录名，核本次候选中的 id 重复及目的地占用；不递归读无关归档正文。改名只豁免明确的同 id 源目录，归档移动另核目标精确路径。非规范目录名或无法枚举的目录报告无法完成防撞，由人/repair 核实，不当作空目录。完整记录中的重复 id、目录名与记录 id 不符由周期巡检及被引用时校验发现；发现已知冲突后阻断相关创建/定位。目录枚举仍随历史目录数增长，但不等于全库反序列化，也不增加权威 id 索引。

创建目标原子发布用同文件系统的临时文件与排他目标检查，合法入口在共同锁内避免互相碰撞；外部写入不可完全防护，发布前最后核对占用并在有冲突时停止。单记录使用同目录临时文件、flush/fsync、原子替换，成功后核实际内容；目录移动在同文件系统完成并核源/目的地。必要时同步父目录；实际持久化错误必须报错，不能以原子可见性宣称断电不丢数据。

只读启动遇 action 未完成，只展示恢复事实/候选出口；该动作授权仍适用时才能补写。启动校验按本节末尾的固定顺序执行，先解决相关未完动作，再计算就绪、挂起复评和可见成功；无关历史不重复执行。

**启动校验固定顺序**：启动时的结构校验按下述顺序逐项执行（挂起复评事实作为固定顺序**之后**的投影项输出，`status=waiting|unknown`，不占序位），每项失败输出对应既有原因码并停止依赖该事实的后续判断，不先写业务文件：① 当前显式对象（`--task`/`--run`）可解析；对象键只作指针，不构成失败码；② 对象与任务/实例记录的对应（`WF_BINDING_MISMATCH`；普通任务只核存在与实例归属）；③ 执行候选事实（多候选合法）——判定前先对活动任务记录做轻量可读性检查（仅要求能取出 status/phase/paused/suspended 各键，完整 schema/取值解释仍归⑤）：可读则核候选事实，多个候选只作事实投影（2026-12-04 人裁：多会话并行可以有多个执行候选，不再判非法组合）；候选与显式对象不符时报 WF_BINDING_MISMATCH；任一活动记录不可读时以“候选未知”上报并在报告中先列该不可读事实（未知优先于判定，不把损坏记录当无任务或零候选；未知态取 WF_HISTORY_UNRESOLVED 并在 facts 写明不可读对象，可确证记录损坏时并用 WF_RECORD_INVALID），完整诊断与出口随⑤的 WF_RECORD_INVALID 给出；④ 维护标记与本次预览范围/操作的对应（WF_WRITER_BUSY/WF_PREVIEW_STALE）；⑤ 本次判定所需记录的 schema/取值可解释，不可解析保留原文（WF_RECORD_INVALID）；⑥ 未结束实例的快照/游标/任务归属及结束中断（WF_HISTORY_UNRESOLVED/WF_ACTION_INCOMPLETE）；⑦ DAG 与被引用归档任务的终态（WF_DEPENDENCY_UNMET/WF_RECORD_INVALID）；⑧ 维护标记/维护回执按记录锚点核对（WF_HISTORY_UNRESOLVED）；⑨ 框架资产可用性——installed 入口核 `.wf/bin` 布局与必需资产存在，缺必需资产输出对应入口不可用（WF_CAPABILITY_UNAVAILABLE）；⑩ 未处置保留 WIP 及维护待持久化组：按本次请求的对象与路径范围判定，不因登记组存在就阻断——同对象（同一任务，或同一实例的当前任务/步骤**及其返工谱系**）且真实指纹与登记一致的保留 WIP，按本文 §4.3 的例外继续恢复，只报告保留事实；与本次请求范围无交集的未结维护组单列保留、不阻塞（其提交授权仍按本文 §4.5）；换对象、转实例下一任务、范围重叠或去向/归属不明时，按 WF_WIP_UNRESOLVED（未处置组确定存在且与请求重叠）或 WF_WORKSPACE_UNRESOLVED（去向或归属未明）阻断（档位由本文 §11.1 码表单一来源）。顺序固定使失败报告稳定可复现；判定使用记录事实的步骤在其数据源通过可解释校验或轻量可读检查之前，只允许输出“未知”并列出该事实（未知优先于判定；未知态取 WF_HISTORY_UNRESOLVED 并在 facts 写明不可读对象，可确证损坏时并用 WF_RECORD_INVALID，不据未知出放行或阻断结论）；本段与本文 §2.3 的开工核对序列同源于设计稿 §5.4 的校验项，两者同为“对象/维护标记 → 记录结构 → 依赖/资产 → 工作区”的顺序骨架、启动段含启动特有项——同一故障在两个入口的首报项一致（对象与记录问题并存时，两序列都先报对象/维护标记类、后报记录类）。各项的判定算法在所属章节（本文 §1.4、§2.2、§4、§6.1、§8.2、§10），本段只固定顺序、覆盖项与出口，与设计稿 §5.4 的启动校验清单逐项对应。

### 5.3 提交、归档与自指消除

归档草稿的 `finish.object_digest` 绑定任务、当前 Check 锚点和本次业务路径的 Git 模式与内容身份（删除以缺失表示），是必填项（缺/空/手改均拒绝，不能由文档声明为可省略）。如明确纳入 Check 日志，额外绑定所展示的日志轮次。`--from-draft` 和 `--decision` 首次应用均在业务提交前重核。业务段尚未落地时，既有固定操作的重试也必须先核当前 Check 锚点与固定提交内容仍等于原决定确认对象（失败历史不赋予旧决定额外授权；输入变化后按 `WF_PREVIEW_STALE` 拒绝并要求新草稿确认），再沿原固定提交计划执行且不把重新 Check 新增的 check-logs 文件默默纳入固定集合（默认托管段已排除 check-logs；显式 `--include-check-logs` 固定的日志成员变化按 `WF_RECORD_INVALID` 拒绝并给 `archive --draft` 重新确认出口，或恢复原字节后重入）。业务段已真实落地、只剩记录后置时只执行固定记录步骤，不重复业务提交、不重新绑定变化后的内容；持久化的 `finish_decision`/`commit_grants`/固定计划足以核实原操作时，`archive --task <id>` 可直接续做，不依赖原临时草稿；业务未落地时 next 必须明确需要原决定文件或原草稿/人的原话。此前已固定的操作继续用原决定与提交计划，避免为补记录段重新签署。


Git 操作只在已有明确授权内按精确路径执行；pathspec 按**字面**处理（`:(literal)`），文件名含 `[`、`*` 等字符时也原样提交，不把实际文件名当 glob 再展开。暂存前核工作树/索引差异及所选组，提交前复核索引内容对应已检查对象；其他路径的预暂存变更保持原状，不能让普通 commit 捎带它们。若不能保证提交范围，输出待人处理，不重置用户索引。**所有实际提交入口共用同一内容保护**（2026-12-16 N03）：提交器强制要求调用方提供固定预期内容身份（`mode:blob` 映射；`expected_ids` 不可省略、不存在无身份弱化档），归档业务段/记录段、放弃改动去向/记录段、收工提交与实例结案记录组同样在提交前核工作树身份、提交后按 `--no-renames` 的真实提交树核授权路径身份与封闭范围；偏离时报告 `changed`/`extra` 与提交号，不自动回退、不改写用户独立暂存，不靠提交后 `git status` 是否干净判断完成；未处置偏离按违规阻断，由人回退/恢复授权内容后重入、重跑 Check 重新确认改写内容，或以人签 `task-attribute`（`choice=attributed`）显式接受额外路径。

归档动作固定步骤：预检终态和目标碰撞 → 保存归档意图 → 写归档终态/时间及已处置等待 → 移动任务目录 → 同步必要实例步骤/相关控制引用 → 写 `task.action.state=persist_pending` 及精确待提交组 → 授权暂存提交 → 只读核对提交与工作树。task.phase 仍为 finish；异常退出保留停止时的合法阶段，不写入动作状态值。最后一步不把该提交 SHA 再写回同一归档记录。

task.action.state=persist_pending 的记录已进入归档提交后，持久化完成按本文 §4.5 的可达提交查证派生：区间下界为该归档动作的 `action.head_before`（本文 §5.1 定义的动作字段：意图写入前的可核对 HEAD；归档动作以 task 为主记录），登记结构为该归档动作登记的终态、目录移动结果与精确路径组登记状态——某个可达提交同时包含这三者即证明该次归档已持久化，保留该检查点不意味着还需再提交一遍。归档组可能含实例记录等共享文件，后续对同组路径的合法推进（游标/任务映射更新等）产生的差异按当前任务/外部变更归属处理，不倒算为该归档未持久化。工作树/索引对该组的额外差异只作“该组当前是否有待处理变化”的独立事实报告，不参与已持久化判定。**持久化判定分三态**（2026-12-13 G06）：① 记录在 HEAD 且工作树对该记录目录无差异 → 已持久化；这是直接事实，不依赖 `action.head_before` 是否可达（浅克隆/历史下界不可达不改变结论）；② 记录有未提交差异（未跟踪/已修改）→ 可证明未提交、可续做；**记录目录仍在活动根**（归档固定步骤 `move` 未完成，例如目标目录冲突或进程在移动前退出）同属②：活动根下的任务目录从不入库，"未提交"同样可证明，续做先补移动再提交记录组（2026-12-14 H01：此前该状态被归入③，合法中断被报成不可核实）；③ 记录既不在 HEAD、工作树也无差异（目录缺失/内容损坏/历史被改写）→ 不可核实：报告原因与诊断入口（`inspect`），不猜完成、也不重复提交。**索引边界**：提交使用独立临时索引；失败时丢弃该临时索引，用户真实索引保持原样，不自动恢复、不重置其他已暂存内容。**父子完成条件**：实例收尾（`run finish` 与 `run terminate` 同一判据）的持久化完成条件包含它负责的每个已归档对象记录组——步骤任务、被替换的旧任务（`task_map.superseded_ids`）、受控返工（`sequence_changes`）；子记录仍有未闭合项时父实例不得报 `persisted=true`，重入只按原操作续做子记录（直接放弃 → `task-abandon` 的续做；被替换旧任务 → `task-replace` 的续做；正常归档 → `archive` 的记录组续做），不重做业务判定。必需**正常**完成的只有当前步骤任务；被替换/返工的旧对象允许合法异常终态，但记录同样必须入库；映射点名却读不出记录的必需对象不得静默跳过。**提交授权随首次结案入库**：逐次提交授权已退役（2026-12-21）；`closing.commit_grants` 记录本次已授权的固定范围，结案主决定授权固定记录组并逐路径核内容身份，提交失败后的重入沿用该固定范围，不需要另交 commit 授权条目。提交成功但进程未报告时，下次读回相同事实返回完成。**提交路径与内容身份**（2026-12-14 J01/J02）：记录组里的路径只有在**当前工作树字节与 HEAD 不同**时才暂存与提交；已在 HEAD 满足的路径不重新 `git add`，用户对它的独立暂存原样保留（HEAD/Index/工作树可以三份不同，提交里没有该文件差异时更不得动索引）。首次固定的记录组按**内容身份**核对：用户定义源在固定之后被独立修改时从有效组里排除（`dropped`），旧授权不得扩大覆盖新字节；恢复原字节后它重新成为有效组成员。记录组缺件（文件不存在）与缺授权（存在但未被覆盖）分开报告，两者都在写 `action.state=done` **之前**拒绝——不提交半份记录组，也不让旧版本留下的半份记录在干净克隆里既不可发现又不可信（J07）。**任务记录组的内容身份**（2026-12-14 J08）：正常归档/放弃在记录组提交**之前**把内容身份写进 `task.json`（`task.json` 写入可执行的固定文件映射 `archive_record_files`：目录内相对路径 → `mode:blob` 的精确集合；gitignore 排除项不计，但 `--include-check-logs` 的强制日志进入映射；0.0.80/0.0.81 绑定的旧格式没有当前文件映射时不提供兼容核对，按当前记录完整性错误处理）。记录段失败后的续做按它逐字节核对；内容在失败之后被改动即 `WF_RECORD_INVALID` 并给 `inspect` 出口——旧路径授权不得覆盖新内容。**记录组提交的固定清单与读取侧身份复核**（2026-12-15 L01，2026-12-16 N01/N02 修订）：普通归档/放弃/记录段续做在提交前把归档目录的实际文件清单与每个文件的 `mode:blob` 身份固定为 `archive_record_files`（`record_group_commit_ids` 有映射时直接使用登记集合，没有时才枚举目录；`task.json` 单独按当前 git 身份纳入提交核对），提交前展开目录核对（缺失/改写/新增都拒绝且不动索引），提交后按真实提交树核对（`pre-commit` hook 在提交内部改写/追加/删除时报告 `changed`/`extra`，不自动回退、不恢复索引；**未处置的 changed/extra 最小事实**写入 `pending_operation.plan.segments.<段>.violation`（提交 sha + changed/extra/authorized/expected）；计划已清理且任务已归档时按记录提交来源分级核对：候选记录提交 = 新增记录文件 + 提交内记录 done + 父树含已批准交付（无交付时用 `wf-task-record-parent` 父标记）；按 `archive_record_files` 核对成员 `mode:blob`，用 `wf-task-record: <mode:blob>` 固定提交前主记录完整内容身份。只有存在已持久化的 `record_violation`（首次记录段 changed/extra 检出时写入任务记录并随 `wf: record violation` 事实提交入库；事实提交只更新任务记录的 `record_violation` 字段、不提交业务内容也不回滚坏提交；提交消息/前置 hook 拒绝时保留本地事实并报告 `record_violation_persisted=false`，不绕过项目规则）或当前 HEAD 主记录缺摘要/摘要无效/内容与提交前绑定的 `archive_record_task_digest` 不符时才判 `violation`；候选内容偏离固定记录组但无持久事实、历史整合（squash/merge/rebase/autosquash）、浅历史边界、候选不唯一或不可达时判 `insufficient`，只报来源不可证明，不制造越权结论。`_violation_pending_paths` 按当前 HEAD 判实际处置：extra 路径回到检出时记下的父树 `baseline`，或锚点之后有提交真实恢复到基线即解除，恢复之后另一任务的合法提交不复活；原提交不可达但记录仍在 HEAD 时以新增记录文件的提交为锚点继续核对，只有原提交被回退且记录不在 HEAD 才视为已处置；主记录回到预期 blob 且 `record_violation` 已清除才解除；普通归档与放弃共用同一关闭逻辑，任务重入确认处置后提交 `wf: clear record violation` 清除提交关闭该事实，使处置结论在正常 squash 后仍成立；清除提交自身出现 `changed/extra` 或索引同步失败时保留事实并按违规阻断，清除提交的违规持久化为 `record_violation`；清除提交已落地但真实索引同步失败时，普通归档与放弃都按清除后的最新结算结果返回 `WF_PERSISTENCE_FAILED`/未完成，保留提交身份、受影响路径与恢复出口，解锁后重入修复索引；清除提交被项目规则/前置 hook 拒绝时，HEAD 仍带已处置 `record_violation` 的记录为 `clearance_pending`，普通归档、放弃与父实例都不报告完成，`status`/`ready` 指出待关闭原因与原操作重入命令；父实例在子任务清除待办完成前不提交父结案记录组，避免结案快照冻结旧子记录字节。普通归档与放弃续做都先核固定记录组内容与主记录摘要，工作树被改写即 `WF_RECORD_INVALID`；接受新内容由人 `record_reconfirm` 重新确认并重绑摘要。日常 `status`/`ready` 直接消费 `record_violation`，不逐个回查归档历史；当前记录内容完整性另由 `archive_persisted` 按固定摘要核对。日常 `status`/`ready` 只发现活动任务、当前工作区未提交记录、已持久化违规事实与明确发现的问题，不逐个回查所有归档任务历史；完整来源诊断由 `inspect` 或显式对象查询承担。run 结案记 `closing.commit_parent`、`closing.expected_record_digest`，同样按父锚点定位直接结案提交并核 run 主记录规范字节与提交树身份，`status`/`ready`/`gate`/各续做入口读同一投影并在处置前拒绝正常完成。提交成功后真实索引同步前重新读取真实索引：只有本次实际提交、提交前无用户独立暂存、且提交窗口内索引条目仍与提交前一致的路径才同步到新 HEAD（含 hook 夹带路径），避免遗留反向暂存；用户原有独立暂存与 hook 运行期间新增的独立暂存都不覆盖。若真实索引仍被并行 Git 操作锁定（`.git/index.lock`），提交已落地但同步失败：先完成同笔提交的树核验（`changed`/`extra` 不得被索引错误掩盖），再按提交/任务在运行态 `.wf/.runtime/index-sync-pending.json` 中保留多项待办（每项含 head + 本次同步路径 + 提交前索引条目身份 + 所属任务 + 已发现的违规事实），后续同步失败追加而不覆盖已有项；共享待办的计算在锁外、索引修复与合并写回在 `git-index` scope 内，其他对象在计算窗口追加的待办不会被较早读到的清单覆盖；无违规时返回 `WF_PERSISTENCE_FAILED`（带 commit/head/paths/index_error，不宣称未提交），有违规时仍按 `WF_PERSISTENCE_FAILED`/`WF_COMMIT_NOT_AUTHORIZED` 返回并同时给出 `changed`/`extra`。首次提交核验通过后把提交号写进未完成操作计划的固定段；进程若在写回计划前退出，读取入口按提交消息的 `wf-chain-head` action 标识从当前历史恢复并核验提交树，所有入口共用这一判据。不保存可绕过可达性检查的 `landed` 布尔捷径，后续提交改动同一路径不抹掉已落地事实，续做按该提交仍在当前历史中判定业务段已完成，只补记录组；原提交被人工回退、不再可达时按“业务段未落地”阻止正常完成并给人工核对出口。重入时只对当前索引条目仍等于提交前身份、且尚未等于新 HEAD 的框架路径同步到新 HEAD；首次同步与失败续做共用同一真实索引事务：在真实索引副本上核对身份并执行 reset，再持 `.git/index.lock` 重读真实索引，只有索引字节未变时才原子替换；比较窗口内用户 `git add` 改动过的路径保留现场并报告待处置，用户独立暂存、未暂存工作树与其他索引条目原样保留；索引冲突回执把“用户独立暂存”与“锁忙”分开，建议先提交或 `git restore --staged <path>`，不得对用户暂存路径执行 `git reset -q HEAD -- <path>`。索引锁释放后重入自动收口；索引待办按所属任务与受影响路径投影，不把其他已归档任务误报为记录未入库；待办仅在与所属对象或本次提交路径相交时阻断，无交集的其他任务提交继续，用户索引与待办都原样保留；已发现的越权/改写事实在真实恢复提交或明确归属前持续阻断。实例结案（`run finish`/`run terminate`）在结案提交已落地但索引同步失败时保留工作树里的 done 记录、不写回 `persist_pending`；重入先修复索引再做冲突预检，保留首次 `closing.commit_parent` 与 `expected_record_digest`，只核已落地提交并报告持久化，不产生第二笔结案提交。`task-attribute --decision` 要求 `task`/`commit` 与命令行一致、`choice` 为 `attributed`，`rejected`/错绑拒绝；有 `pending_operation` 时只追加归属事实并保存，不覆盖外层动作 `task.action`；只有 `source` 为 `human:*` 且 `decision=attributed` 的归属记录才清除 extra 阻断，并作为这些已提交路径的定向范围确认（`delivery_set` 计入交付面）；旧 Check 仍须重跑绑定当前内容，未确认的面外改动走 `expand`/回 Plan。Check/gate/archive 共用 `check_validity` 与范围核对，`final_gate_nonstep` 不跳过仍有效的 Check/范围闸门；业务段已落地不得成为绕过旧 Check 失效的通道。stop/task-abandon 的已提交业务内容被改写时，重新出各自草稿并按当前 HEAD 内容确认（新决定/去向）可续做原操作，不改为正常归档。目录授权不扩展到提交期间新增的未确认文件。`--include-check-logs` 的合法日志不是按目录排序/扩展名/存在性枚举出来的：只取任务记录里最后一次有效（通过）Check 的 `commands[].evidence_ref`（经 `moved_from` 映射到当前记录位置）并核对工作树字节等于 `log_digest`；被引用却缺失、无摘要或内容变化的日志按持久化失败拒绝且发生在任何终态写入/目录移动/业务提交之前；未声明的辅助文件与失败后新增的排序靠后 `check-logs/` 子目录都不会进入固定清单。恢复只执行原授权的剩余动作：已有固定清单时不再重新绑定/扫描目录，`--include-check-logs` 首次写入清单的合法日志在重入时按固定映射的强制暂存集合入库（调用方不需要重新提供首次参数），既不得遗漏已确认日志，也不得新增文件；日志被改/缺失时按固定身份核对拒绝。读取侧（`archive_persisted` 与放弃回执的 `_record_committed`）同样按 HEAD 树核对 `archive_record_files`（缺失/新增/内容变化都判不可核实、只给 `inspect`；按 `task.json` 里的映射**逐文件精确比对** HEAD 条目的 `mode:blob`，包括 `--include-check-logs` 强制入库的日志——未确认的额外文件（含 `check-logs/` 下的注入文件）不再被任何“排除目录”的匹配放过；旧格式没有文件映射时不提供兼容核对，按当前记录完整性错误处理；额外忽略文件只有能被任务记录里的 `evidence_ref` + `log_digest` 自证（`--include-check-logs` 的真实日志）才纳入，无法自证的仍判不可核实（既不误伤升级，也不放过注入）），所以 0.0.81 留下的错误提交在干净克隆里也不再宣称完成。缺当前身份字段的记录不提供兼容核对、不补写身份，按当前记录完整性错误处理。**读不出的事实不折成空结果**（2026-12-14 J03/J08）：完成、持久化与恢复判据上的记录缺失是 `missing`、读取失败是 `unverifiable`，都给 `inspect` 诊断；`gate` 对归档任务的结算读取失败同样报不可核实，`ready` 对缺失的游标任务给 `cursor_task_missing` 阻断——不把"读不出"说成"没有待提交"或"可以接续"。任务归档后 `write_mark.action_id` 仍指向归档动作，不要求它指向包含自身的提交；写入前 HEAD 由 `action.head_before` 承载。旧记录缺当前记录组身份字段时不提供 legacy 兼容层，按当前记录完整性错误处理。**完整性判定先于不可逆 Git 副作用**（2026-12-14 K01/K02）：记录组的内容身份在写 `action.state=done` 与任何提交**之前**核对——固定定义快照与用户定义源按 `definition.digest`、实例产物按步骤记录里落下的 `digest`。记录摘要只有两种成立方式：① Git 仓库内容（HEAD blob）就是那一份；② 工作树当前字节就是那一份（本次可按它提交）。两者都不成立即阻断写 done：既不把改过的字节当成记录组成员提交，也不因为“HEAD 里已经有这个路径”就当成已满足（**已提交但内容与记录摘要不同 = 未满足**）。因此不产生“声称完成却缺必需产物”的提交——干净克隆里也没有可被误认的完成态。记录组固定后快照读不出/摘要不符时保留 `snapshot_error` 事实，不把记录组静默缩小成“没有声明产物”（读不出的事实不能作为成功前提）。提交本身另带 **git 内容身份**（`mode:blob`，过滤器已应用）做提交前后核对：`.gitattributes` 的 `text eol` 转换、检出转换都不会把正确提交判成内容不符，工作树字节与仓库内容身份的差异由这条判据吸收，不靠无条件忽略差异处理。**实例产物的记录身份分两层**（2026-12-14 复核缺陷 2；2026-12-23 去除旧回退）：`digest` 是 Check 核过的工作树原始字节摘要，`git_blob` 是同一份内容的**仓库形态** `mode:blob`（推进时落盘）。结案的“已满足/可提交”判定只用 **Git 内容**：`step_artifact` 必须同时登记 `digest` 与 `git_blob`，按 HEAD 条目的 `mode:blob` 核对；缺 `git_blob` 的记录按记录不完整阻断，不按 `digest`/仓库形态摘要回退，出口是 `inspect` 只读核对后由人 `run terminate` 接管（或按新身份重新验收后重建实例）。定义快照/用户定义源仍按 `definition.digest` 的仓库内容身份核对。工作树字节单独成立不算完成——否则同一 HEAD 会随检出（LF/CRLF、克隆、另一台机器）给出相反结论。**快照/定义内容的身份是仓库内容**（2026-12-15 复核）：`definition.digest` 记的是快照内容在
Git 里的仓库形态（文本规范化后的字节）；工作树字节只是它在某个检出处的一种表示。
读取侧（`fixed_snapshot`、`definition_drift`、创建动作的后置核对、Check 锚点的快照分量）一律用
「原始字节相等，或**仓库形态**摘要相等」判定——同一份 HEAD 在原目录、LF/CRLF 检出与干净克隆里
必须给出同一结论（否则 eol 克隆会同时出现 `complete=true` 与 `all_steps_settled=false`）。
写入/提交/重新检出因此共用同一语义，不靠"忽略差异"了事。
**判据与检出无关**（2026-12-14 复核缺陷 5）：
「记录摘要不是仓库形态」由两条事实认定——① 工作树字节等于记录摘要、而 Git 对它的仓库形态不同；
② 本检出对该路径没有独立改动（工作树的仓库形态 == HEAD 条目）而记录摘要仍不等于 HEAD 内容——
两者任一成立，该摘要都不可能由 Git 内容产出。只在 CRLF 检出里成立的分支会让同一份 HEAD 在 LF
克隆里被判成"内容被改"、接管被拒；所以两条都算"不可能补齐"，两处检出给同一结论。**接管判据与提交判据同源**
（2026-12-14 复核缺陷 2）：`run terminate` 接管正常结案的唯一前提是正常记录组**不可能**补齐
（缺件，或内容身份不可能成立），判定读同一份 `record_group` + 内容身份问题；「内容被改、恢复原字节
即可」不算不可能，仍由 `run finish` 续做（不给终止绕过内容核对的通道）。接管一旦成立就按异常终止
落 record group 并如实写 `closing.takeover`。读取入口（`status --run`/`ready`/`gate --run`）投影同一
事实（`record_unprovable`/`record_missing`），给出与执行入口**同一条**出口——不得一边让去接管、
一边让回去补授权（同一缺陷的循环）。实例记录本身由机制生成、其最终字节在写 done 之后才确定，
所以它**不参与**「已在 HEAD 满足」的提交前判定：幂等由提交器按提交时刻的 HEAD 与工作树比较。**候选提交树核验通过后真实分支才前移、hook 改写不进历史**（2026-12-15 复核缺陷 11；2027-01-01 A1 修订）：
`git commit -- <路径>` 记录的是**工作树**内容，所以紧挨提交之前必须再核一次工作树的内容身份
（预检之后、提交之前被改过的内容因此不进历史）。`pre-commit` 一类的 hook 在提交**内部**
改写并重新暂存文件，任何提交前检查都看不到——因此候选提交在**临时 Git 目录**里生成，
真实分支引用只在主进程按**候选提交树**核完两件事之后才以 base 为条件 CAS 前移：
授权范围内每条路径的树身份 == 预检身份（`mode:blob`），且树里**没有**授权范围之外的路径
（`git commit -- <路径>` 期间 pre-commit 可以先 `git add` 别的文件）；核验通过后更新真实分支，
再执行真实 `post-commit`（与原生 `git commit` 同口径，`post-commit` 的退出码不影响提交结果）。
核验失败时**真实 HEAD 不变**，候选提交未被引用并丢弃（`head_untouched=true`、`head_moved=false`、
`rolled_back=false`），报告 `changed`/`extra` 与 `candidate_commit`，工作树保留 hook 的改写、
**不恢复用户索引**，留给人工决定保留或撤回（要保留就重跑 Check 并按当前内容重新确认）。
`post-commit` 包装器不再更新真实分支：hooks 被忽略时不补跑真实 `post-commit`。**目标分支与 base 一并固定**：候选构造前读取 HEAD 的符号引用，发布时只对该 ref 做 CAS；提交窗口内切到别的分支（即使新分支同样指向 base）时拒绝发布、真实 HEAD 不前移，由人核对当前分支后重入。**路径核对不依赖 diff 配置**：改动路径按「候选树 vs base 树」的条目差集算（`ls-tree -r -z` 严格解析、保留含空白与非 UTF-8 的原始路径、读取失败即拒绝发布），`git show --name-only` 的路径解析不再用于发布判据。**索引先于 post-commit**：CAS 成功后先把本次提交路径同步到真实索引（保留用户独立暂存与提交窗口内新增暂存），再执行真实 `post-commit`——hook 看到的索引视图与新 HEAD 一致；同步失败（索引锁被占用/索引在窗口内被用户改动）仍按既有 `index_sync_pending` 待办语义记录并拒绝，并把「该提交的真实 post-commit 尚未执行」随待办记下（`post_commit` 项 + facts `post_commit_pending`）：重入修复索引后由修复流程补跑一次真实 `post-commit` 并清掉待办标记（同一提交只补一次），不重复提交、不覆盖用户独立暂存。**补跑前核实 hook 看得到该提交**：真实 hook 与原生 git 一样在真实工作树/真实索引上运行，修复时若 HEAD 已前移到别的提交（并行对象又落了提交），补跑只会让 hook 处理错误的提交——此时不补跑，在 `post_commit_hooks` 里如实报告（`started=false`、`skipped=true`、`reason=head_moved`、`commit`/`head` 与人工处置出口），待办照常清掉；归档/结案结果把它们投影成 `post_commit_hooks` 事实并在 `next` 附上出口；**记录段续做同样消费**：归档/放弃的已归档分支（`resume_archived_record_group`、`_abandon_resume`）把该事实随回执透出并附出口，不静默丢掉（子记录续做也把该项事实挂在 `children` 对应项上）；**实例侧两条路径都收口**：① 结案记录提交已落地但有未收口的索引同步待办时，`_run_record_pending` 判未闭合，`terminal_complete_result` 不得直接报完成——重入走原续做路径修索引并补跑/交代该 hook（用户自行把索引暂存成与 HEAD 一致也不算收口）；② `run finish`/`run terminate` 的成功回执保留本轮实际执行的子记录恢复（`children_recovery`）并把其中的 hook 处置并入顶层 `post_commit_hooks` 与 `next` 出口——完成判据仍只取提交后的缺口事实，恢复过程不能因为"子记录已闭合"而从回执消失；`pending_index_sync_problem` 的出口按「该提交是否仍是 HEAD」区分「重入会补跑」与「HEAD 已前移、只修索引不补跑」。**提交路径枚举禁用重命名检测**：`git show --name-only` 在 `diff.renames`
开启时会把同 blob 的删除+新增折叠成 `R100 old -> new`，只列目标路径——越权删除会因此逃过范围核对
（2026-12-15 复核缺陷 14：结案提交里带上了 `D prior-release-cases.md` 却报 `persisted`）。范围核对
一律用 `--no-renames` 枚举真实改动路径。**结案提交来源分级**（2026-12-15 L02，2026-12-29 锚点修订）：结案提交消息可带 `closing.close_token` 对应的 `wf-close-token` trailer（辅助线索），但记录身份定位不依赖提交消息：读取侧在 `HEAD` 历史中查找父提交等于 `closing.commit_parent`、改动 run 主记录且提交内 `action.state=done` 的直接子提交（JSON 内 `close_token` 仅作辅助/squash 检测；缺失时若提交内 run 主记录偏离预期身份仍判 `changed`/violation，主记录匹配且无令牌时按来源证据不足处理），再用结案提交消息的 `wf-run-record: <mode:blob>` 固定提交前 run 主记录完整内容身份（缺失时回退 `closing.expected_record_digest` 规范 JSON 摘要 + 提交 blob 等于规范序列化）与登记内容身份核对提交树；记录组内容身份核对只对 `closing.record_group` 的成员做——`allowed` 里的其它授权路径（例如异常终止不随组提交的用户定义源）树里可以仍是旧版本，不把"这次提交没碰过"的路径判成改写；主记录被改写（含删除 `closing.close_token` 字段）即判 `changed`，不因令牌缺失提前报 `insufficient`。**结案提交来源分级只报告事实**：浅历史边界（提交或父提交不可达）、缺少 `closing.commit_parent`/`close_token`、找不到锚点匹配提交，或同一 close token 仍存在于其它 ref/`ORIG_HEAD`（说明本提交是 squash/rebase 整合/替换历史）时，证据报 `insufficient`——不把后续整合改动误判为结案越权，也不建议 revert 已完成记录。当前锚点对应的直接结案提交已证明含 `extra`/`changed`（含 run 主记录被 hook 改写/追加换行）且未在后续 HEAD 中恢复时，记 `state=violation` 并写入实例结算 `record_scope_evidence` 与违规事实：实例 `complete`/`persisted` 为假，原操作重入、`run finish`/`run terminate` 跨入口重入与干净克隆均拒绝正常完成且不产生第二笔结案提交；人回退该提交（新记录提交更新 `closing.commit_parent`）或在 HEAD 恢复违规路径后重入收口。提交偏差本身**不持久化 `closing.commit_failure` 账本、不自动回退、不恢复用户索引、不二次提交失败账本**；不旧 schema 兼容。**提交失败不得留下假完成态**（复核缺陷 6）：写盘失败回滚一律把动作放回
`persist_pending`，绝不把上一次结案的 `done` 原样留在工作树；完成判定另外要求工作树里的实例记录
与 HEAD 一致（有未提交改写就是"记录组未提交"）——只看"HEAD 里有一条 done"会把两份不同的结案事实
（HEAD 的 normal/done 与工作树的 abnormal 接管记录）混用，重入就会在没有任何新提交的情况下宣称
已持久化。**Git Index 是独立用户工作**（K03）：记录组要暂存的每条路径先按操作前的三份身份（HEAD 条目 / 索引条目 / 工作树的 git 内容身份）核对；索引条目等于 HEAD（没有用户暂存）或等于工作树（暂存的就是这份内容）才按精确路径暂存，索引同时不同于 HEAD 与工作树（含“HEAD 尚无该路径但索引里是另一份”“索引已暂存删除”）时**不动索引**：阻断本次提交，在 facts 的 `index_conflicts` 里逐路径给出三份身份，出口是“提交它或 `git restore --staged <path>` 后重入”。「已在 HEAD 满足的路径不暂存（`HEAD=v1 / Index=v2 / 工作树=v1` 的索引原样保留）；不得用 reset、清理索引或覆盖工作树来绕过冲突。这道核对在**所有**提交路径上执行（普通归档的业务段与记录段、放弃改动去向与记录段、收工处置、实例记录组）：`git add`/`git commit -- <path>` 都会把同路径的独立暂存换成工作树内容，提交在独立临时索引中执行、失败不改用户索引，所以成功提交前必须先按三份身份拒绝（`WF_WORKSPACE_UNRESOLVED`，`facts.conflicts` 给 mode:blob 与出口，索引未被触碰）。
**目录请求按 git 的展开语义落到具体文件**：记录段交给提交器的是归档记录目录，而
`git add -A -- <dir>` 会重写目录下每个文件的索引，所以三份身份必须逐**文件**比较（索引条目 ∪
HEAD 条目里落在该范围内的文件）——用目录名去索引/HEAD 里查会两边都取不到，把「索引 == HEAD」
误判成立而漏过子文件的独立暂存（2026-12-14 复核缺陷 1：归档记录段重入覆盖了归档目录内
`prd.md` 的暂存）。

每次正常或异常归档的持久化被核实成功后、以及本文 §5.2 的启动校验固定顺序通过后，都触发本文 §6.2 的挂起复评。归档入口先以只读事实确认原归档 action 已结束，再调用 task.reassess；不在已归档任务内追加复评结果，关联未归档 T 的变更由其记录承载并核当前写权范围。复评触发面只报告挂起集合与逐条条件、“待复评”及重入出口（不代写、不撤销已成立归档、不伪称清挂起）；清挂起由任一会话的 `task-reassess` 执行（写权已退役，2026-12-05）（2026-11-28 人裁：触发面只报告）。复评与归档本身两个结果分别报告，避免为重试复评重复归档或重复提交。

正常/异常归档未完成持久化时，依赖与流程推进保持等待，避免只见 archived 就消费未完成动作。对象记录仍保留。归档成功后记录处置只作事实（不设写权/绑定），其合法待提交公共控制差异按本文 §4.5 单列，不以反复写“已提交”制造无限提交链。

### 5.4 repair 与不可解析记录

repair 先只读汇总对象原文的安全片段、Git 锚点、引用图与已落盘步骤，再给具体候选修复与影响。预览指纹只授权该方案；应用时同锁重核，维护标记状态不明时先确认无其他维护进程，恢复能证明的范围，再按 action 受控写入，验证全图/引用及结果。原文保存在预览确认的恢复材料中，敏感内容不进入报告；恢复材料不是新的任务事实源。

维护事实不可证明时不给常规推进伪造新起点；保留诊断与独立卸载。单记录删除前核活动/归档前置、来源、继任与实例引用；不能通过删坏记录获得可继续状态。记录原文无法解析时允许人指定可证明事实重建，不要求先能解析才 repair。项目标识重建由 repair 入口在同一动作内生成新 UUID4，并与预览登记的旧值比对，相同则重新生成直至不同，落实设计稿 §3“重建不复用旧值”；同时对旧标识的本机解释器确认记录执行明确失效并保留依据；只有模型代填确认的路径不允许。

完整修复后回执、提交/待提交和释放按本文 §4.5；失败保持恢复检查点。锚点修复只恢复定位，不恢复已失效的批准/Check。repair 不能代替合法日常删边、内容修改或范围批准；例如正常删掉冗余依赖走建删边入口，不算结构修复。

## 6. 依赖、返工、替换与放弃

### 6.1 依赖计算与局部图校验

就绪以任务唯一 prerequisites 为准，查活动成员及被引用归档成员；满足条件为正常归档且其归档持久化已完成（按本文 §4.5 定义的可达提交查证、以本文 §5.3 的归档登记结构派生）。图遍历按稳定 id，DFS 三色或等价拓扑算法检测自环/环；候选图校验在全部写入前完成。无法解析的被引用对象阻断相关子图，不把“未知”当依赖满足。

独立建边由人发起，两端都在活动区且前置未归档；新任务定义可引用已正常归档历史前置。执行中新增前置允许继续当前执行，只挡收尾；首次开工、暂停后恢复和重新 Plan 入 Execute 仍核各自前置。删边仅改未归档持有侧，目标可在归档区，死引用走 repair。

无显式对象的新会话先按下述独立接续资格过滤，再按 created_at、id 排序给就绪建议；人选择后带 `--task` 接续。就绪是可选择性，不等于已有开工批准。阶段尾任务只是普通任务的人约定，不引入另一项目状态机。

**独立接续资格（所有入口共用）**：task.run_id=null 时可作为普通任务候选；非空时先读取该实例的终态和必要任务映射。在途实例的任务只可由处理该实例且 cursor.task_id 正确的会话推进，不得直接以 task 绑定选取。实例已异常结束时，只有 task.independent_resume 非空、其 decision 明确保留本任务、termination_action 对应实例已持久化的终止动作，且实例处置摘要与任务许可一致，才可在新会话独立接续；正常结束实例没有未完任务可借此恢复。未知、缺失、冲突或 closing 未完成只诊断/恢复，不当作独立任务。历史 run_id 保留，不因独立接续置空。

显式对象/创建身份候选过滤、开工/恢复、本文 §5.2 的启动校验和 Check/Finish 都调用同一资格判断；它只授予选择当前对象的资格，仍须核暂停、依赖与批准。合法保留任务后续完成不重开原实例；无许可直接选择在途任务输出 WF_BINDING_MISMATCH，记录事实未明输出 WF_HISTORY_UNRESOLVED。周期巡检按本文 §8.5 检查“非保留任务绕过实例独立执行”的历史非法组合。任务记录枚举跳过损坏记录（由对应对象的诊断入口报告），创建判重与同名提示只扫活动区。**已归档对象不接受实例暂停/恢复的附带修改**（2026-12-14 J04）：`run pause`/`run resume` 只对仍在途的当前任务写 `paused`；已归档任务是已入库的业务终态，不因实例暂停而变脏，也不因此被要求重新归档。

### 6.2 返工与挂起复评

> 2026-12-29：复杂替换/返工状态机已删除。当前 `task-rework` 只建 `rework_of` 子任务；默认不改原任务前置/挂起/暂停，需要暂停时显式 `--pause`。暂停提示按最终 `task.paused` 事实生成（本次刚暂停 / 原本已暂停 / 未暂停），重复执行同一决定或原任务已暂停时不得把已暂停说成未暂停（2027-01-01 A5）。不自动改实例映射/游标，不建谱系放行/自动核销 WIP；返工谱系 WIP 阻断豁免保留（见本文 §3.5/本文 §4.3）。以下历史段落仅作存档，不描述当前实现。

人确认 T 缺陷与 R 范围后，在 T.action 登记完整候选：R 继承 T 的原前置与 rework_of=T，T.prerequisites 增 R 且 suspended=true；先预检 R 目标碰撞和候选图，再固定 R id。落盘顺序为创建 R 规划记录 → 更新 T 挂起及前置 → 同实例时更新 task_map/sequence_changes → 验证后置。未完成动作阻止 R 提前执行或 T 清挂起。

同实例在 sequence_changes 保存 R 的原步骤、source_task=T、resume_task=T，cursor.task_id 临时定位 R，T 不自动 paused；R 完成并复评后，按已登记返回目标恢复 T，T 仍等待其他返工时仅报告等待。嵌套返工按这些来源引用恢复最近尚未完成的返回目标，不成为用户可编程的嵌套工作流。普通任务绑定则 T 显式暂停、保存交接/工作区，新会话绑定 R。**R 是 T 的交接承接方**：T 的保留 WIP 不构成 R 的绑定/开工阻断，也不构成 R 的 Check 争抢（本文 §3.5/本文 §4.3 的返工谱系例外）；返工集合全部归档后，`task-reassess` 清挂起时把 T 的 wip 记为 `resolved={choice:"rework-completed", rework:R}`（核销点），旧登记不再挡住其他对象；**全或不动**：登记路径仍有工作区差异时不核销，保留登记并在 facts 报告`unresolved_after_rework`，交承接方/人处置（2026-11-27 人裁：全或不动）。R 仍须独立批准与开工，不能消费 T 的批准。

**返工来源 T 的终态（2026-12-01 人裁 ①）**：返工集合全部归档、R 的交付路径覆盖 T 的批准触碰面（`attributed` 路径对 `touch_paths` 的可证包含，本文 §3.4 同一算法）、且 T 无自身交付时，`task.work-satisfied` 按谱系交付放行（facts 记 `{mode: "rework-lineage", covering_reworks: [...]}`），T 正常归档；部分覆盖仍按剩余工作恢复续做（拒绝 facts 带 `lineage.uncovered` 与恢复出口）。T 的验证命令在 R 修复后的代码上执行；谱系受验路径进入 T 的内容指纹与检查锚点（只取 T 批准触碰面内的 R 交付路径；R 的提交归属不变），交付后内容再变即让旧 Check 失效。

返工集合由所有 rework_of=T 的活动和归档记录重建。复评条件为 T 未归档且挂起、集合非空、集合无未归档成员、T 前置全部满足，且相关跨记录动作已恢复（上位依据：设计稿 §5.4 失败/中断先恢复，不先清挂起掩盖残留）。清 suspended 保留 paused，复评不改变 paused（其他执行候选只作事实，不因它暂停 T）；T 仍暂停时出口是 `task-resume`，复评不代恢复。多个 T 按 created_at、id 排序逐个应用。

复评在锁内核对显式对象与复评条件后执行（不设写权/绑定参与判定），目标属于必要关联控制写入范围。它不是让 R 会话修改 T 业务内容的权限。R 异常归档不会自动满足 T 的前置；按已确认删边/重连后才可能清挂起。

`task-rework` 保留：v42 分析稿第 4 节 的删除要求属审查稿意见，不覆盖本机制稿；要删除须按设计稿 §0 的维护协议同批改本节、部署声明与 handler 自检，不以分析稿替代权威源。

### 6.3 替换

> 2026-12-29：复杂替换状态机已删除。当前 `task-replace` 只新建继任任务并写 `replaced_by`/`successor_id` 链接；不自动改依赖图、放弃旧任务、改实例映射/游标，也不继承前置。以下历史段落仅作存档，不描述当前实现。

输入为未归档、暂停已处置且未挂起的 T，继任者 S 的规划/继承路径与人的替换决定。决定数组首条为替换决定，其 `touch_paths` 是 S 的拟触碰面；T 有未提交改动时首条带 `disposition`（与本文 §6.4 同形状）。**逐次提交授权已退役**：disposition 本身授权 commit 路径；**commit 授权条目已退役**（给出即 `WF_RECORD_INVALID`）。决定的对象摘要：已批准任务只认批准对象（`approval.object_digest`、`approved_version` 或等价链归一版本），未批准任务以当前 PRD 摘要为对象。预览与正式首次执行共用唯一候选关系构造函数 `_replace_candidate_plan`（重入消费已固定快照）：统一继承集合为（T 的 `scope.attributed_paths(baseline_head)` ∪ `scope.attributed_by_decision` 的交付路径）∪ 正式确认 disposition 中 `commit` 去向的交付路径（预览在决定未给 disposition 时以未提交交付路径的默认 commit 建议展示），三者均剔除 `_is_control_record` 固定职责控制记录；先提交再替换与替换内 commit 因此产生同一继承口径。预览只读零写入，预生成并固定候选 S id，给出 `inherited_paths`、`uncovered_by_touch_paths`、`predecessor_prerequisites`/`successor_prerequisites`、`rework_of`/`successor_rework_of`、`downstream_to_repoint`、`unfinished_rework`、`run_mapping`、`sequence_change`、`disposition_draft`；`decision_draft` 预填上述决定字段并附带机制绑定的 `successor_id`、`expected_downstream`、`expected_prerequisites`、`relation_digest`，随人补全 `source`/`reason`/`disposition` 后原样回传。预览与正式入口的 `object_digest` 统一由 `_replace_accepted_object_digests` 解析：已批准任务取批准对象/等价链归一版本，未批准任务取当前 PRD 原始字节摘要；预览允许种子决定不填摘要并按该来源回填；显式给出的摘要仍须匹配当前批准/PRD，正式入口精确绑定，PRD/批准对象变化后旧草稿失效并指向重新预览。已有未落地意图时，预览沿用固定关系快照、只按新决定重算继承路径与内容身份，并附带 `operation_id` 与 `cancel_draft`（绑定当前操作与继任者的撤回决定骨架）；状态投影同样暴露 `successor`/`operation_id`/`cancel_draft`。预览与正式入口共用适用性判定 `_replace_applicability`：已归档/有终态、挂起、暂停、未给 `touch_paths` 的对象在预览阶段即按正式入口同一判据拒绝；已归档对象不是新替换候选（有已登记替换意图的记录组续做除外），`next` 也不得把它推荐为恢复方式。

已有未落地意图时，`task-replace --preview` 可省略 `--decision`，以固定决定为种子并按当前批准/PRD 重算摘要与 disposition 草稿；`--refresh-object-digest` 用于旧草稿摘要漂移后的只读刷新，正式入口仍要求精确绑定。业务内容或 PRD/批准对象漂移时，`status` 的 `content_drift`/`object_digest_stale` 与裸重入拒绝的 `next` 都指向不带旧决定的 `task-replace --task <T> --preview`（或 `status` 的 `cancel_draft`），不再重复失败的裸重入。`task-check`、`archive --draft`、`task-abandon --draft` 与正式入口共用未落地替换冻结判定：草稿可只读查看，但 `next` 直接指向应先完成的 `task-replace --task <T>`，不得建议必然被拒的收工/归档/放弃。T 的 `pending_operation`（`operation="task.replace"`，含固定 `action` 快照与 `_apply_abandon` 同构的 `plan`）是唯一权威恢复意图载体；`task.action` 是其同源投影，两处 `inputs` 指向同一份事实。首次意图登记通过 `_start_task_action` 的 `__commit_plan` 把预构建的完整放弃计划（含 `segments`）与动作快照一次原子写入 `task.action` 与 `pending_operation`，**早于** S 发布、下游重连与实例映射更新，普通动作覆盖 `task.action` 也不丢失恢复意图；未落地期间 `stop`/`archive`/`task-abandon`/`run terminate` 对 T 的新操作被拒（同码同出口），不会清除或覆盖该字段，普通暂停/恢复等不改写它的动作可照常使用；归档后内层放弃按协议清理 `pending_operation`，记录组续做阶段由留在归档记录里的同一 `task.action` 承接。`plan.replace` 只作 `{task, successor}` 身份引用（不作为恢复 `inputs` 来源，避免拼装残缺意图）。`action.inputs` 固定 `task`、`successor`（S id）、`decision`/`decisions`（人确认决定）、`inherited`（完整继承路径）、`prior_state`（T 在首次意图登记前的 `action`/`pending_operation`/`disposition`/`commit_grants`/`successor_id`/`write_mark`/`commit_failure`/记录身份快照，供人签撤回恢复）与 `relation`（候选关系快照：`prerequisites`、`inherited`/`inherited_commits`、`rework_of`、固定下游 `downstream[{id,before,after}]` 与 `downstream_ids`、实例 `run{run_id,step_id,task_map_step,seq_index,seq_resume_was_task}`）；内层放弃计划 `plan` 的业务与记录文件内容身份由 `segments.changes`/`segments.record` 与既有 `authorization.disposition` 内容承诺持有（经共享 `_new_abandon_commit_plan` 构造），`plan.replace` 只存 `task`/`successor` 身份引用，不复制决定或继承副本。`action.steps` 固定为 `preflight/create_successor/register_inheritance/reconnect_downstream/update_run_map/abandon_task` 六步，`action.targets` 覆盖 T、S 与固定下游，`action.steps[].state` 与 `next_step` 在需要保存 T 的原子保存点按真实后置谓词投影（`actions.STATES` 枚举不变，`done` 仍只表示控制后置成立、与 Git 提交无关；T 已异常归档但记录组未入库时 `action.state` 可为 `done`，不能据此判结清）。

正式执行在锁内按同一纯只读后置/阶段推导函数判定内部阶段（普通内部字符串，不进 `action.state` 枚举）：`settled`（T 异常归档、`settlement_facts` 已入库且无剩余责任）、`business_landed_record_pending`（T 已异常归档、记录组未闭合）、`partially_applied`（T 未归档且已有 S/关系副作用）、`not_started`（意图未固定或尚未产生关系副作用）、`conflicted`（候选图成环、受控关系第三方矛盾或记录不可核实/违规）。任何新替换意图登记前与重入重连前，都在首个写副作用前依次完成：① `_replace_applicability` 与 `_replace_binding_error`；② 对 T 未归档执行 `abandon_operation_preflight`（对象绑定、逐路径去向、预览内容身份与共享引用、`disposition.pending` 未落实项、暂存冲突、归档目标碰撞）；③ 首次执行必须具有完整的关系预览身份：`successor_id`、`expected_downstream`、`expected_prerequisites`、`relation_digest` 缺一不可，并与锁内候选关系快照一致；缺字段、不同继任者、不同关系快照或预览后新增下游/前置变化一律报 `WF_PREVIEW_STALE` 零写入，`next` 指向带 `--preview` 的重新预览命令（不得把缺字段当作“无变化”放行）。重入时若携带与固定决定不同的新决定，还必须绑定当前未落地操作：`operation_id` 等于固定 action id、`successor_id`/关系快照等于固定快照，内容身份由 disposition 预览身份与当前工作树核对；两份不同预览不能交叉使用，同一继任者不同内容或同一内容不同继任者都必须被检查，拒绝零副作用且原合法操作仍可完成；同决定续做或仅凭任务 ID 续做仍严格沿用固定快照。④ 以正式确认 `disposition` 重算完整 `inherited` 并核对 `touch_paths` 覆盖（`uncovered` 非空报 `WF_SEMANTIC_DECISION` 零写入）；⑤ 基于固定下游目标值应用后的全活动任务图做 `_prerequisite_graph` + 全图 DFS 无环核验，并核对 S 固定前置子集、下游受控关系（T 在而 S 不在为可写前像、T 不在而 S 在为后像、其余无关前置保留，T 与 S 同时在或同时不在为冲突）与实例 `task_map`/`sequence_changes` 条目可定位性（与执行器共用同一选择判据）无外部冲突——冲突在任何写入前报 `WF_DEPENDENCY_UNMET`/`WF_SEMANTIC_DECISION` 等码。冲突 `exits`/`next` 给最小且不丢第三方边的修边命令：T 与 S 同时存在时给 `dep rm --task <D> --prereq <T>`（删 T 保 S），T 与 S 都不在时给 `dep add --task <D> --prereq <S>`（保留 P_other 等既有前置只补 S）；环 `dep rm` 只针对盘上真实存在且通过同一守卫与实例动态写资格核验的边；意图已持久化时末尾附 `task-replace --task <T>`（意图尚未落盘则带真实 `--decision` 路径，绝不附必报缺参的裸重入命令）；无安全机械修边命令时只给 `status --task <T>`/`inspect` 只读核对出口而不给原样重撞命令。替换自身的 `next`/`exits` 命令统一使用不带 `wf ` 前缀的子命令形式。缺固定 `relation`/`decisions` 关键字段的残缺意图 fail-closed 报 `WF_RECORD_INVALID`；当前记录的残缺意图由 `status`/`next` 指向只读 `inspect` 与当前任务重建，不推断历史关系或授权。受控关系写入前统一核对未完成替换意图占用的具体边：`dep add/rm`、`task-replace`（含其下游重连）、`task-rework`、替换撤回、实例 `task_map`/`sequence_changes`/游标更新共用同一守卫；冲突在发布第二个继任者或改写关系前报 `WF_ACTION_INCOMPLETE` 并指出先完成哪个 `task-replace --task <T>`，允许无关边正常更新、固定下游恢复前像/后像与删除冲突态中 T/S 之一。固定下游任务在替换未落地期间不得被 `task-rework`（返工新任务会复制其前置并成为固定关系之外的新下游）；固定下游在未落地期间也不得被 `task-abandon`/`run terminate` 异常归档或 `archive`/`task-replace` 冻结——target 态虽然仍可向前完成，但冻结后无法再改回 T，同样会收走原替换的撤回能力；只有替换完成或撤回后才可处置。`run terminate` 的 keep 不归档，不受此限。固定前置任务不得被 `task-abandon`/`run terminate` 异常归档或被 `task-replace` 改写；正常 `archive` 保持原边、不制造不可消费前置，允许与替换并行（正常归档后 T 仍可续做或撤回并保留 P）。替换锁集合同步覆盖固定前置任务。恢复时不得把已归档异常/已被其他操作淘汰的固定前置重新加回 S；固定前置缺失/异常归档或固定下游冻结且未到目标关系时按 `WF_SEMANTIC_DECISION` 拒绝，`status` 投影列出 `dead_prerequisites`/`downstream_problems`（当前关系缺失时直接拒绝并指向当前任务重建）且不再推荐原样重入，改为 `inspect` 或按 `cancel_draft` 撤回，预览也不再生成不可消费草稿。

通过预检后按固定顺序幂等执行：发布 S 规划记录（未发布才 `_publish_task_tree`，`run_id` 归属与独立接续规则不变）→ 同步 S 的 `prerequisites`（补齐固定前置子集）与 `attribution.inherited` 条目 `{source_task, commits, paths, decision}`（已一致跳过 `save_task`）→ 只对固定候选 `downstream` 中仍指 T 的下游替换 T→S 并写回（已是目标后像跳过 `save_task`，不重新 `iter_tasks` 扩大写入面）→ 对固定 `run` 映射更新 `task_map`/`sequence_changes`（`superseded_ids` 去重追加 T，不重复 append）、`resume_task`（仅原 `resume_task` 为被替换 R 时改指 S）与游标指向 S（已是后像跳过 `save_run`；恢复时已切到 S 的游标/映射识别为同动作后像；若实例已终止或任务已有 `independent_resume` 则不改写其映射与游标，`update_run_map` 视为无剩余映射后置，S 作独立普通任务）→ 将 `successor_id`、已投影 `action` 与 `_apply_abandon` 的固定计划合并进一次原子 `save_task` 后调用 `_apply_abandon`（外层 `outer_action`/`outer_inputs` 贯穿内层放弃，内层不覆盖父动作身份与固定 `inputs`；T 业务处置未落地时内层按 `segments.changes` 提交并核 `expected_ids`，终态写盘、移动前 `action` 控制后置成立统一标 `done`，记录组经 `lock.outside` 提交）。正式回执与结清判据核对真实记录：已结清或重入已结清 T 在任何写操作与 Git 提交前只读返回 `WF_OK`；T 已异常归档但未结清只走 `_abandon_resume` 补记录组，不重写下游/游标或业务放弃。S 的 `attribution.inherited` 已并入 `scope.attributed_by_decision`/`classify_candidates` 归属事实，只要 S 的批准 `touch_paths` 覆盖继承路径，已提交继承路径即算 S 的归属交付，`work_satisfied` 与 Check 不要求 S 重复改写同一字节。

已结束实例留下的保留任务替换时，S 是独立普通任务，只引用来源，不重新加入原实例。普通任务对象仍是 T，T 结束后新会话处理 S。

中断期关系占有与继任者推进边界（T 存在未完成 `task.replace` 且 `status != archived`，即业务处置尚未落地期间）：本次固定意图占有 T 的前置关系、T 的下游重连候选边界与已发布 S 的固定继承前置。`dep add` 在写入前拒绝非幂等新增边 `--task <T>`、`--prereq <T>` 与 `--task <S>` 的非固定前置（已存在边的幂等 `dep add` 照常放行），返回 `WF_ACTION_INCOMPLETE`（returncode 非 0），`facts.exits` 与 `next` 给出 `task-replace --task <T>` 且记录/HEAD/索引/工作树零变化；`dep rm` 禁止删除 S 上固定继承前置（同码同出口），允许删除 S 的非固定额外边（用于解除冲突图）；T/D 的受控边只在 T 与 S 同时存在（删 T 保 S 修冲突）或都不在（补 S 恢复后像）时按冲突出口删除，删除会破坏唯一受控边/前像的 `dep rm` 仍拒绝；无关普通任务之间的 `dep add`/`dep rm` 不受影响。同一期间 `task-rework` 也拒绝作用于未落地替换的源任务 T 或其继任者 S（报 `WF_ACTION_INCOMPLETE`，`next` 为 `task-replace --task <T>`），防止绕过占有改写 T 前置/挂起或抢占实例游标；已有 `pending_operation` 时普通暂停等动作覆盖 `task.action` 也不影响恢复；`run terminate` 对含未落地替换的计划条目拒绝，普通任务 `stop` 与 T/S 的 `archive`/`task-abandon` 同拒（`WF_ACTION_INCOMPLETE` → `task-replace --task <T>`；实例内 `stop` 仍按实例语义拒绝），S 的 `task-abandon` 在来源未落地时也被拒；固定下游恢复被删掉的原 T 前置（前像）时 `dep add --task D --prereq <T>` 被允许，扩边仍拒。冲突出口给最小且不丢第三方边的 `dep` 命令：T 与 S 同时在时删 T 保 S、T 与 S 都不在且 S 未发布时恢复 D→T 前像、S 已在时补 D→S；命令与 `dep` 入口（存在性/当前 schema/终态/动态写资格/守卫）同判，意图未落盘或新决定尚未持久化时重入命令带真实 `--decision` 路径，无安全修边命令时只给 `status --task <T>`/`inspect` 只读诊断出口；继任者已归档/终态/旧 schema 在预检即报 `WF_HISTORY_UNRESOLVED` 零写入。同一期间 S 的推进类入口（`task-approve` 正式批准、`task-start`、`task-check`，以及 `task-replace` 自身）核 `S.attribution.inherited[*].source_task` 指向的 T：T 尚未异常归档时以 `WF_ACTION_INCOMPLETE` 拒绝，`facts` 给 `blocking_source_task=T`、`reason`、`exits`，`next` 主命令为 `task-replace --task <T>`；不拦 S 的只读查询、PRD 起草编辑与 `task-approve --draft` 只读骨架，也不拦无关任务。一旦 T 已异常归档（即使只剩记录组未提交），不得再用该守卫冻结 S，S 可正常批准、开工、Check 并归档，T 的记录组稍后由 `task-replace --task T` 补齐（即使 S 已归档或游标离开也不因游标位置拒绝）。

未落地替换的人签撤回（`task-replace --task <T> --decision <决定>` 且决定 `choice=撤回/cancel`、结构化 `task` 绑定 T）：撤回决定还必须绑定当前未落地的具体操作与继任者——`successor_id` 与 `operation_id` 等于当前固定意图；旧轮次/旧操作的撤回决定不得撤回新一轮替换，拒绝零写入并给当前操作/预览出口。仅当 T 未归档且固定业务计划 `_plan_irreversible_landing_detail` 为 `not_landed`、意图含 `prior_state` 时允许；T 已归档/已落地报 `WF_ACTION_INCOMPLETE` 并给 `task-replace --task <T>` 续做，`unknown`/`violating` 给 `inspect` 只读诊断，旧残缺意图缺 `prior_state`（或其键不全）/`relation`/权威 `pending_operation` 固定计划时 `WF_RECORD_INVALID` 零写入 fail-closed。撤回先全量只读校验 T、固定下游、实例 `task_map`/`sequence_changes`/`cursor` 与 S（已链接的 S 已归档/终态、自身有未完成操作或自身已有 `successor_id` 时拒绝，不写冻结记录），再按实例映射→固定下游（只把 S 边换回 T，保留第三方前置）→S 来源/实例绑定剥离→T 恢复 `prior_state`（清 `pending_operation`/`action`/`disposition`/`commit_grants`/`successor_id` 等替换痕迹并还原 T 原动作与处置）的顺序写入；S 不删除，只清 `attribution.inherited` 中 `source_task=T` 的条目、`rework_of` 与 `run_id`，成为可独立处置的普通任务。撤回幂等（重复调用无意图报 `WF_USAGE_INVALID` 零写入），`--preview` 不接受撤回决定。

未落地替换的撤回资格与预览共用同一业务落地事实：`cancel_available` 只在固定业务计划 `not_landed`、关系/前态完整时为真；业务已提交但终态未写时不得输出 `cancel_draft`，预览也不得生成新替换草稿，统一给裸续做/`inspect`。预览与正式入口共用外部冻结判定：T 是另一未落地替换的固定下游、固定前置或继任者时，预览即拒绝并给阻塞操作命令，不能先给可执行草稿再在正式入口拒绝。内容或 PRD 漂移时，`status`、`task-check`、`archive --draft`、`task-abandon --draft`、`run terminate` 和正式拒绝的 `next` 统一指向 `task-replace --task <T> --preview`，不再拼必然失败的裸重入。替换决定的同决定续做与未落地重签：调用方未带 `--decision` 或所带决定与固定 `decisions` 的 `plain_digest` 相同时，一律沿用固定决定与原 `segments` 计划续做（原字节未变时不需要原临时草稿文件）。业务已落地、记录待补或已完全结清时，显式决定必须与固定 `decisions` 摘要一致，且输入数组只能有这一条主决定；追加 `commit`/其他条目、文件缺失或损坏都 `WF_RECORD_INVALID` 零写入（裸重入仍可续做）。不得让另一操作的显式决定触发本操作的记录组提交或结清回执。所带新决定摘要不同且 T 尚未归档时，核对固定计划 `_plan_irreversible_landing_detail` 为 `not_landed`（已落地报 `WF_ACTION_INCOMPLETE`、不可核实报 `WF_HISTORY_UNRESOLVED`、违规按既有违规处理，拒绝用新决定覆盖已落地事实并给 `task-replace --task <T>` 原意图续做出口）：新决定仍须通过 `_replace_binding_error` 与 `abandon_operation_preflight` 的 disposition 内容身份预检及完整 `inherited` 覆盖检查，然后更新同一意图的 `decision`/`decisions`/`inherited`/`relation`（保留同一 `action.id` 与 S id，不另建第二个 S，同步 S 的继承元数据并跳过已处目标后像的下游/实例写入），随后由 `_apply_abandon` 以新 `decision_digest` 重建未落地业务计划并继续幂等执行至归档与记录组入库。同决定续做严格沿用固定快照中的 `relation.inherited`/`inherited_commits` 与 `inputs`，不因中断期外部 T 标记提交而重算扩大继承；新决定 `landing` 为 `landed` 时给 `WF_ACTION_INCOMPLETE` 与 `task-replace --task <T>`（续做原固定计划完成收尾），为 `unknown`/`violating` 时给 `WF_HISTORY_UNRESOLVED`/`WF_PERSISTENCE_FAILED` 与只读 `inspect` 出口。已固定放弃计划内层关于「不同决定已落地不可覆盖」的出口文案对 `task.replace` 统一指向 `task-replace --task <T>` 原决定续做，不进入死循环。

**替换记录不完整**：活动 T 只从 `pending_operation` 读固定替换计划，异常归档后的记录续做从 `task.action` 读取同一动作。缺少固定决定、关系、前态或业务/记录段时，预览、续做和撤回返回 `WF_RECORD_INVALID`，给出 `inspect` 与人工重建出口。仅有继任引用可以证明关联记录异常，不能作为恢复意图。已知关系冲突按受影响对象阻断。

**被替换旧任务后的下一步**（2026-12-14 H06）：T 的异常归档与"直接放弃"不同——它仍有合法继任者，实例继续在 S 上推进。因此 `task-replace` 的回执、`status --task T`、`status --run`、`gate --run`、`ready` 与 `run advance` 都指向继任者的当前阶段或未闭合记录的原操作续做，**不**建议 `run terminate`；只有没有继任者的直接放弃才使实例层只剩终止一条真实出口。实例正在结案/已经结束时，按首次结案方式续做提交或选择下一对象。

### 6.4 放弃与改动去向

对任一未归档 T，人可先决定停止；该决定立即冻结业务，不依赖原规划批准、Check、前置或返工成功。预览列未完返工、下游、尾任务职责、已有提交与未提交改动；每项给保留现状/反向修正/具名承接的实际去向，无改动显式记载。

disposition.pending 记录未落实项；放弃入口遇到非空 `pending` 在首个写入/业务提交前拒绝（零副作用），待决时不继续业务，也不提前归档。未提交改动须已授权提交或由人实际处置；同对象收工 WIP 的例外不扩张为放弃后遗留无主 WIP。停止决定可先保存，结案等实际处置；人仍可暂停释放，但工作区限制继续生效。

直接执行 `task-abandon` 时，逐路径 `disposition` 的 commit 去向本身授权提交（**commit 授权条目已退役**：给出即 `WF_RECORD_INVALID`，内容身份只由去向的 `contents`/`preview_digest` 与逐路径条目承载）。**预览内容身份（2026-12-22）**：`--draft` 生成的 `disposition_draft` 是 `{preview_digest, contents, changes}`——`contents` 是每条预览路径的 git 内容身份（`mode:blob`/`null`），`preview_digest` 绑定这份映射，每条去向条目也带该路径的身份摘要。正式入口**只消费与核对**这份身份：逐条 commit 路径必须给出明确结论（仍是确认的那份 → 提交；HEAD 里正是确认的那份且工作树另有改动 → 记为已落地、不重复提交也不带走新改动；内容变化/消失/读不到 → 在首个副作用前拒绝并要求重新预览）。正式入口**不得**按当前工作树重新生成授权依据自证。放弃决定以结构化 `task` 绑定当前任务（草稿已预填；缺该字段即输入不成立，`subject` 只是人读线索、可自由引用别的对象；错对象拒绝且零业务变化）。逐路径 `disposition` 的每个实际路径只允许一条去向（`commit|reverse|transfer|retain`；路径按仓库相对规范化后判重/判冲突），缺失去向、重复路径、提交与保留冲突、确认集合与当前可执行集合不一致都在首次写入/提交前拒绝；不得只提交剩余路径而静默缩小确认集合。保留部分路径 commit、其余明确 retain/已处置的合法组合。首次固定计划与本文 §4.3 使用同一内容核对；提交内容核验是直接入口、`task-replace` 与 `run terminate` 共用的必要约束，不是默认关闭的入口选项。已有固定计划的重试沿用原计划（内容偏离由固定身份拒绝，恢复原字节或人给新决定后推进）。

候选图允许下游/返工保留合法阻塞边；只有另有人确认才删边、重连或放弃这些对象。阶段目标保留则指向具名承接任务；明确撤回目标可不造替代任务，但不能宣称阶段已完成。归档时暂停/挂起以“放弃取消”历史处置，terminal=abnormal；只报告退出完成与保留风险，不报告业务验收通过。

## 7. 用户工作流与实例

### 7.1 有限定义格式

`.wf/user-workflows/<workflow-id>.md` 使用唯一 `<!-- wf-definition:v1 -->` 标记，其后紧邻一个 `json` 代码围栏承载机读定义，余下 Markdown 为说明。通用入口只解析该块，不求值 Markdown/输入。workflow-id 与 step/action/output 的局部 id 使用 `[a-z][a-z0-9-]{0,63}`；`human_points` 与 `verifications` 的局部 id 同受该字符集约束——它们同样是**引用标识**（前者进 `human_decisions`，后者作为验证声明 id 被命令参数引用），非该字符集会破坏引用与回执的拼装；这是引用标识编码，不限制业务路径的字符集。

| 字段 | 类型与语义 |
|---|---|
| `format_version` | 整数 1；未知版本不可实例化 |
| `workflow_id`、`content_version` | 稳定局部 id；正整数，每次源内容改变递增；快照哈希同时覆盖完整文件。`content_version` 的消费点仅限人查看与实例记录的版本展示（创建时随人确认的版本呈现、终止摘要引用），**不参与实例选择、迁移或任何门禁判定**（判定一律按快照 `digest`）；因此未递增只作可见提示，不阻断操作，静态校验只核其为正整数 |
| `purpose`、`applicability` | 非空文本；人的用途/适用性判断，不作表达式求值 |
| `inputs` | 名称 → `{type, required, description}`，type 为 text/path/artifact_ref/secret_ref |
| `steps` | 有序非空数组；每步为下述 task 或 human；id 全局唯一 |
| `completion` | 非空完成条件说明数组；结案核已满足的事实/人判，不从自然语言自动判真 |

设计稿要求的定义级“必要验证”由各任务步骤的 verifications 共同承载，completion 引用这些步骤的实际满足结果，不另在定义根复制一份验证清单。跨步骤整体验证须在末尾适用任务步骤明确声明其来源与所需前序产物，进入该任务批准规划并执行；只写 completion 自然语言不能替代必要验证。未明确承载步骤的必要验证使静态校验不完整，先完善定义，不让解释器猜测放到哪个任务。

共同步骤字段：`id`、`type`、`title`、`inputs`、`outputs`、`required`、`skip`、`human_points`。required 默认 true；skip 在必需项为 null，可略项为 `{condition, decision_point, downstream: [{consumer, output, mode, replacement}]}`，mode 为 unused/replacement，replacement 必须有合法来源。condition 是待人判的自然语言条件，不是代码或隐藏条件跳转。human_points 为 `{id, question}` 数组，id 在本步骤内唯一且禁止以 `plan-q-` 起始（保留前缀约束使本文 §1.3 的人判点 id 来源仅凭前缀即可区分，静态校验拒绝违例 id）；task 级问题在 Plan 完成、开工前处理，action 级问题在该动作完成前处理。可与同对象的规划批准等已有确认合并记录，不增加内容相同的重复问答。

task 步骤另有 `task_kind`（ordinary/initialize/bootstrap）、`goal`、`acceptance`、`actions`、`verifications`。actions 为有限有序 `{id, text, inputs, outputs, required, skip, human_points}` 数组；它只是单任务内的工作说明，不能产生新步骤类型或绕过四阶段。任务记录里的步骤契约随带 `outputs`（`step_artifact` 在此展开为实例专属落点；`{input: name}` 按实例输入解析成真实路径，解不出才保留声明），任务开工即可见必须产出什么，不必回读定义或等归档预检（r3 后续审查 b.2）。human 步骤有 `question`、`choices` 和答复记录要求，允许输出人的文本决定，不修改交付物、不承载业务命令。skip.decision_point 引用相应步骤/动作声明的人判点；**该判点的第一个选项约定为"允许略过"**，答复取其他选项时 `waived` 不成立（有答复不等于允许略过，r3 后续审查 b.3）；人判点可声明 `choices`（≥2 项）；skip 判点没有选项时定义入口即拒绝（步骤级与动作级同判据），旧定义/在途快照仍在 Check 按"无法判断是否允许"阻断（r3 后续审查 b.5）；答复保存实际决定及适用快照哈希，任务内部人判进 task.execution，独立人判步骤进实例结果。

输出声明为 `{id, kind, path, description, required}`，kind 取 delivery/step_artifact：delivery 路径相对项目根；step_artifact 的 `path` **是相对本实例/步骤专属产物根（`.wf/workflow-runs/<run-id>/artifacts/<step-id>/`）的片段**，只允许 `{run}` / `{step}` 两个占位，带 `.wf/` 前缀或指向项目数据目录的声明在静态校验即被拒绝——否则两个实例会解析到同一路径，上一轮留下的同名文件就能满足下一轮的必需产物检查。path 是具体安全路径，或 `{input: name}` 指向 path 类型输入，不拼接任意模板表达式；解析结果均核本文 §3.1 边界。delivery 的共享路径仍逐任务批准并纳入 Check，不因放在 `.wf/` 而排除交付。输入引用的唯一取值域如下；工作流 inputs[].type 表示输入值类型，from 表示该值的来源，两者不互相充当枚举。所有消费者只接受本表结构，不在 PRD/检查记录另扩 from 值。

| from | 结构 | 可用场景与解析 |
|---|---|---|
| input | `{from: input, name}` | 工作流任务/动作引用本实例已声明输入，按其 type 校验 |
| project | `{from: project, path}` | 普通任务及工作流，path 是已授权的项目相对路径，核真实文件和边界 |
| secret_ref | `{from: secret_ref, provider, name}` | 普通任务及工作流，provider 只取 env/host_store，name 是已配置秘密入口名；只保存引用，宿主传递值不进入 argv/日志/记录 |
| step | `{from: step, step, output}` | 工作流引用严格早于当前步骤的已声明产物，来源身份为前序步骤产物；消费按本节统一消费规则解析 |
| action | `{from: action, action, output}` | 同一工作流任务内部引用前序动作的已声明产物，来源身份为同任务前序动作产物；消费按本节统一消费规则解析 |

**统一消费规则**：上表 from 引用的消费方分三类——步骤输入（from: step）、动作输入（from: action）与验证来源（source: prior_step 的 stored_in: step_output），三类同用一条替代语义。解析时先核来源实际结果：来源正常完成则核验被引用产物本身；来源为合法略过且略过决定中已确认对该输出的替代映射（skip.downstream 的 replacement）时，改为核验替代来源声明的真实产物就绪并固定到当前任务批准验证材料；来源既未正常完成、也无已确认替代映射才阻断。“来源实际结果”按消费方身份取值：步骤输入取来源步骤在实例 step_results（本文 §1.5）的结果，动作输入取该动作在 task.execution.actions 的结果；验证来源按 established_by.action_id 定位来源身份——action_id 非空时定位到该具名动作，同时核前序任务的合法完成事实（由 task_map 解析）与该动作在前序任务 task.execution.actions 中该动作 id 的结果、其略过决定及已确认替代映射（略过决定的人判答复保存于前序任务 task.execution、动作结果行记 skipped，替代映射为该动作 skip.downstream 的 replacement），合法略过与替代分支按上述统一规则执行；action_id 为空时使用步骤级结果，即前序任务的实际完成事实（由 task_map 解析实际产物）。替代产物核验等同原产物，验证强度不降；验证来源走替代时的具体强度要求见下文验证声明段。

普通任务仅接受 project/secret_ref，因其没有实例 inputs/步骤/动作引用上下文；工作流按顺序边界使用全表。工作流创建时 type=secret_ref 的输入值采用本表 secret_ref 对象，type=artifact_ref 的值采用可解析的 project/step 引用；type=path/text 分别为安全路径/文本。通过 from=input 取得秘密引用后仍按 secret_ref 对象处理，不解析为要落盘的明文。秘密不可用仅报告引用名与缺失事实，不要求抄入定义/快照/实例输入；具体秘密通道由宿主能力及当前授权确认，不提供秘密通道的调用不能改用 argv。

验证声明保存 `id`、`source`、`established_by`、`stored_in`、`consume_at`（start/check/finish）。建立者与落点采用下表带类型引用，禁止把步骤名、任务 id 和自由文本混用；静态校验核类型和来源顺序，消费前解析为具体任务/文件/验证声明并固定版本。定义中的 `project_file` 和 `step_output` 可省略 `verification_id`，生成任务契约时由步骤声明 id 写实；`task_plan` 必须显式声明落点 id。固定任务契约必须带有效 `stored_in.verification_id` 与 `consume_at`。批准草稿、批准、开工和 Check 遇到缺失或无效字段时拒绝，并指向检查定义和重建受影响实例。

| source | established_by | stored_in 与解析 |
|---|---|---|
| existing_project | `{kind: project}` | `{kind: project_file, path, verification_id}`；path 是已有基线或已有验证说明文件的项目相对路径 |
| current_plan | `{kind: current_task}` | `{kind: task_plan, verification_id}`；在该步骤生成任务后，取其已批准 PRD 块的 verifications 项；不是源定义的步骤 id |
| prior_step | `{kind: step, step_id, action_id}`；action_id 可为 null | `{kind: step_output, step_id, output_id, verification_id}`；建立者必须是更早的任务步骤，action_id 非空时须命中该步骤声明的动作；落点必须是同一步骤声明的产物 |

project_file/step_output 的验证说明在对应文件内使用唯一 `<!-- wf-verifications:v1 -->` 标记与紧邻 JSON 块，内容为 `{verifications: [...]}`，各项复用本文 §2.3 的验证项格式；该块附着既有基线/声明产物，不另建命令注册库。prior_step 可在创建时尚无实际文件，但必须有建立者和产物声明；**推进、批准与 Check 共用同一来源解析**（原产物或定义声明的合法替代；替代按 `consumer` **与 `output`** 双重匹配，同一下游消费多份产物时不会用第一份的替身抵第二份；声明 id 与落点 id 都作为消费方候选）（r3 后续审查 b.4）；推进到消费步骤时，上游产物文件必须真实带 `wf-verifications:v1` 块并声明该验证，批准时若来源已可解析还要核其调用/工作目录与计划一致——只核文件存在会让任意同名文件冒充上游验证来源（r3 后续审查 b.2）；消费按本节统一消费规则解析——前序正常完成时由 task_map 解析其实际产物，前序为合法略过且已确认对该产出的替代映射时按替代来源核验，替代文件本身仍须带 `<!-- wf-verifications:v1 -->` 块、来源合法，其调用纳入当前任务批准并实际通过必要验证，验证强度不降；两者皆无才阻断。current_plan 的条目可以在任务 Plan 中补齐，但开工前必须落入批准版本。缺项、重复验证 id 或引用错位即阻断，不能用同名其他任务的声明补位。

消费任务把解析后的来源定位、版本/哈希和实际 invocation/cwd/input_refs 固定在本任务批准验证材料中；源声明只说明调用从何而来，不授予执行权。consume_at 指核对声明与就绪事实的时点，必要业务验证仍纳入 Check；到 Finish 才发现新增必要检查时回 Check 完成，不用待执行的 Finish 命令证明先前 Check 已通过。人调用 finish 的决定另存 finish_decision，不作为一个预先必需的 manual 检查制造循环。项目既有脚本仍以批准的固定调用执行，不把流程输入拼入 shell 正文。

下例是一个完整的定义文件，由 `<!-- wf-definition:v1 -->` 标记与其紧邻机读块构成，可直接复制到 `.wf/user-workflows/` 按本节规则解析校验；示例为存量项目的单任务定义，实际任务仍需批准验收与命令，示例不声称项目测试已存在：

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "bounded-change",
  "content_version": 1,
  "purpose": "完成一个已限定范围的变更",
  "applicability": "已有项目基线与配置",
  "inputs": {"request": {"type": "text", "required": true, "description": "人的变更要求"}},
  "steps": [{
    "id": "change", "type": "task", "title": "实施变更", "task_kind": "ordinary",
    "inputs": [{"from": "input", "name": "request"}], "outputs": [],
    "required": true, "skip": null, "human_points": [{"id": "approve-plan", "question": "是否批准当前规划与复杂度？"}],
    "goal": "按输入形成规划并完成获批变更", "acceptance": ["当前批准的验收项实际通过"],
    "actions": [{"id": "work", "text": "在当前任务批准范围内实现并验证", "inputs": [], "outputs": [], "required": true, "skip": null, "human_points": []}],
    "verifications": [{"id": "task-check", "source": "current_plan", "established_by": {"kind": "current_task"}, "stored_in": {"kind": "task_plan", "verification_id": "task-check"}, "consume_at": "check"}]
  }],
  "completion": ["change 对应任务正常归档"]
}
```

### 7.2 定义校验与创建

定义校验是**只读动作**：`definition validate` 不写记录（准备记录 2026-12-11 退役），只读文件并回显问题清单。静态校验依次检查格式/schema → id 唯一（含 human_points id 的保留前缀约束：禁止以 `plan-q-` 起始，见本文 §7.1）→ 步骤内人签对象 id 不得互相覆盖（步骤 id（human 步骤按它取答复）、步骤/动作级 human_points、actions 的 id 与空 `verification_ids` 的步骤直接验收 id，按决定匹配的分隔符边界两两比较；冲突在定义入口拒绝，已固定实例按冲突对的来源分档处置——来源按**每一处声明**判，同名跨来源记混合，固定直接验收/验证的 id 记定义出处）→ 引用来源与顺序 → 路径 → 必需/可略及替代 → 完成/验证/人判声明。必需/可略及替代环节同时核替代映射的下游一致性：可略项声明的 downstream.consumer 须指向定义中实际存在的下游消费方（消费方所属步骤/动作的 id 或验证声明的 id），replacement 须为合法来源引用且静态可核；步骤输入、动作输入与验证来源三类消费方均适用本文 §7.1 的统一消费规则，不设某类默认不允许替代的暗规则——未来若要禁止某类消费方使用替代，须在静态校验显式拒绝，避免定义通过静态校验后才在消费时被另一套规则阻断。静态校验不要求未来产物已经存在；但待解析验证必须声明建立者、持久落点与首个消费时点，不能用无来源自由文本占位。

未通过静态校验的草稿可以保留（它是普通文件），但不能创建实例；校验随时可重跑。定义是否提交由人按普通 Git 决定，校验不处置工作区、也不构成提交授权；换对象边界按设计稿 §4.4 的普通任务规则核。

创建输入为所选定义确切版本/哈希、确认后的实际输入、人已明确表态的步骤适用性与展开规则；`steps` 只承载已表态条目（`applicable`/`skipped`），必需步骤默认适用、可略步骤可省略（`deferred`）——省略不是“推断适用”，而是把该步的“做不做”留给首次推进时的 `skip.decision_point`（本文 §7.3）；创建时已表态且事实未变的决定直接复用，不重复索取。锁内重核定义未变、对象冲突、工作区合法，以及无基线时首任务自举约束；预检 run/快照/目标碰撞。先在 run.action 保存固定 run id/快照摘要及全部目标，再落完整快照、run 记录与目标范围，验证后置；成功仅取得规划权限，不自动批准业务。

实例步骤转成任务规划时，**定义声明的验收与验证必须镜像进已批准 plan**：该步骤声明的验收项 id 须全部出现在 plan.acceptance 的覆盖关系里；验证声明经其声明的持久落点（固定任务契约中的 `stored_in.verification_id`）镜像进 plan：落点 id 与 `consume_at` 逐项一致（批准入口核，可在 PRD 补齐或修正镜像后重批）；**声明 id 是定义侧身份，不要求在 plan 中重现**（2026-12-01 人裁：以落点 id 为唯一 plan 侧引用）；结构化验收的 `verification_ids` 同样经落点映射比对（声明 id → 落点 id）。该核对只防"定义里承诺的检查被规划悄悄丢掉/改名"，不替规划生成验收，也不把未声明的检查追加成必过项。

静态有效的定义仍可能在消费时阻断；例如前序应产命令声明但实际缺失，应停在相关步骤而非用备用命令替换。未知来源、输入缺失与类型不支持是阻断；授权/语义不明为需人裁决。

### 7.3 推进与任务映射

每次推进先核显式对象、本文 §6.1 的实例/独立接续资格、固定快照/格式、未完 action 与 cursor，再核真实输入、前序完成事实和验证就绪。首次到达 task 步骤时：**先复用与 `task-new` 相同的自举前置**（普通步骤要求当前基线/配置已生效；initialize/bootstrap 步骤不允许与在途自举任务并行；前置不满足即 `WF_CAPABILITY_UNAVAILABLE`/`WF_TARGET_COLLISION`，不写 run.action、不生成任务）→ 读取 task_map → 若无映射，预生成 task id/规划目录 → 校验上一未略过 task 步骤的正常归档继任者 → 在 run.action 固定新任务和顺序边 → 创建 task(run_id=本实例) → **预填 PRD 机读块里可推导的字段**（结构化 acceptance 同 id 镜像、声明验证的落点 id 与 `consume_at`；`existing_project`/已落盘 `prior_step` 来源可解析时连 `invocation`/`cwd`/`input_refs` 一起预填——批准按同一份声明核对；解析不出才留 `__WF_REQUIRED__`；`touch_paths` 不预填；写入结果进 `run advance` 的 `facts.prefilled_plan`，目录已存在的中断续做不重写）→ 写 task_map → 定位新任务 Plan。重入从固定 id 与映射找回，不新建第二份。

顺序前置只直接引用上一未略过 task 步骤的正常归档任务；human 步骤不生成任务边。**人判答复必须绑定本实例**：`run advance` 只接受 subject 含本实例 id、或 `object_digest=run:<id>` 的答复；一份决定同时命中步骤 id 与其 `skip.decision_point` 时，不作为该步骤的答复（一份决定只服务一个对象，步骤 id/判点 id 的重叠在定义入口已拒绝）；**定义摘要相同不构成实例绑定**（同一份定义可跑多个实例，输入与交付物不同），只按步骤 id 匹配会让上一实例的旧答复跳过本次人工确认（r3 后续审查 b.2、a.2）。**可略动作的输入不是建任务前置**：它们本次可能不做，缺件在 Check 真的标记 done 时才核（r3 后续审查 b.4）。**human 步骤的 `from: step` 输入在消费答复前核真实产物**：上游结果合法、产物声明存在、文件当前落盘；缺件以 `WF_DEPENDENCY_UNMET` 阻断，不先记 satisfied（R2）。额外前置、返工、替换按本文 §6 的人发起动作处理。整个任务四阶段完成且归档持久化可核后，才记录该步骤 satisfied 并推进 cursor（完成判定只有一份：`tasks.settlement_facts` 的四态——在途／终态已落且记录组入库／终态已落而记录组待提交／记录不可核实；正常终态但记录组未入库按可恢复态拒绝推进，以 `WF_ACTION_INCOMPLETE` 点名重入 `archive` 续做，不得报成「任务已异常归档」或引导 `run terminate`，`status --run`/`gate --run`/`ready` 读同一投影；2026-12-13 P02）；记 satisfied 前还须核该步骤全部 `required` 输出真实落盘（路径可解析、磁盘存在），`run finish` 对已 satisfied 的步骤重核，缺失不得正常结束。**同一核对前移到任务归档预检**：归档是任务进终态的那一步，`archive_precheck` 在业务提交之前按实例步骤声明核必需产物，缺失以 `WF_OUTPUT_MISSING` 阻断（出口：先产出这些路径再归档 / 改定义后迁移 / `run terminate`）；不能等到任务已归档、`advance` 才发现——那时任务已终态，出口只剩补产物或终止实例（r3 后续审查 a.1）。已有产物核条件通过可记复用，但任务 Check/finish 仍执行。**开工时点验证的来源同批核对**：验证声明以任务契约的 `execution.verifications` 为准（不读取旧 `step.verifications`），开工核验的 probe 也按同一形状传入（否则核验读到空列表）；`consume_at=start` 的验证在 `task-start` 就复用步骤契约的来源解析（原产物/声明文件/合法替代），来源不可解析时以 `WF_VERIFICATION_UNREADY` 阻断，不等 Check 才拒绝（r3 后续审查 a.5）。**预检顺序**：`archive_precheck` 按"实例必需产物 → 最终门禁 → 步进核对 → 提交授权"排列，产物缺失在最终门禁与提交授权之前就以 `WF_OUTPUT_MISSING` 报出，不让人先准备授权再返工（r3 后续审查 a.7）。**产物进入两条闭环**：它们按实例专属落点解析后并入该步骤任务的 Check 内容指纹（`content_paths`），Check 之后被替换即旧 Check 失效；`run finish` 的记录组提交只包含**定义声明过的** `step_artifact` 落点中已存在的文件（不递归收整棵目录，避免调试/临时文件随记录组提交），未覆盖时 `persisted=false` 并把路径列入 `uncovered`（正常结束不得声称完整；`run terminate` 不追加这条）（r3 后续审查 b.1）。**记录组在首次结束时固定**：首次 `run finish` 在**任何早退之前**把当时的记录组写入 `closing.record_group`（包括首次未获提交授权的情形），提交失败回滚也保留该字段；`persist_pending` 重入按同一组核对——文件在两调用之间消失、或存在但未被授权，都算缺件并保持 `persisted=false`（不按"此刻还在磁盘上的文件"重算，r3 后续审查 b.2）。**结案意图生效后只能续做结案**：`closing.mode` 一旦写入，`run advance` 与**该实例任务写入**（`write_scope`/`action_holder`）都按 `WF_SEMANTIC_DECISION` 拒绝，status 指向对应的 `run finish`/`run terminate`；**记录组在提交前核完整**，缺件时不写 `action.state=done`、不提交（Git 历史里不会留下假完成态）；正常结束的记录组已无法补齐时，人可用 `run terminate` 显式接管，记录 `closing.takeover` 并把终态如实改为异常终止（r3 后续审查 a.1–a.3）；**结案方式同样由首次结案固定**：`closing.mode=normal` 只能由 `run finish` 续做、`abnormal` 只能由 `run terminate`；换命令续做按 `WF_SEMANTIC_DECISION` 拒绝，避免缺产物实例用更宽松的终止规则报 `persisted=true`（r3 后续审查 a.1）。**产物字节以任务 Check 记录为基准**：Check 把 `step_artifact` 的逐路径摘要写入 `check.step_artifact_digests`，推进时用它核当前字节并把它记进 `step_results[].outputs[].digest`，收尾与 `persist_pending` 续做都比对这份摘要——归档后、推进前被替换的版本不能当基准，被替换的产物也不进提交组（r3 后续审查 b.3）。仅 `step_artifact` 受此约束：`delivery` 共享路径允许后续步骤合法改写（设计稿 §5.7）。

actions 的判定进度与人判保存在所属 task.execution，叙述与证据引用保存在 handoff/检查材料中，实例只引用任务事实；脚本核必须动作的结果/必要验证留痕，AI 在批准范围执行工作说明。任务内步骤级与动作级 `human_points`（不含已在实例推进消费的步骤 `skip.decision_point`）都必须有命中声明选项的答复；`waived` 一律要求定义声明 `skip`（不论 required 取值，2026-11-28 控制流修复批 + r3 R3）。**动作依赖必须兑现**：下游动作报 `done` 却引用一个未完成的上游动作产物时，步骤契约核对列出 `action_dependencies` 并阻断；上游 `waived` 但为该消费方声明了 `mode=unused` 或可解析的 `replacement` 时放行；上游 `done` 时按**当前步骤**定位动作产物（不同步骤可复用同一动作/产物 id，不能取到前一步的文件），缺失即登记 `action_dependencies` 阻断；动作的 `from: step` 输入在动作标 done 时同样核上游产物存在（可略动作的输入不再作为建任务前置）（r3 后续审查 a.3）；`replacement.from` 支持 `action`（同一任务更早动作的既有产物）（r3 后续审查 a.4、b.5）；`required=false` 的待办不阻断本身，但被他人消费时仍要结案。**`skip` 声明的人判点是略过的成立条件**：`waived` 只表示执行侧结论，不能替代 `skip.decision_point` 指向的那次人判——该判点没有人的答复时动作仍按未结案处理，其余动作级判点才随略过不再要求（r3 后续审查 a.2）。cursor.task_id 为受控返工 R 时只执行 R 及既定返回定位，不把 R 归档当作原定义步骤完成。结果不明的业务命令先查真实产物与结果，控制动作幂等不授权重放业务副作用。

可略步骤在生成任务前先处理 `skip.decision_point`：创建时已声明 `skipped` 且同批无相反答复的直接复用（`decision_source=creation`）；创建时未声明（`deferred`）或声明 `applicable` 的，按判点答复决定——判点必须声明 ≥2 个选项、首项为“允许略过”，取首项记 `skipped`（`decision_source=decision`），取其他选项按执行推进；声明 `skipped` 但同批判点答复为执行时两条人的事实冲突，`WF_SEMANTIC_DECISION` 阻断并给出口，不静默覆盖。判点略过的当前记录以 `decision` 字符串保存已选选项，完整答复存 `decision_detail`。收尾只认可核的当前选项或创建时已声明的合法略过。人确认条件与下游替代成立后在实例 step_results 保存决定并记 skipped，不为保存答复强建任务。**步骤级 skip 判点是实例级控制点，不再进入任务 `human_points` 重复索取**；动作级 `waived` 仍按同一判点选项核（见后文）。**复用满足的承载（2026-12-01 补登记，第十二轮盲审 P2-4）**：设计稿 §5.8「已有产物可复用，记复用满足」不另设 step_results 的 reuse kind——复用决定按既有通道落痕：decision-point 步骤记 `satisfied`（decision=认可复用的选项）；产物复用经 `from: step` 的 resolved 事实与 outputs 记录承载；跨任务的复用判断（如 LICENSE 属哪个任务交付）用 judgments 的「沿用」kind 留痕（可跨会话重建）。skill 指引（run advance 的复用核对）与该口径一致，不新增字段。已生成 task 则先明确放弃/替换及改动去向，未完对象不能被游标绕过。必需步骤变更必须按定义版本迁移/退出路径处理；口头略过不放宽框架 required 门禁。可略 action 同样要核其下游使用，不能把必要测试编码成可略业务动作。下游引用解析按本文 §7.1 的统一消费规则执行（来源正常完成核原产物；合法略过且已确认替代映射则核替代来源声明的真实产物就绪并固定到当前任务批准验证材料；两者皆无才阻断；三类消费方同用该规则），替代产物核验等同前序产物，不降低验证要求。

创建中断由当前请求侧车的完整 `inputs.creation` 与原授权续做；缺固定创建输入的旧意图拒绝补造。确认目标实例记录尚未落盘后，可由人保留原意图证据并重新创建。记录已落盘、只差清意图的当前中断按实际记录核后置。

### 7.4 正常结束、异常终止与迁移

正常结束核所有必需步骤满足、可略项合法、关联任务终态一致及人判齐全；保存 closing.mode=normal，核真实工作区后写 terminal=normal、ended_at 与 `run.action.state=persist_pending`，再按授权提交并只读确认持久化完成，最后释放。`--decision` 显式给出时逐项核验（只接受记录组 `choice=commit` 与绑定本实例的结案主决定；错对象/错实例摘要/记录组外路径/带 `task` 字段拒绝，且不写入有效 `closing.decision`）；不给 `--decision` 的简化路径仍合法。`run finish --draft` 只给出结案主决定骨架（`decision_draft`），不再给出旧 `commit_entry`。任一提交中断按本文 §5.3 的同一完成判据恢复，不在提交后追加尚未持久化的终态。任务 finish 调用由人实际完成，实例结束入口不代调。

异常终止可从任意未结束实例发起。锁内核身份/对象后保存人停止请求与 closing.mode=abnormal，逐个列出已生成任务、返工/继任者、未生成步骤、已有改动、外部依赖，并逐任务给出合法内容确认材料（`commit_contents`/`disposition_draft`）。人一次确认批量计划：放弃者走本文 §6.4，保留者在其任务记录写 independent_resume；执行中保留者先 paused，未开工者保持原 status，挂起/前置如实保留；未生成步骤记 not_executed，不创建空壳任务。内联 `decision_ref` 与独立决定走同一完整人签字段/来源/时间/理由/无占位/对象绑定校验（结构化 `task` 必须等于计划条目的 `object`；缺该字段即拒绝，`subject` 只是人读线索），不完整或错误对象的决定拒绝且零写入。**两个授权作用域分开（2026-12-22）**：`plan[].decision_ref` 承载子任务的放弃/保留决定与子任务业务文件提交（其 `disposition` 提前向预览给出内容身份）；`--decision` 只承载**父实例记录组**（记录 + 定义快照 + 落盘产物）——只接受覆盖记录组路径的 `choice=commit` 或绑定本实例的 `choice=finish/完成/pass`，错对象/错操作/错实例摘要/带 `task` 字段的条目一律拒绝。子任务的业务确认不得改变父实例记录组的完成条件，父通道的授权也不得顺手提交子任务业务文件。**终止续做保留首次结案意图**：首次异常终止在写 `closing` 时固定 `plan`（逐任务处置/决定/逐路径去向身份）；同一计划重入（如子任务提交失败后重试）不重建 `closing`——`close_token`、`commit_grants` 范围限制与已固定的 `record_group` 原样保留，只有本次父通道显式追加的授权才扩大范围（2026-12-22 复核）。已落地任务的决定/来源/内容不得被后续传入的计划改写；仅未落地任务经显式新决定时追加 `redecisions` 并保留 `initial_plan`/`initial_decision`。临时计划文件丢失时按 `closing.plan` 重建，缺 `plan` 不猜计划。

先校完整候选终态/图/全部放弃任务的逐路径去向/提交授权内容身份/共享引用（与直接放弃入口共用同一实现与内容核验强度），全部在写 `closing` 之前完成；任一失败零写入（不写 closing、不动任务、不提交业务），不冻结原本可推进的子任务。再按固定顺序逐 task 应用、保存实例终态及处置摘要、授权持久化、释放。若执行点发现改动未落实，保持 closing 与待决，不恢复业务；对象/记录无法核实时只读接收停止请求，待恢复后再写。中断后已归档的 task 不再次放弃，保留任务后续在新会话独立接续，不更新旧实例终止快照。异常终止的完成条件包含每个已归档任务的记录组：子记录未闭合时父实例不得声称持久化完成；空计划与多任务实例按同一判据。终态已落、父记录已持久化而子记录未闭合的存量状态在重入时只续做子记录并重新核对，不直接报已完成。

**记录组未闭合不得报成功（2027-01-01 A2）**：`run finish` 与首次/续做 `run terminate`（首次 finish、`persist_pending` 重入、首次 terminate 共用同一完成判据与缺口回执）只有 `persisted=true` 且无子记录缺口、无违规（终止另含步骤后置齐全）时才返回 `WF_OK`；父记录组与子记录组同时未闭合时，回执按父记录实际持久化事实写（`parent_record_persisted=false`，不得说"实例记录已入库"，`reason` 同样不得写成 `run record committed`），`next`/`exits` 同时给出父记录缺口与子记录续做两组恢复动作；**子记录是否闭合一律取提交后的 `instance_settlement` 事实**（首次 terminate 不再用提交前收集的 `children` 快照判完成——父记录提交期间真实 `post-commit` 可以改写已归档子任务的记录，旧快照会把有缺口的实例报成 `WF_OK`）；**结案提交失败回执按真实发布状态分档**：提交器把未发布的候选号放在 `candidate_commit`（`commit` 为 null、`head_untouched=true`），`_persist_failure` 只在提交**真的落地**（非 `head_untouched`）时判 `proven_violation`，候选被拒/未发布/索引待恢复各自给出口，不得把候选说成"提交仍在分支上"去引导人 revert；回执同时保留 `persisted=false` 与 `missing_records`——`missing_records` 在提交异常分支也按**实际未闭合的必需成员**生成（不折成空清单）；`persisted=false` 时按既有缺口码返回 `WF_PERSISTENCE_FAILED`、`WF_COMMIT_NOT_AUTHORIZED`、`WF_ACTION_INCOMPLETE` 或 `WF_HISTORY_UNRESOLVED`（tier 与退出码随之非 pass/非 0），并在 facts 保留 `persisted`、`missing_records`、`children` 与全部缺口事实、在 `next`/`exits` 给出可执行续做入口；恢复语义不变（不重复提交、不覆盖用户索引）。**实例完整性（正常结束与异常终止共用）**：实例是否"完整持久化"只有一个投影——实例终态已落、实例自身记录组（记录 + 定义快照）已入库、且它负责的每个已归档对象记录组已入库；执行入口（`run finish`/`run terminate`/`run advance`）与读取入口（`status --run`、`gate --run`、`ready`）都读它，不得对同一事实给出相反结论（2026-12-14 H02/H03）。实例负责的对象集合 = 步骤任务 ∪ 被替换的旧任务 ∪ 受控返工：步骤任务必须正常归档，被替换/返工的旧对象允许合法异常终态但记录同样要入库，未归档对象由任务轴（或终止计划）负责、不构成"记录未闭合"。终态已落但记录组（自身或子对象）未闭合时，各入口只报告未闭合事实与**原操作**续做入口，不宣称完成、也不改变首次结案方式。**结案提交与历史诊断**：正常结束和异常终止保留本次提交前后的内容与路径核对，以及本工作区失败后的原授权重试。已结案后的日常投影核对动作 done、父子记录存在且已入库、自身必需成员已入库且在当前检出无独立改动。检查历史成员的原有内容身份、提交来源和跨检出差异使用 `inspect` 的 `facts.run_closings`；已保存的实际提交失败仍进入完成判据，直到本地处置事实成立。固定记录组在首次结案时写入 `closing.record_group`，草稿与重试复用；`persist_pending` 可由原结案入口续做首次固定，已写 done 却缺组时只提供 `inspect` 诊断，不补造历史身份。**结案快照可核对**（K04/K05D）：`closing.objects` 里已归档对象的 `record` 必须是**项目相对路径**，`record_digest` 必须等于 **HEAD 字节**摘要；引用不可移植或摘要缺失的存量快照（0.0.80 的绝对路径 + `null` 摘要）不得算已核实的完成，只给 `inspect` 诊断。映射/快照点名却读不出记录的对象是 `missing`（阻断完成，只给 `inspect` 诊断，不得折成在途、不得伪造续做命令）；结案后被独立改写、且结案字节不在 HEAD 的对象是 `unverifiable`（同样只给诊断）——两者都不靠新建空对象、伪造终态或重执行业务补齐（2026-12-14 J03）。**结案责任快照**（2026-12-14 J06）：`closing.objects` 固定结案当时的对象集合、归档状态与记录字节摘要；完成条件只覆盖快照里**已归档**的对象。结案时仍在途的任务进入 `left_open`（历史引用，不是当前责任），其后续独立接续/归档不回写旧实例，也不改变原实例的完整性。旧 run schema 不提供兼容分支；当前 schema 缺 `closing.objects` 时如实标记 `closing_objects_missing`，不把缺口折成“无责任”，也不补写旧记录。

**记录组与用户定义源**：正常结束的记录组 = 实例记录 + 定义快照 + 定义声明过的已落盘实例产物 + 用户定义源（`.wf/user-workflows/<workflow-id>.md`）。定义源是 Git 跟踪的用户数据（设计稿 §5.7），但只有它的**当前内容的仓库形态（git 内容身份）仍等于本实例固定的快照摘要**时才进入记录组：实例创建后用户对定义源的独立修改只改变"下一次选择"（本文 §7.4 首段），不得被静默纳入本次提交，作为 `definition_source_drifted` 事实报告；未被提交授权覆盖时保持未提交并列入 `uncovered`，不自动提交。异常终止不追加定义源（终止是把现场留下、不声称完整），其记录组按首次固定值核对。**定义源不进入完成判据**（2026-12-15 复核缺陷 8）：
它随结案入库只是为了让别的检出能继续用这份定义；实例是否"完整持久化"由**实例记录 + 固定定义快照**
（+ 固定组里的实例产物）证明。用户之后提交新版或用 `git rm` 退役定义源，只影响"下一次选择"，
不得让已由结案提交与固定快照证明过的实例重新变成未完成，也不得成为"记录组不可能补齐"的理由
（否则恢复入口会把已验证的正常结案改写为异常终止）。**已退役的定义源同样从有效组排除**
（2026-12-15 复核缺陷 9）：记录组固定之后源被删除/改名时，它从**本次提交**的必需集合里去掉并作为
`dropped` 事实报告——否则恢复必需产物时会被要求补回已退役的定义源，而草稿只列磁盘上存在的路径，
授权范围与实际阻断条件不一致（提交被拒、接管也不成立，恢复因此死锁）。**漂移判据与检出无关**（2026-12-15 复核缺陷 7）：创建时
`_definition_text` 以文本模式读定义源（换行归一到 LF），快照摘要因此是**规范化后**的摘要；判定漂移必须
用同一形态——工作树内容的**仓库形态**摘要（`hash-object` 后的字节摘要）与快照摘要比较（只读核对不得把未入库的用户内容写进项目 Git 对象库：对象已存在时只读，否则只写进程私有临时对象目录并在读完删除，`git cat-file -e` 不因此由失败变成功），而不是工作树
原始字节。否则 `.gitattributes` 的 `text eol=crlf`（或 `core.autocrlf`）下，一份从未被改动的定义源会被
判成漂移、排除出记录组，结案后别的检出没有这份定义（`definition validate`/`run create` 全部
`WF_PATH_INVALID`）。真正的内容改动仍改变仓库形态，照旧判漂移；只改换行不算改动（Git 本身也不存这种
差异）。

**跨会话发现**：实例记录组未闭合（未获提交授权、提交失败、父记录提交失败、子记录缺失）时，`status`/`status --short`/`ready` 按两个 git 事实（`.wf/workflow-runs/` 下仍有未提交路径，或 HEAD 里存在记录组未闭合的实例记录）列出该实例、未闭合阶段与原操作续做入口；业务在途的实例（尚无终态、也没有未闭合的已归档子对象）不算"记录待处理"，不列成恢复对象（2026-12-14 H04/J03：旧版本产生的"HEAD 已 done、快照缺失"在干净克隆里没有未提交差异，只扫工作区会漏掉）。

编辑定义只改变下一次选择，不改既有快照。采用新执行语义时，先终止旧实例并处置未完任务，再由新会话新建实例；可只读引用旧产物并重新核验，不能认领旧 task 或直接套旧 cursor。纯文字修订仍生成源内容版本/哈希，实例无需迁移。

## 8. 配置、执行器与本地知识

### 8.1 项目配置与缺省

`.wf/project-config.json` 的首版 schema 为下表。发行骨架包含缺省而不是占位；初始化/接入由批准提案生成实际配置。后续通过 baseline 子操作成组应用变化文件，升级保留项目数据。

| 键 | 类型/缺省 | 消费与非法出口 |
|---|---|---|
| `schema_version` | 正整数 1 | 配置解释版本 |
| `python_executable` | 可选路径，无缺省值 | 本文 §8.2；设置但失效不得向下回退 |
| `tdd_default` | 布尔 false | Plan 按项目缺省提出任务取值，人批准 |
| `review_file_hint`、`review_line_hint` | 正整数 3、80 | 提醒复评复杂度，不自动分类 |
| `split_file_hint`、`split_line_hint`、`merge_line_hint` | 正整数 8、400、10 | 体积提示，不自动拆合任务 |
| `spec_verify_days` | 正整数 90 | 到期与 extracted 分流 |
| `spec_reclaim_tasks` | 正整数 5 | 回收统计窗口 N |
| `inspection_every_tasks` | 正整数 10 | 正常归档累计数整数倍触发巡检 |
| `spec_output_codepoints` | 正整数 12000 | 每次 spec 加载/输出响应的软预算 |
| `verification_timeout_seconds` | 整数 1800（默认 1800 秒；0 = 显式 opt-in 不设上界） | `check.py::_run_argv`；负数、布尔、非整数（含字符串）即 `WF_RECORD_INVALID`，不静默退为无界；0 合法且不视为非法值。**参与检查锚点**：它改变单条命令的通过/失败 |
| 不进检查锚点的键 | — | 只影响提示、节奏与回收观察：`spec_verify_days`、`spec_output_codepoints`、`tdd_default`、`split_file_hint`/`split_line_hint`/`merge_line_hint`、`review_file_hint`/`review_line_hint`、`inspection_every_tasks`、`spec_reclaim_tasks`（`check.CONFIG_ANCHOR_NON_JUDGMENT = config.PROMPT_ONLY_KEYS + tdd_default`；除 `tdd_default` 外的提示键变化不阻断有效配置，新增键默认参与锚点与批准快照） |

**有效配置的唯一解析（2026-12-22）**：普通任务只使用“已批准且当前文件仍一致”的项目配置。唯一解析器 `tasks.effective_baseline_config()` 扫描活动与归档的当前 schema 任务记录：首次接入必须存在一条同时覆盖 `.wf/baseline.md` 与 `.wf/project-config.json` 的已批准 `baseline_apply`（按该记录的 `full_approval.files` 判定同一份提案同时覆盖；分开签的两份单文件提案只累计后续更新，不构成首次完整批准）；之后每个文件取最近一次覆盖它的批准记录（按逐文件 `approved_at` 实际批准时点排序，不用累计记录的本次操作 `at`），分别比较其 `digests` 与当前两文件摘要。返回 `effective`、`effective_source`（含逐文件 `sources`）、`full_approval_source`、`approved_files`、`approved_digests`、`current_digests`、`changed_after_approval`、`pending_bootstrap`。`task-new`/`task-approve`/`task-start`/`run advance` 生成普通子任务、`task-rework`/`task-replace` 创建普通继任者、`check.current_anchor`、`check.verification_timeout`、`gates.evaluate_cli`（含 `gate --run`）的普通任务判定及 `_resolve_tdd` 的项目缺省都消费同一解析结果；配置不生效时阻断，不得退回直接读取活文件作为默认值；出口必须可执行（2027-01-01 A3）：① 误改 → 只把被改动的文件恢复为 `facts.approved` 摘要对应的字节（从已批准版本的提交/备份取回，如 `git show <已批准提交>:<文件> > <文件>`；不用 `git checkout --`，它取的是索引内容、可能含用户独立暂存），普通任务随即恢复；② 保留修改 → 用在途接入任务（已有就带 `--task <id>` 继续，不新建第二个）：`task-new --kind bootstrap --title <标题>` → 写 PRD 把 `.wf/baseline.md` 与 `.wf/project-config.json` 写进 `touch_paths` → `task-approve --task <id> --decision <批准文件>` → `task-start --task <id>` → `baseline-apply --task <id> --files .wf/baseline.md,.wf/project-config.json --preview --out <草稿>` → 人填批准 → `baseline-apply --task <id> --files .wf/baseline.md,.wf/project-config.json --decision <批准文件>`，完成后重跑原命令。`status --task`、`status --short`、无对象 `status` 与 `ready` 消费同一解析结果：普通任务不生效时 `next` 指向上述恢复路线（并投影 `effective_config` 事实），不再推荐必被拒的 `task-approve`/`task-check`/`task-new`；具体对象续做（记录组未闭合、后继任务、实例在途/续做）优先于恢复路线，但归档对象兜底的“直接建下一对象”（`ARCHIVE_TERMINAL_NEXT`）在漂移下会被拒，同样让位给恢复路线（`status` 完整视图与 `--short` 同口径）。**已有在途接入任务时优先继续它**：`changed_after_approval` 与 `pending_bootstrap` 同时存在时，保留修改路线带 `--task <id>` 继续该任务，并提示批准触碰面须覆盖这两份文件——不再引导新建第二个接入任务（会被 `WF_TARGET_COLLISION` 拒绝）；`pending_bootstrap` 带阶段事实（`phase`、`status`、`paused`/`suspended` 与 `approved`＝该任务规划是否已按 `_is_approved_plan` 批准），提示只列该阶段真正还缺的步骤；任务暂停/挂起时先回显恢复前置（`task-reassess`/`task-resume --task <id>`，暂停是人的决定、框架不自动解除）再列应用步骤；**直接入口共用同一套前置**：自举任务的 Check 与单项验证在基线前置命中时同样先给恢复前置，并把续做入口保持为用户原本发起的那个（`--prepare`/`--finalize`/草稿/单项验证 `--run-verification <id>` 按原旗标重建，不换成无阶段参数的整轮 Check）：Plan 未批准 → 批准规划+开工；已批准未开工 → 只开工；已开工 → 只 `baseline-apply` 预览/人批/应用（不列必被拒的步骤）。initialize/bootstrap 自身在建立或更新基线/配置时可读写当前工作树，但其 Check/Finish 仍要求本任务有已批准 `baseline-apply` 且整体有效配置成立（首次接入完整覆盖两文件；后续单文件批准可沿用历史已批准的另一个文件）。Check 的 `config_digest` 仍对当前活文件求**内容身份**以检测变化，不作为普通任务的配置默认值；`complexity_hints`、`spec_verify_days`、`spec_output_codepoints`、`inspection_every_tasks`、`spec_reclaim_tasks` 等纯提示/节奏/输出预算读取可保留活配置，但只作提示，不参与门禁或任务默认值。**提示键只影响提示，不阻断无关普通任务**：`.wf/project-config.json` 的 `config_guard_digest` 在批准时保存去掉 `config.PROMPT_ONLY_KEYS`（`spec_verify_days`、`spec_output_codepoints`、`split_*_hint`/`merge_line_hint`/`review_*_hint`、`inspection_every_tasks`、`spec_reclaim_tasks`）后的内容摘要；`effective_baseline_config()` 在当前配置仅这些键变化且 guard 摘要未变时仍视为有效配置（但如实保留 `changed_after_approval`/`config_prompt_only` 事实），普通任务不因提示键草稿停摆；`tdd_default`（解析为任务 TDD 默认）、其余配置键与未知新增键仍按整份配置批准快照阻断。提示键变化仍可按原方式 `baseline-apply` 审批，修改 `tdd_default` 等判定键仍须批准当前内容或恢复已批准字节。

无完整配置的自举仅使用对应版本骨架的缺省参数。旧 schema 缺失非授权类新增键可按版本表取发行缺省并可见报告；未知/非法键不静默当无限或 false。未知配置键原样保留且不阻断，但在 `status`/`inspect` 与配置诊断中输出可见警告；对与有效键高度相似的拼写给出建议，并展示真正生效的键默认值（已知键非法仍按原局部阻断）。2026-12-11 删除项目谱系 `project_id`：配置里出现该键时按普通未知键原样保留、输出 warning 诊断、不消费（不再作为免警告的 legacy 例外）；审查暂存目录改用项目根哈希（`paths.project_key`），不再有重建入口或身份匹配语义。

### 8.2 执行器选择与确认

本机用户配置在仓库外 `~/.wf/config.json`。其中 `python_executable` 是全局绝对启动路径。每次普通调用：项目 `.wf/project-config.json` 的 `python_executable` 直接采用（必须是项目内绝对路径、可执行且 Python ≥ 3.11），未设置时回落全局键、系统 Python。项目键失效时明确报错，不静默换解释器，也不执行项目外任意路径。`project_executors` 手工信任层已删除。

独立 repair 以已核实 Python 启动，`--unset-python-executable` 仅作可选修复入口：预览后确认，备份配置并移除项目键，后续由本机正常解析。项目键失效时也可直接修正 `.wf/project-config.json`。启动解析不写确认集合。

如果项目配置结构损坏，执行器按本机配置解析，`status`/`inspect` 报出结构问题，依赖该配置的动作阻断。`baseline-apply` 的预览和正式应用在生成/核验提案前都必须用 `config.validate_config_data` 校验 `.wf/project-config.json` 内容（结构/字段错误在批准前逐项拒绝；warning 仍只作诊断），并对 `.wf/baseline.md` 用 `scope.parse_governance_text` 校验治理块（缺失/非法 JSON/无效条目同样在批准前拒绝）。独立 `repair --restore .wf/project-config.json --from <来源文件>` 从人核实的来源恢复；应用前核预览指纹、源文件与目标内容，备份原文与预览后替换，登记维护回执。

installed 入口从自身真实位置核 `.wf/bin` 与项目根，位置无法确认时缺省取 cwd；源码/重取恢复入口 `--project` 可选、缺省同样取 cwd（两者都要过 `.wf/` 布局核对）。未知目标或布局先诊断。最低版本与锁平台不支持时停止依赖操作，独立恢复仍需满足其可运行解释器与最小互斥条件，不宣称任意系统都可恢复。

### 8.3 spec 元数据、策展与读取

spec frontmatter 使用 `---` 分隔，内部采用标准库可解析的受限形式：每行 `key: <JSON值>`，key 为固定 ASCII 名称，字符串双引号、数组为 JSON 数组、整数为十进制；没有多行 YAML、alias、tag 或隐式类型。未知键保存原行，重复键/不支持结构可见标不可解析。只对本框架 spec 使用此格式，不要求改写其他流程规范。正文 Markdown 不作程序执行。**结构文件不是规则**：`.wf/spec/` 顶层的 `index.md`、`pre-dev-checklist.md`、`quality-checklist.md` 由本节「三段同步」维护、从不按 paths 匹配，不进规则集也不参与元数据校验（否则出厂模板会被判 3 条「frontmatter missing」）；子目录里的同名文件仍按规则校验，缺 frontmatter 的真规则照常报出。

首版字段：`paths` 为字符串数组；`status` 为 template/active/disabled；`verified_at` 为合法日期或 extracted（template 可为 null）；`schema_version=1`；`author` 为 human/ai；`counterexample` 为非空字符串或明确模板标记；`check` 为该规则的可执行判定（引用项目内验证命令或等价可判事实的字符串，可为 null）；`clauses` 为判定条件数组，每项 `{id, status, statement, deprecated_summary?}`。active 才参与规则加载，模板不是已核实知识；extracted 永久待核实直至人实际核验转日期。

**clauses 写法（只增不改）**：`status` 取 active/deprecated；语义变化必须新建条目并把旧条置 `deprecated`，**不得原地改字**；`id` 在文件内唯一，同一 id 不得有两条 active；`deprecated` 条目必填 `deprecated_summary`（≤80 字符的一行摘要）；标准摘要只算 `status=active` 的条目，材料与预览只显示 active 全文并提示历史修订条数，`d:` 只能引用 active 条目。`check` 与 active `clauses` 构成该规则的实质输入：它们变化即标准变化（锚点失配），排版变化不算。

合法组合：active 的 verified_at 必须为日期/extracted，counterexample 必须有实际内容；template 可用 null/模板标记，disabled 保留停用前的证据值而不参与当前路由。只有人实际核实的动作可将 extracted 变日期；单纯编辑/改名只改内容版本，不自动刷新核实时间。

`author` 只影响复核排序，不改变真伪或门禁结果：同一检查周期内，若多个命中规则都到期或存在冲突，复核队列先列 `author=ai`，再把 extracted 列在日期项之前、日期项按 verified_at 升序，最后按路径字典序排序；human 条目仍必须按同一到期和冲突规则处理。排序结果只写当前巡检报告/读取顺序，不写可变优先级到账本，也不允许用 human 身份跳过核实。

task.curate 由当前任务入口在同记录 action 中把选择的 path/digest/purpose/time 写 task.curation；Plan 从索引选，Execute/Check 新发现时补充。2026-12-11 删除 spec 读取侧车：`spec` 只返回正文与预算事实，不再写 `{spec_path, digest, read_at, complete}`；是否完整读过由当次输出与 Check 事实承载，换宿主会话或上下文压缩后按纪律重读，机制不假装持有跨会话读取回执。

当前依赖以未解除条目的逻辑路径去重，digest 表示选用时的内容而非锁定旧规则；正文变化时读取当前文件并由策展入口刷新已选版本，原事实由写入标记/Git 追溯。已选路径不会因自动匹配结果减少而被删除，解除条目也保留历史引用。无绑定会话只能读新版；持久策展更新按对应入口的显式对象授权执行。

按真实路径匹配后，排序键为：精确匹配优先；字面段数降序；通配符数升序；模式长度降序；spec 路径字典序。窄规则不推翻宽规则的禁止项；语义冲突需人裁决。无合法 paths 的策展项仍需读，不因自动匹配不到而消失。

### 8.4 预算、变更与统计

`spec_output_codepoints` 是同一个“spec 加载/输出软预算”，同时约束一次响应中为本次加载形成的正文装载和对用户/执行器输出的总量，不是只限制展示。它计标题、路径/版本标签、正文、索引、提醒与汇总的 Unicode 码点数（换行也计数）；运行诊断单独输出，不借诊断通道隐藏被截断内容。流程/基线/配置/skill 正文不受该预算裁剪。多文件超预算先减少本批、分文件输出，单个必需文件超预算则整文件超额输出并明示；正文未完整时 complete=false，依赖前再读全。批量入口 `spec --files a,b,...`（或 `--files-from <逐行清单>`，供含空格/逗号的路径）与单文件 `spec --file` 互斥，是同一预算契约的调用面：一次 `--files` 调用把本批总量按上述阶梯处理，截断条目不计完整读取、逐条可见，不把一次分批读取拼成未经记录的完整读取。预算计数不改变文件内容，也不把一次分批读取拼成未经记录的完整读取。

spec 变更前取现有文件、索引、活动策展与本地证据，批准范围内编辑；改名同步活动引用路径/哈希，旧归档按历史解释；删除前每个活动引用须有人的 released 决定。同步是固定职责窄写入，仅修改引用路径/哈希/解除标记，其他任务批准与目标保持不变。成组动作统一为当前发起 task.action 的 spec.update，按本文 §5 预检目标文件、索引和全部关联任务策展字段并恢复；关联任务仅合并许可的引用字段、不覆盖其已有 action，若目标有未完冲突动作则先恢复，不并行叠写；读取缓存保守失效；涉及本任务检查输入的变化回 Check，不能为保持 pass 排除整个 `.wf/`。

| 知识操作 | 候选结果与关联写入 | 通过/拒绝的决定性条件 |
|---|---|---|
| 新增/更新 | 准入依据、正文/metadata 与索引三段一致；当前任务知识处置保存前后路径/哈希 | 有真实约定及消费者可准入；模板/空泛建议不作 active |
| 拆分 | 人审各新规则族及旧文件保留/停用/删除决定，逐项 paths/index；需要删除旧文件则先解除旧活动依赖 | 只改结构且引用处置明确可应用；不能自动把其他任务改依赖全部新文件 |
| 合并 | 人裁冲突与目标规则，索引单一入口；每个旧文件按实际保留/删除处理 | 决策与引用齐全才应用；同路径冲突未裁决不覆盖 |
| 改名 | 先检查目标碰撞，再更新文件、索引与活动策展路径/哈希 | 旧归档按历史路径解释；不因改名强改历史任务 |
| 删除/停用 | 人决定去留；仍需当前规则的活动任务（不含任何已归档任务，正常与异常归档都不算）须明确解除或指定替代；替代策展由所属任务按其权限维护 | 未解除的活动依赖阻断删除；停用不能绕过必要规则的读取/依赖判断 |

index 与 metadata 同步是这些操作的后置，不单靠文件写成功判完成。知识变更记录的 changes 每项为 `{operation, old_paths, new_paths, before_digests, after_digests, reference_dispositions}`。**起草依据与执行前像分成两个事实**：update/merge/rename/delete/disable 必须在 `before_digests` 按适用路径顺序提供起草时读到的真实文件身份（来自 `wf spec --file <path>` 的 `facts.digest`，不要求手算哈希；add 不需要，目标不存在保护仍在），入口在动作开始时另从真实文件取得执行前像并登记为 `before_images`（声明值不能替代机制前像）。两者分别保存与核对：目标在起草后变化、依据缺失/不匹配、add 目标后来出现、update/merge 目标不再对应原内容、rename 目标碰撞或 delete/disable 对象/依赖不再成立时拒绝静默覆盖，保留双方内容并给重新读取、合并、重新起草的可执行出口。`reference_dispositions` 只能处理当前变更 `old_paths` 允许解除的规则，无关规则处置明确拒绝并回显允许路径；归档、终态对象保持只读。正式写入前先整批预检索引/清单结构、路径/目标碰撞、处置范围、依赖与目标元数据；首个业务副作用前把步骤、目标路径、起草依据、执行前像与预期后像固定在本任务的规范局部恢复状态（不新建事务账本、不占用任务级 `pending_operation`）。续做时已完成的步骤/目标按预期后像跳过，等于前像才执行，两者都不符停止交人处置；同批共享结构文件合并为一份最终同步，其他任务合法推进后的独立变化可受控合并、未知或冲突内容保留现场。该局部恢复状态允许诊断、暂停、恢复、停止与独立 Check，但存在时 `status`/`ready`/`gate`/`task-check` 必须显示未完成责任且不得宣称可直接收工；归档预览必须显示该计划，正式 `archive` 前必须先按原变更完成或经人明确确认 `task-abandon` 放弃任务，避免归档冻结后无法续做。未完成规范操作不得被 `knowledge_default` 或显式 `task-knowledge --no-update` 登记成 `no-update`，其实际已写入的目标才归本任务范围、不误判为外来内容，也不能把其他任务刚写入的内容算成本任务交付；操作成功后仍按既有方式登记 `knowledge_activity`，其中 `written_paths` 记录本次实际写入的变更目标与确实同步过的结构文件；只更新已登记规则正文时不会把未改动的结构文件算成本任务写入。其中改名/合并映射供本文统计回扫；不另造可变引用计数。

核实到期计算为 UTC 当日距 verified_at 的天数达到 spec_verify_days（该键不可用时到期提醒降级为 `period_problems` 事实，不阻断 Check；规则本身读不出来才按 `WF_SPEC_INCOMPLETE` 阻断）；未来日期或非法日期报需核对，不能用未来日期绕过。extracted 作为未核实提示交人判断，必要业务验证仍按自身条件判定。人的长期约定可作为准入证据，不要求先发生失败。准入/合并/删除决定及最近正反例由 task.knowledge-dispose 写入 task.knowledge 的处置记录并引用实际证据，人判语义不由 metadata 合法性代替。

周期清点是本文 §8.5 巡检中的知识治理部分，报告名称固定为“策展引用统计”；共享同一次记录遍历，从活动与归档 task.curation 重建引用，连同过期/extracted、路径漂移和需人工比对项输出。它统计任务选用/引用，不称“实际加载次数”，读取侧车清理/丢失不改变结果。历史曾选用但当前已解除仍计为该次任务引用，活动依赖阻止删除只看未解除项。计数与触发统一由巡检定义，不在知识清点另维护一份节奏或累计数。

回收看该 spec 存在期间最近连续 N 个正常归档任务的完整清单且无当前活动依赖；窗口中任何一次引用即不列回收候选。存在起点、改名/合并映射从 Git 与知识变更记录核对；缺清单、样本不足或映射不明报告未知。候选只供人决策，删除仍走引用解除与准入/去留判断。`.wf/out-of-scope/` 一概念一文件：文件名为 `<concept>.md`，frontmatter 用本文 §8.3 的受限形式登记 `concept`（稳定概念名，与文件名一致）、`reason`（非空）、`reconsider_when`（非空）三项；正文固定 `## 既往请求` 段，重提时在该段追加一行 `- <YYYY-MM-DD> ｜ <请求摘要> ｜ <结论或裁决引用>`，不新建文件、不另起概念文件，同一 concept 出现多个文件由巡检报重复登记；写者为知识处置入口（spec-update），消费者为重提前的人工对照与巡检知识治理清单。临时困难放 task.handoff.pending，不伪装持久拒绝。**启用前置**（设计稿 §6.3）：写入者（spec-update）、消费者（巡检重复登记核对与知识处置引用）、路径放行与一组正反用例先就绪。**状态（2026-11-12 事实订正，只改状态表述、不改本节判据）**：四项前置已交付（见实现稿「已知边界与实现说明」节，用例 `test_out_of_scope.py`）；本节的 schema 与「只增不改」由机制校验，**语义去留仍由人判**——不得据此宣称「拒绝项已自动判定」。

### 8.5 周期巡检

巡检由人发起。项目总览 `status` 按正常归档累计数达到 inspection_every_tasks 的整数倍给提示；归档动作不运行巡检。累计数按 archived_at、id 排序，从归档记录重建，异常归档不计也不重置，人工巡检不改计数；无持久计数标记。普通 start 仍按需读归档，只有本巡检可执行全库一致性遍历。只读巡检无项目写入前置；若要持久报告、更新知识或 repair，分别按对应入口的授权执行。

一次遍历建立仅存内存的 task/run/binding 引用视图，包含活动与归档记录，按下表检查；相同记录只解析一次，知识统计复用此视图。非法记录保留并报告相应检查未知，不当作零引用或无任务。报告含对象、记录版本、事实和出口，不自动修复。

| 检查类 | 必查对象与断言 | 失败处置 |
|---|---|---|
| 归档引用 | prerequisites/rework_of/successor_id、实例映射、历史引用和 independent_resume 的被引用对象及可用历史锚点 | 缺失/冲突交本文 §5.4；正常历史路径移动按稳定 id 定位 |
| 终态 | archived 的 normal/abnormal、时间及归档持久化、暂停/挂起处置；实例 terminal/closing 与任务许可的一致性 | 非法组合或未完成动作给恢复/repair，不重开旧任务 |
| 重复 id | 全活动/归档记录 id、目录 id 对应、同 id 多位置与实例/对象冲突 | 列全部冲突位置，拒绝相关定位；不删记录取巧 |
| 知识治理 | 当前 spec/index/metadata、过期/extracted、策展引用/路径漂移/改名映射、按 paths 交集生成的“需人工比对”清单、缺链/孤儿页/已知被新证据替代的断言、回收候选及 author 复核顺序 | 按本文 §8.3 核结构/加载，按本文 §8.4 在授权内修正缺链、维护索引及处置孤儿/被替代断言；结构损坏交本文 §5.4，语义去留交人裁决 |

“需人工比对”按稳定 spec 路径对去重，每项含双方文件/哈希、参与比较的合法 paths、分类及依据；比较使用本次有效 active spec 的合法模式和同一次巡检的项目路径范围。分类只取 witnessed/potential，显示名分别为“已证实交集”“待核实的潜在交集”，算法顺序固定如下：

1. 按本文 §3.1 匹配本次巡检可读的合法仓库路径，记录路径→命中 spec 的关系；任一同路径同时命中两份规则即生成 witnessed，列出见证路径及对应模式。它证明当前适用范围相交，不证明内容矛盾。
2. 对没有当前见证的 spec 对，逐对比较模式：任一侧是**纯字面路径**时直接按匹配判定（能精确算出是否相交）；两侧都含通配时比较**完整字面前缀段**：从根起只取遇首个含 `*`、`?`、`[` 段之前的普通字面段，整个 `**` 段也在此前停止；`[` 未闭合时亦保守停止，不据其特殊解析得出不相交。若两个前缀在共有位置出现不同字面段，这一模式对可证明不相交；否则只记“不能排除重叠”，不宣称精确求交成功。仅当两份 spec 的全部合法模式组合均已按此前缀规则证明不相交时，才可从比对候选中排除该 spec 对。
3. 其余无当前见证的 spec 对均生成 potential，附未排除的模式组合及“前缀检查不能排除、无当前路径见证”的依据；将来可能命中的组合不会因目前没有文件而被静默忽略。没有合法模式、非法项、不可读/边界外路径或未完成的扫描单列未核实对象，不当作模式不相交；无 paths 的显式策展知识不凭空推断路径适用范围，仍参与既有准入/引用检查。

报告同时列扫描范围、候选总数与 witnessed/potential 数量，宽 glob 产生大量 potential 时可按稳定文件路径对分页展示，但须显示尚未展开的数量及完整清单出口，不按预算默默删候选。它不实现任意 glob 的精确语言求交，potential 可能为保守多报；例如无现存文件的 `src/**` 与 `**/*.md` 列 potential，现有 `src/a.md` 同时命中则列 witnessed；`src/**` 与 `tests/**` 的首段不同可排除。两类都不判定语义矛盾，也不以“疑似冲突”替代人工正文判断；两份互补规则命中同一路径仍可同时成立，只有对照正文和真实证据后才按既有语义冲突出口交人裁决。

缺链、孤儿页及被新证据替代的断言均作为明确处置项记录对象、依据和出口；被替代判断须能指向新证据及旧断言位置，依据未核实则保留待核对，不自动停用。按本文 §8.4 同步完成获批的正文/索引/metadata 与活动引用维护；合并、删除、降级仍由人裁决，活动依赖未解除则阻断相应删除。只读巡检或当前范围不足时明确报告待处置及所需授权，不把列入清单称为已清理，也不借“同步清理”擅改历史任务或用户文件。

报告四类各自 passed/failed/unknown 及未覆盖对象，不能只给知识统计就称巡检通过。归档正常/异常不自动免于引用核对；这是周期操作，不把相同全扫搬进每次任务创建/start。

## 9. 审查协议与最终门禁

### 9.1 发起、材料与报告 schema

复杂任务 Check 有效后，人授权本次材料范围；实施 CLI 可选（单值，只进独立性 advisory，不影响发起资格）；reviewer CLI 与**审查份数都不在发起时声明**（2026-12-10 收敛；2026-12-23 起请求中出现 `reviewers`/`slots`/`implementation_clis`/`attempts`/`export_decision` 等退役字段直接 `WF_REVIEW_INVALID` 拒绝，不静默忽略；报告文件名 `review-<agent>.md` 就是身份）。入口在 task.reviews.launches 保存 `{round, decision, implementation_cli, anchor, submitted_scope, readable_scope, exclusions, export_decision, temp_paths}`（单值口径；不写旧 `slots`/`implementation_clis`/`attempt` 字段）。round 从 last_round+1 分配，**轮次不设上限**（2026-11-09 人裁：删除两轮额度，收敛由设计稿 §6.5 的完成条件与判断清单决定），旧报告路径不复用；返工是独立任务 R，有自己的 task-id 与轮次序列。

submitted_scope 只有 diff、需求、测试结果；readable_scope 分列允许只读的业务代码（项目内、排除面之外）、spec、需求 PRD 与**本任务实例步骤声明的 `step_artifact` 产物**（`artifacts` 由入口按任务记录算出、不接受请求注入；只读，不自动外发），`focus_paths` 标出批准触碰面作为审查重点（不是读取上限）。默认业务代码范围不把 `.wf/` 运行态与 `.git/` 私有配置算作可读面（spec/PRD 显式放行除外）；本任务 PRD 虽命中 `.wf/tasks/**`，在 `readable_scope.prd` 放行后不再算排除冲突；`readable_scope.prd` 必须是入口算出的本任务 PRD，自定义请求不能借它放行别的任务 PRD；只读材料包时 `read-scope` 写 `materials`，显式空 `readable_scope` 时空数组表示未做仓库补读。exclusions 明列凭据、私密配置、项目外非报告路径、其他任务目录；暂存报告目录是单独授权的输出位置，不开放它的父目录。**不声明审查份数**（2026-12-10；`reviewers`/`slots` 退役字段在请求中出现即拒绝；报告文件名 `review-<agent>.md` 即报告标识）；`review_environment` 是审查 CLI 的可用名单，只核本次声明的 reviewer CLI 是否在其中，不用实施 CLI 是否在名单里告警（r3 后续审查 a.5）。`review-context` 把 `submitted_scope`、`readable_scope`、`exclusions` 一并交给 reviewer；`check.json` 只含 Check 的公开身份、结果与锚点，不投放 `internal_review` 等实施侧自评。发起入口先核 `submitted_scope` 与交付集合/PRD/当前 Check 一致；`diff.paths` 必须显式给出（布尔或非数组形状拒绝），不得与本轮 `exclusions` 交叠，`null`/非数组拒绝、重复去重后计 `selected`；`exclusions` 的必排敏感面只能追加、不能被请求整体替换，显式空 `readable_scope` 表示不授权额外读取；收窄比例随 launch 记录与 `review-context` facts 可见（`selected`/`total`/`narrowed`）；`review-decide` 的 `result.scope` 记录 `selected`/`unselected`/`total`/`narrowed`，供只看 verdict 的调用方核对。**材料差异源**：diff 取任务基线提交（`baseline_head`）到当前工作树的逐路径差异，不是仅比 HEAD——任务中途提交后再接续时，已提交的交付变化必须出现在材料里；基线不可达时如实报告并退回 HEAD（不静默）。**验证日志物化按证据身份核对**：材料包 `materials/check-logs/` 的每份日志在复制前与命令记录的 `evidence_ref`+`log_digest` 比对，**先核身份、再决定要不要进包**——一致才复制并标 `verified=true`；字节不符或读不到的日志**不进材料包**，改计入材料 `status.json.problems`（不静默省略，也不把新字节冒充该 Check 的原始证据）。**红证据摘要**：`tests.json` 另附 `failing_runs`（`execution.verification_runs` 中 failed/not_run 的最近 10 条，逐条 `{verification_id, status, at, last_line?}`，末行输出经同一脱敏协议；读取前按写入侧同一路径判据核 `evidence_ref` 在项目内，越界只留空摘要、不读项目外文件）——只给事实行、不复制失败日志正文，使 reviewer 能判断"测试是否真的在测"而不必只凭 diff 推断（r3 后续审查 b.2）；无失败运行时该键不出现。**发起请求机械化**：三类材料、只读范围与排除面由入口按当前对象生成，`--launch-request` 只作覆盖/补充（2026-11-22 三轮起为**嵌套字段级深合并**：dict 逐键下沉、列表/标量整体替换——只覆盖 `submitted_scope.diff` 的局部键不再连带丢掉其余默认材料；显式非法值如 `diff.paths: null` 仍拒绝，不猜整份交付面），不再要求模型手写这三类字段。**只读预览出口（`review-launch --preview`，2026-11-22 三轮增）**：按当前对象生成（并与 `--launch-request` 深合并后的）请求并回显，含外发授权入库状态、diff 路径数、排除面与本轮 Check 的日志文件清单+逐文件摘要（`test_results_preview`，与材料物化同源计算、不复制本体）；不落盘、不启动轮次、不取锁；失败出口同 launch 的输入校验。消费点：人签 export 确认前的信息核对（授权仍只绑任务+材料类，见「外发确认绑定范围」）。**外发确认绑定范围**：轮次记录的 `decision`/`export_decision` 记入口实际核验的确认摘要（确认的 `original_digest`），请求里的旧 `export_decision` 字段出现即 `WF_REVIEW_INVALID` 拒绝；确认入库时记 `scope_digest=H("wf-export-scope-v1", C({task, materials}))`（task 为任务 id，materials 为本次材料类集合）；发起时按本次任务与材料类集合重算并要求一致——换任务或新增材料类都不再匹配，旧确认不得复用；`readable_scope` 与 `exclusions` 按**整键替换**合并（不逐键下沉）：显式空 `readable_scope` 就是"只读材料包"，默认的 `business_code: ["**"]` 与入口自动展开的实例产物都不会再塞回去（r3 后续审查 b.4）；确认缺 scope_digest（旧格式）按未绑定处理，要求补一条。**本次范围 = 任务 + 材料类集合**；具体路径由批准触碰面、交付集合与排除面约束，摘要不证明具体路径。项目配置/基线哈希属于对象锚点元数据，不因它在指纹里就授权 reviewer 读取私密配置。材料不够覆盖检查面时 reviewer 回报，不自行扩大；与检查有关的公开需求事实可在原授权范围内整理，新增外发范围仍需人确认。

自有审查适配资产只实现一种报告形态：最小报告（`wf-review-min-v1` JSON 块，`review-context` 默认生成的骨架）。`wf-review-v1` 旧协议报告、旧槽位导入流及报告里的 `excluded-scope`/`scope-exceptions`/`material-gaps`/`materials` 字段明确拒绝、不再读取。

**当前：最小报告（`wf-review-min-v1`）**。报告 = 状态行 + 协议标记 + 一个 JSON 块（`review-context` 默认生成的骨架，`report_skeleton` 是唯一来源）：

```
<!-- wf-review-agent:v1 status=in-progress|done -->
<!-- wf-review-report:v1 -->
```json
{
 "protocol": "wf-review-min-v1",
 "task-id": "<task id>",
 "round": 1,
 "check-anchor": {"check_id": "<check id>", "check_anchor": "sha256:<...>"},
 "read-scope": ["materials"],
 "axes": {"range": {"conclusion": "", "basis": "", "sources": []}, "...": {}},
 "verdict": "",
 "findings": []
}
```
```

`status=done` 必须在报告开头的 4096 字符内；导入/判定只认 done（in-progress 是续写态，`lint report` 对它只提示）。机器只核：协议标记与 `protocol` 取值、`task-id`/`round`/`check-anchor` 与本轮一致、`read-scope` 可选且不再按 launch 排除面校验、`axes` 若给出其键须在五轴内（未给出 = 未覆盖事实）、`verdict` 与申报轴一致、finding 的 `id` 唯一且 `statement`/`evidence` 非空、`severity` 落在 `blocking|suggestion`（blocking 还须可解析的 `assertion_ref`）。`agent` 由报告文件名 `review-<agent>.md` 承载，正文不重复。最小报告**不声明材料身份**；导入时入口按本轮材料登记导入记录，判定按锚点核材料是否变化（见本文 §9.2）。上面的骨架是**唯一合法形态**：`--as <cli>` 是 `review-context` 的**必填**署名参数（没有信封/宿主身份回退；也是报告文件名 `review-<agent>.md` 的来源）；`review-import` 可省略 `--as` 按已落盘文件名发现本轮报告，显式给出时作为身份筛选并与文件名一致。旧 `wf-review:v1` 报告明确拒绝。

**旧协议已删除**：旧报告字段表（`protocol=wf-review-v1`、`source-cli`、`materials`、`excluded-scope` 等）不再保留为读取契约；出现旧协议报告按输入不成立拒绝，并给出用 `review-context` 重新生成的出口。

**审查身份与人数（2026-11-07 修订；2026-12-08 收窄为"只核报告有效性"）**：身份由**报告文件名** `review-<agent>.md` 承载，正文不再要求 `reviewer-id`/`source-cli`，写了也不与文件名核对。reviewer 侧只声明**任务与轮次**，其余事实由入口 `review-context` 提供（占位、材料、锚点、报告路径）；**同一 agent 同一轮只允许一次审查调用**（占位即闸门）。**人数、是否真的换了另一个 agent/CLI、署名是否与实施 CLI 相同，都不参与判定**：报告身份是自报文件名、实施 CLI 是自报声明，机制无法区分“同一份工作的自审”与“同一 CLI 的独立会话”；这些事实只进 `review.decide` 的 `facts.advisory`（`review_independence_advisory` 唯一实现，`launch_facts` 与 `review-status` 同源消费），不阻断判定。实施 CLI 可用 `--implementation-cli` 声明并写入 launch；宿主身份不是该事实来源；它只进独立性 advisory（`implementer_overlap`），不再单独使旧结论失效。单 reviewer 只进 `facts.advisory`，不设专用接受/撤回入口；判定不依赖任何“接受”签名。中途更换 agent/CLI 只需报告如实署名。

CLI 参数 `--task`、`--round` 与 `--as <cli>`（`review-context` 必填；`review-import` 可选）由入口提供；wf 总提供 `--review-focus`；`--as` 是署名（也是报告文件名的来源），没有信封/宿主身份回退。参数拼写沿用设计稿，其完整调用语法由实现方案负责。主会话不传作者会话/自评充当需求。

### 9.2 导入、判定与轮次

判定与发起共用 `check_validity`，并在其前核当前 PRD 仍对应批准版本：规划批准失效时即使 Check 锚点未变也不得发起/判定；`--register-only --plan` 关闭同样要求当前有效批准/Check，Check 失效不属 `--unavailable`；Check 失效时不得产生 verdict；关闭判定只看最新处置的 `decision`：`resolved`/`invalid` 关闭，`deferred`/`rejected` 不关闭；关闭处置须显式 `round`+`slot`+`finding_id`、非空 `reason` 与非空 `recheck_by`，reviewer 报告提出的 finding 不允许 `recheck_by` 等于提出者（`main` 提出的 finding 可由 main 复核关闭）；`evidence_refs`/`finding_review.check` 不作证据前缀硬门禁，只作审计与复核事实。报告陈述与计划形制不是修复证据，修复侧自己的复现与修法属 AI 判断（口径见 `wf-repair-loop` 0 节）。机械修订同时核对验证项定义（command/cwd/required/consume_at），变化即回 Plan 重批。交付集合按"框架自有资产 = `.wf/**` 里不属项目数据"判定，`.wf/spec/**` 等**项目数据**归本任务时照常进交付/材料/提交；`readable_scope.spec` 默认覆盖 `.wf/spec/**`、`.wf/baseline.md` 与策展条目；报告 `read-scope` 可选且不作判定校验，finding id 单份唯一、`severity` 只接受 blocking|suggestion（非法值输入不成立），spec 子句引用须精确存在；草稿阶段 lint 视 in-progress 为预期状态（notes 提示导入前改 done），import/decide 仍只认 done；导入先做形状检查再比身份字段；默认必排面含子目录同名敏感文件；覆盖缺口只作事实投影；`review-context` 对 `approval` 键（含 replan 的 null）复查批准/Check；报告可不声明轴（未声明 = 未覆盖事实）；默认 diff.paths 先扣必排面；standard-drift 只阻断正式判定，不阻断 unavailable/register-only；context 对 in-progress 草稿返回同一 `report_path` 续写。status 的 arrived/material_ready 只认 imported 或 `status=done` 的暂存报告，`in-progress` 单列 writing。

报告字段见本文 §9.1。

**材料身份已整体退役（2026-12-12，R4）**：不再有 `materials-manifest.json`、五态身份（fixed/legacy/legacy_adopted/drift/unmaterialized）、`materials_identity_state`、`round_materials_basis`、`--restore` 的材料身份语义，也没有 `materials_drift` 事实与 `stale_cause=materials`。材料是**纯派生数据**：`review-context` 首次按当前 Check 物化（staging 原子发布保留），同一锚点的续写复用已有材料；锚点是唯一新鲜度门禁——锚点没变，报告继续有效；锚点变了才重写/开新一轮。旧协议报告明确拒绝，不再读取。

reviewer 只在已给的项目树外暂存路径写报告。**暂存目录按 task/round 隔离**（R12：不再声明份数，报告文件名 `review-<agent>.md` 即报告标识）。导入主会话在自己的对象内，以当前 task.action 固定报告原始摘要、目标身份（文件名 token）、round/报告标识、人工身份声明与 anchor；先读完整报告并核元数据及当前锚点一致，再预检目标碰撞。以同目录临时文件写完整内容、读回哈希后原子发布最终报告，最后更新 reviews.imported 并核两侧一致；不把“目标路径存在”当作已导入。最终文件已发布而 imported 未写时，按同 action 意图核哈希补字段；临时文件未发布时只恢复该动作登记的临时目标，不认领其他文件；截断或来源报告变化就停在恢复诊断。两侧已一致的同路径同摘要重入返回已导入，不同摘要报冲突。

**同轮修正报告的边界（2026-12-22 对齐实现，复核 P7）**：

- **判定前**：同一轮、同一报告标识已导入时，允许写入新字节并把旧摘要追加进该导入记录的 `revisions[]`（`{digest, path, at, reason}`），无需开新一轮；这用于形状/范围声明/自述的修正。
- **判定后**：不同摘要一律拒绝（`报告摘要在导入后不可替换`）：换一份报告必须换一轮（`review-launch`）。
- **同摘要重复导入是幂等的**：不论判定前后，导入记录重建时必须**保留已有 `revisions[]`**；一次无变化的重复导入不得清空修订历史。
- 导入不改变交付指纹与任何记录，reviewer 不需要项目写入许可。

暂存目录由主会话输出其确切范围；源报告在导入成功、目标摘要/元数据均核对且 reviewer 已结束写入后才成为可清理项。主会话报告这些精确目录的导入/待决状态，由人确认后清理；默认保留尚未导入、冲突或恢复中的轮次，不静默删旧轮或全局临时根。项目卸载/purge 的清单不覆盖这些项目外目录，只列残留位置及人工清理出口，不授予删除权限；导入的项目内报告按任务归档/保留策略处理。正文和摘要均避凭据，需求/测试内容的外发和保留仍在原授权范围内。

reviewer 身份不要求人在发起时事先声明（设计稿 §6.5 2026-11-07 修订；2026-12-08 收窄）：身份由报告文件名 `review-<agent>.md` 承载。**判定只核报告有效性**——结构/锚点/摘要、dispositions 关闭结构、主会话复核、规划与 Check 仍有效；人数与署名独立性合入 `facts.advisory`（`single_reviewer` / `implementer_overlap` / `duplicate_reporter`），不拒绝判定。实施 CLI 可在 launch 时用 `--implementation-cli` 声明并写入 launch 记录；它只进独立性 advisory，不参与判定资格。主会话对照实际导入的报告核对事实；文件不能证明身份真实性——这正是不把自报值当判决的原因。单 reviewer 轮次可发起并直接判定（`launches[].advisory` 记 `single_reviewer`）；不设专用接受/撤回记录，`review-status` 与收工预览只回显 `facts.advisory.single_reviewer`。**人签的适用边界（三轮二审登记，仍适用）**：人签只用于“改变承诺或承担残余风险”，不用于“机制能核但增加摩擦”的情形——能由明确输入稳定计算的核对不得借人签绕过。

task.reviews.imported 保存 `{round, slot, report_path, report_digest, anchor}`（`slot` 仅为旧字段名，取值等于报告标识；`--restore` 只记 `restored: true`）；dispositions 每项含 `{finding_id, round, slot, decision, reason, evidence_refs, follow_up, recheck_by, at, submitted_round, check_id}`（decision 取 resolved/invalid/deferred/rejected）。关闭处置只按 `dispositions_problems` 的字段、三元组身份与复核人规则判断；`check_id` 随处置留痕，但不再作为关闭的前置门禁。result 保存当前对象的 pass/fail/unavailable 和引用。**关闭某条 finding 的复核不得由提出它的报告给出**：`recheck_by` 必须非空且不等于该 finding 所在报告的 slot/agent，缺失或相等的关闭视为未处置（不构成关闭，也不据此判 pass）；单 reviewer 场景退回人确认，人确认记 `recheck_by=human:<来源>`。**规则不得自证（K4c）**：报告 `findings[].assertion_ref` 必须属于当前批准集合（验收项 id、验证 id，或参与 spec 的路径与 `path#clause-id`；另含 `t:<批准触碰面内路径>`——2026-11-21 批I：批准判据之外、仍在批准触碰面内的缺陷可引用该事实作为 blocking 判据，入口按可证包含核验路径确在触碰面内，不参与"规则不得自证"——它引用的不是规则而是归属事实）；**本任务内新增或修改过的规则不得充当判据**——判据是该规则在策展记录里的选用摘要与当前实质摘要是否相同（不同即改过），blocking finding 必须带引用。`check_fix_kind=broken-reference` 的声明可解除该禁令，但**豁免 = 声明 + 人复核**（2026-11-09 人裁 B：旧 check 原文不落盘，框架不假装能验证声明真伪）；被解除禁令的每条 finding 在判定时必须有一条 `recheck_by=human:<来源>` 的处置，否则拒绝并给出两条出口。**主会话复核（最小为主路径）**：reviewer 报告是辅助证据。产生 verdict 前，主会话提交本轮复核（`--main-review`），协议必填 `protocol: wf-main-min-v1`；最小形态只需 `{protocol, task, round, main_findings}` 或填 `verdict` 的骨架（`adopt` 可选，空占位按未采信处理；`axes`/`report_review`/`finding_review` 是可选富输入，空占位按未声明处理）。入口仍把 `adopt` 展开成 `report_review` 投影后走同一校验；可选富字段给出非法形状才报错，不作为最小复核门禁。旧五轴复核文件不再读取，缺协议/未知协议明确拒绝。入口校验：`task`/`round` 与当前对象一致、至少给出 `verdict` 或 `main_findings`、`pass/fail` 与未关闭 blocking 不矛盾、`fail` 必须指回未关闭 blocking；`adopt` 形状非法或可选富字段给出非法形状时按各自问题报告；只有 protocol、缺 task/round 或原样未填骨架拒绝。复核记录写入 `task.reviews.main_reviews[]`，按 `(round, file_digest)` 幂等。判定为 `pass`/`unavailable` 后不同摘要拒绝；判定为 `fail` 或尚未判定时允许追加修正复核（旧记录保留并标 `supersedes`），用于误报/重分类关闭后的同轮收敛。覆盖由 `merged_coverage(主会话复核, 报告)` 计算：主会话 `pass/fail` 按其 `sources` 归属（`main` 或采信的报告槽位；仅引用 reviewer 的不记作独立核实）；报告按主会话 `reliance` 采信——`none` 不贡献，`partial` 只贡献主会话在该轴 `sources` 中明确列出的槽位；`primary` 贡献其全部 `pass/fail` 轴；收窄发材料时，主会话把某轴标 `uncovered` 又把某份报告标 `primary` 是覆盖声明之间的事实提示：只写入 `coverage_conflicts` 事实供 AI/人判断覆盖是否充分，不拒绝 `pass`/`fail`（覆盖充分性仍由 AI/人按实际材料判断；blocking、锚点、报告有效性与 verdict 一致性等实际审查控制不变）；`sources` 列出的槽位必须被采信、该报告确实覆盖该轴，且 `pass` 不得引用该轴判 `fail` 的报告；关闭处置按 `resolved`/`invalid`/`deferred`/`rejected` 与复核人归属记录；证据前缀硬门禁已裁剪，`evidence_refs` 只作审计事实。误报/重分类用 `disputed`（其本地核实依据写 `basis`/`reason`，不是修复证据）。关闭处置按显式三元组身份匹配当前已知 finding。同一 finding 按最新处置算（只认当前四值），后续有效处置覆盖旧处置；主会话 `main_findings` 由入口按 id 并集合并，并沿用被并入项当时的核实状态（`main_findings` 与 `finding_review` 分开继承，草稿重交也不会把旧 unable 改 verified）；登记入口已知集合取任务全量，继承的 reviewer 条目不算未知；复核骨架只给 blocking 留占位；`finding_review` 是可选富输入（未给时由 `findings` 的 `check`/`basis` 投影，缺省 verified）；`check_id` 随关闭处置留痕但不作关闭前置；`finding_review` 唯一推断 slot 写回记录；报告未到齐时可用 `review-decide --register-only --main-review` 先登记 main_findings（不产生 verdict）；最小形态按 `protocol: wf-main-min-v1` + task/round/main_findings（`adopt` 可选，缺省不采信），入口补 discovery（status 标未就绪），不能改写已判 pass/unavailable 的轮次，`form_tolerant` 不把缺字段降成警告：最小形态必须显式含 `task`/`round`，并至少有 `main_findings` 键或非空 `verdict`；空 `verdict`/`adopt`/轴结论按未声明处理，显式 `finding_review.check` 空占位拒绝。未覆盖轴只作事实投影，不设人签缺口通道。主会话 `pass` 不覆盖未关闭 blocking；`fail` 必须指回 reviewer 或 `main_findings` 中未关闭的 blocking，两者都没有才按输入不成立（`WF_REVIEW_INVALID`）。`main_findings` 用 `slot:"main"` 关闭，修正复核不得静默丢掉上一份复核的 main finding，也不能只改 severity 降级 blocking；blocking main finding 与 reviewer finding 同核 `assertion_ref` 的批准集合与规则不得自证，`broken-reference` 豁免同样要求人复核，其 `finding_review` 可省（默认 verified），并进入复核草稿与 `f:` 判断引用。它记录 AI 自己核实的缺陷，不伪造 reviewer finding。`review-decide --main-review-draft <file>` 只生成待填骨架，不产生结论；骨架另回显 `report_axes`（槽位 × 各轴原始 `pass/fail/uncovered`，入口读报告时已算出的事实），供主会话判断采信而不必重读报告——并集仍由 `merged_coverage` 在判定时计算，骨架不预填 `reliance` 与各轴结论。

**实施/修正主体原则（消费设计稿 §6.5）**：实际实施/修正的 agent 是代码、任务记录、修复方案、修复面与自审结论的作者和决策者；外部 reviewer 与 Check 内双轴自审中的审查角色只提供报告、证据和约束输入，不写项目文件、不提交、不替实施者决定修法或填写自审结论。报告是待核对的假设，实施者先复现/定位再定修法与是否否定；核实的 blocking 作为完成约束须修复、证据化否定或交人，不要求照搬 reviewer 建议。验证结果是证据不是结论：测试通过不等于双轴自审通过，双轴 notes 的结论与 `basis` 由实施者给出，机制/测试/外部报告不自动填充或推导。外部审查与双轴自审分别保留、不互相替代。

输入不成立（报告缺失/元数据非法、身份声明缺失或冲突、主会话复核缺失或不合规）先拒绝、不产生 verdict（人数与署名独立性只作 advisory）；**报告输入面**（状态头位置与取值、必需字段、finding 基本形状与 verdict 一致性）只有一个实现，`lint report`、导入与判定共用，同一份报告在三处的输入结论一致。输入成立后，`uncovered` 轴**不构成缺陷、也不构成审查通过**：主会话复核与主会话采信的报告都未覆盖任何轴时只作事实投影（`result.facts.coverage` / `undeclared_axes`），不设人签缺口通道，也不因此拒绝判定；已有经复核 blocking 时允许记录 fail（不把已知缺陷改写成缺口）；未覆盖的轴不得推出「无缺陷」。剩余已覆盖轴存在**未关闭的 blocking finding**、未决人判、必要验证 fail/未跑、范围核对失败即 fail；已确认的未关闭 blocking 直接产出 fail，不先被未覆盖轴拦住；未覆盖轴只作事实投影。pass 判定另做**任务级校验**（2026-11-24，P1-3）：全部轮次的已知 blocking 必须已关闭（本次 `--plan` 的处置计入；本轮之外的旧轮 blocking 未关闭时拒绝判定并给处置出口，不产 verdict）——pass 与归档门禁 C2 的关闭事实同源，不再出现"判定可 pass、收工被拦"的打架；unavailable 判定不受此校验约束。主会话复核仍把某轴判 `fail` 时不得产 `pass`（提交修正复核或保持 fail）。误报/重分类经复核关闭后可同轮重判，已修复或实质修改内容仍须重跑 Check 并发新轮。**结论只属于最新一轮，空新轮例外（A2，2026-12-21）**：`reviews.result` 只由最新 `review-launch` 轮次的判定产生/改写，旧轮重判被拒（该轮结论在 `rounds[]` 只读，`review-status --round <n>` 可看）；`--register-only` 不产生结论，不受此限。`review_binding` 核结论绑定当前 Check 且属于有效轮：等于最新已发起轮，或之后的空新轮（该轮及中间新轮都没有任何已导入报告、主会话复核、判定或处置记录）不使旧 pass/豁免失效；一旦新轮已有记录证据，旧 pass/豁免不得再绑定当前对象（已导入 blocking 仍由全历史 C2 阻断）。未 import 的暂存报告不在记录证据内，这是机制的证据边界。**判定即固定本轮证据集合**（2026-12-08）：`rounds[]` 逐轮记 `slots` 与逐槽位报告摘要 `image`，`result.imported` 只含判定当时已导入的报告；之后导入或替换的报告不并入该轮（`launch_facts[].evidence_drift` / `evidence_replaced` 列出差集，同轮重判会被 `WF_REVIEW_INVALID` 拒绝并指向新一轮；集合按该轮记录核对，新轮判定不会顶替旧轮）；取材料/写报告、导入与 `task-check` 的下一步也走同一轮次规则（旧轮不能再取材料或建报告骨架；`import_next_text` 唯一实现：旧轮报告只留档、不劝去判定）；人签接受留痕在 `review-decide` facts、`review-status` 与 `archive --draft` 预览里一律读**记录现状**（`acceptance_projection` 唯一实现），不随"最近一次调用是否传参"变化。`read-scope` 仅作可选信息字段，不按 launch 排除面判输入。驳回须本地核实，不把“作者不认可”当证据。审查 pass 后采纳纯建议（不影响 verdict 的建议项）分两条路径，判据是**改动是否超出建议范围**（2026-12-12，R9）：
① **在建议范围内**（只改 reviewer 自己提的 `suggestion` 涉及的代码/文档，blocking 走正常关闭路径）——改完一批 → 重跑 Check → `task-check --post-pass-adoption` 记一条 `reviews.post_pass_adoptions[]`：`{round, passed_check_id, passed_anchor, check_id, anchor, finding_ids, basis, by, at}`。**只在 Check `pass` 时写**；失败不写、不消耗额度。匹配按 `round` 相同、`passed_anchor` 等于该轮结论锚点、`anchor` 等于当前 Check 锚点、`at` 晚于该轮 `decided_at`，不要求 `check_id` 相同；同轮可重记录/合并。`review_binding` 命中后不 early return，仍核报告摘要与有效轮（空新轮例外；新轮有记录证据即取代），**不要求新轮**。`basis` 要写清"只改了这些建议涉及的什么、无其它改动"——这是已接受的残余风险（没有第二次外部审查），由 Check + 双轴 + 这条记录承担。
② **超出建议范围**（AI 自发现的缺陷、扩面、blocking 修复）——重跑 Check 并发起新轮次；「不在旧对象内」不构成保留依据：判断单位是当前对象集合与验收影响，不是旧集合的成员关系。

实际 fail 后在范围内修复、重跑 Check，再发新轮次；**不设轮次上限**（2026-11-09 人裁：删除两轮额度），是否继续由当前完成条件与未关闭项决定，"轮次用尽"不再是合法阻断理由；返工是独立任务 R，各自的 round 号从 1 起（不再有"尝试计数"）。unavailable 只用于实际缺 CLI/适配/启动能力，不把实际 fail 伪装成不可用；无豁免且当前任务仍复杂时暂停或异常退出，人明确以 `--waiver-draft` 取得预填 `task/round/check_id/check_anchor` 的骨架后签发 `--waiver` 可按已豁免收尾（verdict 仍为 unavailable；旧豁免不能重绑到变化后的 Check；未关闭 blocking 仍须处置），只有事实范围变轻并获重新分级后才走轻量 Check。失效锚点一律重审，不能因旧文件仍在而复用。

历史失败由 `reviews.rounds[]`（append-only，每轮 `{round, verdict, check_id, slots, image, decided_at}`）重建：后轮 pass 不覆盖前轮 fail，不另落"尝试/失败轮次"容器。2026-12-10 删除 `attempts[]`——一个任务恒只有一次实施尝试，返工由独立任务 R 承载。R 有自己的 task-id 与审查序列，两者不能互借报告；同一任务的旧轮次路径永不覆写。任务替换后新任务采用自己的 task-id，旧任务报告只作来源参考。

### 9.4 标准面漂移、位置引用与判断偏好（2026-11-09 采纳 v42 独有概念）

**判断指引的位置（本文 §9.4）**：十条判断指引（交付面 / blocking 关闭 / 影响面 / 扩面 / 标准变更 / 规模 /
报告有效性 / 标准缺失 / 未核实 / 与用户限制冲突）**不单独成 skill，也不构成一个"指引层"**——它们散落在
**用得上它的那一步**的流程 skill 判据位上：交付面/扩面/与用户限制冲突在 `wf-continue`，blocking 关闭在
`wf-repair-loop`，报告有效性在 `wf-review-action`，影响面/规模/缺口/未核实四项在 `wf-finish`，
标准变更在 `wf-spec-update`；`wf help judgments` 只给「哪条口径在哪」的指针。
按 v42 分析稿的要求，这些指引**不写进代码**——代码只保留机械事实（字段、引用校验、门禁），写得好不好由人与 AI 判断。
**载体规则（2026-11-12 人裁；定义位在设计稿 §0.1「指引就地、不成层」，此处只登记实现侧落点）**：判断类指引写在需要它的判据位点上；同一口径的**完整论述只写一处**，
其余位置只留一句判断句 + 指针（指针可跨文件，**论述不跨文件复制**，复制即漂移源）。
独立 skill 或独立层只允许承载「被多处需要且无法就近落位」的口径；本节的十条不满足该条件——
曾单独承载它们的 `wf-judging` 已按人裁删除。

**漂移位置是事实**：`check.anchor.parts` 里保存的实质字段与当前重算的 parts 逐项比较，差异项产出位置 `d:<字段>`
（`spec_versions`、`assertions_digest`、`acceptance_digest`、`paths_digest` 等）。位置列表由记录重建、不落盘（K8）。

**判「沿用」必须引用一个存在的 `d:` 位置**：位置存不存在是机械事实，相关性与粒度是判断。引用不存在的 `d:`
（含引用已停用子句 `path#clause-id`）一律拒绝，出口是换用当前 active 判据或重新加一条新子句（只增不改）。

**标准面漂移与判定**：漂移位置落在 `spec_versions` / `assertions_digest` / `acceptance_digest` 三项上即记
`standard_drift` 事实。此时若任务还没有 `kind=标准变更` 或 `kind=沿用` 的 judgment，判定入口输出
`WF_SEMANTIC_DECISION` 并给两条出口（补判断 / `outcome=escalated` 交人）——框架只标事实，后果由判断承载。

**judgment 记录字段**：`{id, kind, decision, basis, outcome, evidence_refs, at, by, escalated_question, supersedes, backfill, waived_by, finding, resolved_by}`；`kind` 取归属/关闭/沿用/扩面/标准变更/缺口/未核实/规模/框架改动，`outcome` 取 applied|escalated，`by` 取 ai|human。写入动作 `task.judge`（追加，不改写；更正用 `supersedes` 指向旧条目；**判定记录动作、不进入 `CONTROL_OPERATIONS`/required_steps/发行清单**——2026-12-01 第五轮盲审补登记：此前本文 §5.1 与本文 §9.4 当它是动作而本文 §11.3 与发行清单不收，悬空无豁免声明）。`框架改动` 是 vendor 改动去向确认（回源仓库立项/另开任务/保持现场）的可审计载体：不参与判定，`by=human` 承载人在场，消费点为 `task-check`/`archive` 的 `vendor_judgments` 投影；失败出口同其余登记值——`judgments.add` 校验不过即 `WF_SEMANTIC_DECISION`，problems 带非法 `kind`。

**2026-12-05 收敛**：`sampling`/`prefs` 机制已删除；本文件不再定义抽样记录与判断偏好。

**展开为空的确认不可用**：K6 确认里声明的模式若在仓库中匹配不到任何实际文件（glob 展开为空），该条确认不算覆盖，
按"确认不可用"处理并在 facts 里列出空展开的模式——人确认了一片不存在的区域，不能当作已确认。

**K6 不可逆确认的唯一通道（登记，2026-11-21 七轮审查 P1-1；三轮修订 W2-1 改通道声明；2026-12-13 规则文件确认彻底退役）**：确认由
`wf authorize record --task <id> --file <决定.json>` 落档，写者是当前会话（内容由人给；导入不核谁持有）；
入库形态为任务目录 `authorization-<action>.json`（脱敏副本，committed；原件留 runtime）。
`authorize record` 覆盖三类动作：`delete`（删除**无历史数据**的数据——`.wf/` 记录、用户数据、项目外路径；已跟踪源码文件的删除在 Git 中可恢复，由批准触碰面、Check 与归档草稿可见，不在此列；当前仅作审计留痕，无运行期门禁消费）、`export`（外发内容）、
`expand`（越出批准面的单点修改——`delivery_set` 据此把确认路径纳入本次交付）。
**三类确认里只有 `delete` 绑内容摘要（2026-12-11 R6 / 人裁 D7 起）**：`delete` 的确认在
**预期终态已知**时作出（删的就是那份内容），所以能把"确认的是什么"钉在摘要上；`expand` 的强度是路径级——
理由是时序（确认在改动之前作出，绑定内容会让确认在正常编辑后立即失效）。它只证明"人同意动这条路径"，
不证明"改成什么样"：改动内容是否合规由 Check、审查与归档提交分别核对。这一强度如实声明在
`wf authorize` 的 help 与 `wf-continue` 的扩面段，不靠 AI 记住一条"机制拦不住"的免责句。
K6 第①类（提交/推送）不经 authorize record；逐次提交授权已退役（2026-12-21）：由归档 `finish.commit_contents`、stop 的 commit 条目、abandon disposition、run finish/terminate 的主决定绑定路径与内容身份完成提交授权；run 的 `choice=commit` 条目是可选的**范围限制**（只提交其覆盖的记录组路径，缺必需路径停在 `persist_pending`），归档与 abandon/replace/terminate 不再接受额外的 commit 授权条目。
决定文件必填 `choice=action`、`quote`（谁在什么范围确认了什么）与 `by=human:<来源>`+`source=user-declared`。
**`delete` 的提交面第二份确认已退役（2026-12-13 人裁 Q1）**：三个公开提交入口（`archive`、`stop` 的 commit 去向、
`task-abandon` 的 disposition 提交）都先核内容身份与路径覆盖；逐次提交授权条目不再必填。
提交由对应的主决定承载：finish/stop/abandon disposition 的绑定路径与摘要就是人看到的集合。
**环境级规则文件的单独确认（原 K6 第⑤类）已彻底退役（2026-12-13 人裁）**：不再有 `repo_rules` 动作、
`authorization-repo_rules.json`、`protocol/repo_rules.json` 清单、`repo_rule_paths` 判据、`repo_rules_hits`
事实、`[规则文件]` 预览段与 `.gitignore` 归属特例；规则文件随本次提交授权覆盖该路径即可，
未被覆盖由 `WF_WIP_UNRESOLVED`/`WF_COMMIT_NOT_AUTHORIZED` 拦。旧的 `authorization-repo_rules.json` 是历史运行态，不读、不迁移。
覆盖判定 `covers()`：路径按确认里登记的模式可证包含；`delete` 按
**内容摘要绑定**（`content_digests` 记录确认时各具体文件的内容摘要，守卫比对当前内容——确认后
再改即失效，需按新内容重新 record；任一端读不到即按未覆盖处理，不静默放行——删除类的例外见下句）。
消费点：`delivery_set` 的 expand、`review-launch`（export 经 `scope_digest`）；`delete` 当前无运行期门禁消费，仅保留授权记录与审计/核对能力（2026-12-13 Q1）。失败出口统一为"把人的确认
写成文件经 authorize record 登记后重入"——写进其他决定文件（如 archive 的 finish.json）不生效：
门禁只读 `authorization-*.json`。
确认与修改的认可顺序：人先同意、改动完成、record 落档（绑定实际生效内容）。**同动作重复授权按累计合并（2026-11-22 十一轮）**：同任务同动作再 record 时，路径/摘要按并集并入既有 authorization-<action>.json（quote/by/at 取最新）——重复授权扩展范围，不覆盖丢失先前已确认的路径与内容摘要。每次确认按序记 `record_log`（脱敏原话，上限 20 条真实条目；更早的折叠数记顶层`record_log_truncated` 累计——超限后逐条原话不再保留、计数可见，这是声明边界）；消费点为 `authorize show` 审计视图。
**删除类确认的例外顺序（2026-11-21 八轮审查 P0-1；2026-12-13 Q1 后仅作审计/核对口径）**：删除必须在 **record 之后**执行——摘要绑定的是被删除时的内容（确认的就是"要删什么"）；核对口径为"确认时存在（有留档摘要）、当前已删除 ⇒ 覆盖"，"确认时已不存在（无摘要可绑）⇒ 未覆盖，需在删除前重新 record"。模式在核对时匹配不到文件不再算"确认不可用"（那是删除本身的效果）；当前公开提交入口不消费 delete 确认。

**归档草稿投影（2026-12-02 r3；2026-12-03 改为默认不纳入，同日 E1 定稿）**：`archive --draft` 的 facts 另列
`preexisting_in_scope`（开工前已存在、命中批准触碰面的未提交路径）与 `deferred_suggestions`（主会话复核
未核实的非阻塞建议，按 round/slot/finding_id 去重）。两者都不新增独立判据：`deferred_suggestions` 不进
交付集合或提交授权；`preexisting_in_scope` 仍是交付候选（进 Check/审查）。提交口径按内容分两档：内容已变（含本任务修复）
默认进确认集合 `finish.commit_contents`（文件粒度不可拆，人的原改动一并提交，授权里说明）；内容未变只作
`preexisting_suggested_entry`，要接手须 `--include-preexisting` 重新出草稿并请人确认，不自动生效。

**提交一致性与归属事实（2026-12-11 R1/R2/R4）**：提交内容一致性用 **git 自己的内容身份**
（`delivery_blob_ids`：`<mode>:<sha>`——`git hash-object` 的 blob 身份、与 `git add` 写入的是同一对象、
过滤器已应用，**并带 git 文件模式** 100644/100755/120000：`chmod +x` 只改模式不改 blob，只比 blob 会让
"Check 之后被改的权限"随提交落库），
三处同口径——**预检之前**取一份（`cmd_archive` 在 `archive_precheck` 之前算，覆盖"预检 → 状态快照 → 提交"
整段窗口）、`_commit_paths` 在**任何 `git add` 之前**重算比对（不一致即拒绝且**不动索引**：`git reset` 会把
用户已暂存的部分改动恢复成 HEAD，实测丢暂存）、提交后按**提交树 blob** 兜底（最后几毫秒的并发改写报
`WF_PERSISTENCE_FAILED` 带提交号，记录不进终态）。不用原始字节摘要：`.gitattributes` 的换行/clean 过滤会让
工作树字节与 blob 天然不同，逐字节比对会把正确提交判成失败（实测）。
提交全程在**独立临时索引**（`GIT_INDEX_FILE`）里执行，提交前核对与 `git commit` 都不写用户真实索引；
hook 拒绝/签名/身份失败时只丢弃临时索引，用户真实索引无需恢复、也不会被回滚。判据只有一处实现
（`_require_expected_delivery`），不为归档主路径另写摘要算法。提交产生后**按真实提交树的 `mode:blob`**
逐路径比对预期身份（`.gitattributes` 过滤器在预期身份计算时已应用），不符即报 `changed`/`WF_PERSISTENCE_FAILED`
并带提交号、记录不进终态。提交成功后只把本次实际提交、且提交前无用户独立暂存的路径同步到新 HEAD 的真实索引；
用户提交前已独立暂存的路径与其他路径保持原索引，不回滚、不覆盖。
归档结果与草稿的 facts 另列**只读投影**（不落任务记录为判定字段）：`post_commit_edits`（提交之后同一路径
又出现的差异：用 git 自己的 `status --porcelain`，过滤器感知，只报事实，不判持久化失败——持久化只按
**实际提交的路径**判）、`delivery_evidence[]`（逐路径 `diff_digest`/`in_scope`/`preexisting`/`shared_path`/
`other_task_pending`/`other_task_approved`/`unattributed_new`：人签"提交这些路径"时的归属输入，不新增门禁）、
`shared_knowledge_index`（本任务提交的共享知识结构文件（`spec.SPEC_STRUCTURE_FILES`）同时被别的在途任务改过：
索引是整文件提交，会带上对方已写但未提交的条目——只报事实，判不判由人看）、
`evidence_unavailable`（**被 pass 判定覆盖**的报告后来不可核：只作保管事实）、`unverifiable_evidence_pending`
（未判定/非 pass 轮、或**判定之后才导入**的不可核证据：仍阻断归档，草稿与预检必须先让人看见）。C3 的分档判据只有
一处实现（`review.split_unverifiable`：该轮 verdict 为 pass **且** `covered_by_pass_decision`——它在该轮判定当时
固定的证据集合（`frozen_evidence_for` 的 `slots`/`image`）里）。"判定之后才导入"的报告从没进过任何结论：它可读时
其 blocking 进归档门禁，不可读时同样按未判定交回（否则删掉报告就能让已知缺陷消失）。旧记录没有可核对的证据集合时
按"已判定"处理（那时引用了哪份报告无从还原，fail-closed 会卡死旧任务——声明边界）。判定入口"报告必须可读"一行未动。
消费点：`archive --draft` 的 `facts.summary` 与 `wf-finish` 的五项判断；`status` 与 `status --short` 的
`repair_scope.evidence_unavailable`（两个视图共用 `review.repair_scope` 的同一份分档结果）。

### 9.3 最终门禁算法

按设计稿 §6.5 的八项定义实现一次最终核验，前七项为动作前置，第八项中人调用是发起条件、归档完成是后置。下表的编号与上位相同，不另立一套完成标准。

| 项 | 读入事实与算法 | 未满足的出口 |
|---|---|---|
| 1 | 当前 plan.version/批准、entry_snapshot 对应的触碰面有效，实际路径经本文 §3.5 的 Check 范围核对通过，治理面未越界（按本文 §3.4 第 2 项的声明判定，与本文 §3.5 的治理面声明核对同一判定）、复杂度有效；按本文 §11.2 计算所有适用的归档前 required 步骤，逐项 completed（回执可按当期次与规则版本追溯） | 列出缺失/过期步骤并回对应阶段；不能以“已有回执均一致”代替全完成 |
| 2 | 当前 check.result=pass 且本文 §3.5 有效，所有批准必要验证及逐项验收结果实际通过 | 回 Check；未跑不得视同成功 |
| 3 | complex 时本文 §9.2 当前对象审查 pass；light 时内部双轴为可选自审（省略不阻断；写了只核结论枚举与实际依据，结论不阻断 Check）；由 complex 降级为 light 的任务另核 plan.complexity_reasons 的降级条目（reason/evidence 齐全且与轻量判据相符），按轻量任务的审查要求执行 | 重新审查/暂停/异常退出或合法重新规划 |
| 4 | 当前命中及策展 spec 全文已读，过期/extracted 已核实或有人接受的未核实留痕 | 重读/核实/人判；缺必要验证仍拒绝 |
| 5 | knowledge 有处置记录，curation 显式存在，最终知识变更已入 Check，有返工者复盘完成 | 补真实处置；新变更回 Check |
| 6 | prerequisites 均满足，无未决暂停/挂起/动作残留，write_mark.action_id 与归属可核 | 依赖/恢复/人裁；不自动删边 |
| 7 | 本任务交付/记录按授权提交，业务 WIP 无未处理项；外来/维护组未捎带 | 待提交授权或实际处置，保留合法独立控制组 |
| 8 | 实际人调用 finish；按本文 §5.3 归档移动、关联记录与归档提交均可核 | 中断恢复，成功前不报告完成 |

task.archive 在本节前置中消费本文 §2.3 的 verification.resolve(finish)；finish 中更新 spec/配置后重新计算 anchor，发现变化回 Check；不会因 knowledge 字段写了“已更新”而排除实际文件。规则兼容语义对齐设计稿 §4.2 检查有效性“规则变化影响门禁/检查项时重跑对应步骤”：本表门禁仍核发行兼容声明，规则类回执因判定面规则变化失配并重跑对应步骤；内容类回执（本文 §11.2 的分类）不因判定面规则字节变化失配，仍按其内容主键核验。正常归档后实例继续步骤或结束，最后清理维护标记（如有）；异常归档只核本文 §6.4 的退出条件，不套上表。

## 10. 发行、维护与退出

### 10.1 资产落点与所有权

本表是类型到既定落点/所有者的约束，细分文件名由实现方案给出；不据目录名自动认领未登记文件。

| 资产/记录类 | 落点约束 | 所有者与升级/卸载覆盖 |
|---|---|---|
| 入口 skill、原语、审查成对副本 | 人声明且宿主确认可读的 skill 根，缺省候选 `.agents/skills/`；claudecode 平台另按其 `dir: .claude/skills` 且 `reads_shared: False` 的平台表条目投放专属副本（2026-12-01 补登记：共享根 + claudecode 专属根的双根双份是安装实现的既成形态——`installation.json` 每个 skill 两条 target，字节相同；升级对两份分别做三方匹配，非 Claude 宿主的 `.claude/` 副本不被读取，属按平台表投放的死资产代价） | 发行资产，精确清单、三方升级、默认卸载移除；本地偏离先裁决 |
| 常规脚本、独立恢复 | `.wf/bin/wf.py`、`repair.py`、`uninstall.py` 及实现方案声明的资产 | 发行资产；恢复脚本单文件标准库、不导入运行时 |
| 框架流程 | `.wf/workflows/` | 发行资产；本地修改作为偏离保护 |
| 配置/spec/任务模板 | 发行资产区，具体子路径由实现方案定 | 模板随发行升级，已生成实例属项目数据 |
| 任务、准备、基线、spec/index、拒绝项 | `.wf/` 内项目数据区；拒绝项 `.wf/out-of-scope/`（字段 schema 见本文 §8.4） | 任务/相应入口写；升级/默认卸载保留 |
| 用户定义、实例、快照、项目配置 | 设计稿明确的 `.wf/` 路径 | 项目数据，升级不 O/L/N 替换 |
| 安装清单、偏离/删除裁决、恢复说明 | `.wf/` 的独立安装恢复数据区 | 本机投放事实，默认卸载保留；purge 单独确认 |
| 活动缓存 | `.wf/.runtime/` | 可丢弃运行态（损坏按丢失处理，重读自愈），忽略后不进任务提交；spec 读取侧车已退役（2026-12-11） |
| 最小互斥文件 | 项目根 `.wf-lock` | 运行态；正常维护只创建不删除，uninstall 确认无进程后删除并记事实；忽略行保留 |
| `.gitignore` 托管段 | 首行 `# wf-managed-v1` 至尾行 `# wf-managed-end` 界定的连续段，段内为框架运行态忽略行（含 `/.wf-lock` 保留行） | 发行资产约定：追加/升级/卸载按标记串定位整段处理，重复运行核对已有标记串、不重复追加；**升级迁移**：当前段精确等于上一安装清单副本（摘要须与安装记录一致）登记的段时，按新清单整段重写并把 `.gitignore` 前后摘要记入维护回执；其他任何段内容差异按偏离交人、不覆盖；段外内容属用户，见本文 §10.2 的清单登记；安装/升级自检须核段内每条运行态路径的实际忽略生效（见本文 §10.4），不以标记存在代替；卸载移除整段后保留的 `/.wf-lock` 忽略行写在**段外裸行**（不带标记串），安装/升级/卸载核对时对段外内容严格等于 `/.wf-lock` 的行予以容忍、不重复追加；默认卸载保留锁文件和裸行 |
| 系统级命令（发行工具，不投放项目） | 人本机 Python 工具环境（`uv tool` / `pipx`）；发行源缓存与按版本 worktree 在用户缓存目录 | 发行工具；随命令重新安装，不由项目升级/卸载覆盖，也不写入项目 Git |
| 系统命令发行附件 | Forgejo release `wf-vX.Y.Z` 的稳定 `install.py` 与 `wf_cli-X.Y.Z-py3-none-any.whl` | 发行工具；bootstrap 用前者，`wf self-upgrade` 优先消费 wheel，缺失时从同一 tag 构建；`wf self-uninstall` 用当前管理器移除命令 |
| 用户层配置 | `~/.wf/` | 人维护、非项目 Git、非发行资产，卸载项目不复制/删除 |
| 本稿、设计稿与 charter | authoring 文档族 | 不投放目标项目 |

宿主根可发现性、调用权声明支持与已有同名文件均在安装预览核实；共享根只是候选，不假定每个 CLI 可用。不同根的自有副本共享同一逻辑来源和版本，不能发展不同平台门禁规则。

### 10.2 发行身份与清单 schema

专用发行引用定为 `refs/tags/wf-v<major>.<minor>.<patch>`，版本按三段非负整数解释，预正式发行使用 0.x.y。目标提交根的清单定位定为 `wf-release.json`；这是发行协议定位，authoring 的打包源码布局另由实现方案定义。清单不写包含自身的 Git SHA；源提交由系统级 wf 命令从发行 tag 解析到 commit 获得。

清单 schema：`{schema_version, version, compatibility, assets, required_steps, template_markers, gitignore_managed}`。compatibility 为 `{python_min, systems, filesystems, record_versions, workflow_versions, rules_digest, judgment_digest}`；assets 为 `{source_path, target_class, target_relative, kind, required, file_kind, executable, judgment, digest}` 数组；`judgment` 为布尔（当前清单逐资产显式声明是否属于判定面；缺键即清单不成立，不按 kind 推断）；其余键按资产类型声明，kind 是资产类型，file_kind/executable/digest 采用本文 §3.2 的文件状态定义，required 缺失按 true。required_steps 的唯一字段定义与适用性算法在本文 §11.2，清单保存其实际条目；清单不复制 skill description。gitignore_managed 为 `{begin_marker, end_marker, lines}`：登记托管段标记串（首行 `# wf-managed-v1`、尾行 `# wf-managed-end`，见本文 §10.1 落点表）与首版段内容（框架运行态忽略行，含 `/.wf-lock` 保留行；B-log-1 起默认包含 `/.wf/tasks/**/check-logs/`，使 Check 日志默认留运行态/不入库，显式 `--include-check-logs` 才强制纳入；另含 `.wf` 内框架派生字节码忽略行 `/.wf/**/__pycache__/`、`/.wf/**/*.pyc`——2026-11-22 三轮补：`.wf/lib` 的 `__pycache__` 是框架资产的派生文件而非框架改动事实，不忽略会以 vendor_dirty 噪声进入分类与控制面摘要；忽略集合唯一枚举仍是本托管段，不越界到 `.wf` 之外）；标记串与段内容属于判定物，随发行版本化、计入 rules_digest 输入，升级/卸载按其定位整段处理，不以散行匹配替代；卸载后保留的单行不属托管段登记内容，不参与段匹配。

compatibility 的取值域：python_min 为 `{major: 3, minor: 11}`；systems 为 `["linux"]`；filesystems 为 `{local_only: true, advisory_flock_required: true, network_or_sync_supported: false}`。record_versions 是对象类型到 `{read: [正整数], write: 正整数}` 的映射：task/run 为 read=[2]、write=2（当前 schema），installation/config/spec 为 read=[1]、write=1；已退役的 binding/preparation/writer 不再列入；未知版本仅阻断依赖判断。`read` 只声明可正常进入读写/审查/推进流程的版本；不保留旧 schema 只读兼容层。workflow_versions 为 `{read: [1], write: 1}`。这些字段表示发行支持声明，不替代安装机的实际能力验证。

template_markers 为 `{formats: [{id, pattern}], uses: [{template_path, selector, format_id, required}]}`，首版 formats 的 id/pattern 固定为 required-field/`{{WF_REQUIRED:<field>}}` 与 required-value/`__WF_REQUIRED__`；前者 field 为非空 ASCII 字段名，后者为完整 JSON 字符串值。selector 用 `{kind: json_pointer, value}`（标准逐段对象/数组路径）或 `{kind: markdown_marker, value}`（模板中唯一标记），仅定位模板已声明的待填位置。uses 引用的模板须在 assets，format_id 须命中 formats，selector 须唯一可解析；自检双向枚举模板的实际占位标记与 uses，漏登记/悬空/重复位置使模板不可用。讨论这些标记的普通正文不是模板使用位点，不能据关键字整文件拒绝。判断必填还核类型/非空，不把删除标记视为填完。

`rules_digest` 是整个发行规则集的内容标识，不是人工填写的兼容结论：`H("wf-rules-v1", C({schema_version, compatibility_without_rules_digest, assets, required_steps, template_markers, gitignore_managed}))`。assets 按 source_path/target_class/target_relative 排序，required_steps 按 id 排序，集合按本文 §1.1 规范化。`wf-release.json` 清单自身不作为 assets 成员，也不把清单自身哈希或规则摘要写入规则摘要输入；版本号、Git SHA 和 rules_digest 自身同样不入输入，避免自指；校验时重算并与声明值比较。首版将清单之外的全部发行资产计入，宁可在无语义影响的资产变化后重新核验，也不由脚本猜测某文件是否影响门禁；版本号单独变化不改变该标识。判定面规则摘要 `judgment_digest=H("wf-judgment-rules-v1", C({schema_version, compatibility_without_rule_digests, assets, required_steps, template_markers, gitignore_managed}))` 只覆盖 `judgment=true` 的资产与清单规则数据，assets 同样按 source_path/target_class/target_relative 排序，compatibility 排除 `rules_digest` 与 `judgment_digest` 自身；`rules_digest` 仍覆盖完整发行包（含 workflow/skill 指导文档）。构建器同时写入两种摘要，安装/升级/发行校验分别重算并与声明值比较；当前清单资产必须带显式 `judgment` 布尔，缺键即拒绝。

运行期 `effective_rule_version=H("wf-effective-rules-v2", C({judgment_digest, installed_assets}))`，`installed_assets` 只取判定面资产（不含 workflow/skill 指导文档），记录项与排序按本文 §1.1 的哈希域登记表，不包含机器绝对目录。原样副本和已接受本地偏离都按实际内容计算；未解决的缺失/不兼容先阻断相关入口。Check.anchor.rule_version 与规则类 required 回执的 rule_version 均取此值；内容类回执不按 rule_version 匹配（分类与匹配键见本文 §11.2）。判定面规则内容变化会失配，重新核对适用清单和对应 gate，不自动把旧回执改写成新版；真正需重新运行的步骤补跑，再形成当前版本 Check；指导文档字节变化只改变 `rules_digest`，不使旧 Check/规则类回执失效。发行规则字节未变时标识相同，但这仍不证明未记录的环境变化不存在。

系统级 `wf` 命令从设计稿 §7.5 固定私有源维护发行缓存：`wf install` 解析命令自身版本对应的 tag；`wf upgrade` 解析默认分支上按 tag 创建时间最新且清单版本与 tag 一致的 tag（新建时间优先，不按版本号最大值猜，避免回退前的旧线被当成最新）。命令把解析出的 tag 交给同一缓存 worktree 中的自包含 `install.py`，安装器仍本地解析 tag → commit → 清单/资产，不查询发布服务。校验 tag 版本与清单一致、每源路径处于发行根内且无越界/嵌套引用、资产实际哈希一致，记录解析出的 commit 与清单摘要。用户不提供 tag、commit 或本地检出根；系统命令的解析结果与安装器校验都必须成立。同一 version 已见不同 commit/清单视为冲突，即便引用名相同；首次没有既往观察时只能核当前身份一致，不声称证明远端 tag 从未移动。

系统命令自身的发行物不是 `wf-release.json` 的 assets 成员，而是同一 release 的稳定 `install.py` 与 wheel 附件 `wf_cli-<version>-py3-none-any.whl`；wheel 版本必须与 tag/清单一致。`wf self-upgrade` 优先下载该附件，附件缺失时才从同一 tag 构建，不能改指未发布分支或任意版本。**资产基址（世界唯一事实，2026-11-26 实测修正）**：取 `WF_FORGEJO_BASE` 环境值 → 本机安装记录 `~/.wf/system-command.json`（`{schema_version, http_base, repo, written_at}`；写者只有人执行的安装入口 `install.py`，它只登记"这个基址确实取到了发行资产"；`self-upgrade` 只读，成功取到 wheel 时也可补写）→ 登记实例缺省基址（含 Web 端口）。**不从 git 源地址推 HTTP 基址**：git 与 Web 端口不同，推出来会缺端口而连不上（该形态曾让自升级静默降级）。附件未取用的两种情形（404 缺失 / 连接失败）都按**降级**报告：输出写明按 tag 从 git 构建、被拒绝的资产地址与原因，不得报成已用发行资产升级。**系统命令与项目资产互不隶属**：`wf self-uninstall` 只移除本机命令（uv/pipx 工具环境），不改读写任何项目的 `.wf/`；项目运行期控制流由 `.wf/bin/wf.py` 承担，系统命令缺席时照常可用——需要它的只有维护面的 `install`/`upgrade`（以及转发便利本身）。

本地安装记录含 `{release_ref, source_commit, version, rules_digest, judgment_digest, manifest_digest, platforms, roots, assets, decisions}`（2026-11-05 修订：`session_profile` 已取消，身份事实改为 `platforms` 清单，按本文 §1.4 判定；同日人裁取消项目外投放根）。roots 为安装时人确认的实际投放根，**一律为目标项目内的相对路径**；assets 每项保存 target、旧模板 O 的哈希与可重取来源、必要本地模板副本、所见 N、接受偏离/删除决定。只从已登记目标判所有权，远端通用清单不证明本机曾安装到哪里。上表定义的 asset 键与安装记录旧字段按“未知字段原样保留但不消费”处理。

### 10.3 预览指纹与应用

所有维护先形成 `{operation, target_root, release_identity, selected_paths, before_states, intended_after, wip_observation, risks, backup_ref}` 的完整预览。确认物是**预览指纹**：本次预览摘要的前 8 位十六进制（预览一变指纹就变；不生成随机 nonce，也不打印长串）。确认方式：`--preview-digest <指纹>`（非交互可用）或终端交互输入 8 位指纹；交互终端也可输入 `y`/`yes` 确认当前预览（归一为当前指纹）。这些方式都必须绑定本次预览指纹（`y` 归一后仍校验指纹），绑定“所批即所应用”。指纹不是跨会话授权凭据、不保存秘密；重新预览即销毁旧指纹。应用时在同一项目锁内重算预览并比对摘要。

upgrade 应用、repair、purge 要求人给出本次预览指纹（`--preview-digest`、终端 8 位指纹或交互输入 `y` 确认当前预览）；模型仅可准备/解释预览。安装与默认卸载按其预览确认要求取得明确人决定。确认后在同一项目锁内重新比对目标/范围/前像/WIP，再写维护标记；任何差异使预览失效，不自动扩大路径。确认只授权维护，Git 提交另有明确精确路径授权。

长期维护可持锁完成其预览确认后的实际应用，但等待人输入在锁外；无其他维护进程仍须人的事实确认，不以 OS 锁已可取得代替。首次安装先在同一锁内核不存在既有项目数据，创建 `.wf/` 骨架并登记维护标记，全部纳入预览，完成后删除标记并追加回执。

### 10.4 安装、三方升级与分支来源

安装投放前仅对预览登记路径作只读 Git 历史/引用核对：当前分支缺失但其他本地分支存在时列具体分支与推荐出口，待人确认再继续。未获取的远端引用不假装已扫描，证据不足可见报告。该观察不保存 branch 字段或管理分支；切换/合并仍由人执行。

每路径读取 O/L/N，先处理上游删除；其余按设计稿 §7.2 的顺序表匹配：本地缺失曾安装 → 新增无占用 → 新增撞用户文件（即使内容等于 N 也须人确认）→ L=N → L=O 且有上游变化 → 同一已接受偏离 → 其他冲突；新增撞用户文件用 `--restore` 认领/写 N、`--keep` 保留为我的文件并退出托管。缺失时先核分支来源并确认删除，不自动恢复；必需资产缺失即相关入口不可用，必需资产也不允许保留删除（`--keep` 只对可选资产有效，否则在写入前 `WF_SEMANTIC_DECISION`）；本地缺失时 `--restore` 优先于既有 keep 决定（否则保留删除不可撤销）。偏离保存 `{local_fingerprint, upstream_version, upstream_fingerprint, decision}`，只对两边指纹均相同的状态免重复询问。

**偏离导出（只读；2026-11-23 补登，2026-11-25 入口改线）**：入口为系统级 `wf upgrade --export-deviations --out <dir>`；命令解析最新发行后由该发行根 `install.py --upgrade --export-deviations` 执行。写者：无——不取写权、不写安装记录、不暂停任务；输入 O（安装记录）、L（目标当前字节）、N（系统命令解析出的最新发行提交）；产物 `<out>/deviations/*.patch` 与 `<out>/manifest.json`。补丁基线为 N（不是 O），O 只登记原版指纹；本地与 N 一致时无补丁。导出范围是全部本地偏离：已登记 decision 的项标 `accepted`，未登记项标 `pending`，都不改变安装记录；上游已删除或用户文件碰撞等无基线的项列 `not_exported` 并写原因。导出不适用升级前置，同版也允许；与 `--apply`/`--keep`/`--restore` 互斥（入口 `WF_USAGE_INVALID`）。`--out` 不存在则创建，已存在非空、符号链接、部分写入失败分别输出 `WF_ASSET_DECISION`/`WF_PATH_INVALID`/`WF_PERSISTENCE_FAILED`，不自动删除已写内容。正例：业务任务内现场修改 `.wf/lib/wflib/scope.py`，人确认回源后在同一项目导出，得到可应用到源仓库当前发行检出根的补丁（补丁头使用清单 `source_path`，不是目标 `.wf/` 路径）；反例：把导出当“接受偏离”、指望它写 installation，或在导出后不检查 `pending` 就声称已回源。

上游删路径只有 L=O 且无用户新增内容时成为可删候选，仍列入预览；本地已无内容则直接退出托管记录；本地有内容时 `--keep` 退出托管（预览/账本记 `unmanaged-keep`）、`--restore` 删除本地跟随上游，否则人裁。移动按旧所有权、新目标碰撞和目录自深到浅顺序执行。O 正文不可得但哈希可靠时，只做哈希可支持的判定；需要内容合并则请人提供原发行副本，或放弃该路径恢复，不猜模板。

完整应用后检查目标资产哈希/已接受偏离、skill 路由、required 步骤与脚本接口属于同一兼容发行集，核 gitignore 托管段（按本文 §10.1、§10.2 的标记串定位：已有标记串不重复追加，段内容与发行登记不符按偏离处理）、按托管段内每条运行态路径做**实际忽略生效核验**（以只读忽略判定确认其确被忽略；被后续否定规则遮住时报告命中的否定规则与位置并拒绝启用，不以标记存在代替）、基础引导与坏配置下恢复。未解冲突/部分投放保持明确维护检查点，不启用依赖缺失步骤。自检成功才记录安装/升级结果；无提交授权时按本文 §4.5 待持久化释放。

普通升级预览用 `apply_preconditions.problems` 报告记录问题、在途任务与实例的暂停事实及未处置的 WIP，`blocking_problems` 列出其中会阻断应用的条目。应用与锁内重核用同一判据：不可读或非当前 schema 的记录阻断；WIP 与实际写入、删除路径（含本次修改托管段时的 `.gitignore`）相交才阻断。新增、更新、恢复和删除资产从三方计划取，原样保留或仅更新安装登记的资产路径只列入预览。`.gitignore` 的动作和文件前像随预览一起确认，锁内重核后与发行资产一并在维护标记下落地。符号链接形式的 `.gitignore` 以 `WF_PATH_INVALID` 拒绝，避免实际改写路径与 WIP 核对路径不一致。同版发行身份仍按本文 §10.2 核对。项目配置不作为发行替换对象。Git 初始化和首个 HEAD 使用单独授权。

### 10.5 独立卸载、purge 与重装

系统级 `wf uninstall` 转交已安装版本的独立卸载入口；缺该单文件时从对应安装版本发行重取。入口只读独立安装清单、精确资产状态和最小协调材料，不解析任务/spec，不导入框架运行时。清单缺失只诊断，不从目录形状猜删宿主根。维护标记可核时正常写入并执行；标记损坏/不可解析则保留原文、人确认无其他维护进程、持同一最小锁，仅在已确认退出范围内处理，不伪造记录。

默认卸载移除精确登记且已确认的发行资产及 gitignore 托管段（按本文 §10.1 的标记串定位整段处理，保留 `/.wf-lock` 保留行，该行以不带标记串的裸行写在托管段外），保留数据/安装偏离/恢复材料、`.wf-lock` 及 `/.wf-lock` 忽略行；本地偏离和未知文件逐项由人选择保留/移走/删除。报告锁保留与人在确认无 wf 进程后清理锁和对应忽略行的顺序；框架不代删锁。

purge 另由人直调并确认数据丢失、备份位置和全部目标。应用先完成其他资产退出，再删除 `.wf/` 数据，运行态协调材料最后删除，仍持锁核目标已移除后释放 fd；不重建运行态记录。部分删除的中断用仍存清单/恢复入口与实际状态诊断，不能因数据目录消失就报告全部完成；锁对象保持同一 inode。

保留数据重装先验证原清单、偏离和数据存在，不覆盖；投放后核 records/schema/定义快照，与 WIP 和卸载期外部提交对应。新会话显式接续原对象，损坏先 repair。卸载期业务提交不要求补建 wf 任务。恢复入口（`wf repair` / `wf uninstall`）可从对应发行重取，`--project` 可选（缺省用当前目录），不能把源码目录误当项目。

## 11. 输出与固定执行面

### 11.1 结果结构与原因码

每次路由/判定返回 `{tier, code, object, position, next, facts, exit, prohibited_repairs, warnings}`。position 为 `{scope, phase, step_id, task_id, action_id, action_state}`：scope 取 task/run/project/maintenance；无适用值写 null，未知记录的事实写入 facts，不猜阶段。任务 phase 取 task.phase，实例 step_id/task_id 取当前 cursor，维护位置取 action.id/state；查询也返回实际定位。next 是具名下一操作及所需人工动作，exit 是失败/待决时可走的出口（通过结果的 `exit` 为 null，下一步只由 next 承载）；通过时 next 给合法后续入口。**next/exits 里的命令必须可照抄执行（2027-01-01 A4）**：命令型文案明确带 `--task <id>` 或 `--run <id>`（对象在作用域内时给实际 id），或写成步骤名而非可照抄命令，不保留"像命令却缺参数"的中间态；`task-check --prepare` 的 next、`review-import`/`review-decide` 的 next、`STALE_CHECK_NEXT`、`run` 各入口的 next 与 `baseline-apply` 的 next 都对象感知；有 `manual` 验收项待办时 `prepare` 的 next 指向人工验收决定草稿/决定入口（`task-check --task <id> --decision-draft --out <文件>` → `--decision <文件> --finalize`），不得说"可直接定稿"；`manual_deferred` 按定稿同一判据（`_must_run_verification`）筛选，声明 `observation_allowed` 的项说明可由 AI 给可核观察证据；人工验收与必需 TDD 证据并存时同时列出两个前置（`--decision-draft` 与 `--review-notes-draft`，最终命令带齐 `--decision <文件> --review-notes <文件>`），复杂任务显式要求 TDD 证据时也不说 notes 可选；初始化/接入任务 Check 前的首次 baseline-apply 出口给出完整可照抄步骤（`--files` + `--preview`/`--decision`）。**实例绑定下的 next 与任务绑定同一判据**：实例暂停先 resume、记录组停在 persist_pending 时指向 finish 续做、当前任务已批准时与普通任务一样给 start（不把 `terminal` 一律当"只读 locate"，也不丢批准事实）；`--short` 与完整视图用同一批准事实与同一投影，不给两个互相矛盾的指令；skill 只解释"这个事实意味着什么"，不复述状态→命令映射（r3 后续审查 b.5、a.6）。tier 为 pass/blocked/needs_decision；object 显示名称与稳定 id。blocked 的 facts 至少含决定性事实，exit 给下一步；needs_decision 列待决事实和人可选出口。执行失败还含命令、关键错误、影响；输出不携带秘密。warnings 用于截断/未核实等降级事实，不自动将 blocked 转 pass。

现行码义固定。无当前生产者的已退役码，经人明确裁决后可移出运行期码表，原义保留在[作者侧修订记录](./wf/analysis/revisions-mechanism.md)，码值不得复用。具体对象/路径/缺失项放 facts，不为每个文件新增原因码。同次多个问题可返回有序 issues，先列权限/结构问题，相关判断停止，无关只读诊断继续。

| 原因码 | 档位 | 适用事实 | 出口与禁止的错误修复 |
|---|---|---|---|
| `WF_OK` | pass | 当前操作所有适用前后置成立 | 继续当前对象步骤；不推断其他对象已完成 |
| `WF_BINDING_MISMATCH` | blocked | 目标与对象记录不一致（已归档/已结束/不存在，或与显式对象不符） | 按 `status` 列出的活动对象重选；不改绑 |
| `WF_WRITER_BUSY` | blocked | 锁占用或维护标记存在 | 等待或核实维护标记；不超时抢占或删锁 |
| `WF_RECORD_INVALID` | blocked | 依赖记录语法/已知 schema 非法 | 保留原文并 repair；不覆盖同名任务 |
| `WF_CAPABILITY_UNAVAILABLE` | blocked | 所需系统/格式/资产能力未支持 | 列支持路径或恢复出口；不退无锁/猜兼容 |
| `WF_PATH_INVALID` | blocked | 非法路径/嵌套/越界/框架资产当交付面 | 按 facts.reason 修正；框架资产从 touch_paths 移除（导出发版）；不跳过非法 touch_paths |
| `WF_USAGE_INVALID` | blocked | 命令用法错误：缺必填参数/未知参数/未知子命令/非法枚举值（2026-11-21 五轮审查 P0-3：与路径语义分离，禁止动作不再指向触碰面） | 按命令自述修正后重试；不改触碰面、不绕过校验 |
| `WF_SCOPE_UNRESOLVED` | needs_decision | 命中但归属/范围意图不明（归属争抢为 d 档） | 争抢路径由持有方处置其 WIP 登记后重扫（人裁决归属只决定由谁处置、不解除 d；expand/排除对争抢无效）；出口按对象形态分档——普通任务 `stop` 可用（choice 取 commit/transfer/reverse，keep 不适用），实例任务 `run pause`（可带 `--decision`，choice=keep：把当前任务批准范围内的归属 WIP 记进 `handoff.wip`）——实例「保留改动」的正常出口；治理面变体（touch_paths 未覆盖声明面）回 Plan 在可证包含的条目后重新批准；恢复序 `wf repair`→`task-resume`（实例先 `run resume`）→重跑 task-check；若当前任务自身有未提交路径，先按对象形态保存/处置（普通 `stop`、实例 `run pause`）——`owned_dirty` 的阻断就是要求先做这一步，不能跳过；面外单点走 expand；其余人核对或回 Plan；不自动扩 glob。**实例任务的交付提交不在 wf 内提供通道**：需要提交时由人在 Git 层按本任务批准范围处置，之后重新取权/重跑 Check（`stop` 拒实例对象、`archive` 需有效 Check、`run pause` 只认 keep，这是有意的边界，不是缺出口）；不在实例 API 新增 commit 入口 |
| `WF_SCOPE_VIOLATION` | blocked | 本任务归属的交付路径不在批准触碰面内（已提交或未提交，含改名两端与删除路径） | 回 Plan 扩范围或经人确认必要变更后重新批准；不自动扩 glob、不追认越界提交 |
| `WF_APPROVAL_MISSING` | blocked | 批准缺失或与版本不符 | 当前规划人批准；不补写伪批准 |
| `WF_DEPENDENCY_UNMET` | blocked | 必要前置未正常完成 | 等待/人确认返工或重连；不把异常当成功 |
| `WF_OUTPUT_MISSING` | blocked | 步骤声明的必需产物未落盘（任务归档预检 / 实例推进） | 按 facts.missing 产出后重跑；改定义后迁移；或用 run terminate；不报成依赖未满足 |
| `WF_WORKSPACE_UNRESOLVED` | needs_decision | WIP/维护组去向或归属未明，或其他对象未处置 WIP 的旧变体（与当前任务无关的外来未提交路径默认忽略，不再产生本码） | 逐路径核实并落实处置（持有方提交/移走/具名承接）；写权前置变体不适用排除/重跑 Check，由持有方处置或 `wf repair`；人明确要求处置无关外来路径时用排除声明；不 stash/捎带 |
| `WF_WIP_UNRESOLVED` | blocked | 本次请求的对象或路径范围与登记的未处置保留 WIP/未结维护组重叠（确定边界事实，非去向未明）；不重叠时不产生本码 | 同对象按本文 §4.3 核对指纹后恢复、或实际处置后重入；不当空闲放行、不捎带 |
| `WF_ACTION_INCOMPLETE` | blocked | 相关动作未完成且事实可定位 | 按原意图恢复；不另生成重复对象 |
| `WF_STOP_REQUESTED` | blocked | 实例停止请求已记录、未执行 | 由绑定该实例的会话执行 run terminate；预览带出请求 |
| `WF_HISTORY_UNRESOLVED` | needs_decision | 锚点/维护事实/记录来源待核 | 只读核 Git/原文，人确认后 repair；不改历史猜锚点 |
| `WF_TARGET_COLLISION` | blocked | 创建/归档/移动目标已占用 | 保留双方并确认目标；不先改状态后覆盖 |
| `WF_TARGET_MISSING` | blocked | 绑定的对象不存在（任务/实例记录缺失） | 核对 id 与目录后重试；不存在与「已占用」是相反事实，不复用 `WF_TARGET_COLLISION` |
| `WF_UNRESOLVED_BLOCKING` | blocked | 审查报出了 `severity=blocking` 的 finding，但**没有任何处置动作**（`reviews.dispositions` 里没有以 `resolved`/`invalid` 关闭它的条目） | 按 K4b 由非提出者复核关闭；或由人确认重分类；或按设计稿 §5.6 异常归档。不把"不处置"当关闭；不靠自由文本理由关 blocking |
| `WF_CHECK_FAILED` | blocked | 必要命令失败/未运行/未结束或内部审查未通过 | 修复并重跑相关项；不称基本通过 |
| `WF_CHECK_STALE` | blocked | 当前路径/内容/规范/环境与检查不同 | 重新 Check/审查；不按归属豁免变化 |
| `WF_SPEC_INCOMPLETE` | blocked | 显式 none 冲突/实质变化/命中或已策展元数据坏 | 按 facts 修 frontmatter、`task-curate` 刷新或交 Finish 人判；不以摘要当已读；非法 glob 按条失效不在此列 |
| `WF_SEMANTIC_DECISION` | needs_decision | 知识/工作流/规划等语义未决 | 列具体冲突与人选项；不由脚本臆造判据 |
| `WF_REVIEW_INVALID` | blocked | 报告、声明、范围或锚点不合格（**输入不成立**，不产生 verdict；人数与署名独立性只作 advisory，不在此列） | 补真实审查/重新发起；不伪造异种身份 |
| `WF_REVIEW_FAILED` | blocked | 审查给出了**正当的不通过结论**（输入成立、有未关闭 blocking；2026-11-26 六轮复核 B2 与「输入不成立」分码） | 按 findings 修复后重跑 Check 再发起新一轮；不把 fail 当输入错误重导、不伪造 pass |
| `WF_REVIEW_UNAVAILABLE` | blocked | 实际审查环境不足且任务仍复杂、无人明确豁免 | 暂停/异常退出，或由人签发 `review-decide --unavailable --waiver` 后按已豁免收尾；不把不可用当 pass |
| `WF_EXECUTOR_UNCONFIRMED` | blocked | 候选不可用或确认元组失配 | 人确认/合法配置修复；不自动回退 |
| `WF_PREVIEW_STALE` | blocked | 预览指纹/范围/前像不匹配 | 重新预览确认；不扩大旧许可 |
| `WF_RELEASE_CONFLICT` | blocked | 发行引用/清单/同版内容不一致 | 核正确发行；不信名称替代内容 |
| `WF_ASSET_DECISION` | needs_decision | 本地偏离/未知文件/分支来源待定 | 预览保留/恢复/合并等具体选择；不认领未知文件 |
| `WF_COMMIT_NOT_AUTHORIZED` | blocked | 本次提交范围无授权 | 等人处理；不借维护确认执行提交 |
| `WF_EXPORT_NOT_AUTHORIZED` | blocked | 审查外发缺确认（2026-11-22 三轮增：外发与提交是两件不可逆动作，各自有码） | 先 `authorize record` choice=export（task + materials）后重发；不以声明替代确认文件 |
| `WF_PERSISTENCE_FAILED` | blocked | 写入/移动/提交失败或结果不明 | 报命令、影响及读回/恢复出口；不盲重试 |
| `WF_VERIFICATION_UNREADY` | blocked | 验证的来源/输入/命令不就绪 | 三出口并列：①补真实来源/设施后重跑（开工/Check/归档）②回 Plan 收窄验收口径并重新批准（人签：`task-replan` + `task-approve`）③暂停等待环境，或按异常归档收口；不以“定义可解析”替代就绪 |
| `WF_DEFINITION_INVALID` | blocked | 工作流定义静态校验非法 | 按本文 §7.1、§7.2 修正定义；不猜测承载步骤或自由文本占位 |
| `WF_TEMPLATE_INCOMPLETE` | blocked | 批准用模板的必填位未填 | 填写模板声明的待填位置并重新核验；不以删除标记充当填完 |

等待人的缺口是 needs_decision；事实已确定违反前置则 blocked。比如审查不可用但复杂度是否已实质降低尚未裁定，先输出 `WF_SEMANTIC_DECISION`；裁定仍复杂且只有一个 reviewer 时输出 `WF_REVIEW_UNAVAILABLE`。一次控制记录合法更新不表示业务内容验收通过。确定性越界与范围意图不明分用两枚码：`WF_SCOPE_VIOLATION` 表示已确定违反批准触碰面（blocked，出口回 Plan），`WF_SCOPE_UNRESOLVED` 表示归属或范围意图待裁决（needs_decision）；把后者用于已确定的越界会让门禁退化为等人确认。

固定处理器的失败输出与原因码固定映射如下；只读断言与状态动作的处理器在无专用码时按该表取值，具体对象/缺失事实放 facts：

| 固定处理器 | 失败情形 | 码（档位由本文 §11.1 码表单一来源） | 决定性事实 |
|---|---|---|---|
| `verification.resolve` | 验证来源/文件/设施不就绪 | `WF_VERIFICATION_UNREADY` | 来源/输入/命令缺失或不就绪的具体项（与 `WF_CHECK_STALE` 分工：后者为检查对象已变化，前者为验证设施本身不就绪） |
| `definition.validate` | 定义静态校验失败 | `WF_DEFINITION_INVALID` | 首个非法项及规则（id 重复、引用错位、替代不合法、根级字段缺失等）；新增专用码而非复用 `WF_RECORD_INVALID`：后者语义是“依赖记录语法/已知 schema 非法”，指运行态持久记录不可解释，定义文件校验失败属输入文档不合法、记录尚不存在，语义不贴切 |
| 批准入口模板核验 | 模板必填位未填 | `WF_TEMPLATE_INCOMPLETE` | 批准用模板中声明必填的待填位置及模板标识 |
| `run.advance` / 实例步骤 pending | 待决人判未完成 | `WF_SEMANTIC_DECISION` | 既有码语义本贴合（语义未决），直接映射，不新增 |
| `gate.evaluate` | required 步骤缺项/过期 | 二维分派：先按未满足的原因事实选码，再以缺失步骤 id 列清单；每分支一码一档，档位由本文 §11.1 码表单一来源、本表不另标——必需人判/批准未答（待决面）→ `WF_SEMANTIC_DECISION`（plan-approved/retrospective-done 的批准或声明待答、work-satisfied 的必需动作未完成 → WF_ACTION_INCOMPLETE）；批准缺失或与版本不符（已确定违反）→ `WF_APPROVAL_MISSING`（plan-approved 的批准缺失/失配面）；产物未做或验证 fail/未跑 → `WF_CHECK_FAILED`（work-satisfied/check-passed/tdd-verified 的交付/检查事实不合格）；知识处置缺记录 → `WF_ACTION_INCOMPLETE`（AI 可补）；审查报告/锚点不合格 → `WF_REVIEW_INVALID`（review-passed，出口补真实审查；人数与署名独立性只作 advisory，不在此列）；提交未获授权 → `WF_COMMIT_NOT_AUTHORIZED`（archive 业务提交的授权缺失面）；提交失败/结果不明 → `WF_PERSISTENCE_FAILED`（archive 提交后回读不符）；WIP 未处置 → `WF_WIP_UNRESOLVED`（archive 提交前的未处置组面）；显式 none 冲突/实质变化/命中或已策展元数据坏 → `WF_SPEC_INCOMPLETE`（spec-loaded） | 缺失/过期步骤的 id、未满足的具体原因事实（清单逐项带原因与码） |
| `run.locate` | 实例内定位失败 | 按原因事实选码（档位由码表单一来源）：目标与对象记录不一致 → `WF_BINDING_MISMATCH`；快照/游标/映射记录待核 → `WF_HISTORY_UNRESOLVED` | cursor/task_map 与实际任务的差异事实 |
| `asset.compare` | 三方比较冲突/缺失登记 | 按原因事实选码：本地偏离/未知文件/分支来源待定、新增撞用户文件、上游冲突 → `WF_ASSET_DECISION`（各面共用一枚码，冲突类型写 facts；码的适用事实见本文 §11.1 码表行） | O/L/N 三态与冲突类别 |
| `task.check`（范围核对步骤） | 交付路径不在批准触碰面、归属不明，或治理面未声明/不可用 | 确定性越界 → `WF_SCOPE_VIOLATION`；归属存疑或治理面未声明 → `WF_SCOPE_UNRESOLVED`；不属本任务的未提交改动 → `WF_WORKSPACE_UNRESOLVED`；治理面不可用 → `WF_SEMANTIC_DECISION` | 越界或存疑路径、改名两端、所属任务或外部来源事实、未声明/不可用的治理面条目 |

### 11.2 required 步骤清单与完成判定

发行清单的 `required_steps` 是应执行步骤的唯一机读来源（**`scope=control` 的条目只用于具名操作的本次 action 回执，`gate --due` 不核它们**），首轮开发态部署也须带同结构清单。流程 Markdown 以稳定 `id` 引用声明并写 `[required · once]` 或 `[required · repeatable]`；安装/升级自检双向核对 id、mode 和 enforcement，缺声明、重复 id、模式不符或找不到执行面均使相关流程不可用。任务中的执行回执不是步骤清单，不能用“已记录的步骤都成功”代替“应有步骤全部满足”。

每项声明为 `{id, scope, workflow_ref, mode, applies, due}`：id 为发行集内唯一的稳定 ASCII 名称；scope 取 task/control；workflow_ref 定位发行流程文件及该 id 的步骤标记；mode 取 once/repeatable。task 的 applies 是 `{task_kinds, condition}`，task_kinds 为 ordinary/initialize/bootstrap 的非空子集，condition 只取 all/complex/tdd，由当前批准分级与 TDD 取值判定，不接受自然语言或可执行表达式。事实未知就给待核对出口，不能按不适用删除步骤。control 声明只应用于具名操作的本次 action，不加入每个普通任务的收尾清单。

task.due 取 before_execute/before_check/before_archive/after_archive，表示最迟满足时点，不是 task.phase 的新值；control.due 为 operation_end。id 同时是框架实现中的固定分派键，下表与本文 §11.3 给出每个键的核验算法和证据类型；不再让清单自由填写 gate/anchor_kind/evidence_kind 或函数名。实现须为每个声明 id 提供对应固定处理器，自检比较支持键集合与清单声明，未知 id 拒绝，不动态加载任意代码。新增阶段内细分步骤要同批增加固定键、投影和断言，不能只在 Markdown 增一句 required。

首版任务声明至少包含以下固定行。前三类任务共用四阶段，差异只由明确条件确定。表中“当前检查”指本次 check.id 及其对象锚点，“当前规划”指 plan.version；这些取值均从已有记录派生，不新增步骤计数账本。

| id | mode / 条件 | due / 期次 occurrence | gate 与证据 |
|---|---|---|---|
| `task.plan-approved` | once / all | before_execute / 当前规划 | 当前规划文件/机读块与批准一致；Decision 及快照 |
| `task.spec-loaded` | repeatable / all | before_execute / 显式对象 + 当前所需 spec 集合及哈希 | 策展条目（path/digest）当前可解析，且与锚点记录的已策展内容一致；机制**不证明模型读过正文**，读取是使用纪律 |
| `task.work-satisfied` | once / all | before_check / 当前规划 + 当前交付指纹 | 规划要求及必需用户动作满足；实际产物、动作结果/人判引用；纯调查也须有可观察成果；其他受控任务提交到本任务批准触碰面的路径同样算可观察成果（`committed_by_other_task`，只作事实、不阻断） |
| `task.check-passed` | repeatable / all | before_archive / 当前检查 | 必要验证通过、检查对象有效；内部双轴为可选自审（省略不阻断；写了只核结论枚举与实际依据，结论不阻断通过）；check 记录 |
| `task.tdd-verified` | repeatable / tdd | before_archive / 当前检查 | 验收项显式 `requires_tdd_evidence: true` 时按已采信条目逐项覆盖其验证 id，未覆盖/无已采信证据阻断；必需验收已覆盖时附带无效可选条目只记事实、不阻断；只选 TDD 策略或未要求时可选，写了仍核引用，不可采信只记未采信事实、不阻断；不人为造红命令 |
| `task.review-passed` | repeatable / complex | before_archive / 当前检查 | 当前对象的审查报告有效且通过（结构/锚点/摘要、blocking 已关闭、主会话复核）；人数与独立性只作 advisory |
| `task.knowledge-disposed` | once / all | before_archive / 当前规划 + 当前知识处置及相关规范指纹 | knowledge 非空、curation 显式存在；无更新也是实际处置。Check 收尾无知识提议时机制自动写 `no-update`（`default=no-proposals`，facts 可见，不按复杂度分流）；有提议仍走 task-knowledge |
| `task.archived` | once / all | after_archive / 归档 action.id | 正常终态、移动及归档提交可核；本文 §5.3 的提交后只读后置 |

下表定义 task 分派键的唯一投影 P；字段名是规范 JSON 键，值从已有记录读取。通用 `occurrence=H("wf-step-occurrence-v1", C({task_id, step_id, P}))`；回执按**可核判据**分两类——gate 处理器是否读取 rule_version 或规则正文：读取者为规则类，不读者为内容类。规则类（task.check-passed、task.tdd-verified、task.review-passed）在按 occurrence 匹配后另核 `rule_version`，内容类（task.plan-approved、task.knowledge-disposed、task.spec-loaded、task.work-satisfied——后两者的 gate 分别只读策展条目的可解析性与锚点一致性、以及批准目标/实际交付/execution.actions，不读规则内容）只按 occurrence 匹配、`rule_version` 记 null：内容类 P 只含内容键（plan_version、内容摘要、读取事实等），不含判定面规则标识（`effective_rule_version`），判定面规则字节变化不改变其期次；两类都不另存 `anchor` 哈希（2026-12-10 收敛：该字段无门禁消费，只被打印）；项目内 spec/基线/配置/定义快照属本文 §3.2 的规则输入，是内容键的一部分，其变化经 content_digest 产生新期次（见本节 P 说明）。P 不包含本回执自身、临时路径、渲染文本或时钟。items/refs/paths 按稳定 id/路径排序；缺所需值即未满足，不以 null 摘要补齐。check_anchor 按本文 §3.2 的定义取值（哈希域名与键集合见该处），输出摘要不包含 check.result/该步骤回执。

| step_id | P 的精确对象形状 | 固定处理器读取的证据 |
|---|---|---|
| `task.plan-approved` | `{plan_version}` | plan.approval、可读快照、当前 PRD 提取值与 execution.human_decisions 的覆盖核对（本文 §1.3 的问题全集均有对应 Decision）；当前 plan.version 经本文 §1.3 的等价链归一到批准版本时，原 completed 回执按归一后的期次可复用（依据为等价链 Decision，不另写回执） |
| `task.spec-loaded` | `{session_key, specs: [{path, digest}]}` | `session_key` 只是显式对象派生的键（`task:<id>`/`run:<id>`），不是宿主身份，也不承载"换会话"语义；证据是策展条目可解析且与锚点记录一致 |
| `task.work-satisfied` | `{plan_version, content_digest}` | 批准目标、实际交付与 execution.actions |
| `task.check-passed` | `{check_id, check_anchor}` | 范围核对结果、commands、acceptance_results、internal_review |
| `task.tdd-verified` | `{check_id, check_anchor}` | 验收 `requires_tdd_evidence`、check.tdd_evidence 或文档适用依据 |
| `task.review-passed` | `{check_id, check_anchor}` | 当前 reviews.result、CLI 声明与报告锚点 |
| `task.knowledge-disposed` | `{plan_version, knowledge_digest, specs: [{path, digest}]}` | knowledge、curation 和实际规范；knowledge_digest 取 knowledge 的规范 JSON 哈希 |
| `task.archived` | `{archive_action_id}` | 归档记录、移动目标和提交后只读断言；只派生后置，不追加任务回执 |


spec-loaded 不是"读完正文"的回执：机制只核**策展条目（path/digest）可解析且与锚点记录一致**，同一期次按内容哈希复用、规则内容变化产生新期次。没有读取侧车，也没有"换会话"这个机器事件——上下文压缩后是否重读是使用纪律，机制不核、也不假装持有跨会话读取回执。每次接续/编辑前/Check/Finish 重跑的是同一条可核判据，门禁 4 直接复用，不另建“Check 必须再读一次”的步骤。因而期次不含 check.id，调用该核验多次不等于伪造重复阅读。

`execution.required_steps` 只保存适用 task 声明的归档前回执，其 id/mode 与相应声明逐项对应；after_archive 的 task.archived 只从本文 §5.3 的持久化后置派生，不要求也不追加 execution.required_steps 行。回执选择规则按上文分类执行：规则类回执的 rule_version 取本文 §10.2 的 `effective_rule_version`；内容类回执不按 rule_version 匹配、按其 P 主键（plan_version/内容摘要/触发事实集合）匹配，rule_version 字段记 null、不作为匹配键，不因判定面规则字节变化失配。occurrence 按上表唯一公式生成，固定处理器核验对应证据；不另存 `anchor` 哈希。result 只取 completed；尚未满足不写成功行。completed 由执行入口在后置成立时记录 completed_at、checked_at、evidence_refs；复盘可用 `task-retrospect` 留痕，缺复盘记录不影响 required 步骤。repeatable 每个新期次必须实际执行，已完成同一期次的中断重入只读核后置，不伪造第二次执行；输入或会话改变会产生新的期次或失效锚点。

回执数组按期次保留 completed 条目；查询按类选择本次可核的结果——规则类按 id/rule_version/occurrence，内容类按 id/occurrence，不能用最后一条未知 id 挤掉缺失项。P 中 plan_version 一律取经本文 §1.3 等价链归一后的批准版本（当前 plan.version 可沿链回溯到既有批准版本时取归一值，机械修订不改变 P/occurrence；链断开即语义变化、P 随之变化）——该规则适用于 P 含 plan_version 的全部内容类回执（task.plan-approved、task.work-satisfied、task.knowledge-disposed），不逐 id 另述；content_digest=本次按本文 §3.2 重算的全对象摘要（交付 ∪ 规则输入；项目 spec/基线/配置/定义快照变化即产生新期次、由状态动作重验，判定面规则字节不进入该键）、check_id/check_anchor=当前 check.id 与其 anchor 的 check_anchor 部分（本文 §3.2 的定义）；知识摘要排除 required 回执。反例：原完成条目还未提交即被原位改成 reused，使其引用落空，属于非法回执，不允许用 Git 中尚不存在的版本解释。

once 的“跳过”仅省略重复执行已满足的工作，不省略条件核验。gate.evaluate 重核实际产物、版本与完成判据，只有找到当期次可核的 completed 回执才判该步骤已满足；查询无论是否持权都只返回结论，不追加或修改 execution.required_steps。只读查询不写回执，也不要求重新实施已满足的工作。

承载本次推进的状态动作（开工/再入的 task.transition、实例推进的 run.advance、归档前的 task.archive）在已满足的 once 步骤上只核后置、不重复执行，也不追加第二条回执：先核对显式对象与当前记录，再按当前规则、期次和真实产物重验，重验通过即完成相应推进。归档需要的复用回执须在归档提交前与本次记录变化同批持久化，提交成功后不为更新 checked_at 再写归档记录。

once 步骤的完成判据仍是当前期次的 completed 回执与本次 gate 重核；重入时按当期次定位原回执，不伪造第二次执行、不追加第二条。task.plan-approved 的等价链归一以等价链 Decision 为依据（链完整、两端规范化 touch_paths 与验收摘要相等），归一后仍按原批准版本的期次核回执。相同 action.id 重入且目标已有该动作写入的预期回执后像时，按本文 §5.2 只补未完步骤，不追加第二条或刷新时间；事实变化时保留原记录并报告失效，不从查询缓存复制过时结论。无原成果、产物变化、规则类回执的规则版本失配、内容类回执的 P 主键失配（plan-approved 含等价链归一后的主键失配，即语义变化使链断开）或条件不成立就重新执行/补齐，内容类回执不因判定面规则字节变化重跑，不接受一句“无需执行”。

门禁按以下顺序算缺项：加载并核验发行声明 → 从当前任务事实计算适用集合 → 按所到达 due 选择需核的声明，并且仅按每项 P 的唯一公式构造期次 → 逐 id 查对应回执并重核 gate → 输出缺失/过期/不适用待决清单。进入 Execute 要满足开工前集合；开始 Check 先满足 before_check 集合，Check 成功后才写 check-passed；归档前第 1 项必须满足所有适用的归档前声明。after_archive 不参与归档前集合，归档提交后由只读事实派生 task.archived 已满足，不为写回其成功再次提交归档文件。异常退出只消费自身控制动作的退出条件，不要求正常流程的任务步骤全部完成。

正例：同一 once 步骤的原产物未变且 gate 重核通过，重入只核后置、不追加第二条回执；反例：删掉任务回执就使 required 消失、repeatable 新检查借旧期次放行、once 仅凭理由跳过，均拒绝。归档前不要求 task.archived 回执，这是前置/后置分工，不是跳过 required。判定面规则版本变化时按本文 §10.2 重新核适用步骤及证据，不从旧回执自动补出新步骤。

### 11.3 固定控制流的执行面

执行面分为下表两类，读写效果由固定操作定义，不能由是否持有旧写权记录临场改变。同一操作的预览只读阶段不属于 apply 动作。发行 required_steps 的 scope=control 只登记下表“状态动作”，每项由 `id=control.<operation>`、mode=repeatable、due=operation_end、applies={operation: action.kind} 定义；纯断言通过固定查询分派表提供，不伪造 required 回执。两类均须有实现支持，自检分别核对固定操作集合和状态动作的清单条目。

| 类别 | operation 集合（逐个展开，独立固定名称） | 处理器核验与证据落点 |
|---|---|---|
| 只读断言 | `gate.evaluate`、`run.locate`、`definition.validate`、`asset.compare`、`verification.resolve` | 本文 §2、§6.1、§7、§9.3、§10；返回当前 gate/建议定位/结构/三方比较/验证就绪事实，不更新阶段、游标、验证记录或所有权 |
| 状态动作 | `task.create`、`task.transition`、`task.attribute` | 本文 §2、§3；创建规划/归属裁决及包含 entry_snapshot 的迁移后置 |
| 状态动作 | `baseline.apply`、`spec.update`、`task.curate`、`task.knowledge-dispose`、`task.retrospect` | 本文 §3.4、§8.3、§8.4、§11.2；当前发起任务主记录，成组活文件/索引/窄引用更新或单任务策展/知识处置/复盘记录 |
| 状态动作 | `task.check`、`review.launch`、`review.import`、`review.decide`、`task.reassess` | 本文 §3.5、§9、§6.2；检查结果/审查记录与导入报告/归档或启动后的挂起复评 |
| 状态动作 | `task.pause`、`session.stop` | 本文 §4.3；实际 WIP、暂停与释放 |
| 状态动作 | `run.create`（对象侧车，按 `creation_digest` 隔离；显式 `--request-id` 另带请求身份）、`run.advance`、`run.pause`、`run.resume`、`run.finish`、`run.terminate`；`task.rework`、`task.replace`、`dependency.change` | 本文 §7.2、§7.3、§7.4、§6.1–§6.3、§2.2；创建与推进、暂停/恢复、终态、返工/替换/建删边 |
| 状态动作 | `task.archive` | 本文 §5.3；碰撞预检、移动及提交后只读事实 |
| 状态动作 | `dependency.change`、`task.rework`、`task.replace`、`task.abandon` | 本文 §6；完整候选图、来源和改动处置 |
| 状态动作 | `asset.apply`、`repair.apply`、`uninstall.apply` | 本文 §5.4、§10；安装/升级投放或受控修复/退出；维护事实不可核验时卸载仅适用既有例外 |

其中 `task.retrospect` 在当前任务中写复盘结论与证据引用；复盘是可选动作。

状态动作的输入由 action 自身记录（`inputs_digest`），不再派生独立的 occurrence/anchor 摘要；纯断言不产生 action 回执，无论调用会话是否持权都如此；下次查询重新读实际事实。需要写校验结论/改变游标时由对应状态动作落盘，不能借查询接口写状态。

动作步骤的唯一形状是 `{"id","state"}` 对象列表（`state` 取 `pending`/`done`）；字符串步骤不再接受，读取侧遇到即按当前 schema 报 `WF_RECORD_INVALID`（2027-01-01 D1，不保留兼容别名）。动作后置证据由 action 自身的 `steps`/`targets`/`state` 承载，`write_mark` 只记最后动作 id：固定处理器逐个核 targets/steps/next_step 与实际后置后才允许 `action.state=done`；恢复入口按同 action.id 的已落盘步骤与后置决定补执行还是返回已完成；后续推进/释放所有权先拒绝相关未结动作，不能以回执存在掩盖内容变化。失败保留未完检查点及失败事实。**不另存只写不读的摘要字段**：2026-12-03 盲审实测原 `control_assertion`（`{step_id, rule_version, occurrence, anchor, evidence_refs}`）在全仓无任何读取/比对，违反设计稿 §0.1「只被打印不算消费点」，已删除；上述三处消费由 action 记录本身承担。

归档/终止的提交后置是特例：从原 action 的固定意图、实际移动/终态和可达提交核对，不把后置写回已归档对象，也不为它再提交；恢复/成功报告/后继消费同一组已落盘事实。其他状态动作在原 action.result 只写 `{summary, failure}`。内部单记录迁移只核父动作的后置，不要求独立的 task.transition 回执；直接调用的 task.transition 必须有自身 action。结构检查不能定夺 glob 是否符合人的意图，这些输出需人裁决；这是固定处理器的语义边界，不是漏执行状态动作的出口。

## 12. 交付与验收追踪

### 12.1 设计稿 §8.1 逐项承接

本表将上位机制交付清单拆为可逐行核对的义务；同一行内列出的子项共用所指机制，不代表可省略其中一项。“跨轮基础项”从首轮起持续成立；“该轮交付·第二/三轮”在未交付阶段只允许报告相应能力不可用，不将缺实现记为已通过。每轮对象若已需要某项前置，就必须先交付该前置，分轮不是绕过门禁的许可。

| 登记 | 上位交付义务 | 本文定义/消费 | 交付归属 |
|---|---|---|---|
| D01 | 任务 schema、状态/阶段、判定字段写者 | 本文 §1.2、§1.3、§2.2 | 跨轮基础项 |
| D02 | skill/机制操作归属、只启用未绑定路由 | 本文 §2.1 | 跨轮基础项 |
| D03 | 定义校验/创建实例路由、静态与消费校验 | 本文 §7.1、§7.2、§7.3 | 第二轮**已交付**（2026-11-12） |
| D04 | 批准触碰面、规划版本、复杂度/TDD（含治理面判定） | 本文 §1.3、§2.3、§3.4 | 跨轮基础项 |
| D05 | 路径集合与内容指纹、检查有效性 | 本文 §3.1、§3.2、§3.5 | 跨轮基础项 |
| D06 | 未提交路径归属、外部变更与提交边界 | 本文 §3.3、§4.4、§5.3 | 跨轮基础项 |
| D07 | 依赖建删边、返工/替换/放弃 | 本文 §6 | 第二轮**已交付**（2026-11-12；首轮异常退出用本文 §6.4 的单任务路径；同批补齐 `task-replace` 预览、返工普通分支的入口内 release、复评按锁内条件核验（写权只作诊断）） |
| D08 | 跨任务目标碰撞预检、记录级幂等指纹 | 本文 §5.1、§5.2 | 跨轮基础项；**第二轮已加入依赖/实例目标**（2026-11-12） |
| D09 | repair 预览/确认/验证/留痕、关闭残留、历史锚点、不可解析记录 | 本文 §4.1、§5.4、§10.3 | 已交付记录恢复（`--restore`）与项目标识重建（`--rebuild-project-id`，2026-11-29 人裁 A）；资产缺失仍由 install/upgrade 承接 |
| D10 | 读未知字段保留、写回不丢未知字段 | 本文 §1.1、§5.1 | 跨轮基础项 |
| D11 | 工作流格式、定义校验/自举、动作与验证边界、固定快照及版本维护 | 本文 §7.1、§7.2、§7.4 | 第二轮**已交付**（2026-11-12；定义校验为只读动作，不建准备记录） |
| D12 | 步骤人判/略过、动作消费、自动任务/边与幂等映射 | 本文 §7.3 | 第二轮**已交付**（2026-11-12） |
| D13 | 实例正常结束、批量异常终止、保留任务独立接续 | 本文 §1.5、§7.4 | 第二轮**已交付**（2026-11-12；`run.terminate` 的固定提交步骤与只读预览同批补齐，见本文 §5.1、§7.4） |
| D14 | 显式对象与对象键 | 本文 §1.4、§2.1、§5.2 | 跨轮基础项（写命令显式 `--task`/`--run`；不读旧绑定） |
| D15 | 维护标记与互斥（原会话写者/交接/代次已删除） | 本文 §4.1、§4.2 | 跨轮基础项 |
| D16 | 同对象 WIP 收工/恢复限制 | 本文 §4.3、§4.4 | 跨轮基础项 |
| D17 | 项目配置类型/范围/缺省、自举骨架 | 本文 §8.1 | 跨轮基础项 |
| D18 | spec 预算键、计数范围、数值缺省及降级 | 本文 §8.1、§8.4 | 已交付（2026-11-29 人裁 B）：`wflib/spec.py::batch_load_with_budget` + `cli.py::_cmd_spec_batch`（`spec --files`）；多文件先减本批、余下索引/短提醒，单文件超预算整文件输出并标 `over_budget`，截断不记完整读取|
| D19 | 命令引导、installed/源码目标、坏配置独立恢复 | 本文 §8.2、§10.5 | 跨轮基础项 |
| D20 | Python 三级解析、缺系统 Python 的已有配置出口 | 本文 §8.2 | 跨轮基础项 |
| D21 | 执行器探测/确认、首次写入批准、项目标识匹配 | 本文 §3.4、§8.1、§8.2 | 跨轮基础项（**部分交付**；2026-11-06 人裁：集合语义负例已补 repro（`d21-executor-set-*`，见 pending-decisions.md 第 6 节），`repair` 重建标识与旧确认失效留第三轮）|
| D22 | 发行引用与本地清单解析 | 本文 §10.2 | 跨轮基础项（**安装侧**：发行根 `install.py` 自含解析 tag→commit→清单→资产并核 `rules_digest`，首轮交付）；该轮交付·第三轮（**运行期升级侧** `wflib/assets.py::parse_release` 仍为桩） |
| D23 | spec 三时点加载、策展/读取侧车、排序/预算 | 本文 §8.3、§8.4 | 跨轮基础项 |
| D24 | 本地 spec 全部变更、持久引用统计/治理 | 本文 §8.4、§8.5 | 跨轮基础项（spec 增删改拆合改名、策展、统计、周期触发）；**拒绝项 `.wf/out-of-scope/`、巡检的「需人工比对」清单/author 复核顺序，以及巡检报告的四类三态结论（passed/failed/unknown + 未覆盖对象）均已于 2026-11-12 交付**（前者经人裁 A 由第三轮提前到第二轮，见实现稿「第二轮与第三轮单列」表的轮次列） |
| D25 | 审查身份声明、报告核对及新鲜度 | 本文 §9.1、§9.2 | 跨轮基础项：首轮允许初始化/治理面任务，可能属复杂，故成对适配须首轮就绪 |
| D26 | 审查读取/外发范围、报告写权与导入 | 本文 §9.1、§9.2 | 跨轮基础项，与 D25 同批 |
| D27 | 维护回执单一（journal）与派生状态、未结回执保留 | 本文 §1.4、§4.5 | 跨轮基础项 |
| D28 | 预览指纹签发/校验 | 本文 §10.3 | 跨轮基础项；第三轮补全升级/purge 路径 |
| D29 | 固定原因码及输出三档 | 本文 §11.1 | 跨轮基础项 |
| D30 | 模板占位标记集 | 本文 §2.3、§10.2 | 跨轮基础项 |
| D31 | 审查适配副本投放、三方升级和卸载覆盖 | 本文 §9.1、§10.1、§10.4、§10.5 | 首轮投放为跨轮基础项；完整发行生命周期为第三轮交付 |
| D32 | 锁原语、落点与支持范围 | 本文 §4.1 | 跨轮基础项 |
| D33 | 资产类型/落点/所有者/升级卸载覆盖表 | 本文 §10.1 | 跨轮基础项；第三轮验收全部适用分支 |
| D34 | 最终门禁与正常/异常完成边界 | 本文 §9.3、§6.4 | 跨轮基础项 |
| D35 | 每条门禁到验收场景的映射 | 本文 §12.2、§12.3 | 跨轮基础项 |
| D36 | 每个固定 required 步骤的执行/检查面 | 本文 §11.2、§11.3 | 跨轮基础项，步骤随交付增加 |
| D37 | 最小安装/自检、完整安装/升级/退出 | 本文 §10 | 跨轮基础项（最小安装与自检：开发态 `wf-dev-deploy.py` + **发行入口 `install.py` 首装**）；该轮交付·第三轮（`upgrade --apply`、`uninstall --purge`、完整升级/卸载矩阵） |
| D38 | 机制/实现分工、使用速查与后续验证责任 | 本文 §0、§12.4 | 跨轮基础项；实现方案产出实际布局/命令和速查 |

首轮复杂审查按真实对象执行，D25 的提前交付选择来自初始化/治理面可能命中的既有判据；这不把所有任务预先判为复杂。若首轮实际范围只含已初始化项目的轻任务，可以在实现规划中明确缩小验收对象，但不能以审查未实现让复杂任务正常完成。

### 12.1.1 设计稿委托句反查表

设计稿正文散落的「由机制设计固定/确定/声明/交付」委托句按下表反查本稿落点；新增修订时按句对照，出现委托句无落点或落点失效即缺口。本表承接设计稿正文明文委托（含隐性委托中已落位的典型项），与上表 D 行并列、不互相替代；表外隐性委托以所属 schema 与算法的逐键定义为准。

| 设计稿委托句（章节） | 委托内容 | 本稿落点 |
|---|---|---|
| 设计稿 §1.6 执行器解析（最低小版本） | 脚本使用的最低 Python 小版本 | 本文 §1.1（3.11）与发行说明 |
| 设计稿 §8.2 判定物（预览指纹） | 指纹的生成/校验/绑定 | 本文 §10.3（预览摘要前 8 位、`--preview-digest`、终端输入 8 位指纹或交互输入 `y`、绑定预览摘要、重新预览失效） |
| 设计稿 §8.2 判定物（占位标记集） | 模板占位标记与使用位点 | 本文 §2.3、本文 §10.2（template_markers 的 formats/uses） |
| 设计稿 §8.2 判定物（归属判定） | 提交归属的判定编码 | 本文 §3.3（trailer/裁决/继承）、本文 §5.1（action 的归属核验） |
| 设计稿 §8.2 判定物（原因码） | 现行码义固定，经人裁的退役码移至作者侧历史 | 本文 §11.1 与处理器映射表 |
| 设计稿 §3 项目配置（未知键诊断） | 已退役的 `project_id` 按普通未知键保留、输出 warning、不消费 | 本文 §8.1（配置解释与未知键） |
| 设计稿 §3 项目配置（预算键/计数范围/数值缺省） | 具体键与缺省值 | 本文 §8.1（全键表）与发行骨架 |
| 设计稿 §4.4 项目写入权（维护标识派生） | 由维护操作标识与预览派生的具体编码 | 本文 §1.4（wf-maintenance-op-v1 公式） |
| 设计稿 §4.4 项目写入权（互斥支持范围） | 支持的系统与退化行为声明 | 本文 §1.1、§4.1（flock、Linux 本地 FS、未声明即不支持） |
| 设计稿 §5.2（任务 id 与 schema 编码） | 具体 id 与 schema 编码 | 本文 §1.1（Id）、本文 §1.3（任务记录表） |
| 设计稿 §5.7 定义校验通道（文件编码） | 定义文件编码（校验不写记录） | 本文 §1.4（定义文件与 legacy 记录说明；文件名/落点归本文 §10.1 实现方案） |
| 设计稿 §6.2 预算降级（计数范围） | 具体键和每次输出的计数范围 | 本文 §8.4（码点计数口径） |
| 设计稿 §7.2 发行身份（引用命名与清单路径） | 引用命名与清单路径 | 本文 §10.2（refs/tags/wf-v…、wf-release.json） |
| 设计稿 §8.1 交付清单（分轮标注） | 逐项机制设计编码 | 本文 §12.1 D01–D38 |


### 12.2 机制到设计稿场景的映射

场景名逐字引用设计稿 §8.2。G 编号只作为本文门禁/检查面定位，不是新的业务状态或第二原因码表。每行的正例与反例以设计稿相应行作为上位断言，本文给出其记录与算法落点；charter 人判项保持人审，不伪装脚本可判断意图。

| 门禁/检查面 | 本文落点 | 设计稿 §8.2 场景 |
|---|---|---|
| G01 目标、边界、演进与停止的人审 | 本文 §0、§12.1 | `扩展与取舍（charter T2、charter T5）`；`边界与边界外出口（charter T3）`；`减法与停止（charter T6）`；`使用负担与缺口（charter T5）`；`演进判断顺序（charter T5）`；`保留机制必答（charter T6）` |
| G02 效力、同批修订与闭环责任 | 本文 §0、§12.4 | `效力与冲突（charter T1）`；`修订同批义务（charter T7）`；`等效替换（charter T4）`；`闭环四条件（charter T4）` |
| G03 仓库/分支观察边界 | 本文 §3.1、§10.4 | `多分支与嵌套仓库（charter T3）`；`分支来源核对` |
| G04 用户定义结构与边界 | 本文 §7.1、§7.2 | `用户定义零框架改造`；`定义有界校验`；`定义与实例固定`；`工作流兼容与迁移` |
| G05 分时消费与展开 | 本文 §7.2、§7.3 | `单任务与多任务流程`；`定义校验与自举`；`验证分时解析`；`接续与任务归属`；`顺序依赖授权`；`人判与略过` |
| G06 实例终态与隔离 | 本文 §1.5、§7.4 | `实例正常与异常终态`；`规划实例直接终止`；`实例放弃与保留`；`终止中断与历史校验`；`实例与产物隔离`；`实例创建中断续做`；`实例历史诊断` |
| G07 显式对象与旧绑定 | 本文 §1.4、§2.1 | `显式对象选择`；`压缩与新会话`；`无会话身份依赖`；`会话实例标识`；`旧会话绑定不再读取` |
| G08 默认指针、交接与收工 | 本文 §4.1、§4.2、§4.3、§3.5 | `多会话并行写`（记录级串行，业务写入并行）；`释放与交接留痕`；`日常收工`；`诊断记录中断恢复`；`无 hook 强度`；`暂停插单恢复`；`保留 WIP 内容变化`；`实例恢复连带任务`；`无关外来改动与排除`；`框架自有改动归属`；`框架缺陷处置` |
| G09 维护组与持久化 | 本文 §1.4、§4.4、§4.5、§10 | `维护标记与回执`；`维护处置单一`；`安装不写 writer`；`未提交记录存在性` |
| G10 恢复与锚点 | 本文 §5、§10.5 | `普通任务持久恢复`；`任务创建中断续做`；`历史锚点不可达`；`数据与恢复`；`受控修复` |
| G11 规划、自举与 Git 就绪 | 本文 §2.3、§3.4、§10.4 | `入口与基线子路由`；`规划授权`；`初始化自举`；`Git 就绪`；`执行器首次写入`；`plan-q 编号唯一` |
| G12 范围与检查有效性 | 本文 §2.3、§3.3、§3.5、§4.4 | `机读触碰面`；`归档提交面`；`归档确认与内容一致`；`同路径交替`；`指纹内容源`；`最终知识变更` |
| G13 共存与启动互斥 | 本文 §2.1、§3.3、§10.5 | `共存与重装`；`Trellis 只读线索`；`紧急变更边界` |
| G14 依赖和异常退出 | 本文 §6 | `返工接续`；`异常归档边界`；`放弃改动处置`；`复盘触发（2026-12-10 收敛）` |
| G15 本地知识与真实复用 | 本文 §8.3、§8.4、§8.5、§9.3 | `extracted 生命周期`；`spec 正向积累`；`spec 跨任务复用`；`知识删除与依赖解除`；`策展引用统计`；`规则周期提示`；`spec 策展与哈希`；`无 MCP 全流程` |
| G16 配置、升级与发行 | 本文 §8.1、§10.2、§10.4 | `升级三方判断`；`流程与配置`；`发行身份` |
| G17 执行器、身份与引导 | 本文 §8.1、§8.2、§5.4 | `Python 执行器`；`本地命令引导`；`执行器配置可信` |
| G18 预算与固定执行面 | 本文 §8.4、§11 | `spec 预算`；`固定流转程序化`；`判定物与原因码` |
| G19 审查身份、人数及适配 | 本文 §9、§10.1 | `审查与正常完成（charter T4）`；`审查 CLI 身份确认`；`审查适配副本`；`审查通过后采纳建议`；`采纳与复检绑定` |
| G20 审查读取、外发、写权及锚点 | 本文 §9.1、§9.2 | `审查材料外发`；`审查读取范围`；`审查报告写权`；`审查回执锚定`；`材料重出与判定新鲜度`；`C3 未判定档出口`；`旧协议明确拒绝`；`assertion_ref 一致`；`直批通道清零`；`用法码`；`知识草稿形状` |
| G21 资产与锁生命周期 | 本文 §4.1、§10 | `资产落点`；`互斥与锁生命周期`；`锁生命周期`；`锁文件归属` |
| G22 复杂度与 TDD | 本文 §1.3、§2.3、§3.4、§8.1、§9.3 | `复杂度分级一致性`；`TDD 开关` |

### 12.3 需人裁决档与恢复窗口

本表反向覆盖设计稿 §8.2 三档场景；实际输出包含待决事实与出口，不能只给 generic needs_decision。

| 上位三档场景 | 相关门禁 | 待决事实/出口在本文的落点 |
|---|---|---|
| `设计稿与 charter 冲突` | G02 | 本文 §0：列两侧条款与输入版本，人裁后同步 |
| `需求是否属边界外` | G01 | 本文 §0：交 charter T3 判定，不在机制层开新通道 |
| `承诺或证据是否成立` | G01 | 本文 §12.4：按上位证据和观察判断，不以实现估算替代 |
| `删除会破坏什么承诺` | G01、G15 | 本文 §8.4：指出现存引用/承诺，保留或人判去留 |
| `语义分叉识别` | G18 | 本文 §11.3：结构算法与人判面分开，未定前不自动执行 |
| `分支来源未确认` | G03 | 本文 §10.4：具体分支与当前缺失路径，去原分支或确认新安装 |
| `历史锚点或维护事实待核对` | G08、G10 | 本文 §4.1、§5.4：核原文/Git/维护标记线索，不抢占 |
| `WIP 去向或维护范围未明` | G08、G09、G14 | 本文 §4.3、§4.5、§6.4：保留现状，待实际处置而非仅人选项 |
| `glob 命中但范围语义存疑` | G12 | 本文 §3.1、§3.3：核归属和意图，确认原范围或回 Plan |
| `审查不可用` | G19 | 本文 §9.2、§11.1：核缺哪一 CLI 和实际分级；无豁免仍复杂则暂停/异常退出，人签豁免后按已豁免收尾 |
| `知识准入冲突` | G15 | 本文 §8.3、§8.4：核真实依据与重复/冲突，人裁合并/拒绝/另立 |
| `工作流动作/验证语义存疑` | G04、G05 | 本文 §7.2、§7.3：核来源/范围/恢复事实，澄清或回 Plan |
| `审查覆盖缺口` | G19、G20 | 本文 §9.2：未覆盖轴只作事实投影，不设人签缺口门禁；可按最小复核判定，补齐/重发只作可选改进 |

三个运行夹具分别为 F0（空目录、无 Git/基线）、F1（有代码与本地测试、无流程/基线）、F2（有其他流程与普通外部提交）。F2 的其他流程资产保持不变；Trellis 只读线索另作只读事实断言（只投影 `facts.trellis` 的 `present`/`artifacts`/`clues`，不迁移、不清理、不阻断普通任务）。每个夹具各跑普通正常闭环与必要拒绝，另用下表的初态/触发/输出区分特有边界。下列全为待实现运行的断言，不记为已运行。

| 夹具/窗口 | 初始事实与触发 | 预期输出与恢复 |
|---|---|---|
| F0 自举 | 无 HEAD/基线，安装后直接请求开工 | 缺 Git/批准时 blocked；授权建立 HEAD、批准初始化后可开工；后续命令待建立不阻止规划 |
| F1 接入 | 无 wf 基线，人调用 bootstrap，代码萃取 spec | extracted 而非伪核实日期；必要检查实际通过后人 finish；缺命令报告缺失 |
| F2 共存 | 其他流程提交无交集，wf 恢复；再制造相关路径变化 | 无交集可继续，相关变化失效并重检；不追认所有外部提交 |
| F2 Trellis 只读线索 | `.trellis/`、平台残留与历史提及只作 `status` 只读线索（`present`/`artifacts`/`clues`）；`install` 不打印线索 | 任何入口不因 Trellis 残留阻断普通任务；`repair`/`uninstall` 可达；不迁移/不清理/不自动删除或改写 Trellis 文件、不新建 Trellis 任务 |
| 交接中断 | 旧会话保存进度后中断 | 新会话按任务记录核对后直接带 `--task` 接续；无 key/两段式协议与中间态 |
| WIP 保留 | A 暂停保留未提交业务；B 请求处理另一对象；另构造 A 自身重入 | 跨对象 WIP 不再阻断（该变体已撤销）；A 同对象核指纹后恢复，启动第⑩项只报告保留事实、不因登记组存在而阻断；归档/维护门禁面报 `WF_WIP_UNRESOLVED`（两码分工，不互换，2026-11-28 人裁） |
| 维护无提交许可 | upgrade 完整应用并有回执；依次执行：不重叠任务开工并归档 → 重叠任务尝试 → 人明确处置维护组 | 维护释放、保留独立待提交组；不重叠任务可开工并完成且不带入维护组；重叠任务被 `WF_WIP_UNRESOLVED` 挡；处置后维护组解除、恢复推进；回执内容对应的路径组未经维护提交许可不能被捎带 |
| 目标碰撞 | 归档目的地已有不匹配对象 | 第一次状态写前拒绝；原任务状态/位置不变 |
| 落盘后游标未写 | 目标是同 action 后像，next_step 落后 | 只补后置和游标；不重复创建 R/实例任务 |
| 归档提交后崩溃 | persist_pending 已入 HEAD，进程未输出成功；随后同一实例文件被另一合法动作推进改写 | 以该归档动作的 `head_before` 为下界、登记结构含终态＋目录移动＋路径组做可达提交查证；后续同组推进不倒算为未持久化；启动只读核为已完成，不重复归档、不重复提交自身“成功”字段 |
| 实例规划直接停止 | 无任务或只有未开工任务，人终止 | 未生成记未执行；已生成逐项放弃/保留，无需 Check pass |
| 旧检查读取 | Check pass 后在同一批准范围内修改交付，再读取旧 check；另构造记录语法损坏 | 前者判 `WF_CHECK_STALE` 并重检/重审，不判 `WF_RECORD_INVALID`、不要求 repair，旧记录原样留在 check_history；后者才按 `WF_RECORD_INVALID`（语法/必需字段不可解析） |
| spec 后变更 | Check pass 后 spec 内容或路径变化 | 当前 anchor 不同，旧 pass 不用于 Finish；重读/重检 |
| 坏执行器/维护事实 | 项目解释器失效、维护记录原文损坏，人卸载 | 独立脚本用可用解释器及最小锁，人确认无其他维护进程后仅退出；不伪造可继续记录 |
| purge 删除尾窗 | 数据已删但还持锁，另一安装进程启动 | 同一锁阻止并发；卸载释放后新安装才可自举，锁路径不删除 |
| debug 失败计数合并 | 2026-12-21 已退役：重复失败计数与阈值提醒不再产出 facts/配置消费 | AI 直接看失败轨迹判断是否重复试同一假设；`task-retrospect` 仍可选 |
| 单 Check 内多次重试 | 同一 verification 在一次 Check 内重试多次后 passed | check_history 中该 Check 只有一条 passed 最终结果、不产生 failed 条目；机械检测不计该重试形态，重试期间的真实失败由 Execute 期声明兜底承载（本文 §3.5、§1.3） |
| 机械修订不重复批准 | 任务已批准开工后，PRD 只修排版/措辞并登记 equivalences（每条衔接有 Decision），随后 Check/Finish | 等价链核对通过：check_anchor 的 plan_version/acceptance_digest 与内容类回执 P 的 plan_version 均经链归一不变（occurrence 不变、原 completed 回执可查得），旧 Check pass 与 task.plan-approved/work-satisfied/knowledge-disposed 的 completed 回执不失效、无重复人批准；改验收口径或范围时链断开 → P/occurrence 变化、回 Plan 重批（对齐设计稿 §4.2“只修排版……不重复问人”） |
| 规则类失配与内容类稳定 | 指导文档（workflow/skill）错字修正后既有任务恢复推进；运行时代码/协议/规则数据变化 | 指导文档字节变化不改变 `judgment_digest`/effective_rule_version，旧 Check/规则类回执保持有效；判定面规则变化使规则类回执（check-passed/tdd-verified/review-passed）因 effective_rule_version 失配须重核；内容类回执（plan-approved/spec-loaded/work-satisfied/knowledge-disposed/retrospective-done）不因判定面规则字节变化失配、不重复人批准或重读未变 spec |
| 启动校验顺序与首报项 | 构造同时含身份冲突与记录不可解析的故障态，分别经启动与开工入口进入 | 两个入口首报项一致（先身份/绑定类、后记录类——启动序列①-④为身份/绑定/写权、⑤起为记录类）；启动十步按固定顺序执行，③多候选只作 facts（不再报 WF_RECORD_INVALID），⑩按请求对象/范围判定：与请求重叠的未处置组报 WF_WIP_UNRESOLVED、不重叠的维护组单列保留不阻断、去向未明报 WF_WORKSPACE_UNRESOLVED（档位由码表派生）；活动记录不可读时③报 WF_HISTORY_UNRESOLVED（未知态）并先列该事实 |
| 缺项分派与未知优先 | 构造 archive 提交后的三种失败事实（未授权/提交失败/WIP 未处置）、work-satisfied 的必需用户动作未答、批准与版本不符，及活动记录不可读的启动态 | archive 后置核验按原因事实选码：未授权 → WF_COMMIT_NOT_AUTHORIZED、提交失败 → WF_PERSISTENCE_FAILED、WIP 未处置 → WF_WIP_UNRESOLVED、必需动作未完成 → WF_ACTION_INCOMPLETE、批准失配 → WF_APPROVAL_MISSING（各码档位与本文 §11.1 码表一致，出口按码分派不混淆）；记录不可读 → 未知态 WF_HISTORY_UNRESOLVED、先列事实，可确证损坏并用 WF_RECORD_INVALID，不据未知出放行/阻断 |
| 治理面机读块 | 基线含 `<!-- wf-governance:v1 -->` 块与两条 paths；构造四种 PRD：条目落在治理面条目之下、与治理面可证不相交、仅用更宽 glob 覆盖、块缺失 | 落在之下 → 条件① true（fact 记 witnessed 或 prefix-unexcluded）且声明判定通过；可证不相交 → 条件① false（fact 记 disjoint）且声明判定不触发；仅宽 glob 覆盖 → 条件① true 但声明判定在 Check 期与门禁 1 同一判定下阻断并交人裁决（`WF_SCOPE_UNRESOLVED`），补出可证包含的条目后通过；块缺失 → ① unknown 按 complex 提出，Check 期声明判定 `WF_SEMANTIC_DECISION` 待核、不判 pass，门禁 1 同样阻断 |
| 治理面声明混合条目 | PRD 的 touch_paths 同时列具体文件与宽 glob（`src/api/types.ts` + `src/**`），执行中实际改了同目录另一文件 `src/api/contract.ts` | 声明判定要求存在「匹配该路径且可证 ⊆ 治理面条目」的条目：具体文件不匹配、宽 glob 不可证包含 → Check 期即阻断并交人裁决（`WF_SCOPE_UNRESOLVED`），不再进入验证与审查；补 `src/api/contract.ts` 后通过 |
| Check 期越界 | 任务已开工；交付中一个已提交路径不在批准触碰面内，另有未提交路径属其他任务 | 范围核对分别输出 `WF_SCOPE_VIOLATION`（本任务越界）与 `WF_WORKSPACE_UNRESOLVED`（他人未提交），不执行验证、不产生 pass、不发起审查；回 Plan 扩范围并重批后重跑 |
| 检查指纹双摘要 | 同一任务先后两次 Check，第二次多交付一个已批准 glob 内的文件 | `touch_paths_digest` 不变（批准面未变），`paths_digest` 与 `content_digest` 改变；旧 Check 失效、旧审查报告锚点失配；check 记录可单列显示两个指纹 |
| 审查链路端到端 | 复杂任务 Check pass 后：两份审查报告产出至项目树外（建议不同 agent/CLI）→ 导入 → 判定 pass → finish；随后改一个交付文件；另构造 reviewer 材料不足 | 首次全链路可完成且报告锚点核对通过；改交付后旧报告 anchor 失配、须重审；材料不足时 reviewer 停止并回报，主会话不得据此 pass；缺 CLI 只记环境不足 |

夹具与设计稿场景的绑定固定如下；通用场景仍可在三个夹具重复运行，绑定只指定必须出现的专属覆盖，避免实现阶段把同一套样本复制三遍而漏掉存量/共存边界：

| 夹具 | 必须覆盖的设计稿 §8.2 场景 | 额外要求 |
|---|---|---|
| F0 全新项目 | `定义校验与自举`、`验证分时解析`、`初始化自举`、`Git 就绪` | 从无 HEAD/基线开始；验证“未来建立的命令”不阻止规划，但消费前必须真实就绪；无 MCP 全流程至少跑一次 |
| F1 存量无流程 | `extracted 生命周期`、`无 MCP 全流程` | 先 bootstrap 再进入普通任务；初始代码/测试/文档作为本地证据，extracted 不得伪造日期；spec 新增/更新/拆分/合并/改名/删除及 index/metadata 同步至少各有一次正反断言 |
| F2 存量有其他流程 | `共存与重装` | 保留其他流程资产和无交集外部提交；另跑 Trellis 只读线索夹具（`.trellis/` 与活跃 Trellis 集成只作 `status` 线索，不迁移、不清理、不阻断；普通任务、Check/归档与日常写入不因 Trellis 残留阻断；install 不打印迁移线索、repair/uninstall 可达；历史提及不阻断）、卸载期提交以及相关路径外部变更 |

三夹具都必须覆盖普通正常闭环、至少一条范围/授权拒绝和一次暂停/接续；实现阶段把每个场景记录为 F0/F1/F2、入口、初态、输出和实际结果。缺少夹具专属场景的正反样本时，该夹具不算完成，即使另外两个夹具通过。

实现夹具必须覆盖每个 action 步骤前/后中断、读回不明、提交失败和真实目标碰撞。单进程模拟不证明跨进程互斥；本文文本推演不证明宿主新会话身份或人判真实性。全部适用场景、三夹具与独立复核完成后才可声明实现可用。

### 12.4 后续交付与本稿收口

实现方案以本文编码为输入，给出文件布局、实际脚本/子命令参数、版本化发行物、自有审查适配和单页使用速查；速查消费设计稿 §8.1，不复制另一套规则。实现方案本体见 [wf 独立框架实现方案](./wf-framework-implementation.md)（本文委托的文件布局、命令面与发行物落点由该文档承载）。实现阶段还须验证 Python 最低版本、支持文件系统、锁中断/恢复、host 身份持久性、可发现入口及成对审查协议。未核实能力明确报告，不从本稿的字段可解析推出可用。

**实现阶段的最小验证顺序与回修判据**：下列五项按顺序先跑通组合（与设计稿 §8.2 的分轮验收并列，不改变轮次划分），不以单条规则可读替代实际运行；每项失败的归因固定为「实现缺陷 → 修实现；实现正确但事实不足以判定 → 才回修本稿」。

1. **多聊天并行对象选择**（本文 §1.4）：同一对象两个聊天分别带 `--task` 推进、压缩后继续、另一聊天接续。失败先判对象显式传递；对象 id 丢失时 `status` 列活动任务，不猜默认指针。
2. **恢复协议跨记录组合**（本文 §5）：用独立进程重入验证，不以构造一份最终 JSON 自证。必须覆盖「归档提交成功但进程未报告 → 同一实例文件随后被合法推进 → 原归档仍被识别为已完成」；只有现有事实不足以区分「未执行」与「已执行」时才回修恢复机制。
3. **维护组与后续任务共存**（本文 §4.5）：按连续场景验证——维护未提交 → 不重叠任务开工并归档 → 重叠任务被挡 → 人明确处置维护组 → 恢复推进；失败先查字段隔离实现，不新增维护账本。
4. **复杂任务审查链路**（本文 §9、本文 §12.1 的 D25）：先跑通「有效 Check → 两份审查报告（建议不同 agent/CLI）→ 项目树外报告 → 主会话导入 → 判定 → finish」，再修改一个交付文件确认旧报告失效；并验证 reviewer 在材料不足时停止回报而非 pass。缺 CLI 只证明该环境不满足条件，不降审查要求；材料在既定读取边界内仍无法覆盖固定检查面时，才形成机制回修依据。
5. **调试与复盘**（本文 §1.3、本文 §8.1、本文 §11.2）：重复失败计数/阈值提醒机制已于 2026-12-21 退役；AI 直接看失败轨迹判断是否重复试同一假设，需要时使用 `task-retrospect`；保留返工的复盘承诺。

设计稿 §8.2 的真实使用观察记录由当前任务/实例的交接、审查声明和本地观察承载：样本版本/环境、对象类型、确认/调用/加载次数、耗时、维护恢复结果、CLI 可用或不足、身份不可用、关闭未收工、连续短对象换会话成本。汇总可重建自原记录，不增跨项目采集或常驻观察器。未运行/放弃必须给原因分类和依据；缺样本为未知，不计零。只有符合 charter T5 的实际场景放弃证据才支持候选重议；操作成本不撤回 charter T4 承诺。debug 失败计数合并（本文 §1.3、本文 §8.1 的合并与判重口径）的触发频率、判重成本与误判情况列为 dogfood 首要观察项；是否收敛按 charter T6 判断，本稿不预判。

本稿验收分两轴：上位承接/内部语义轴检查定义、写者、消费、前后置与恢复出口；机械轴检查引用、schema 示例、执行面及场景映射。作者自检与独立会话复审分开记录；未参与编写的会话须绑定本稿内容版本、声明覆盖轴与未覆盖项，人工确认后才称机制设计定稿。设计阶段不以未运行的框架夹具阻止交付待审稿，也不以文本通过宣称框架已实现。
