---
name: wf-bootstrap
description: 人显式调用：存量项目首次建立基线、项目配置与初始 spec。
disable-model-invocation: true
user-invoked: true
---

# wf-bootstrap

在已选择 wf、对象由 `--task` 给出的会话内做存量接入。产出是项目基线、项目配置与 spec 骨架；不接管既有开发流程。

**与 Trellis 的边界**：wf 不与 Trellis 共存。首次接入任务必须一次性吸收有效规则并清理 `.trellis/` 与仍在加载 Trellis 的集成；清理完成前首次接入任务的 Check/归档被阻断是设计预期，不是需要绕过的兼容问题，也不要求保留 Trellis 并行运行。

**适用范围**：已有业务代码/测试/文档/本地命令的存量项目。只有空仓库、仅占位 README 或没有业务事实的项目走 `initialize`；不要用 bootstrap 代替 initialize（两者产物相同，但任务 kind 与入口不同）。

## 步骤

1. 清点本地事实：代码、测试、已有文档、本地命令。命令缺失就写“缺失 + 核验出口”，不猜。
2. 起草接入 PRD（`task-new --kind bootstrap`），机读块列出触碰面（`.wf/baseline.md`、`.wf/project-config.json`、`.wf/spec/**`）与可立即运行的基本核验。
   只有人要求由项目建议解释器时，才在基线提案列出 `python_executable`，批准后用
   `baseline-apply` 写入。使用该路径还需用户在仓库外登记同一绝对启动路径。
   未匹配时入口提示实际选择，已选路径失效时按 `WF_EXECUTOR_UNCONFIRMED` 的出口处理。
   默认选择和配置损坏的恢复见 session-flow「执行器」节。
3. 规划经人批准后 `task-start`；把基线/配置/spec 内容写进工作树；项目已有规则 spec 时，**触碰面无通配且无命中**才由开工入口自动记 `none`（`facts.curation_default` 可见）；含通配段不会自动记。**具体路径命中由机制登记策展**（`facts.curation_matched` 可见），只需 `spec --file`/`spec --matched` 读全；通配命中在 Check 按实际交付路径逐条 `task-curate`。先用 `baseline-apply --preview --out <文件>`
   把决定骨架直接落盘（`object_digest` 已预填；不带 `--out` 时取 facts.draft 的预填值），请人补 source/reason 后，
   用**同一批 `--files`** 与 `--decision <该文件>` 成组落盘——提案由入口生成，不手写 proposal JSON。
   旗标拼写与示例见 `wf help baseline-apply`。
4. 从代码推断的技术事实标 `verified_at: extracted`，不伪造核实日期。
   起草的 spec 规则文件须带 frontmatter 结构（照 `.wf/templates/spec/rule.md` 骨架：
   `schema_version: 1`、`paths`、`status: "active"`、`verified_at`、`author`、`counterexample`）——
   缺 frontmatter 的规则会在 `baseline-apply` 写入时或 Check 读取时被拒，不会静默进入规则集。
5. `task-check` → 人调用 `wf-finish` → `archive`。

## 证据文件纪律

论述见 `wf-continue` 的「证据文件纪律」（唯一完整定义位，不在本文件另留清单）：按"谁生成"判断——入口产的结构不自建文件；人/模型填写的输入以 `wf help <命令>` 的 `inputs` 与 `--draft` 骨架为准。

## 不做

- 首次接入时一次性迁移/清理 Trellis：只读盘点并吸收 `.trellis/spec/**/*.md` 中有效规则、已完成/共享 research 结论与 workspace 经验（jsonl 不吸收，journal 不整册搬运；未做完的 Trellis 任务忽略，不新建 Trellis 任务），写入 `.wf/spec`/`.wf/baseline.md` 后，按共享文件剥离、归属不明文件先备份/核对、Trellis 专属文件删除的分类清理 `.trellis/` 与仍在加载 Trellis 的集成；迁移记录在 `.trellis/spec` 仍在时补齐覆盖与去向。该迁移只在首次接入任务完成一次；完成后的普通任务不再检测 Trellis。**清理前被 `WF_FLOW_CONFLICT` 阻断是预期行为**（wf 不与 Trellis 共存），不是错误。
  这不算违反：只读核对本项目自身的代码、提交与工作区状态是建立基线的份内事。
- 不把既有业务提交追认成本任务改动。
  这不算违反：在基线提案里如实登记既有提交的存在与归属（那是证据，不是追认）。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。
