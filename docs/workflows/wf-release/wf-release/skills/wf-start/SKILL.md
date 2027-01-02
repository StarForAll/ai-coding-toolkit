---
name: wf-start
description: 人显式调用：选择或接续本次受控对象（普通任务，或准备/创建工作流实例）；平台/安装/Git 状态用 `status`，Trellis 只作只读线索（不迁移/不清理/不阻断）。
disable-model-invocation: true
user-invoked: true
---

# wf-start

> 单页速查见项目内 `.wf/workflows/quick-reference.md`；运行纪律见 `session-flow.md`「运行约定」；
> 定义/实例的完整步骤见 `.wf/workflows/instance-flow.md` 与 `wf help definition`/`wf help run`。
> 本 skill 只负责“选对象 + 走对象的第一步”，不批准规划、不 Check、不归档。

仅由人显式调用生效。安装/Git/平台事实由 `status` 只读报告；Trellis 只作只读线索（存在 `.trellis/` 时由 `status` 投影），不迁移、不清理、不阻断。写命令只认显式 `--task`/`--run` 作为对象前置。

## 1. 启用不是前置

- 写命令以显式 `--task <id>`（实例 `--run <id>`）选择对象；不需要先启用就能 `task-new`/`task-approve`/`task-start`。
- **用户明确禁写 `.wf/`，或明确要求不启用流程**：wf 无法推进（所有受控命令都要写 `.wf/`）。停止推进，按设计稿 §1.1 的三个固定出口由人选择：解除限制 / 换执行边界 / 本次按普通开发；选普通开发时如实标注“本次无任务/无 PRD/无门禁”，不要先做后补。
- **宿主拒绝运行态写入或 doctor 事实不可用**：显式 `--task` 路径不受影响（任务记录可写时）；`status` 的核对缺失只作事实报告，不是停点。
- 缺显式对象（既无 `--task` 也无 `--run`）时返回 `WF_USAGE_INVALID`；带 `--task` 的写命令不依赖任何身份通道。

## 2. 选对象

- 新任务：直接 `task-new`（`kind`/`title`/`template` 见 `wf help task-new`），对象只由返回的任务 id 给出。
- 既有任务：直接带 `--task <id>`；可先 `wf ready` 看候选与阻断，它给出可执行入口。
- 上一件事刚归档、接着做下一件：直接 `task-new`，不需要另开终端或换会话身份。
- 维护事实由 `status` 回显，详细回执可用 `inspect` 核对。

## 3. 新建项目还是存量接入

- **新项目首次接入**（没有既有业务代码/测试/文档，只有空 README 或 init 提交）：`task-new --kind initialize`。
- **存量接入**（已有业务代码/测试/文档/本地命令）：先请人调用 `/wf-bootstrap`（`user-invoked`，AI 不代建），由它清点本地事实并引导 `task-new --kind bootstrap`；宿主没有技能通道时，请人直接用等价 CLI 入口 `task-new --kind bootstrap` 发起。
- 普通任务创建前核对**当前**基线、配置与治理面是否**已生效**：必须有覆盖 `.wf/baseline.md` 与 `.wf/project-config.json` 的已批准 `baseline-apply`（归档任务里的批准记录也算），且当前两文件摘要与该记录的 `digests` 一致；只有刚写入的草稿（没有批准记录）或当前文件偏离最近批准摘要时不能建普通任务。出口必须可执行：**误改**就只把被改动的文件恢复为已批准摘要对应的字节（从已批准版本的提交/备份取回并核对摘要；不要用 `git checkout --` 取索引内容），普通任务随即恢复；**保留修改**就用在途接入任务（已有在途 bootstrap 就带 `--task <id>` 继续它，不要再新建第二个）：`task-new --kind bootstrap --title <标题>` 建接入任务（把两份文件写进它的 `touch_paths`）→ `task-approve --task <id> --decision <批准文件>` → `task-start --task <id>` → `baseline-apply --task <id> --files .wf/baseline.md,.wf/project-config.json --preview --out <草稿>` → 人填批准 → `baseline-apply --task <id> --files .wf/baseline.md,.wf/project-config.json --decision <批准文件>`，完成后重跑原命令。`status`/`ready` 的 next 也指向这条恢复路线。**同一时间不能并行创建第二个 initialize/bootstrap 任务**。在途的初始化/接入任务尚未批准新的 baseline-apply 且活文件未变时，旧批准继续有效，不阻断无关普通任务；活文件已偏离则阻断；满足前置后可以创建独立普通任务，无需等待该初始化/接入任务 Check 或归档。
- initialize 任务产物：`.wf/baseline.md`（含 `wf-governance:v1` 块）、`.wf/project-config.json`、`.wf/spec/**` 骨架（文件名固定 `index.md`/`pre-dev-checklist.md`/`quality-checklist.md`）。
- 初始化和接入顺序见 `wf-bootstrap`。执行器解析、已选路径失效和项目配置恢复见 session-flow「执行器」节；读入口回显的实际选择及修复出口。

