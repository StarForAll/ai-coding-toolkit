# 设计与判定台账

## 1. 判定口径

每条指控按四档判定，并要求一条能独立复核的源码/文件事实：

- **成立**：当前源树上仍存在该行为或文本缺陷。
- **不成立**：指控与当前实现/设计不符，或把已声明的边界当缺陷。
- **已被前轮修好**：旧版本存在、当前已交付；引用实现位置。
- **需人裁决**：涉及已由人裁定的政策口径，本轮不得自行改动。

批注沿用仓库既有惯例：`[旧问题]` 表示实测日志里的失败在当前版本已不适用。

## 2. a 报告逐项

| 项 | 判定 | 决定证据 |
|---|---|---|
| a1 治理面命中即复杂、审查链过重 | **需人裁决（不改）** | 设计稿 §4.3：治理面命中即复杂是「有意的强约束」，并已给出三处泄压（治理面旋钮、机械修订等价链、单 reviewer 人签）；2026-11-29 人裁「接受该设计张力」。a 的方案（由 AI 判断是否发生实质治理变化）等于把分级交回模型，改变承诺强度 |
| a2 每任务都要人批准规划 + 人调 finish | **需人裁决（不改）** | 设计稿 §4.2 规划批准「只对当前任务与当前版本有效」、charter 把承诺边界交人。实测里的摩擦不是批准动作本身，而是 `task-approve` 的机检失败（见 §4 N3）；修法是把机检前移（`--draft`），不是取消批准 |
| a3 会话绑定/任务切换成本高 | **成立为观察项（不实施）** | 实测每换对象 = `enable` + `task-new` + 上下文重载；这是设计稿 §1.3 的固定绑定。可量化输入（轮换次数、间隔）当前无可重建记录；设计稿 §8.3 已有候选行与重议条件。本轮只记录，不新增状态 |
| a4 运行指引上下文负担 | **部分成立** | `wf-continue` 路由表单元格最长 1506 字符；`wf-start` 重复了 `wf-bootstrap` 的执行器顺序论述。修法：结构拆分 + 删除重复，不加路由层 |

## 3. b 报告逐项

| 项 | 判定 | 决定证据 |
|---|---|---|
| §1.1 行 46 判据段是「修订史」，违反自身写作规则 | **成立** | 该段单行约 1800 字符、7 处日期批注、括号嵌套；维护协议自己要求「历史修订理由写任务记录与 Git，不堆入产品规则」 |
| §1.1 行 50 人签清单可读性 | **部分成立** | 单行 2332 字符。但其**实质**缺陷不是排版，是「封闭清单」的封闭性不完整（见 §5） |
| B-II.1/B-IV.1 使用成本观测没有采集机制 | **不成立** | 设计稿 §8.2 明写「样本取自本任务审查声明、验证/交接及本地观察」——义务的承担者是任务记录与人的观察，不是仪表盘。要做统计需要新增可重建输入（轮换事件与时间），当前记录里没有；这违反「可计算只是资格，还须有消费点」 |
| B-II.2/B-IV.2 judgments kind 无全集登记位 | **部分成立** | `wflib/judgments.py::KINDS` 是唯一元组，`wf help judgments` 已逐值列出——「全集不可发现」不成立。真实缺陷是 help 里的取值域是**手写副本**，与登记表可漂移；修法：由 `KINDS` 生成帮助文本 |
| B-II.3 c 档复发性噪音计数 | **不成立** | 没有可重建的计数输入（每次 Check 只报本次分类结果）；要做就要新增运行态计数，而设计稿 §4.2 明确不建项目级忽略清单。现有出口已写两条合法路线（写 `.gitignore` + `authorize record`，或逐次排除） |
| B-II.4 `verification_timeout_seconds=0` 持锁提示 | **不成立** | 已声明边界（thresholds 自身写明）；等锁超时已输出持锁者与检查点。加「持锁 N 分钟」提示需要时钟状态，属新状态无消费者 |
| B-II.5 `baseline-apply` 写键后缺 confirm-executor 提示 | **不成立** | `.wf/bin/wf.py` 在确认元组失配时已输出 `人执行：<python> .wf/bin/wf.py confirm-executor --scope <scope>` 及 candidate/scope/config_value 事实。再加回执提示是第二处表述 |
| B-III.1 换任务必须换会话身份 | 同 a3：**观察项** | — |
| B-III.2 `stop` 单选 | **需人裁决（不改）** | 设计稿 §4.4：2026-11-30 人裁「维持单选边界」，要混合先改 wip schema |
| B-III.3 handover stale warning 是身份口子 | **不成立** | 64 位十六进制 key 的转抄错误无法「恰好命中」另一会话；错 key 的可恢复路径是接收前 `cancel`/重发 `begin`、接收后 `repair`，均已登记。改成硬拒会挡住显式信封接收方（本来就无附件） |
| B-III.4 `wf-continue` 路由单元格膨胀 | **成立（结构）** | 最长 1506 字符的单元格把「读哪几个事实、走哪个出口」压成一段；拆成表内一行指针 + 表下小节 |
| B-III.5 `python_executable` 顺序陷阱 | **部分成立** | 失败本身自述（同上 B-II.5）；缺陷在 `wf-start` 把 `wf-bootstrap` 的完整顺序又抄了一遍且表述绕，违反「论述不跨文件复制」。修法：只留一句判断 + 指针 |
| B-IV.3 「收敛版边界」不可判定 | **不成立（观察）** | 它是写作约束、由复审把守，不是门禁；量化会新增一条无失败证据的 lint |
| B-IV.4 试点抽样放在 required 章节内 | **成立** | `task-flow.md` 的 `[pilot · 可选 · 不阻断]` 位于「一、任务级 required 步骤」中，会诱导按 required/once/repeatable 扫描的读者误读为门禁 |
| B-IV.6 批准后审查环境变差缺路由 | **不成立** | `plan.review_environment` 缺失=warning；真实不可用走 `review-decide --unavailable` + §6.5 的暂停/异常归档/重判轻量三条出口，`review-flow.md` 与 `wf-repair-loop` 都已承载 |

