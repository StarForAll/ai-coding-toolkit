---
name: wf-start
description: 人显式调用：选择或接续本次受控对象（普通任务，或准备/创建工作流实例）；Trellis 迁移/集成状态用 `status`。
disable-model-invocation: true
user-invoked: true
---

# wf-start

> 单页速查见项目内 `.wf/workflows/quick-reference.md`；运行纪律见 `session-flow.md`「运行约定」；
> 定义/实例的完整步骤见 `.wf/workflows/instance-flow.md` 与 `wf help definition`/`wf help run`。
> 本 skill 只负责“选对象 + 走对象的第一步”，不批准规划、不 Check、不归档。

仅由人显式调用生效。Trellis 迁移/集成、安装/Git/平台事实由 `status` 只读报告；写命令只认显式 `--task`/`--run`，没有写权/绑定/代次前置。

## 1. 启用不是前置

- 写命令以显式 `--task <id>`（实例 `--run <id>`）选择对象；不需要先启用就能 `task-new`/`task-approve`/`task-start`。
- **用户明确禁写 `.wf/`，或明确要求不启用流程**：wf 无法推进（所有受控命令都要写 `.wf/`）。停止推进，按设计稿 §1.1 的三个固定出口由人选择：解除限制 / 换执行边界 / 本次按普通开发；选普通开发时如实标注“本次无任务/无 PRD/无门禁”，不要先做后补。
- **宿主拒绝运行态写入或 doctor 事实不可用**：显式 `--task` 路径不受影响（任务记录可写时）；`status` 的核对缺失只作事实报告，不是停点。
- 缺显式对象（既无 `--task` 也无 `--run`）时返回 `WF_USAGE_INVALID`；带 `--task` 的写命令不依赖任何身份通道。

## 2. 选对象

- 新任务：直接 `task-new`（`kind`/`title`/`template` 见 `wf help task-new`）。不需要绑定；没有 `bind` 命令。
- 既有任务：直接带 `--task <id>`；可先 `wf ready` 看候选与阻断，它给出可执行入口。
- 上一件事刚归档、接着做下一件：直接 `task-new`，不需要另开终端或换会话身份。
- 不设会话写权/代次/绑定：不需要 acquire/release/交接；维护事实只看 `.wf/.runtime/maintenance.json` 与 `.wf/install/maintenance.jsonl`。
- 绑定文件与 `activation` 事实已退役（R12，2026-12-12）：对象只由显式 `--task` 给出，不存在"按旧绑定补默认"。

## 3. 新建项目还是存量接入

- **新项目首次接入**（没有既有业务代码/测试/文档，只有空 README 或 init 提交）：`task-new --kind initialize`。
- **存量接入**（已有业务代码/测试/文档/本地命令）：先请人调用 `/wf-bootstrap`（`user-invoked`，AI 不代建），由它清点本地事实并引导 `task-new --kind bootstrap`；宿主没有技能通道时，请人直接用等价 CLI 入口 `task-new --kind bootstrap` 发起。
- 普通任务的前置只有两条事实：`.wf/project-config.json` 可解析、`.wf/baseline.md` 存在。initialize 任务用 `baseline-apply` 把这两项写进工作树后，普通任务即可创建，**不必等它 Check/归档**；多会话下另一个会话可以先建自己的对象。
- initialize 任务产物：`.wf/baseline.md`（含 `wf-governance:v1` 块）、`.wf/project-config.json`、`.wf/spec/**` 骨架（文件名固定 `index.md`/`pre-dev-checklist.md`/`quality-checklist.md`）。
- **初始化/接入的完整顺序只在 `wf-bootstrap` 定义**（含 `python_executable` 的提案→批准→写入→版本检查）。本入口只提醒：写不可用的执行器键会让后续命令被 `WF_EXECUTOR_UNCONFIRMED` 阻断；执行器只做配置键 + Python>=3.11 检查，不再要求 TTY 确认。

## 4. 定义与实例（只给入口，不展开）

人要把一件事做成多步流程时，走「定义 → 校验 → 创建实例」：

1. 直接起草 `.wf/user-workflows/<workflow-id>.md`；定义校验不需要人签范围，也不写准备记录（准备记录已退役）。
2. 定义文件格式以 `.wf/templates/user-workflow.md` 为骨架；字段闭集与引用规则由 `definition validate` 的 `problems[].stage` 逐项给出。`purpose`/`applicability`/`completion` 是否真的覆盖目标由你判断，机制不替你判。
3. 起草后重跑 `definition validate --id <id>` 看 `problems`；定稿后直接 `run create`（无准备记录，也不需要 `--end`）。同内容再次裸创建是独立新实例；同一请求重试/幂等返回原在途实例时带 `--request-id <请求id>`。旧 `.wf/preparations/` 目录已不算项目数据（R12，2026-12-12）：存在时按外来路径报告，不写、不迁移。
4. 创建实例要人确认确切输入；创建授权绑定这份输入，版本/输入/已表态适用性任一变动都要重出决定。实例创建只取得规划权限，不批准业务、不建任务、不推进游标。

完整步骤、出口与 `run advance` 的 facts 对照只在 `instance-flow.md`；旗标与字段形状只在 `wf help definition`/`wf help run`。

## 5. 交接留痕

不需要 key / begin / accept / cancel。旧会话保存进度并暂停；接收方直接带 `--task <id>` 继续。旧 `recovering`/handover 记录不再投影任何事实（该事实已删除），需要清理时 `wf repair`。

## 6. 不做

- 不批准规划、不 Check、不归档；`run create` 只建实例，不建任务（任务由 `run advance` 在首达步骤时建）。
- 不因“只有一个活动任务”推断当前对象。

## 7. 工作习惯与纪律

- 写命令一律带显式 `--task <id>`；不同聊天各带各的 id，不共享默认指针。`status` 不带 `--task` 列活动任务。
- 并行写同一项目时 `touch_paths` 用精确文件路径；目录 glob 只用于独占目录/单会话。同一文件相交不阻断（只作事实）；精确路径是为了少把对方改动算进你的交付面，不是门禁。
- 验证范围先取受影响面；需要全量回归时先确认对方改动状态（完整口径见 `wf-continue`「工作习惯」）。
- 运行纪律见 `session-flow.md`「运行约定」：对象由命令行给出；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。

## 8. 出口

- `WF_FLOW_CONFLICT`：日常运行期只表示 `.trellis/` 仍存在；完整集成面与迁移清单用 `status --deep`/安装/升级核对。先按一次性维护流程吸收 spec/已完成或共享 research/workspace 经验，写迁移记录并核 `acceptance_evidence=true`，再卸载 Trellis；未做完的 Trellis 任务忽略，不新建 Trellis 任务。清理后用 `status --deep` 核 `trellis.present=false` 并核对 `clues`。显式 `--task` 路径**同样**被阻断；只读/诊断、只读子命令与草稿/预览分支放行。
- `WF_EXECUTOR_UNCONFIRMED`：按 `session-flow` 的执行器段修正配置键或安装 Python>=3.11 后重跑；不换解释器重试同一条命令。
