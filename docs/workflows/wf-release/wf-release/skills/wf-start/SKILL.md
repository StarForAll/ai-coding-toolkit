---
name: wf-start
description: 人显式调用：在当前会话启用 wf 框架，并选择或恢复本次受控对象（普通任务，或准备/创建工作流实例）。
disable-model-invocation: true
user-invoked: true
---

# wf-start

> 单页速查（时刻→入口→人工动作→阻断出口）见项目内 `.wf/workflows/quick-reference.md`；本 skill 与流程文档仍是判断与机制的权威面。

> **判断指引**：交付面（哪些文件算本次任务的交付）是判断不是判决——口径见 `wf-continue`「实施期要自己判的几件事」。

仅由人显式调用生效。它负责“启用 + 选对象”（写权只作诊断，不需要取得）；选定后继续该对象的第一步（新任务→PRD/规划；实例→`run advance`），不把“已启用”当终点；不代替人批准、Check 或归档。

## 步骤

1. 若用户明确禁写 `.wf/`、明确要求不启用流程，或当前宿主策略已拒绝写运行态：**不要先跑 `enable` 或试写**，直接如实报告并进入下节「启用无法建立时」由人选择出口。否则先跑 `wf.py enable`，取得启用核对结果（Trellis 互斥、宿主身份能力、activation）。
   - `WF_FLOW_CONFLICT` / `WF_SEMANTIC_DECISION`：停，按 facts 清理或交人核实后再换新会话。
   - `WF_IDENTITY_UNRESOLVED`：停，按 facts 核实宿主身份能力。自动锚点模式会为本会话签发 `issued_id`；宿主标识模式使用宿主会话标识（`issued_id` 为 null）。
     旧对象终态后直接 `task-new`/`bind` 选择新对象（旧绑定留档）；需要锚点/wf 身份轮换才用
     `wf.py enable --new-session`（旧附件/绑定保留为历史；绑定只是指针，在途对象也可轮换，新身份可重新 bind 同一对象）。
     宿主提供会话标识时该命令不适用——新开宿主聊天/终端（新会话标识）后重跑 `enable`。
     宿主提供会话标识的平台由适配层映射（安装记录 `session_identity` 的 `env:` 声明由 bootstrap 适配层实现，命中的宿主会话标识映射成请求信封 `WF_HOST_ENVELOPE`；显式信封优先），`/clear` 后新会话标识
     使宿主身份换新；宿主标识缺位时同边界按在途会话续用（`host_identity_present`/`session_provider`
     facts 如实报告），在途期内 /clear 仍不可区分是已声明边界。
2. `enable` 的 `facts.binding` 给出当前绑定（`terminal` 为真表示对象已归档/已终止）。已绑定：默认继续原对象；
   任何时候都可直接 `task-new`/`bind` 换对象（旧绑定留档在 `.wf/session-bindings/history/`；
   要回到旧对象直接 `bind --task <id>`）；在途对象也不需要先收尾，需要独立会话身份时才新开聊天/终端。
   **已终态是最常见的换对象场景**：上一件事刚归档、接着做下一件——不需要另开终端、不需要换会话身份，
   直接 `task-new` 即可（2026-12-05：旧文案漏了"已终态"，照它执行会把归档后的会话误判成不能开新对象）。
   会话写权已退役：**不需要**为了建/做对象去 acquire/release 或交接。
3. 未绑定：由人选择
   - **只启用、不建对象**（只读调查/了解现状）：本步只完成启用；不 `task-new`/`bind`/`run create`，
     不取写权，不写业务。调查结论直接回报；需要受控任务时再回到下面的选择。只读调查不是“先建任务再补流程”，
     也不产生 PRD/门禁。
   - 判断 initialize 还是 bootstrap：项目没有既有业务代码/测试/文档（只有空 README 或 init 提交）→ 新项目首次接入，用 `task-new --kind initialize`；已有业务代码/测试/文档/本地命令 → 存量接入，先请人调用 `/wf-bootstrap`（`user-invoked`，AI 不代建该入口），由它清点本地事实并引导 `task-new --kind bootstrap`。普通任务在缺这些前置时会在创建时被拒并给同一出口；**第一个 initialize/bootstrap 任务是串行前置**，它完成并归档前普通任务创建会被拒（多会话也要先等它闭环）。**initialize 任务的产物**：`.wf/baseline.md`（含 `wf-governance:v1` 块）、`.wf/project-config.json`、`.wf/spec/**` 骨架（保留文件名固定：`index.md`、`pre-dev-checklist.md`、`quality-checklist.md`；别的名字会被当成规则文件、要求 frontmatter）。
   **初始化/接入的完整顺序只在 `wf-bootstrap` 定义**（唯一完整定义位：含 `python_executable` 的
   "提案→批准→写入→版本检查"与三件套的落盘次序）。本入口只提醒一条判断：**写不可用的执行器键会让后续
   命令（含初始化自身）被 `WF_EXECUTOR_UNCONFIRMED` 阻断；执行器只做配置键 + Python>=3.11 检查，
   不再要求 TTY 确认**——所以按 `wf-bootstrap` 写入可用的键；旗标与回显字段见 `wf help baseline-apply`；
   - 新普通任务：`task-new`（`kind`/`title`/`template` 的取值见 `wf help task-new`）；
   - 既有就绪任务：`bind --task <id>`（可先 `wf ready` 看候选与阻断；`legacy_handover` 表示旧交接记录只作历史事实）；
   - **工作流实例**（顺序见下节「定义与实例」：先取人的准备范围授权，再起草；定义还不存在时
     `definition validate` 必然报路径错误，不要先跑它）：`definition prepare`（登记准备范围与校验） →
     `run create --authorization <人的创建授权>`；已有实例换到新会话接续用 `bind --run <id>`。
     实例的首次绑定由 `run create` 完成。
   - **交接留痕**：不需要 key / begin / accept / cancel。旧会话保存进度并暂停；接收方直接
     `bind --task <id>`（绑定只是指针，随时可换；旧绑定留档）。旧 `recovering` 记录只作历史事实，
     `status` 会报 `legacy_handover`，需要清理时 `wf repair`。