## 4. 本轮自行发现（来自实测会话，逐条对当前源码复核）

| # | 事实 | 当前状态 | 处置 |
|---|---|---|---|
| N1 | 会话 4 的 PRD 把 `.wf/lib/wflib/cli.py`、`.wf/lib/wflib/check.py`、`.wf/workflows/review-flow.md` 写进 `touch_paths`，AI 直接修改安装副本；随后 `task-check` 的交付集合按 vendor 排除这些文件（K5），它们既不进检查也不进提交，但每次改动让 `control_plane_digest` 变化、Check 反复失效，触发多轮 `task-replan` | 源码无批准期拦截：`paths.touch_path_errors()` 只核 glob 合法性与仓库边界 | **成立，但机制化推迟**：试做了「批准/草稿/开工拒绝框架资产」的判定后回退——`full/r54_tests.py` 用 `.wf/lib/wflib/gates.py` 作契约面的代理，且 `candidate-audit.json` 绑定其脚本字节；改夹具必须与候选审计同批（无候选/无 tag 时手改审计等于伪造证据）。本轮只加指引（`wf-continue` 的 vendor 段），机制化登记为下一轮与 r54 夹具同批的候选 |
| N2 | 旧会话里 `wf.py --help` 返回 `WF_PATH_INVALID` | 已在 `cli.dispatch` 把 `--help/-h` 别名到 `help` | `[旧问题]` 不重开 |
| N3 | 旧会话里 `task-approve` 连续失败 5 次（`WF_GENERATION_STALE` ×2、`WF_TEMPLATE_INCOMPLETE`、`WF_APPROVAL_MISSING`、`WF_SEMANTIC_DECISION`） | generation 已由运行态自动携带；模板/占位/机读块问题 `--draft` 可一次性预检 | 指引补一条：请人批准前先跑 `task-approve --draft` 并消掉全部机检问题 |
| N4 | `task-rework`、`review-restart`、`review-reauthorize` 在旧会话里分别报 `WF_CAPABILITY_UNAVAILABLE`/不存在 | `task-rework` 已交付；`review-restart`/`review-reauthorize` 已从命令面移除，重开轮次走 `review-launch` | `[旧问题]` |
| N5 | 旧会话频繁 `WF_IDENTITY_UNRESOLVED`（heredoc/不同进程链）与 `WF_EXECUTOR_UNCONFIRMED` | 宿主会话标识适配层（codex hook）与执行器确认记录已交付；失败自述出口 | `[旧问题]`，仅登记宿主能力边界 |

## 5. §1.1 AI 指导要点的准确性结论

| 要点 | 结论 | 依据 |
|---|---|---|
| 主动触发 | 准确 | 机制只核 activation 成立，不冒充人身份 |
| 强度如实声明 | 准确 | 自报字段只核名称/文件名/差异；客观事实才直接核 |
| 默认规则 + 正面授权 | 准确且最关键 | 「批准前的调查与可逆准备属自决面」把动作分界落在受控写入，而非「是否已批准」 |
| 指令分工 | 准确 | help 是用法权威面，skill 只带到该步消费者需要的程度 |
| 指引就地、不成层 | 判据准确，文本自身不合格 | 判据（资格→后置条件→门禁；可计算≠同一结论；指引写到收敛动作）成立；段落本身成了修订史 |
| 人签封闭清单 | **不完整** | 清单自称「封闭」，但 `task-check` 的外来改动排除、`prefs set`、实例暂停的 `keep`、`sampling confirm` 都要求 `source=human` 而未列。修法：加一句把边界系到机制判据（凡命令契约要求 `source=human:<来源>` 的输入都属人签面），不再逐项追加 |
| 读法标注 | 准确 | 四段机制契约与 AI 使用要点已分开标注 |

## 6. 改动清单与取舍

