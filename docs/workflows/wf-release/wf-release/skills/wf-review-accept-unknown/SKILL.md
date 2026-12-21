---
name: wf-review-accept-unknown
description: 当**判定时刻**确实无法核实报告、需人裁放行（或撤销放行）时使用：向人呈现登记事实、采集 quote、写放行记录或撤销。判定之后文件丢失不走这里。
disable-model-invocation: false
---

# wf-review-accept-unknown

放行是**人对"当次不可核实情形"的决定**，不是永久豁免，也不是"缺陷已处置"。
本 skill 只管人机分工与文件形状；判据在入口（`status` 的 `unverifiable[]` 与 `release_allowed`）。

**适用范围（2026-12-11 R4 / 人裁 D5）**：只用于"**这一轮还没判定通过**、而它的报告已经核不了"。
判定已经通过、之后报告文件才丢失/损坏/被改的，**不走这里**：那份 verdict 按记录成立，
归档不再因它阻断，`status`/归档预览会把 `evidence_unavailable` 当事实列出。
判据是**记录**（它是否在判定当时的证据集合里、且该轮 verdict 为 pass），不是"文件什么时候不见的"：同一份损坏
报告，被 pass 判定覆盖就是事实，未判定就仍是阻断。**判定之后才导入的报告**（迟到报告）从没进过结论：它可读时
其 blocking 进归档门禁，不可读时同样交回——要么开新一轮把它纳入判定，要么在这里人裁放行。

## 1. 什么时候问人

只有一种情形值得问：**判定还没完成**、而 `unverifiable[]` 里有条目，且找回原字节已经不可行
（`cause` 为 `missing` / `changed` / `unreadable`，`restore_bytes` 走不通）。

- **不要**在还能 `restore_bytes` 时问人：先把原字节找回来放回原路径，该条会离开 `unverifiable`。
  `status --short` 的 `exits` 会同时给出这两条（`restore_bytes` / `human_release`，后者只在
  任一条 `release_allowed` 时出现）——先按它们处置，不要自己发明出口。
- **判定后再丢了文件不要来问**：那不是放行问题，是事实（`evidence_unavailable`），
  既不阻断归档、也不需要人签一条放行来"解锁"。
- **不要**把放行说成"问题解决了"：放行只解除判定时刻的不可核实；`open_blocking`（C2）不会因此变化。
- 若是 complex 的**引用证据**（`release_allowed == false`），**不能放行**：
  先 `review-launch` 做一次新审查，让旧报告变成非引用证据，再回头问人。

## 2. 呈现哪些事实（签字前必须让人看到）

逐条给出（都来自 `wf status --json` 的 `repair_scope.unverifiable[]`）：

| 字段 | 为什么必须给人看 |
|---|---|
| `round` / `slot` | 是哪一轮、哪一份报告 |
| `cause` | `missing`（文件没了）/ `changed`（摘要不符）/ `unreadable`（读不出） |
| `report_digest` | 登记的摘要（放行键的一部分；`null` 表示遗留记录缺摘要） |
| `cited` | 是否被**当前结论**引用（引用证据在 complex 下不可放行） |
| `release_allowed` | 现在能不能放行（取**当前** complexity，降级会翻转） |
| `state` | `unresolved`（未放行）/ `accepted-risk`（已放行）/ `consumed`（放行已失效） |

另附事实：该轮 `verdict` 与已导入/声明数量（`launches[]` 对应行）。

## 3. `release_allowed` 的取值含义

`release_allowed = !(cited && review_required)`：

- complex 的引用证据 → `false`（不可放行，只能改事实）；
- light 的引用证据 → `true`；
- 非引用证据 → `true`（不分复杂度）。

`review_required` 取**当前** `plan.complexity`：complex→light 降级后，同一份损坏证据的
放行资格会翻转。不要凭印象，读该条目的现值。

## 4. 「未知 findings 一并豁免」意味着什么

报告不可核实时，里面的 findings 也随之无法枚举（`open_findings` 整份跳过）。
因此放行**必然同时豁免该报告中未知的 findings**——这不是副作用，是放行的定义。
决定文件必须按 `wf help review-accept-unknown` 的 inputs 显式声明豁免未知 findings（字段名以 help 为准；缺失即整批拒绝）；
`quote` 里要能看出人知道这一点，**不要**把放行描述成"已处置/已关闭"。

## 5. 决定文件与命令

**命令与对象**：`review-accept-unknown`（任务 + 决定文件）；撤销用同一命令的撤销入口
（按批次或按轮次/槽位/摘要）。旗标拼写、取值与示例只在 `wf help review-accept-unknown`。

决定文件的字段形状与逐项校验**只在 `wf help review-accept-unknown` 的 inputs 一处登记**
（入口用法的权威面；本 skill 不再复制形状与规则清单，防止两处漂移）。
写决定时带上文第 4 节的判断：`quote` 里要能看出人知道「未知 findings 一并被豁免」，
不要把放行描述成"已处置/已关闭"。校验失败时按入口报的 `bad_items` 逐项改，不要绕。
撤销入口只标记不删除；按批次与按轮次/槽位/摘要同时给出会报错（不猜优先级；旗标见
`wf help review-accept-unknown`）。
一次一事件：报告一旦恢复可核实，受控写点（`archive` 预检 / `review-import` / `review-decide`）
会把该放行标 `consumed`，旧放行不再生效。**归档时报告仍损坏**不再是阻断面：它只进
`facts.evidence_unavailable`（判定按记录成立，可核性如实报告）。

## 6. `quote` 怎么采集

- 让本人写一句能指回**这份证据风险**的原话；不要代写、不要润色成"已确认无误"。
- `by` 写 `human:<来源>`，`at` 写实际时间，`source` 写 `user-declared`（声明式，无签名）。
- 采集完把整条决定文件**原样**保存，用 `--file` 提交；不要手工改任务记录。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。
- 本 skill 的决定承载是 `--file` / `--decision`（不接受/审查环境不足的声明文件）。