4. 会话写权已退役：没有 `writer release` 可做；`.wf/writer.json` 只作诊断/维护回执，不阻断写入。
5. **自动模式默认不手写 session 信封**：直接 `enable`（JSON 输出按需），身份由执行边界派生
   （会话 leader + 进程链），`activation`/`instance_id` 由入口写进运行态附件并由后续命令自动读取。
   **会话标识不用手填**：入口把会话绑定/实例标识记进本会话运行态，后续写命令缺省取它；
   会话写权与代次已退役，只作诊断投影，不需要填写（入口不再读取 `inputs.generation`）。
   只有在**拿不到执行边界**（容器逐命令、跨命名空间读不到 `/proc`）、需要兼容旧项目，
   或同一聊天内要并行多个 agent/命令流时，才用显式信封（每个流一个 `session.identity.session_id`）。
6. **启用事实由同一身份的附件读取，不需要每次请求重放 activation**：`enable` 的 `facts.activation`
   供缓存/展示；显式信封可以带 `session.activation`，缺省时入口按同一身份从附件回填（不把“没带”当成未启用）。
   `facts.cache_hint` 只在适配层读不到附件时使用；缓存丢了重跑 `enable` 即可（幂等，不改绑定）。
7. **显式模式**下适配层只映射身份（`--envelope`/stdin/`WF_HOST_ENVELOPE`），不要求重放 activation；
   实例标识也由绑定/附件回填。真正会拒的是身份缺失/不可核（`WF_IDENTITY_UNRESOLVED`）；
   携带的实例标识与绑定不同只作会话事实，不阻断写入（未结的 `task.create` 意图仍按原意图的实例标识续做）。

## 定义与实例

人要把一件事做成多步流程时，走「定义 → 准备 → 创建实例」。三步都在本入口，但它们**不是三次确认仪式**：
机制只核可观察的事实，其余交给你判断。

1. **先取人的准备范围授权，再起草**：准备入口的只读授权骨架会把范围与摘要预填好（形状见
   `wf help definition`）；请人确认"允许准备哪些路径"后，把 TODO 换成人的答复再落准备记录
   （`.wf/preparations/<id>.json`）。准备通道**不持写权**（2026-12-05 退役）；
   别的会话持有写权记录也不阻断准备。**没有授权就停在需人决策**（不会写一条自报 `source=human` 的记录）；
   定义还不存在时也可以先跑这一步固定范围（校验必然不过，准备记录照常保留为草稿）。
   **准备通道不要求未绑定**：绑定只是默认指针，不阻止起草定义；准备范围仍由独立的人签授权限定。
   准备会话丢失（终端关闭/宿主会话不可续）时，按 `instance-flow` 的出口直接在新会话重入 `definition prepare` 接续；准备记录按会话隔离，不需要 `wf repair` 复位写者。
2. **在已授权的范围内起草** `.wf/user-workflows/<workflow-id>.md`：唯一 `<!-- wf-definition:v1 -->` 标记 + 紧邻 `json` 块。
   机制会拒的（`WF_DEFINITION_INVALID`，按 `problems[].stage` 顺序修）：结构/schema、id 重复与保留前缀
   （人判点 id 不得以 `plan-q-`/`debug-ruling-` 开头）、引用来源与顺序（`from` 只能取 input/project/secret_ref/step/action，
   `step` 必须指向更早步骤且引用它已声明的产物）、产物路径（`delivery` 相对项目根、`step_artifact` 落在实例产物根）、
   必需与可略的冲突、`skip.downstream.consumer` 必须真实存在、每条任务步骤都要承载验证。
   **机制不会替你判**：`purpose`/`applicability` 写得够不够清楚、`completion` 的条件是否真的覆盖目标、
   某个 `skip.condition` 该不该被认可 —— 这些写不清，定义即使过了校验也没有意义。