1. **设计稿 §1.1**：把行 46 拆成「判据（5 句）+ 两条护栏 + 已登记例外（列表）+ 反例（一句）」，修订日期批注压缩到定义处；
   给行 50 加封闭句。不删任何规范句，不做整章搬迁（会牵动 § 粒度索引）。
2. **`task-flow.md`**：`试点期抽样` 移出 required 章节，单列「三、试点期自验证（非门禁）」。
3. **`wf-start`**：删掉重复的 `python_executable` 顺序论述，保留一句判断 + 指向 `wf-bootstrap`/`session-flow`。
4. **`wf-continue`**：把 1506 字符的 `WF_WORKSPACE_UNRESOLVED` 单元格拆成表内一行 + 表下小节；批准行补 `--draft` 先行。
5. ~~机制（新）：`paths.framework_asset_touch_errors()` + `tasks._deliverable_touch_paths()`~~ **已回退**（理由见 §4 N1）：
   试做的判定在 `full/r54_tests.py` 与候选审计的耦合下无法同批收口；本轮改为在 `wf-continue` 的 vendor 段写清
   「框架资产不进 `touch_paths`」的判断与后果，机制化转入下一轮候选。原计划保留在下文以记录取舍：
   `paths.framework_asset_touch_errors()`（纯判定，唯一实现）+ `tasks._deliverable_touch_paths()`（载入 `protocol.project_data()` 与调用）；
   批准、草稿、开工三处消费；新原因码 `WF_ASSET_NOT_DELIVERABLE`（blocked）。
   - 判定：模式的字面前缀落在 `.wf/` 且不在 `protocol/project_data.json` 声明的项目数据内 → 拒绝。
   - 边界：纯通配起始（如 `**/*.md`）不在此判定内，仍由 Check 的交付集合排除 vendor；此边界写入机制稿。
6. **机制（小）**：`wf help judgments` 的 `kind` 取值域由 `judgments.KINDS` 生成，消除手写副本。

**取舍说明**：N1 的机制化本身是对的（批准期拒绝比 Check 告警更早），但当前仓库的夹具/审计耦合让它无法在本轮做完整：
`r54` 的脚本字节绑定候选审计，改夹具会让 T0 在没有候选/tag 的情况下直接红，而手改审计记录等于伪造证据。
按「不引入新问题」优先，本轮把可做的部分（判断与后果写在使用点）落地，机制化留给下一轮与夹具同批。

## 7. 风险与回退

- 文本改动可能牵动索引：以 `validate-wf-design.py` 为准，逐项回写索引的语义消费列。
- `WF_ASSET_NOT_DELIVERABLE` 可能误伤 `.wf/**` 项目数据声明：用例必须覆盖 `.wf/spec/**`、`.wf/baseline.md`、
  `.wf/project-config.json`、`.wf/tasks/**` 四个放行面，以及 `.wf/**`、`.wf/lib/wflib/new.py` 两个拒绝面。
- 不重建 `wf-release/`：发行树由人在发版时重建；本轮只在源树交付。

## 8. 第三轮：用户裁定的三条（2026-12-02）

| 项 | 用户裁定 | 落地 |
|---|---|---|
| F1 规划批准的机检往返 | 同意 | `task-approve --draft` 的失败现在带 `facts.repairs`：逐项 `{where, got, expect, fix}`（模板字段/plan 指针的可取值已解析）；`next` 直接点名 `repairs[0]`。同时把此前的 `facts["next_"]` 误置改为构造参数 `next_`（`next` 字段终于有值）。断言：`test_approve_draft_facts::test_draft_repairs_are_per_field` |
| F2 外来未提交路径 | 无关的直接忽略，只有人工要求才处理 | c 档不再阻断开工/Check：`task-start`/`task-check` 只报 `ignored_foreign`（check 另存 `scope_check.ignored_foreign`），不进交付/指纹/材料/提交；排除声明保留为"人明确要求处置"的通道。**执行期间新出现的路径**仍由 Check 分前/后扫描判 `WF_CHECK_STALE`（R21 不退化）。写权前置的"其他对象 WIP"按窄口径保留阻断（那是已知在途对象，不是无关外来路径） |
| F3 复杂任务审查成本 | 不改 | 无改动 |

**F2 的边界（写进设计稿 §4.2 / 机制稿 §3.5）**：忽略只针对"与批准触碰面不相交、且范围核对时已存在"的路径；同一路径若在任务执行期间出现，仍判对象变化；`stop --keep/--commit` 的归属门禁不变（c/d 仍不能借提交入库）。

**验证影响**：`full/repro/task-start-surface.py` 与 `full/repro/check-exclusion-persists.py` 已按新口径改写（前者断言 `ignored_foreign`，后者先断言"无声明也通过"、再断言"人要求时排除声明落盘"）；`test_workspace_exclusion` 的阻断断言改为分类/交付面断言。两个 repro 的 red 注入改为"把 ignored_foreign 置空"，注入点可达。

## 9. 最终验证（2026-12-02，全权限会话）

