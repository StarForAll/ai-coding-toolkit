---
name: wf-repair-loop
description: 当 repair_scope 有未关闭修复项或 Check 失败需要判下一步时使用：读四组事实与 exits，决定动作（重查/重判/重发/放行/终止）。
disable-model-invocation: false
---

# wf-repair-loop

`repair_scope` 是**事实集**，不是状态机：它同时给出全部四组事实与可执行出口，
**不排顺序**、不产生"等待评审"状态。怎么走由你判断；判断不是自由发挥，要按下面的事实读。

## 0. 报告是假设，修复是你的判断（判据，不是格式）

辅助审查（其他 agent/CLI 的报告）只提供**待核对的线索**：它不是任务清单、不是修法说明、也不是验收标准。
不要按 finding 逐条排产，也不因为报告写了就一直认为问题成立——否则就退化成"辅助方发现问题、你执行修复"的回路。
这一轮的题目始终是「这个对象还差什么」，不是「这份报告说了什么」。**实施/修正主体原则（设计稿 §6.5）**：实际实施/修正的 agent 是代码、修复方案、修复面与自审结论的作者和决策者；审查 agent 只提供报告、证据和约束输入，不替你决定修法，也不替你填写自审结论。核实的 blocking 是完成约束（须修复、证据化否定或交人），不是照搬 reviewer 的补丁；验证结果是证据，测试通过不等于自审通过。

**质疑，而不是执行**：报告可以作参考，但它的覆盖、证据、因果链与建议都要自己核——它没看到的路径、
没复现的现象、解释不通的地方，以你的第一手复现为准；多份报告互相矛盾时先解决矛盾，不挑一份顺手的照做。
质疑不等于否定：核实成立的照收，不成立的写清为什么（`finding_review.check=disputed`），判不了的
保持 open 或交人。

**修正收敛到关联面**：按根因与影响面决定改什么——同一根因的其他入口、调用方、契约、文档、spec、
测试与同类模式一并核对（要改到批准面外，先按扩面规则取授权）；核对深度按影响面与风险判断，
不要求穷举所有同类模式，超出本轮价值的登记去向、不无限扩范围；报告点到的那一行只是线索，
不是修复的全部。**不打补丁**：不用局部条件分支、白名单、特判或"先让它过"的写法把症状压下去；
根因在别处就改别处，旧路径该删就删，不叠两层逻辑。

**不引入新问题**：改动后重跑受影响的验证，核对调用方、边界与契约；机制只核证据引用与 Check 结果，
"是否真的修好、是否引入回归"由你判断并在 `reason` 里写清。

**不遗留**：每条 blocking 按核实结论走对应出口——`verified` 修复后用 `v:`/`p:`/`d:` 关闭；
误报/重分类用 `disputed` + 依据关闭（不需要修复证据）；`unable` 保持 open 或交人。本轮不修的
写清去向（judgment、后续任务或明确说明，**写去向不等于关闭**），不能因为"报告没再提"就当已解决；
非阻塞建议按价值决定是否采纳，未处理的会记进 `deferred_suggestions`，不必逐条填。

每条 blocking 走同一动作链（同一根因的多条可合成一次修复、一次重查）：

1. **先自己复现/定位**：读代码、跑验证、比对行为，拿到"问题在哪、为什么发生"的第一手结论；
   报告里的位置与解释只是需要核对的说法。
2. **自己定修复面**：按根因与影响面决定改什么、改多宽——可以比报告更宽（根因在别处）或更窄
   （报告描述不准）。触碰面外的改动先取 `expand` 授权（判断要点见 `wf-continue`「实施期要自己判的几件事」）。
3. **留自己的证据**：至少一条 `v:`（本次 Check 实际通过的验证）或 `p:`（交付/触碰面内路径），
   或当前锚点差异里的 `d:`；报告陈述、验收项存在与判断记录（`f:`/`a:`/`j:`）只能随附，不能单独关闭
   （误报/重分类走第 4 步的 `disputed`，不要求修复证据）。机制按类别核这一条，`f:` 指向被关闭的
   finding 自己会被当自证拒绝。
4. **否定就指回核实的事实**：`finding_review.check=disputed` + `invalid`（误报/重分类），reason 写你看过什么、
   为什么该断言不成立；"作者不认可"不是证据。判不了就保持 open（`unable`）或交人，不要为清零而否定。
5. **报告没提但影响判定的问题**：写成 `main_findings[]`（不是伪造 reviewer finding）；
   不影响判定的顺手修复按正常实现处理，不必都变成 finding。

