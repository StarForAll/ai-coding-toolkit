---
name: wf-start
description: 人显式调用：选择或接续本次受控对象（普通任务，或准备/创建工作流实例）；enable 只作 Trellis 迁移/集成状态的只读 doctor。
disable-model-invocation: true
user-invoked: true
---

# wf-start

> 单页速查（时刻→入口→人工动作→阻断出口）见项目内 `.wf/workflows/quick-reference.md`；本 skill 与流程文档仍是判断与机制的权威面。

> **判断指引**：交付面（哪些文件算本次任务的交付）是判断不是判决——口径见 `wf-continue`「实施期要自己判的几件事」。

仅由人显式调用生效。它负责“选对象”（`enable` 只读报告 Trellis 迁移/集成状态、安装/Git/平台，写权只作诊断）；选定后继续该对象的第一步（新任务→PRD/规划；实例→`run advance`），不把 doctor 当终点；不代替人批准、Check 或归档。

## 步骤

1. **不需要先启用**：写命令以显式 `--task <id>` 选择对象；没有 `enable` 也能 `task-new` / `task-approve` / `task-start` 等。`wf.py enable` 只作**兼容/doctor**（Trellis 迁移/集成状态、平台事实；不写 activation），不是任何写命令的前置。
   - **宿主策略拒绝运行态写入**，或 `enable` 的核对不可用：显式 `--task` 路径不受影响（任务记录可写时）；`enable` 的核对缺失只作事实报告，不是停点。
   - **用户明确禁写 `.wf/`，或明确要求不启用流程**：wf 无法推进任何任务（`task-new`/`task-approve`/`task-start`/`task-check`/`archive` 都要写 `.wf/`）。停止 wf 推进，按设计稿 §1.1 的三个固定出口由人选择：解除限制 / 换执行边界 / 本次按普通开发；选普通开发时如实标注“本次无任务/无 PRD/无门禁”，不要先做后补流程。
   - `WF_FLOW_CONFLICT`：`.trellis/` 或仍在加载 Trellis 的集成还在；按 facts.doctor.checklist（enable）或 facts.trellis.checklist（status）先看 `facts.absorption`（`status` 需非 `--short`），在 `.trellis/spec` 仍在时吸收 spec、已完成/共享 research 结论与 workspace 经验（jsonl 不吸收，journal 不整册搬运）、写迁移记录并核 `acceptance_evidence=true`，再卸载 Trellis；未做完的 Trellis 任务直接忽略，不新建 Trellis 任务；清理后用 `status --deep` 核 `trellis.present=false` 并核对 `clues`（DSH/SNOW 历史说明、平台/宿主残留）；删除前按 `cleanup` 分类：`strip` 只剥内容、`review` 先备份/核引用、`delete` 只对 Trellis 专属文件且确认无其他 agent 使用。只读/诊断、只读子命令（`definition validate`/`run locate`/`judgments show`/`authorize show`）与草稿/预览分支放行；`archive --draft --from-draft`/`--commit-delivery`、`task-approve --draft --approve` 仍按正式动作阻断。迁移记录只在源资料仍在时校验，源资料删除后不再重验；历史提及不阻断。显式 `--task` 路径**同样**会被该门禁阻断。
   - `WF_IDENTITY_UNRESOLVED` 只在显式信封/旧启用路径出现；带 `--task` 的写命令不依赖它。
2. **选对象**：新任务直接 `task-new`（不需要绑定）；既有任务直接带 `--task <id>`。`bind` 只是留痕提示，**不改变任何后续判定**（`enable` 的 `facts.binding` 同样只作历史/提示）——不要为了"接管/接续"去先跑它。
   - 上一件事刚归档、接着做下一件：直接 `task-new`，不需要另开终端或换会话身份。
   - 会话写权/代次已退役：不需要 acquire/release/交接。
3. **未绑定/无启用**：由人选择
   - **只启用、不建对象**（只读调查/了解现状）：本步只做只读检查；不 `task-new`/`run create`，不写业务。调查结论直接回报；需要受控任务时再回到下面的选择。
   - 判断 initialize 还是 bootstrap：项目没有既有业务代码/测试/文档（只有空 README 或 init 提交）→ 新项目首次接入，用 `task-new --kind initialize`；已有业务代码/测试/文档/本地命令 → 存量接入，先请人调用 `/wf-bootstrap`（`user-invoked`，AI 不代建该入口），由它清点本地事实并引导 `task-new --kind bootstrap`。普通任务在缺这些前置时会在创建时被拒并给同一出口。**实际前置只有两条事实**：`.wf/project-config.json` 可解析、活基线 `.wf/baseline.md` 存在——initialize 任务用 `baseline-apply` 把这两项写进工作树后，普通任务即可创建，**不必等它 Check/归档**（多会话下另一个会话可以先建自己的对象，不需要排队等自举闭环）。**initialize 任务的产物**：`.wf/baseline.md`（含 `wf-governance:v1` 块）、`.wf/project-config.json`、`.wf/spec/**` 骨架（保留文件名固定：`index.md`、`pre-dev-checklist.md`、`quality-checklist.md`；别的名字会被当成规则文件、要求 frontmatter）。
   **初始化/接入的完整顺序只在 `wf-bootstrap` 定义**（唯一完整定义位：含 `python_executable` 的 "提案→批准→写入→版本检查" 与三件套的落盘次序）。本入口只提醒一条判断：**写不可用的执行器键会让后续命令（含初始化自身）被 `WF_EXECUTOR_UNCONFIRMED` 阻断；执行器只做配置键 + Python>=3.11 检查，不再要求 TTY 确认**——所以按 `wf-bootstrap` 写入可用的键；旗标与回显字段见 `wf help baseline-apply`。
   - 新普通任务：`task-new`（`kind`/`title`/`template` 的取值见 `wf help task-new`）；
   - 既有就绪任务：直接带 `--task <id>` 继续（可先 `wf ready` 看候选与阻断，它直接给出可执行入口；`legacy_handover` 表示旧交接记录只作历史事实）；
   - **工作流实例**（顺序见下节「定义与实例」：先取人的准备范围授权，再起草；定义还不存在时 `definition validate` 必然报路径错误，不要先跑它）：`definition prepare`（登记准备范围与校验） → `run create --authorization <人的创建授权>`；已有实例换到新会话接续直接带 `--run <id>`（`bind --run` 只是留痕提示，不影响判定）。
   - **交接留痕**：不需要 key / begin / accept / cancel。旧会话保存进度并暂停；接收方直接带 `--task <id>` 继续。旧 `recovering` 记录只作历史事实，`status` 会报 `legacy_handover`，需要清理时 `wf repair`。