3. **起草后重跑** `definition prepare --id <id>`（同一命令、同一范围）固定校验结果——**同范围复用已签授权，
   不必重复索取**；改范围才要新签。定稿后二选一收口：直接 `run create`（创建实例即准备的天然收口，
   准备记录随之收口），或只备不建时 `definition prepare --end`。`--end` 认两条**事实**出路：定义已由人
   提交或移走；或按条件**保留**草稿（disposition 里 `action=retain` + `risk` + `pending`，机制记内容摘要、
   暂存事实与保留范围）。都没有就报 `WF_WORKSPACE_UNRESOLVED`——**准备通道不授权提交**：提交/移走由人做，
   你只按人给的处置转录；保留的草稿仍留在共享工作区，并作为**保留 WIP** 作为保留记录——准备草稿的去向由人判断（status 会报待处置事实），不阻断新对象创建（提交 / 移走 / 具名承接）或由准备会话重出处置，别把它当已定稿。
4. **创建实例要人确认确切输入**：先取创建输入的只读骨架补齐输入值；必需步骤已预填 `applicable`，可略步骤可留空（deferred，首次推进由判点决定）或按人表态写 `applicable`/`skipped`，再取创建授权的只读骨架
   （两者形状与旗标见 `wf help run`），请人确认后转录成决定文件，最后带授权创建实例。
   机制会拒的：定义摘要与当前文件字节不符（定义在确认后改过）、必填输入缺失或类型不符、
   `secret_ref` 输入写成明文、未声明的输入、没有本会话的有效准备记录（含授权）、创建输入与授权摘要不符、
   目标路径已存在。**创建授权绑定的是这份创建输入**：版本/输入/已表态的适用性任一变动都要重出决定。
   **实例创建只取得"规划权限"**：它不批准任何业务、不建任务、不推进游标。

创建后 `run locate --run <id>` 可以随时只读回读（`cursor`/`step_results`/`task_map`/各步骤任务的状态）。
推进、暂停、以及"实例暂停怎么恢复"的判读口径见 `wf-continue`。

## 启用无法建立时（宿主拒绝写入 / 身份不可核实）

`enable` 是启用步骤，不是一个可以跳过的仪式：它要写本会话运行态（`.wf/.runtime/`）。遇到下面任一情形，
先**如实报告"本次未启用"及事实**，再由人从固定出口里选一条：

- 宿主执行策略拒绝写入 `.wf/`：报告被拒绝的路径、拒绝来源（宿主策略/沙箱）与 `enable` 的错误码；
- `WF_IDENTITY_UNRESOLVED` / `WF_FLOW_CONFLICT` / `WF_SEMANTIC_DECISION`：按 facts 与 `next` 处理。

出口（只按人明确选择的一条走；模型不代选）：
1. 解除写限制（允许 `.wf/` 下的运行态写入）后重跑 `enable`；
2. 换到满足条件的宿主/新会话后重跑 `/wf-start`；
3. 人明确选择"本次按普通开发继续"——此时如实说明：本次没有任务、没有 PRD、没有 wf 门禁，
   结果不能称为 wf 流程产物。"先做后补流程"不在出口内（开工门禁必须先于业务改动）。

## 不做

- 不批准规划、不 Check、不归档；`run create` 只建实例，不建任务（任务由 `run advance` 在首达步骤时建）。
  这不算违反：启用、建任务/实例与绑定是本入口的份内事（写权已退役、只作诊断，不用手工取得）。
- 不因“只有一个活动任务”推断当前对象。

## 工作习惯

- 宿主未提供会话标识时同一边界只推进一个任务；逐聊天可区分的通道（如 dsh `env:`）可并行不同对象，hook 映射出现 `inflight_reuse` 时按单槽复用处理（换终端或等对象终态/暂停）。并行写同一项目时 `touch_paths` 用精确文件路径；目录 glob 只用于独占目录/单会话。
- 同一聊天内并行多个 agent/命令流时，由主进程给每个流不同的显式信封身份（`session.identity.session_id` 不同）；没有独立信封时它们共享 session key 与绑定，默认 `--task` 会作用到最后一个对象，并行请用不同聊天/终端。自动模式不手写信封——完整定义见 `wf-continue`「工作习惯」（唯一完整定义位），此处不重复论述。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：身份只经信封或宿主映射通道；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。