## 4. 定义与实例（只给入口，不展开）

人要把一件事做成多步流程时，走「定义 → 校验 → 创建实例」：

1. 直接起草 `.wf/user-workflows/<workflow-id>.md`。
2. 定义文件格式以 `.wf/templates/user-workflow.md` 为骨架；字段闭集与引用规则由 `definition validate` 的 `problems[].stage` 逐项给出。`purpose`/`applicability`/`completion` 是否真的覆盖目标由你判断，机制不替你判。
3. 起草后重跑 `definition validate --id <id>` 看 `problems`，定稿后先 `run create --creation-draft --id <id> --out <创建输入文件>` 取创建输入骨架；填完按回显 `next` 走 `run create --authorization-draft --creation <创建输入文件> --out <授权文件>` 取授权草稿，再由人确认后用 `run create --creation <创建输入文件> --authorization <授权文件>` 创建实例。同内容再次裸创建是独立新实例；同一请求重试时带同一 `--request-id <请求id>`。
4. 创建实例要人确认确切输入；创建授权绑定这份输入，版本/输入/已表态适用性任一变动都要重出决定。实例创建只取得规划权限，不批准业务、不建任务、不推进游标。

完整步骤、出口与 `run advance` 的 facts 对照只在 `instance-flow.md`；旗标与字段形状只在 `wf help definition`/`wf help run`。

## 5. 交接留痕

原会话保存进度并暂停；接收方直接带 `--task <id>` 继续。

## 6. 不做

- 不批准规划、不 Check、不归档；`run create` 只建实例，不建任务（任务由 `run advance` 在首达步骤时建）。
- 不因“只有一个活动任务”推断当前对象。

## 7. 工作习惯与纪律

- **并行与显式对象**：对象只由**显式 `--task/--run`** 给出、不设默认对象；多会话并行时各会话各带各的显式对象 id，同一对象也可由多个会话接续处理（对象不独占）；同一对象记录写由对象级锁串行化、不同对象可并行，维护/跨对象操作用项目级 `.wf-lock` 排他。完整口径见 `wf-continue`「工作习惯」。`status` 不带 `--task` 列活动任务。
- 并行写同一项目时 `touch_paths` 用精确文件路径；目录 glob 只用于独占目录/单会话。同一文件相交不阻断（只作事实）；精确路径是为了少把对方改动算进你的交付面，不是门禁。
- 验证范围先取受影响面；需要全量回归时先确认对方改动状态（完整口径见 `wf-continue`「工作习惯」）。
- 运行纪律见 `session-flow.md`「运行约定」：对象由命令行给出；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 8. 出口

- Trellis 只作只读线索；已有 `.trellis/` 的项目可创建并完成普通任务，不迁移、不清理、不阻断。
- `WF_EXECUTOR_UNCONFIRMED`：按 `session-flow` 的执行器段修正配置键或安装 Python>=3.11 后重跑；不换解释器重试同一条命令。