- `run_all.sh --full --repro green`：**163 单元全过**（59 套件 + 5 流程/extra + 99 repro），`fail=0 bad=0`，
  `GATE-OK`（run_id 1796179358769-4097768-d392264b8ab5）。两条改写的 repro（`task-start-surface`、
  `check-exclusion-persists`）与受 F2 影响的 `snapshot-empty-check` 均 green 通过；后者另在 red 面验证
  （注入"空面回退 plan" → 断言变红）。
- 全量单元层（T0）：2572 例，仅 4 条环境/存量失败（`test_python_runtime_identity` 存量红 + 三条
  session 锚点测试在无 session leader 的 shell 下失败；`setsid --wait` 复跑全过）。
- `validate-wf-design.py` / `validate-skills.sh` / `check-doc-refs.py`：全绿。

## 10. 第二轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| a1 / b-P1：面外未提交路径"无关"未核实，漏交付/按时机阻断 | **成立（最重）** | 用开工快照机械分面：路径在 `preexisting_uncommitted` 且内容与 `preexisting_digests` 一致 → `ignored_foreign`（忽略）；路径不在、或内容已变 → `new_since_start`，Check 以 `WF_WORKSPACE_UNRESOLVED` 停下并报 `unattributed_new`，出口扩面/排除。旧记录缺字段 fail-closed。开工回显也分列 `ignored_foreign`/`unattributed_new`。机制稿登记两个字段（写者/消费者/失败出口） |
| a2：验证运行复用可能让当前会失败的必需检查通过 | **成立** | 删除跨调用复用（`_reusable_run`/`_copy_reused_log` 一并删除，含不可达 return）；Check 一律现场重跑，`--run-verification` 只作红证据/取证。机制稿 §3.5/§1.3、代码注释同批更新；单元测试改为断言"匹配的旧运行也不替代执行" |
| a3：保留草稿仍挡新任务入口，文案说不会 | **成立（文案）** | 保留写权守卫（记录在案的保留 WIP 不是"无关外来路径"）；改 `wf-start` 与设计稿 §5.7：保留草稿占写权前置，处置前不能切换对象 |
| a4：草稿修复清单把实例任务引向重做 prepare | **成立** | `facts.repairs` 按 `definition_owned` 分档：定义持有 → 改定义+重建实例；PRD 持有 → 只改 PRD、保留实例。测试断言两条文案 |
| a5：外部提交命中路径即强制人签"已核对无影响" | **需人裁，不改** | 这是 2026-12-01 登记的人签项；放宽等于改承诺。待你裁决是否允许 AI 在可核对影响时记 `已核对无影响`（附 diff/针对性验证证据） |
| b-P2：排除声明失去消费点仍收人签 | **成立（随 a1 解决）** | `new_since_start` 的"别人的活"出口重新消费排除声明；开工前已存在的路径用它只作处置留痕。机制保留，设计稿/机制稿写清两种效果 |
| b-P3：`wf-continue` 小节"两种事实面"却列四条、c 档已死 | **成立** | 改为三种事实面（写权前置 / 开工后新出现 / d 档），开工前已存在的无关路径明确"不产生本码" |
| b-P4：人签清单"封闭"改"非穷尽"，枚举面无机检锚 | **成立** | 恢复"当前完整枚举"并保留兜底：新增人签输入同批补清单与 help；`source=human` 输入即使漏列仍按人签面处理。易漏项显式列出 |
| b-P5.1：使用成本观察无机械产出位 | **维持（不改）** | 轮换/交接次数没有可重建的持久输入；要做需新增事件记录（新账本），未获授权。§8.2 的观察义务仍按任务记录/本地观察执行；§8.3 候选的重议条件应允许人工观察记录（现有文本已是"观察记录"） |
| b-P5.2：交接 stale warning 未收紧 | **维持（不改）** | 64 位 key 的转抄错误无法恰好命中历史绑定；错 key 有 cancel/重发 begin/repair 三条已登记出口；硬拒会挡住显式信封接收方（本就无附件） |

## 11. 第二轮修正的最终验证

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），`fail=0 bad=0`、`GATE-OK`
  （run_id 1796181270710-346221-553ee4ee7b59）。受影响的三条 repro（`check-exclusion-persists`、
  `task-start-surface`、`snapshot-empty-check`）均 green，且各自在 red 面验证过注入可达。
- 全量单元层（T0）：2569 例，仅剩 `test_python_runtime_identity` 一条存量失败（与本次改动无关）；
  期间两次红分别是"运行中改文件导致的发行源树摘要变化"与"设计稿摘要未同批更新"，均已按纪律修正后复跑。
- `validate-wf-design.py` / `validate-skills.sh` / `check-doc-refs.py`：全绿。

## 12. a5 人裁落地（2026-12-02）

用户选择「允许 AI 在附 diff 与针对性验证证据时记 `已核对无影响`，人只兜底证据冲突」。落地：