- **关闭证据必须指回那个问题**：用哪条证据、它为什么覆盖该问题。不拿"某条宽标准通过了"搪塞。
- 框架只核可解析事实：引用存在、`v:` 验证确实通过、复核人不是提出者（K4b）；
  `a:`/`p:` 只核引用存在，**不核内容是否变化**（没有“修复前后字节比较”）。**是否真修好、是否只是
  打补丁、关联面是否完整、是否引入回归，都由你判**，依据写进 disposition 的 `reason` 与 `judgments add`
  （kind=关闭）；不要把“引用能解析”当成“已修好”。
  `v:` 的 passed 以 Check 实际记录为准（计划只提供验证项定义），`s/g/h` 不作关闭证据。
  关闭会记 `check_id`：本次关闭只认这次 Check，不能借同名旧 passed；后来补证据用新的 `resolved`
  覆盖旧空记录，或 `deferred` 撤回关闭。
  **修复是改规则/基线**（spec 规则、`.wf/baseline.md`）时用 `p:<该路径>` 作证据——它必须已在
  交付面内，且规则变动会改锚点，需重跑 Check 后再关。
  旧轮把某项标 `unable` 不算死结：后续轮提交带证据的 `resolved` 即视为核实完成（不必回头改旧轮复核）。
- **"不处置"不是"关闭"**：blocking 无处置即阻断项，三条正路是 resolved / reclassification / task-abandon。
- **"同意某种修法但还没做"不能写 `resolved`/`invalid`**：保持 open，或写 `deferred` + 理由（不关闭）——
  完整论述（后果、`deferred`/`rejected` 不关闭、误报写 `invalid`）在 `wf-review-action`「处置（只有 `resolved`/`invalid` 清零）」一处，此处只留判断。
- 人的挑战：「这条测试/这段改动，和这个问题是怎么对上的？」

## 1. 先读什么

**命令与对象**：`status --short`——先取短视图（三条件 + exits + 确定阻断），需要细节时取全量 facts；
旗标与示例见 `wf help status`。

`status` 与 `status --short` 的 `repair_scope` 是**同一个投影**（三条件 + `exits` + 确定阻断），
完整视图只是多出明细（`conclusion` / `launches` / `undecided` / `review_required`）——详细程度
不同，结论与下一步必须一致；下面的字段表对两个视图都成立：

| 字段 | 含义 |
|---|---|
| `conditions` | `C1_check_valid` / `C2_no_open_blocking` / `C4_review_bound_pass` 的真假（C3 已降为事实，不再是完成条件） |
| `exits` | `[{condition, action, round}]`——机制产出的全部出口，没有优先级 |
| `blocking` | 与归档预检**同一个函数**给出的"还有哪些确定阻断"（`stage` 标明来自 nonstep 还是步骤面） |
| `open_blocking` | 未关闭的 blocking（每条带 `round`；已写 `deferred`/`rejected` 的条目带 `disposition`，仍算**未关闭**） |
| `unverifiable` | 不可核实的证据（见 §3） |
| `evidence_unavailable` | 判定后仍不可核的报告（只作事实，不阻断归档） |
| `rounds` | 逐轮决策（只记实际判定，不推断历史轮；见 §4） |

## 2. 九个动作 token

`exits[].condition` 说明是哪个条件未满足，`action` 是要执行的动作：

| action | 对应命令 | 说明 |
|---|---|---|
| `rerun_check` | `task-check` | C1：当前检查不能用于完成任务（内容变了 / 规则版本变了 / 规范覆盖或规则有效性不足 / 失效登记） |
| `record_disposition` | `review-decide`（登记关闭，或带复核产生判定；旗标见帮助） | C2：关闭 blocking；只有"接受"一类清零（见 `wf-review-action`） |
| `resume_inflight` | 继续该轮证据收集后 `review-import` / `review-decide` | C4：该轮 `blocked` 为空、未判定、且是**最新轮**（被新轮取代的未决轮判不了，只可显式留档） |
| `redecide_round` | `review-decide`（对象：任务 + 轮次） | C4：该轮已判定、是**最新轮**、且不是"当前绑定的 pass 轮"（旧轮重判不改写当前结论，会被拒） |
| `relaunch_review` | `review-launch` | C4：改变事实（新轮新报告），常列 |
| `pause_for_human` | `task-pause` | 终局动作之一 |
| `abandon_task` | `task-abandon` | 终局动作之一；**不得**把"当前推进不动"推成"应放弃" |

## 3. `launches[]` 逐轮看，`unverifiable[]` 按三态看

- `launches[]` 每轮一行：`{round, form, imported, decided, blocked}`（`declared` 份数已随 R12 退役）。
  `blocked` 是**已成立的事实列表**（`report_invalid` / `anchor_stale`；`implementer_overlap` 只进
  `facts.advisory`，不是阻断——2026-12-08 独立性交人），
  不是分数、不做优先级合成。**人数与槽位未到不再进 `blocked`**（2026-12-08 人裁：人数靠人自觉）：
  它们在 `launches[].advisory` 里如实列出（`single_reviewer` / `duplicate_reporter`），
  不阻断判定，`exits` 也不再有"等材料"一档。**不再声明份数**（R12，2026-12-12：`slots` 读取已删除），
  因此没有"未到槽位"或"还差几份"这类事实：槽位就是报告身份，来几份按几份判定。