4. 会话写权已退役：没有 `writer release` 可做；`.wf/writer.json` 只作诊断/维护回执，不阻断写入。
5. **旧会话兼容**：先 `enable`/`bind` 的旧流程仍可用；旧 `activation`/`instance_id` 重放/附件/绑定只读为提示，不参与显式 `--task` 的写入判定。`enable` 只作 doctor；对象由命令行给出。

## 定义与实例

人要把一件事做成多步流程时，走「定义 → 准备 → 创建实例」。三步都在本入口，但它们**不是三次确认仪式**：
机制只核可观察的事实，其余交给你判断。

1. **先取人的准备范围授权，再起草**：准备入口的只读授权骨架会把范围与摘要预填好（形状见
   `wf help definition`）；请人确认"允许准备哪些路径"后，把 TODO 换成人的答复再落准备记录
   （`.wf/preparations/<id>.json`）。准备通道**不持写权**（2026-12-05 退役）；
   别的会话持有写权记录也不阻断准备。**没有授权就停在需人决策**（不会写一条自报 `source=human` 的记录）；
   定义还不存在时也可以先跑这一步固定范围（校验必然不过，准备记录照常保留为草稿）。
   **准备通道不要求未绑定**：绑定只是默认指针，不阻止起草定义；准备范围仍由独立的人签授权限定。
   准备会话丢失（终端关闭/宿主会话不可续）时，按 `instance-flow` 的出口直接在新会话重入 `definition prepare` 接续；准备记录按**定义 id** 归属（`.wf/preparations/<id>.json` 单槽：同一 definition 再 prepare 会覆盖前一次的授权与范围——并行时给每个实例用不同定义 id），不需要 `wf repair` 复位写者。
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

**旧会话兼容**：先 `enable`/`bind` 的旧流程仍可用；旧 `activation`/`session-bindings` 只读为提示，不参与显式 `--task` 的写入判定。身份轮换旗标已移除：下一对象直接 `task-new`，不用换身份。

## 启用（可选，不是前置）

`enable` 仍可用于只读报告 Trellis 迁移/集成状态、平台/宿主身份；它写 `.wf/.runtime`，不写任务/批准/Check。写命令不依赖它：

- 未被要求启用、或宿主拒绝写运行态：直接 `task-new` / 带 `--task` 推进；`enable` 的核对缺失只作事实。
- `WF_FLOW_CONFLICT`：按 facts.doctor.checklist（enable）或 facts.trellis.checklist（status）先看 `facts.absorption`（`status` 需非 `--short`）完成 Trellis 迁移与卸载（吸收 spec/研究记录/经验，未做完的 Trellis 任务忽略，不新建 Trellis 任务）；迁移记录只在 `.trellis/spec` 仍在时校验，`acceptance_evidence=true` 才是验收证据；清理后用 `status --deep` 核 `trellis.present=false` 并核对 `clues`。显式 `--task` 路径同样被阻断，只读子命令与草稿/预览分支放行，`archive --draft --from-draft`/`--commit-delivery` 等正式分支仍阻断。
- `WF_IDENTITY_UNRESOLVED`：只在显式信封/旧启用路径出现；带 `--task` 不依赖。
- 人明确选择“本次按普通开发继续”：如实说明本次没有任务/PRD/门禁；不要先做后补流程。

## 不做

- 不批准规划、不 Check、不归档；`run create` 只建实例，不建任务（任务由 `run advance` 在首达步骤时建）。
  这不算违反：选对象、建任务/实例是本入口的份内事；`enable` 可选、写权已退役（只作诊断，不用手工取得）。
- 不因“只有一个活动任务”推断当前对象。

## 工作习惯

- **写命令一律带显式 `--task <id>`**；不同聊天各带各的 id，不共享默认指针。`status` 不带 `--task` 列活动任务。
- 并行写同一项目时 `touch_paths` 用精确文件路径；目录 glob 只用于独占目录/单会话。同一文件相交不阻断（只作事实）；精确路径是为了少把对方改动算进你的交付面，不是门禁。
- `bind`/旧 `session-bindings` 只作提示；`enable` 只是 doctor、显式信封只在旧协议命令（`review-context`）需要；换对象不换身份。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由命令行给出；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。