- **判据**（`check._external_checked`）：`source=human:*` 直接生效；`source=ai:*` 还须
  全长 `commit`、`diff_digest`（与提交补丁同源）、`evidence_refs` 含 `v:<id>`（该运行必须在提交之后、
  当前内容摘要上通过），并带当前 `plan_version`；任一不满足则不生效，`facts.ai_evidence_problems`
  列出原因，出口补证据或改人签。
- **入口**：`task-check --decision-draft` 现在也为触及批准面的外部提交生成条目（预填 `commit`/
  `diff_digest`/提交后通过的验证候选）；`wf help task-check` 的 `--decision`/`--decision-draft`
  同批写明形状与 diff 命令；顺带修正 `--run-verification` 帮助里"Check 会复用"的过时句（a2）。
- **文档**：设计稿 §1.1 把人签清单里的外部核对移到「正面授权」（附证据时 AI 自决）、§4.2 外部变更处置；
  机制稿 §3.5 外部变更核对段。
- **测试**：`test_external_ai_evidence`（AI 证据成立/缺 diff/提交前运行/失败运行/内容不符/人签不受影响）；
  `external-change-boundary` repro 扩成四段：面外不阻断 → 面内阻断 → 人签放行 → 第二笔面内提交由
  AI 证据放行（同一决定文件混用两种来源）。

## 13. a5 后的最终验证

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796183698564-994213-304db4483551）；`external-change-boundary`
  green（red 面另跑：相交提交不核对时会被判红）。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败；新增 `test_external_ai_evidence` 6 例全过；
  `test_gate_timing` 已按 `_external_checked` 的新返回形状（checked, problems）更新。
- 设计机检 / 技能校验 / doc-refs：全绿。

## 14. 第三轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| P1 / b4：`wf-code-review` 仍指导「Check 复用旧运行」 | **成立（改漏）** | 改写第 4 条：保留「证据在前、结论在后」，删掉复用/省一轮的执行模型；明确 Check 现场重跑、预跑只作红证据/取证。顺带修编号重复 |
| P2.1/P2.3：AI 证据的 `content_digest` 与 `--run-verification` 落盘域不一致 | **不成立** | 核对 `check.run_single_verification`：落盘的是 `object_content_digest`（全任务交付摘要），与 `_ai_external_problem` 同域；分项摘要是 manual/验收用的 `_verification_content_digest`，不是运行记录。分析把两处摘要混了 |
| P2.2：草稿候选只按时间过滤，正式判定会拒 | **成立** | `post_commit_runs` 改为同时核「当前内容摘要 + 当前批准验证定义」；候选说明注明相关性由 AI 判断 |
| b1：AI 证据未核 `verification_digest`，同名旧定义/伪造运行可过 | **成立（机械部分）** | 加入运行定义摘要 == 当前批准验证定义的核对；同名旧定义不再算证据。运行与提交影响的**相关性**仍由 AI 在 reason 给、机制不判语义（§1.1 边界） |
| b2：草稿/正式把「任意提交后通过」当针对性验证 | **部分成立** | 草稿过滤 + 文案注明「候选只保证时间/内容/定义一致，相关性由你判断」；机制不冒充能判相关性 |
| b3：实现文档仍称外部提交必须人确认、保留 `external-changes` 别名 | **成立** | 更新实现稿 §2.3.11 外部变更条：人签或 AI 证据；移除整体别名口径 |
| b5：`run create` 文案仍说保留定义「不阻断开工」 | **成立** | 改为「保留草稿=保留 WIP，占写权前置，处置前不能建新对象/取写权」，与设计稿 §5.7、wf-start 一致 |
| P3：交接 stale warning / 使用成本观察 | **维持（不改）** | 前轮已给理由：错 key 有 cancel/重发 begin/repair 三条出口，硬拒会挡显式信封接收方；成本观察无持久可重建输入，机械化需新增事件账本（未获授权） |

## 15. 第四轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| P1：AI 证据摘要域退回全任务口径 | **不成立（与上轮 P2 同一误读）** | `check.run_single_verification` 落盘的是 `object_content_digest`（全任务交付摘要），不是 `_verification_content_digest`；两者同域，不存在"声明 content_paths 的验证永远对不上"。已在机制稿 §3.5 写明该区分，避免下次再误读。全任务绑定是保守口径（命令可读任意输入），不改成按项回退 |
| P2：交接 stale warning / 成本观察 | **维持（不改）** | 前轮理由不变 |
| b：框架资产可经批准却不属交付 | **成立** | `paths.framework_asset_touch_errors`：`.wf/` 下非 `protocol/project_data.json` 项目数据、安装记录投放目标（skill 副本/hook）都不是交付面；批准/草稿/开工统一走 `WF_PATH_INVALID`，出口指「导出发版→源仓库→升级」。项目数据（`.wf/spec/**` 等）放行；纯通配起始不在此判定（vendor 仍由 Check 交付集合排除）。夹具：r54/complexity 的契约面改项目提示 `api/**`；p5_v2v3 的维护组重叠路径改用共享文件 `.gitignore`（三者都已在 DECLARED_UNVERIFIED 或 repro 非审计单元）。新增 `test_asset_delivery_guard` 4 例 |
| b：每任务换会话身份 | **设计取舍（人裁项，不改）** | 固定绑定的成本与 `enable --new-session` 机制是 §4.4 的承诺；要改需先改设计并人裁 |
| b：复杂审查成本 vs 自报身份 | **已声明边界（观察）** | 设计稿 §6.5 已写明自报不防伪；成本与信号落差作为观察项，不新增机制 |
| b：§1.1 长段 | **部分成立（观察）** | 判据段已拆短；人签清单仍是密集枚举（字段形状与条件同段）。本轮未做大改（会牵动大量规范句），登记为独立编辑项：把字段形状移 help、历史移分析记录 |

