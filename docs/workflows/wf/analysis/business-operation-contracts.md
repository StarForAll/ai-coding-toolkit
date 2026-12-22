# 业务操作契约统一（wf 0.0.91 修复轮作者侧分析）

本文件是作者侧分析，不进入 payload/发行资产。目标：同一已授权业务操作从入口解析、预检、
首个不可逆副作用到失败恢复，始终满足同一组不变量。

## 不变量

1. 每份决定唯一绑定当前操作对象（task/run）；对象不一致零业务副作用。
2. 授权与实际去向一致：commit 授权只能覆盖实际提交的路径；同一路径不得既 commit 又 retain；
   逐路径去向必须覆盖且唯一；缺授权的路径不得进入提交阶段。
3. 所有可提前核实的授权、路径、去向、未落实项（`disposition.pending`）、固定文件、内容
   身份、共享引用、拟提交路径的用户暂存冲突、归档目标碰撞与 Check 有效性都在首个业务提交/
   终态写入前核完；执行点重新核验真实并发变化。
4. 直接入口、组合入口、内联/独立决定复用同一对象核验、字段校验、内容核验；不保留默认关闭的
   强度开关（`bind_commit=False` 退役）。
5. 未落地：重新核当前授权/内容（同决定相同内容可复用；变化则要求新决定）。已落地：只执行
   剩余固定后置，不重复业务提交、不重新绑定变化后的内容；失败历史不赋予旧决定额外授权。
6. 恢复从持久化事实（计划、授权、真实历史提交、固定记录组）出发；临时草稿不是唯一依据。
7. status/ready/gate/next 与实际入口一致；恢复命令可直接执行，或明确说明缺少哪份材料。
8. 帮助、草稿示例、skill、流程文档与实际执行一致；摘要是入口填的，不需要人抄 64 位值。
9. 保留记录互斥、内容身份、提交后核验、违规事实、路径保护、恢复机制。
10. 不增加无消费者的持久字段/中间状态。
11. **T1（人确认）必须能被 T2/T3/T5 核对**（2026-12-22）：预览/草稿入口把"人看到的内容身份"
    带入决定（archive 为 `finish.commit_contents`；abandon/replace/terminate 为
    `disposition.{preview_digest, contents}` 与逐路径 `object_digest`）。正式入口**只消费、
    核对**这份身份，不按当前工作树重新生成授权依据自证。确认集合里每个路径都要有明确结论：
    内容相同 → 提交；HEAD 里正是确认的那份（工作树另有新改动）→ 记已落地、不重复提交也不
    带走新改动；内容变化/确认后消失/读不到 → 在首个副作用前拒绝并要求重新预览。
12. **授权作用域分开**：子任务业务文件、子任务归档记录、父实例记录组是三个作用域；
    `run terminate` 的 `plan[].decision_ref` 只授权子任务，`--decision` 只授权父实例记录组；
    子任务的业务确认不得改变父记录组的完成条件。显式决定必须能对本次操作解释清楚：错对象、
    错操作、错实例摘要、带 `task` 字段的实例记录组决定一律拒绝，不写入有效 `closing.decision`。
13. **决定以结构化对象绑定**：草稿/预览自动填 `task`，正式入口只认该字段（缺失/不等即拒绝）；
    自然语言 `subject` 可自由引用别的对象，不参与操作对象判定，也不作为兜底判据。

## 逐操作

