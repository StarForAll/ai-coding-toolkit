---
name: wf-code-review
description: Check 内使用：同会话顺序做标准轴与需求轴检查，分别给结论与依据。
disable-model-invocation: false
---

# wf-code-review

Check 的第 ④ 步（双轴内部审查）。结论写入 `check.internal_review`，作为 `--review-notes` 提交。

## 两轴

| 轴 | 看什么 | 结论要件 |
|---|---|---|
| 标准轴 | 契约/spec 一致性、错误处理、边界与可维护性、是否引入未批准依赖 | 结论 + 具体位置/证据 |
| 需求轴 | PRD 验收项逐条是否被实际覆盖、是否有未声明的行为变化 | 结论 + 逐条对应 |

## 做法

1. 逐条对照批准验收与当前 diff；指出未覆盖项，而不是泛泛评级。
2. 两轴分别给结论，不用一轴掩盖另一轴。
3. 发现的问题在范围内修复后重跑相关验证；旧结果不挪用。
4. **先拿到本轮验证证据，再写结论**：用 `task-check --review-notes-draft` 取骨架（`check_anchor`/`content_digest` 已按当前证据预填——修复、replan 换验收或 spec 更新后沿用旧 notes 会被 Check 以锚点不符拒掉）；需要针对性取证时用 `task-check --run-verification <id>` 留下带内容摘要的运行，据其结果写双轴结论，再跑 `task-check --review-notes`。**Check 会按批准定义现场重跑所有必需验证**——`--run-verification` 只作红证据与取证，不作 Check 的正式证据（复用会让"输入已变"的验证假通过）；预算时按"正式执行仍会发生"算。
   不要在结果未知时先写 pass、指望 Check 替你验证。**结论必须先于正式结果固定**：防止事后合理化
   （看到结果再改结论）。这条纪律不靠"省时间"来交换——`--prepare` 已经把"跑验证"与"写结论"分成两段，
   双轴结论写在两段之间即可，不必为它额外排期。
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
| 最近正例 | 两轴各有依据且结论为 pass，Check 才允许 pass |
| 最近反例 | 两轴只写结论不写依据；缺失时 Check 的通过判据无从核对 |