## 16. 第五轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| a1 归档按授权清单整份提交，可能捎带交付外路径 | **成立** | 归档提交改为按 `pending_delivery_paths` 实际集合提交/做 K5/K6/删除核对；提交前重算 pending⊆grant，覆盖不到即 `WF_WIP_UNRESOLVED`。设计稿 §5.3、机制稿 §5.3 注记 |
| a2 开工后新增/变化的面外路径在 Check 定稿漏判 | **部分成立** | Check 定稿按 `new_since_start` 复核（含开工前已存在但检查期间内容变化）→ `WF_CHECK_STALE`；**归档/再入开工不另设阻断**——F2 已裁定无关外来默认忽略，cp3 实测「预暂存无关文件」会被误挡；提交入口只提交待交付集合（a1）不捎带。设计稿 §4.2、机制稿 §3.5 |
| a3 外部 AI 证据只比提交者时间，不能证明运行包含该提交 | **成立** | `verification_runs` 增 `head`（运行时 HEAD）；AI 证据与草稿候选都要求 `git merge-base --is-ancestor <commit> <head>`。机制稿 §1.3/§3.5、设计稿 §4.2 |
| a4 Check 先收 notes 再跑验证 | **设计取舍（不改）** | 「结论先于结果」是防事后合理化的固定步骤；取证入口 `--run-verification` 就是为此存在。改时点会动双轴盲审语义 |
| a5 纯通配 glob 被安装资产误拦 | **成立（上轮回归）** | 无字面前缀的模式跳过资产匹配（`**/*.py` 放行）；显式 `.wf/**`/skill 目标仍拒绝。机制稿 §3.1 与实现对齐 |
| a6 实例人判已落盘但重检仍要重交 | **成立** | Check 准备段消费 `execution.human_decisions`（同对象/版本绑定）；新增 `test_recorded_human_decision_is_reused` |
| a7 wf-continue 仍写决定只能转录人 | **成立** | 补 AI 自决例外（诊断裁定 + 外部核对附证据），与 §1.1 一致 |
| b-A1/C3 TDD properties 只查非空、TODO 可过 | **成立** | 四键对象逐项核非 TODO；旧一句话形态仍接受；新增 placeholder 用例 |
| b-A2 双轴 basis 只查非空 | **声明边界（不改）** | basis 是语义自述，机制只核形制；§1.1 已声明不判断内容真伪 |
| b-A3 subject 一个决定覆盖多个提交 | **成立** | 一份决定只核一个提交；多提交号对每个都不生效。机制稿 §3.5 |
| b-A4 双轴审查对一切任务硬门禁 | **设计策略（不改）** | 「所有任务都要双轴」是既有承诺；轻量任务已有条件化（TDD/复杂审查/复盘） |
| b-B1~B5 draft/手抄/双份门禁/占位 digest | **设计取舍/观察** | draft 只读是写权边界；stop/archive 逐路径是提交面精确性；复杂度/对象摘要是人签字段。留作后续 UX 观察 |
| b-C1 spec 读取留痕按会话 | **声明边界（不改）** | 机制只能核「本会话读过该版本」，核不到上下文；task-flow 的压缩重读是 AI 判断，不矛盾 |
| b-C2 TDD 历史红缺 `verification_digest` 被拒 | **声明边界（不改）** | 旧运行无法证明同一定义；升级后重跑是 fail-closed 代价 |
| b-D1 WF_OK.exit 死文案 | **不改** | pass 层无条件置 None；码表语义不改，文案仅供阅读 |
| b-D2/D3 states.json 与实现漂移 | **部分成立** | 补 `fail_codes`/归档出口文案（见同日修正）；不改状态机 |
| b-D5 原因码使用面窄 | **不改** | 码表为可扩展枚举，单抛出点不等于死码 |
| b-E1/E2 无出口错误 | **成立** | `check requires in_progress` 与 `finish decision required` 补 exits |
| b-F/G 结构/backlog | **登记** | 属写权/WIP 归属族与 UX 结构，另行裁决，不在本轮夹带 |

## 17. 第五轮落地后的验证

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796189326137-2097531-63c071851294）。
- 定向复核：`cp3_tests`（含 A6 预暂存不捎带、未覆盖授权 WF_WIP_UNRESOLVED）、
  `p5_v2v3`、`r54_tests`、`external-change-boundary`（both）、`check-exclusion-persists`、
  `snapshot-empty-check`、`task-start-surface` 均通过。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败；新增/更新
  `test_asset_delivery_guard`、`test_external_ai_evidence`（head/多提交）、
  `test_recorded_human_decision_is_reused`、TDD placeholder 用例全过。
