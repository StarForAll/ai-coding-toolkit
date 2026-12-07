---
name: wf-finish
description: 人显式调用：核对结果与未核实项后执行最终门禁与正常归档。
disable-model-invocation: true
user-invoked: true
---

# wf-finish

> **判断指引**：收工四项判断（影响面 / 规模 / 缺口 / 未核实）见下节「收工前要自己判的四件事」；关闭证据见 `wf-repair-loop`。

仅由人调用。它是正常收工的人调用入口（落到 CLI 的 `archive`）；机制只核决定形状、不核调用者，**AI 不发起正常归档**是纪律。

## 收工前要自己判的四件事

- **影响面**：缺口影响谁、什么后果、能否回退；建议（补计划 / 接受 / 异常归档）。
  **`required` 验收项不得以"接受风险"结案**——只能按下面"收窄"或异常归档。人的挑战：「这个缺口影响谁？接受之后出问题谁负责？」
- **规模**：这次改了多少（新增/删除/移动、净增删、扩面条目、与批准面偏离）。框架给"自上次人确认以来的累计量
  vs 本项目历史最大"的事实（在 `judgments show` 的 `preview`/facts 里看 `[规模]` 行），**不设阈值**。
  人的挑战：「这次一共动了多少？为什么不需要我看？」
- **计划没覆盖的缺口**：检索了哪些验收项与 spec 规则、为什么认为没覆盖、影响多大、建议补计划还是接受。
  人的挑战：「你查了哪些标准就说没有？影响有多大？」
- **未核实项**：哪些本机验不了、影响多大、能否收窄。收窄必须同时给**四项依据**：被收窄/去除的验收项 id、
  不可验证的客观原因、影响与被放弃的保障、补偿措施——缺一不予接受；`required` 只能收窄或异常归档。
  收窄依据经 `verify resolve` 落档，人工核验证据走它的核验入口（取值与旗标见 `wf help verify`；`--by human:<来源>` 与 `--quote` 必须由人给出）；
  **`verify resolve` 只落档、不改变当前 Check**——实质收窄是规划变化，须按 `task-replan` 改 PRD 验收口径、
  重新批准并重检；失败项先修复后重检，不能以收窄结案。
  **手工验证与直接验收都不是收窄**：它们要的是人给的验收结论，且该结论必须绑定"人当时看到的交付内容"
  （入口按 `content_digest` 核这个绑定）——缺它该项按未运行/待定处理，不能当成通过。决定文件的字段形状见
  `wf help task-check`。

## 步骤

0. **先读修复态，不要试归档探路**：
   **命令与对象**：`status --short` 的短视图（四条件 + exits + 确定阻断）与 `gate` 的归档前到期项；
   旗标拼写、取值与示例见 `wf help status` / `wf help gate`。
   `repair_scope` 的读法见 `wf-repair-loop`；`unverifiable` 未放行时按 `wf-review-accept-unknown`
   找人裁（先呈现事实、再由人写 quote）。不要用 `archive` 试探（完整理由见 `wf-repair-loop`「不要试归档探路」）；
   本 skill 只呈现事实，不宣告结论。
1. 呈现给人：Check 结果与锚点、验收逐项结论、未核实项、复杂任务的审查结论（含每轮 `launch_scope` 的
   `selected/total/narrowed` 与判定 `scope.unselected`；发起前的人外发确认——choice=export——见
   `wf-continue`「复杂任务审查」）、材料身份状态（`review-status` facts 的 `materials.state`
   与判定 facts 的 `materials_state`：非 `fixed` 的 pass 按弱证据对待——结论有效、证据强度如实报）、
   知识处置状态、待提交路径、`archive --draft` 的 `preexisting_in_scope`（开工前已存在的面内未提交路径：
   单独标来源，不把它说成本次交付；内容已变的路径（含本任务修复）默认进 commits，人的原改动
   会一并提交（文件粒度不可拆，授权里说明）；内容未变只作 `preexisting_suggested_entry`，
   要接手须显式 `--include-preexisting` 或把建议条目加入 `commits`）、`spec_stale`（已读但过期/extracted 的 spec：逐条说影响，
   由人决定是否收工）、草稿的 `verification_inputs`（已声明验证输入中、缺失或不在工作树的（`verification_inputs.missing`，验证可能回退默认样本）：
> （照 `finish` 回显抄）

