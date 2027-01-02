---
name: wf-code-review
description: Check 内使用：同会话顺序做标准轴与需求轴检查，分别给结论与依据。
disable-model-invocation: false
---

# wf-code-review

Check 的可选自审指引。双轴 notes 只作指引，不阻断 Check；形制成立（两轴结论 + 实际依据）才写入 `check.internal_review`，不成立记 `review_notes_problem` 事实、notes 不采用（仍不阻断 Check）；自审结论本身（pass/fail/undecided）也不阻断 Check，Check 通过只看验证与验收。

## 两轴

| 轴 | 看什么 | 结论要件 |
|---|---|---|
| 标准轴 | 契约/spec 一致性、错误处理、边界与可维护性、是否引入未批准依赖 | 结论 + 具体位置/证据 |
| 需求轴 | PRD 验收项逐条是否被实际覆盖、是否有未声明的行为变化 | 结论 + 逐条对应 |

## 做法

1. 逐条对照批准验收与当前 diff；指出未覆盖项，而不是泛泛评级。
2. 两轴分别给结论，不用一轴掩盖另一轴。
3. 发现的问题在范围内修复后重跑相关验证；旧结果不挪用。
4. **验证结果是证据，自审结论是你的判断**：可先用 `task-check --task <id> --prepare` 跑批准验证并留存证据（有人工验收项待办时 next 会指向 `--decision-draft`/`--decision` 入口，按它先给出人判答复）；需要 notes 时用 `task-check --task <id> --review-notes-draft` 取骨架，据证据写出 `standard`/`requirement` 结论（pass/fail/undecided）与实际 `basis`（骨架 TODO 占位不算依据）；骨架预填的 `check_anchor`/`content_digest` 必须与本次 Check 一致——改了交付或规划就重新取骨架，旧 notes 会被判输入问题丢弃。再 `task-check --task <id> --finalize --review-notes <文件>` 定稿。也可单段自审先行。notes 可选、普通/复杂任务都不阻断；自审结论不参与 Check 通过判据；测试通过不等于自审结论，不把 reviewer 报告当任务清单或修法说明。**Check 会按批准定义现场重跑所有必需验证**。
5. 按 `wf help task-check` 的 `--review-notes` 输入形状写双轴结论（字段形状以 help 为准，不在此复制）。

## 不做

- 不替代外部审查（复杂任务另开一个独立 reviewer 会话走 `wf-review`；人数与独立性是使用要求，不是机制门禁）。
  这不算违反：双轴结论写入 `check.internal_review` 是 Check 第 ④ 步的份内事，它补充而非替代独立审查。
- 不以「已审查」为由跳过必要验证。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 来源与差异

| 项 | 值 |
|---|---|
| 来源 | 同作者的通用 skill `code-review-expert`（**非本仓库资产**，位于用户全局 skill 库；路径随机器而异，不以路径作基线） |
| 许可 | 跟随本仓库（内部私有源；同作者资产，无第三方 NOTICE 义务） |
| 基线 | 适配基线＝该上游 `SKILL.md` 的内容摘要 `sha256:976a50590858d05edea95f3b6dfac126be79ec9f88aeb11bbc50a1ecce356379`；本副本为唯一发行件，上游改动不自动流入。换机或上游更新时先按摘要核对差异，再决定是否吸收 |
| 差异 | 双轴拆成同会话顺序两步，结论结构对齐 check.internal_review |
| 最近正例 | notes 是可选自审输入；写了才要求两轴结论（pass/fail/undecided）与实际依据成立（TODO 占位不算依据）；结论不阻断 Check，notes 本身也不阻断 Check |
| 最近反例 | 两轴只写结论不写实际依据，或照抄骨架 TODO 占位；这类输入按问题忽略（notes 不采用），Check 仍按验证/验收判定 |