| 操作 | 对象 | 授权输入 | 路径去向/提交 | 可提前核实 | 首次不可逆副作用 | 失败后必须保持 | 恢复/合法结束 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| archive（正常） | task | finish 决定（结构化 `task`；object_digest 绑定 Check 锚点+确认集合+内容身份+是否含日志；`commit_contents` 是可反解的确认集合）；**只接受 finish 条目（显式 commit 条目已退役，给出即拒）** | 人确认的 `commit_contents` 是唯一提交面（新决定缺该字段即拒；续做按首次固定的路径/身份）；路径逐条给出可执行结论；未覆盖/预览后新增即拒 | 对象绑定、finish 摘要与当前 Check/内容、before_archive 门禁、输出、共享引用、固定记录文件、授权覆盖 | 业务提交 | 业务提交前：无记录/无终态；业务提交后：固定计划、finish_decision、commit_grants、固定记录文件身份 | 业务未落地：同决定重试（重新核 Check 摘要/内容/记录集）或重新草稿新决定；业务已落地：仅记录后置，允许 `archive --task <id>` 不带决定（消费已持久化计划与授权），不重复业务提交 |
| stop（收工） | task | 决定数组：commit 授权（subject 路径+object_digest 绑定 Git 内容）、keep 路径、整任务 reverse/transfer | commit/keep 必须互斥且覆盖 pending；commit 路径须授权且归属本任务 | 决定字段/内容摘要、路径覆盖/归属、反向/承接事实、共享引用、固定提交内容 | Git 业务提交（commit 时） | 未提交：事务前无 WIP 记录；失败后原决定+固定内容可重试 | 同决定重试（固定内容核对）；内容变化后由新决定覆盖或恢复原字节 |
| task-abandon | task | 主决定（choice=放弃，结构化 `task`）；**只接受首条决定（commit 授权条目已退役，给出即拒）**；`disposition = {preview_digest, contents, changes}`（逐路径预览内容身份） | pending 每路径唯一去向；commit 路径用预览身份核验（不重新生成），不得与 retain/其他去向冲突；确认集合与当前可执行集合不一致在首个副作用前拒绝 | 对象绑定、决定字段、去向归一/冲突/覆盖、授权内容摘要、共享引用、固定记录文件、无未落地非 commit/retain 残差 | Git 改动去向提交 | 未提交前零写入；提交后固定计划+授权+去向在记录里；记录段失败保持 archived/pending | 未落地且无提交副作用：新决定可重来；已提交业务段后只补记录组（`task-abandon --task <id>`），不重复提交；对象已异常归档记录未闭合由持久化事实续做 |
| task-replace | task (→ 继任 S) | 替换决定数组（首条**结构化 `task` 等于 T**（`subject` 只是人读线索）、object_digest 绑定当前批准/PRD；可带预览身份 disposition；**只接受首条决定，commit 授权条目已退役**） | 继承 T 归属路径；T 经 _apply_abandon 异常归档；commit 授权缺口/暂存冲突/目标碰撞在创建 S 前拒绝 | 替换适用性、绑定摘要、继承覆盖、图无环、与放弃相同的去向/授权/内容/共享引用/暂存冲突/目标碰撞预检 | 建继任/登记/重连/异常归档 | 预检失败零写入、不建 S、不改下游/游标；意图已登记可续做；T 已归档只补记录 | 原决定条目重入（意图固定）；T 记录未闭合 `task-abandon --task T` 续做；S 独立批准开工 |
| run terminate | run + 每个已生成 task | 计划逐任务 `{object, decision_ref(Decision 或数组), disposition?, reason}`（子任务作用域；`disposition` 用预览身份）；外层 `--decision` 只承载父实例记录组（`choice=commit` 记录组路径或绑定本实例的结案决定） | abandon 任务按 disposition 唯一去向与授权；keep 写 independent_resume；未生成步骤 not_executed | 计划形状/完整覆盖/重复、每份内联决定六字段/source/at/reason/TODO、对象绑定、逐任务去向/授权/内容摘要/共享引用（全部在写 closing 前） | 写 run.closing（随后任务终态、实例终态、记录提交） | 预检失败零写入（不写 closing、不动任务）；closing 写入后可续做同一计划，不换计划 | 同一计划重入续做；子任务记录未闭合按 children 的 resume（task-abandon 或 archive）；已归档任务不重复处置 |
| run finish | run | 可选 `--decision`（记录组 `choice=commit` 或绑定本实例的结案决定；错对象/错实例摘要/记录组外路径/带 `task` 字段拒绝） | 记录组路径（记录、定义快照、声明产物） | 步骤/任务/产物/postcondition、记录组完整与授权 | 写终态/记录提交 | closing 固定；失败只补固定记录组 | 原记录组重入（`run finish --run <id>` / `--decision` 原授权）；不能补则人显式 `run terminate` 接管 |

## 失败恢复入口与 next 一致性

- `task.archive` pending：业务未落地 -> next 明确要求原决定文件（`--decision <原决定>`）或
  `--from-draft <原草稿> --quote <原话> --source human:<来源>`；业务已落地 -> `archive --task <id>`
  可直接执行（消费记录里的 `finish_decision`/`commit_grants`/固定计划，只补记录组）。
- `task.abandon` pending：业务段未落地 -> 需要原决定与处置（或记录里的固定处置可核时复用）；
  业务段已落地而记录未闭合（对象已归档）-> `task-abandon --task <id>`。
- `session.stop` pending：`stop --task <id> --decision <同一决定>`（记录里有固定内容身份）。
- `run terminate` 子记录未闭合：按 children[].resume（`task-abandon --task T` 或
  `archive --task T`），父实例再按提示重入核实。
- `run finish` 记录未闭合：`run finish --run <id>`（无授权时仍按原记录组续做授权核对）。

## Check 日志与固定记录组

- 默认尊重 `.gitignore`；未忽略的日志属于记录目录文件，进入首次固定的 `archive_record_files`；
  `--include-check-logs` 才用最后有效 Check 的 `evidence_ref`+`log_digest` 越过 ignore 强制纳入。
- 重新 Check 产生新的日志文件会导致记录目录成员变化：旧计划固定集合不得默默扩大。业务未落地时
  旧决定重试只在记录目录与确认对象均未变时可续做；成员变化则明确报告原因并要求 `archive --draft`
  重新确认（新草稿带新时间戳 → 新决定身份 → 新固定集合），或在记录内容恢复原字节后重试。
- 输入变化使 Check 锚点变化：即使旧计划已存在且业务未落地，也必须按当前 Check 重算确认摘要并拒绝
  旧决定（`WF_PREVIEW_STALE`），不得因“有过一次失败历史”而放行。
- 业务段已落地后只核固定记录后置，不再要求当前业务内容/Check 重新通过，也不重新扩大固定集合。