已声明验证输入中、不随本次提交的部分：从提交检出后相关验证可能失败——接手要把路径纳入批准触碰面与提交授权，不接手也可归档但别宣称交付提交可复现该绿）与 `debug_repeat`（同一验证项反复失败越过诊断阈值：只作诊断提醒，是否复盘由人/AI 判断）`deferred_suggestions`（主会话复核未核实的非阻塞建议：
   逐条列出 round/slot/finding_id，由人决定是否接受为遗留，并把接受/拒绝的结论写进 finish 决定的 reason——
   该清单没有独立决定字段，reason 是它的落点），以及当前生效的放行清单
   （`unknown_acceptances`，归档回显会再列一次）、**K6 不可逆确认项**（收工/归档的只读预览里 `irreversible`：命中的规则文件、删除路径与缺的 `authorize record`——缺删除/规则确认会被 `WF_DELETE_NOT_AUTHORIZED`/`WF_REPO_RULES_NOT_AUTHORIZED` 拦；确认文件结构拿不准先取 `authorize record` 的只读骨架（`--draft`））、**审查降级事实**（同投影的 `review_degraded`：本轮若是人签接受的单 reviewer 留痕降级，单列说明并附接受记录摘要，人基于降级事实决定是否收工）。若 `judgments show` 有 `[vendor]` 框架自有改动，
   单列说明它不计交付/审查/业务提交；归属确认记录（kind=框架改动）按 `wf-continue` 的 vendor 段；
   本任务声称修框架时按 `wf-continue` 的 vendor 段定去向（回源仓库立项/另开任务/保持现场），
   不在收尾里吞掉，也不混入业务提交。
2. 人确认后，先用 `archive` 的只读草稿入口取决定文件草稿（入口按当前待提交路径生成、只打印不落盘；旗标见 `wf help archive`）。
   草稿可原样保存为 JSON，用 `archive --from-draft <草稿> --quote <人的原话> --source human:<来源>` 转录
   （时刻/理由由入口填，摘要与路径不手抄；`--source` 是必填）；也可以按草稿写成决定文件。
   高频路径可直接 `archive --commit-delivery --quote <原话> --source human:<来源> --seen-paths <人看过的路径>`（入口算路径集合）。开工前面内已有未提交路径要接手时加 `--include-preexisting`（直连通道也接受，会一并提交原有改动，授权里说明）。
   按草稿把「finish 调用证据 + 按精确路径的提交授权」写成决定文件（授权来自人给出的确认内容；你按该内容
   转录，路径取草稿，不代人选范围）：
   决定文件的**字段形状与 choice 取值以 `wf help archive` 为准**（本文件不复制）；内容上要包含
   「finish 调用（已了解结果与未核实项）」与「按精确路径的提交授权」两部分。
3. `archive --task <id> --decision <decision.json>`。
4. 正常归档持久化成功后，入口自动完成记录处置（对象已到合法终态）；`write_release` 只作事实，会话写权已退役，没有释放动作可做，也不影响已完成的归档。

## 框架缺陷不是完成

旧记录带 `legacy_isolated` 时只作历史事实：先按 `wf-continue`「框架把任务卡死时」暂停、
登记证据与去向；不要把它当"已完成待收工"，也不要据此正常归档。

## 出口

- `WF_COMMIT_NOT_AUTHORIZED`：等人处理，不自行提交。
- `WF_SCOPE_UNRESOLVED`：按入口 `facts.exits` 逐路径处置；范围类可回 Plan 补声明重批，归属争抢（d 档）回 Plan 无效——须由该路径的负责会话/人有登记的任务处置其 WIP 后重扫。`WF_WORKSPACE_UNRESOLVED`：按入口 `facts.exits` 分来源处置——其他对象的保留 WIP 只作报告事实，不构成阻断（2026-12-04 人裁）。记录处置只作事实；出口以入口回显为准。
- `WF_REVIEW_INVALID` / `WF_SEMANTIC_DECISION`：按 `facts` 判断来源——复杂任务缺真实审查/主会话复核不合规、
  知识处置缺失、复盘未覆盖触发事实等都会用这两个码；先按 facts 补齐对应项，审查环境确不可用才按异常退出
  处置（不降级归档）。

## 工作习惯

- 宿主未提供会话标识时同一执行边界只推进一个任务；逐聊天可区分的通道（如 dsh `env:`）可并行不同对象；同一聊天内多个 agent/命令流没有独立信封时共享 session key 与绑定，默认 `--task` 会作用到最后一个对象，并行请用不同聊天/终端。自动模式默认不手写信封（同聊天多流并行是例外，每个流不同显式信封；写权/代次已退役，不读 generation）——完整定义见
  `wf-continue`「工作习惯」（唯一完整定义位），此处不重复论述。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：身份只经信封或宿主映射通道；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。

## 证据文件纪律

论述见 `wf-continue` 的「证据文件纪律」（唯一完整定义位，不在本文件另留清单）：按"谁生成"判断——入口产的结构不自建文件；人/模型填写的输入以 `wf help <命令>` 的 `inputs` 与 `--draft` 骨架为准。