- 设计机检 / 技能校验 / doc-refs：全绿。
- 修正记录：a2 的归档/再入开工阻断在 cp3 实测中误挡「预暂存无关文件」后按 F2 回退，
  只保留 Check 定稿的对象变化检测；a1 的归档提交改按 `pending_delivery_paths` 后，
  K5/K6/删除核对也只针对实际提交集合。

## 18. 第六轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| a1 静默降级：安装记录/stop draft 分类失败 | **成立** | `framework_asset_touch_errors` 对不可读记录报可见错误（`*` + 原因）；`stop --draft` 分类失败改 `WF_SCOPE_UNRESOLVED`，不再退回全量；`stop` 草稿分类补 receipts |
| a2 外部证据失败归因不可见 | **成立** | `_ai_external_problem` 逐项收集原因（缺 head/定义不符/内容不符/时间/祖先）；缺 `plan_version`/`object_digest` 也记 problem |
| a4 码表 exit 长文案 | **观察（不改）** | 码表 exit 是兜底文案；抛出点另有 exits；`WF_OK.exit` 为 pass 层死文案，不改码值语义 |
| a5 决定文件打印→手抄 | **设计取舍（观察）** | 只读 draft 是写权边界；落盘需另立 `--decision-out`，属 UX 变更 |
| a6 双轴对一切任务 | **设计策略（不改）** | 既有承诺；轻量任务已条件化 TDD/复杂审查/复盘 |
| a7 spec 读取留痕按会话 | **声明边界（不改）** | 机制只能核「本会话读过」；压缩重读是 AI 判断 |
| a8 archive 双份门禁 | **不改** | 中间无人改动时是重复求值，但换来预览/正式一致 |
| a9 §1.1 清单 5151 字符 | **观察（未做）** | 独立编辑项：拆行不删条件，不与功能修正混做 |
| a10 码表使用面窄 | **不改** | 可扩展枚举，单抛出点不等于死码 |
| b1 归档续做重新展开授权 | **成立** | 续做只提交当前 `pending_delivery_paths`；提交后残留核对改用实际业务提交路径+记录，不再用原始 grant |
| b2 面外改动在归档/再开工漏判 | **部分成立** | Check 定稿已拦；**再入开工**恢复 `new_since_start` 阻断（防重拍快照洗白）；归档不阻断（F2 无关外来忽略，cp3 预暂存用例为反例），提交面按实际待交付集合不捎带 |
| b3 运行记录 HEAD 取在运行后 | **成立** | 改为**运行前**取 `head`；证据要求该 head 已包含提交 |
| b4 排除声明草稿锚点不符 | **成立** | `--decision-draft`/`--review-notes-draft` 与正式 Check 共用排除感知的分类/锚点（副本上重放 `persist_exclusions`，不落盘）；repro 增加批准 glob 内的开工前路径排除用例 |
| b5 人判复用未核版本 | **成立** | 已落盘答复按 `plan_version`/`object_digest` 过滤；旧规划答复不消费；新增用例 |
| b6 Check 先收 notes | **设计取舍（不改）** | 与 a6 同：结论先于结果，取证入口是 `--run-verification` |

## 19. 第六轮落地后的验证

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796190837273-2352850-e73820e877e6）。
- 定向：`check-exclusion-persists`（含批准 glob 内开工前路径的排除草稿/正式同锚点）、
  `external-change-boundary`（both）、`task-start-surface`（both）、`cp3_tests` 均通过。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败；新增/更新
  `test_external_ai_evidence`（运行前 head、逐项失败原因）、`test_step_contract`（旧版本答复不消费）、
  `test_asset_delivery_guard` 全过。
- 设计机检 / 技能校验 / doc-refs 全绿。

## 20. 第七轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| 高1 归档续做绕过授权/不可逆确认 | **成立** | 提取 `_commit_scope_violation`（授权覆盖 + K5 + K6⑤ + K6②），首归档与续做共用；续做提交前重算 pending 并复核原 `commit_grants`，未覆盖/未确认即结构化报错，不提交 |
| 高2 实例人判首次落盘缺版本绑定 | **成立** | `record_human_point_decisions` 落盘时补 `plan_version`/`object_digest`；`_recorded_answer_binds` 对两者都缺的记录 fail-closed；新增旧答复不消费用例 |
| 中 Check 先收 notes | **设计取舍（不改）** | 与 a6/b6 同：结论先于结果；取证入口 `--run-verification` |
| 实例任务提交自身交付无入口 | **backlog（人裁）** | 需新增受控入口/语义，非本轮补丁 |
| 启动面代次只回显 | **不成立** | 机制稿 §5.2 ① 原文已登记「代次由写入口 `require_held` 自查，启动报告只回显 `holder.generation`、不另出 `WF_GENERATION_STALE`」；实现与登记一致 |
| d 档四步序列未写全 | **backlog（人裁）** | 写权/WIP 归属族契约，另行裁决 |
| stop --draft 新出口指向必失败路径 | **成立** | `stop_work` 的分类失败改结构化 `WF_SCOPE_UNRESOLVED`（`TaskError` 原样上抛），draft 的出口不再撞裸异常 |
| 伪 pattern `"*"` 混入错误列表 | **部分成立** | 降级条目改用 `entry=None`，与真实路径可区分；仍 fail-closed（安装记录损坏时批准被阻断至 repair），不改为放行 |