- `unverifiable[]` 每条带 `cause`（`missing` / `changed` / `unreadable`）与 `state`：
  - `unresolved`：未放行；
  - `accepted-risk`：已由人裁放行（不等于"已处置/已关闭"）；
  - `consumed`：放行已失效（报告曾恢复又被再次损坏；需要新的放行决定）。
  **C3（报告保管）按"是否被 pass 判定覆盖"分两档**（2026-12-11 R4 / 人裁 D5，判据是记录不是文件）：
  - 判定当时**就在证据集合里**、且该轮 verdict 为 pass → 报告后来丢失/损坏/被改只是**保管事实**
    （`evidence_unavailable`），不阻断归档；
  - **未判定/非 pass**，或**判定之后才导入**（从没进过任何结论）→ 报告不可核就说不清"还有没有未关闭的
    已知缺陷"，**仍阻断**（归档预检报 `WF_REVIEW_INVALID`）：找回原字节、重新导入/判定，或由人按
    `wf-review-accept-unknown` 放行。迟到报告可读时它的 blocking 同样进归档门禁——两种状态必须一致，
    不能靠"删掉报告"过关。
  判定时刻（还没判定时）报告必须可读，这一条没变。
  **出口与阻断同源**（2026-12-12 R8）：未判定档非空时，`status --short` 的 `exits` 会给
  `restore_bytes`（该轮找回原字节/重导），并在任一条 `release_allowed` 时给 `human_release`
  （人按 `wf-review-accept-unknown` 放行）；被 pass 覆盖的那一档只列事实、不给出口。
- `release_allowed` 取**当前** complexity，complex→light 降级会翻转同一份损坏证据的放行资格——
  读条目现值，不要凭记忆；取值公式与含义见 `wf-review-accept-unknown`「`release_allowed` 的取值含义」。

## 4. `rounds[]` 不推断历史轮

`rounds[]` 只记录实际发生的逐轮判定；存量任务没有 `rounds[]` 时，机制不按 `result`
**推断**或回填（不产生 `inferred: true`、`decided_at: null` 条目）。没有记录的历史轮次不可知，
不要把 `result` 当成旧轮事实：旧轮只按真实记录只读查看，需要新结论时按当前对象发起/判定新一轮。

## 5. 四条容易误判的地方

1. **`check_valid == false` 必须先重查**：正式判定会拒绝失效 Check，不存在“先重判”的合法路径；
   内容/规则/失效登记处理完后重跑 Check，再判定。结论写入后再重查会让结论失绑，所以顺序是重查在前。
2. **fail 轮重判看未关闭项**：报告载荷可能仍是 fail，但本轮 verdict 由**未关闭** blocking
   推导。误报/重分类经复核写 `invalid`、已修复写 `resolved`（未改内容、锚点仍匹配）后，同轮重判可转 pass；
   修正复核可追加（旧记录保留并标 `supersedes`），但 pass/unavailable 后不可替换。
   已修复的 finding 会改变内容，旧报告锚点失配，必须新 Check + 新轮。
3. **你的否定只清 C2**：把 finding 以 `invalid` 关闭可以让 `open_blocking` 清零，
   但 complex 任务的 C4 仍要求一次 `pass`——否定不能替代审查结论。
4. **`stale_extra` 非空**：判定之后该轮又导入了未被引用的报告。**它们不并入旧轮结论**
   （同轮重判会被拒，`launch_facts.evidence_drift` / `evidence_replaced` 会标出），出口只有两个：发起新一轮把它们
   纳入判定，或在收工时如实说明为何不纳入；不得跳过实质检查，也不得靠重跑旧轮"顺带"吸收。

## 6. 换实施宿主

实施 CLI 是可选 advisory：`review-launch --implementation-cli` 记事实、进独立性提示，不决定发起资格；`gates.review_binding` 核结论绑定当前 Check 且属于有效轮：等于最新已发起轮，或之后的空新轮（无已导入报告、主会话复核、判定或处置记录）不使旧 pass 失效；新轮一旦有记录证据，旧 pass 不再绑定当前对象（实施/修正主体原则见设计稿 §6.5）。换实施宿主不需要为新 CLI 重发同一轮；是否再审查按内容/风险判断。

## 7. 不要试归档探路

归档会先做业务提交；虽然 `archive` 现在有提交前只读预检（阻断会先于提交返回），
预检通过也**不等于**可以归档——步骤面、escalated 待答、required 未核实、依赖
各自还有自己的门禁。要问"还差什么"就读 `status --short` / `gate --due before_archive`，
不要用 `archive` 试探。

## 维护组待处理（安装/升级回执）

`git status` 里恒定出现的安装树未跟踪条目（`.agents/`、`.wf/bin|lib|...`）来自安装/升级的
`applied_pending_commit` 回执：按维护变更持久化规则（`maintenance-flow.md`），处置出口是**人实际提交该路径组**
（或用具名任务承接/反向修正并在回执中登记），入口把去向写回维护回执后即解除待处理——不阻断任务推进与
归档门禁（工作区边界对已登记维护组单列）。不要试图把安装资产捎带进任务归档提交。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。
