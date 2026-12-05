---
name: wf-bootstrap
description: 人显式调用：存量项目首次建立基线、项目配置与初始 spec。
disable-model-invocation: true
user-invoked: true
---

# wf-bootstrap

在已启用的会话内做存量接入。产出是项目基线、项目配置与 spec 骨架；不接管既有开发流程。

## 步骤

1. 清点本地事实：代码、测试、已有文档、本地命令。命令缺失就写“缺失 + 核验出口”，不猜。
2. 起草接入 PRD（`task-new --kind bootstrap`），机读块列出触碰面（`.wf/baseline.md`、`.wf/project-config.json`、`.wf/spec/**`）与可立即运行的基本核验。
   **`python_executable` 的项目键按"提案→批准→写入→确认"顺序**：提案写键与值 → 人批准 → `baseline-apply` 写入 → 人在终端 `confirm-executor --scope project`（project 档确认要求键值已批准且已写入，"先确认再提案"会被 `WF_APPROVAL_MISSING` 挡回）。system/global 键是"先确认再配置"。写入未确认的项目键期间命令被 `WF_EXECUTOR_UNCONFIRMED` 阻断（`help`/`version` 仍可达），确认要求 TTY，AI 不能代确认。**该键可以不写**：未设置即按解析顺序回落到全局键、再回落系统 `python3`（§1.1「执行器解析」的合法默认），所以「配置要完整」不是写它的理由——只在人当场要指定解释器时才提案。解析顺序与失配后果见 session-flow「执行器」节（唯一论述位）。
3. 规划经人批准后 `task-start`；把基线/配置/spec 内容写进工作树；项目已有规则 spec 时，**触碰面无通配且无命中**才由开工入口自动记 `none`（`facts.curation_default` 可见）；含通配段不会自动记，需显式策展。有命中才逐条 `task-curate --spec <路径>`。先用 `baseline-apply` 的
   只读预览取 `proposal_digest`，请人对该摘要批准（决定文件的 `object_digest` **直接取 preview 回显的 facts.draft 预填值**，不必手抄摘要），
   再用同一批文件与人的批准决定成组落盘——提案由入口生成，不手写 proposal JSON。
   旗标拼写与示例见 `wf help baseline-apply`。
4. 从代码推断的技术事实标 `verified_at: extracted`，不伪造核实日期。
   起草的 spec 规则文件须带 frontmatter 结构（照 `.wf/templates/spec/rule.md` 骨架：
   `schema_version: 1`、`paths`、`status: "active"`、`verified_at`、`author`、`counterexample`）——
   缺 frontmatter 的规则会在 `baseline-apply` 写入时或 Check 读取时被拒，不会静默进入规则集。
5. `task-check` → 人调用 `wf-finish` → `archive`。

## 证据文件纪律

论述见 `wf-continue` 的「证据文件纪律」（唯一完整定义位，不在本文件另留清单）：按"谁生成"判断——入口产的结构不自建文件；人/模型填写的输入以 `wf help <命令>` 的 `inputs` 与 `--draft` 骨架为准。

## 不做

- 不读取、不改写其他框架（含 Trellis）的资产；Trellis 有效指令存在时先按 `wf-start` 的互斥出口处理。
  这不算违反：只读核对本项目自身的代码、提交与工作区状态是建立基线的份内事。
- 不把既有业务提交追认成本任务改动。
  这不算违反：在基线提案里如实登记既有提交的存在与归属（那是证据，不是追认）。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：身份只经信封或宿主映射通道；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。