## 21. 第七轮落地后的验证

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796191924594-2568376-f367c26045c7）。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败；`test_step_contract` 的
  「已落盘答复复用/旧版本不消费」、`test_asset_delivery_guard` 全过。
- 设计机检 / 技能校验 / doc-refs 全绿。

## 22. 第八轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| 实例任务「提交自身交付」无入口 | **边界明确（人裁）** | 机制稿 §11.1 明写：实例交付提交不在 wf 内提供通道，需提交时由人在 Git 层按批准范围处置后重新取权/重跑 Check；不在实例 API 新增 commit 入口 |
| d 档四步序列/owned_dirty 矛盾 | **部分成立** | §11.1 补全：当前任务自身持写权且有 WIP 时先按对象形态保存/处置（普通 stop、实例 run pause+release）；owned_dirty 的阻断就是要求先做这一步 |
| §1.1 清单长段 | **已拆（仅分行）** | 拆成 22 条 bullet，不删条件/字段说明；设计机检 784 行、定义位点与覆盖率全绿 |
| 高：步骤契约接受过期 --decision | **成立** | `_step_decision_current` 过滤本次传入决定（plan_version/object_digest）；动作结果与人判答复都不再接受旧版本；新增两个用例 |
| 中：首次人判答复绑定只覆盖落盘 | **成立（同一修法）** | `current_decisions` 过滤后，首次旧决定也不会满足人判点；`record_human_point_decisions` 同过滤，避免把旧决定洗成新记录 |
| 中：Check 先收 notes | **设计取舍（不改）** | 结论先于结果；取证入口 `--run-verification` |

## 23. 第八轮落地后的验证

- `run_all.sh --full --repro green`（产品最终态）：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796193297898-2783415-9812f16d35c5）。
- 其后仅拆 design §1.1 人签清单为 bullet（doc-only）；设计机检 784 行、输入摘要 4/4、覆盖率全绿。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败；`test_step_contract` 的
  “旧版本本次决定/旧版本落盘答复不消费”用例全过。
- 机制稿 §11.1 已明写实例交付提交的边界与 d 档释放前置（doc-only）。

## 24. 第九轮外部审查（2026-12-02）逐项判定

| 项 | 判定 | 处置 |
|---|---|---|
| a 复杂度 unknown 未折算复杂 | **不成立** | `_complexity_proposal` 的 `record` 对 true/unknown 都入 reasons，`proposed=complex if reasons`；docstring 明写「unknown 同样按复杂处理（宁高不低）」；四个条件全 unknown 也提议 complex，不是 light |
| b 高：步骤契约接受旧规划决定 | **部分成立（版本缺失面）** | 带旧 `plan_version`/`object_digest` 的决定上轮已被过滤；**两者都缺**的决定此前按 legacy 放行，可被旧文件绕过。现收紧：任务已有规划面时，缺绑定的本次步骤决定不当作当前答复；`record_human_point_decisions`/`apply_decisions_to_actions` 同口径；新增“无绑定动作决定不生效”用例。`instance-task-phases` 的动作决定本就带 `object_digest`，repro 通过 |
| b 中：Check 先收 notes | **设计取舍（不改）** | 结论先于结果；取证入口 `--run-verification` |
| §1.1 清单 | **上轮已拆** | 22 条 bullet，不删条件；设计机检 784 行、覆盖率全绿 |

## 25. 第九轮落地后的验证

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796194044233-3004286-f57b85e8e93b）。
- `instance-task-phases`（both）通过：其动作决定带 `object_digest`，符合收紧后的步骤绑定。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败；`test_step_contract` 22 例
  （含“无绑定动作决定不生效”）全过。
- 设计机检 / 技能校验 / doc-refs 全绿。

## 26. 第九轮重复项（Check 先收 notes）

同一项在第五至九轮反复出现，判定不变：**盲审的结论先于结果**是设计稿/机制稿的固定步骤（机制稿 §3.5 ③/④：notes 在 ③ 之前解析，避免白跑验证；结论由 AI 在调用前写）。`--run-verification` 是给长验证的取证口，正式 Check 重跑全部是“输入不在锚点内、不能复用”的保守代价（a2 已裁）。本轮只在 `wf-code-review` 补一句“这是有意成本，按正式重跑排期”，不改机制顺序；否则要么引入两阶段 Check/复用（新层级且 a2 已否决），要么让结论事后合理化。