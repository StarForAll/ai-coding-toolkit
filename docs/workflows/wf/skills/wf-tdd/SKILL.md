---
name: wf-tdd
description: 任务选择 TDD 时使用：针对真实行为取得红→绿证据（仅验收项显式要求时校验可采信证据；否则只作指引）。
disable-model-invocation: false
---

# wf-tdd

开关由项目缺省 + 任务取值决定，Plan 末与人批准同批确认。文档/调查类任务用独立可观察产物验证，不人为造失败命令。

**适用性怎么定**：Plan 机读块写可选 `tdd_applicability`（`code` 缺省 / `docs` / `investigation`），它随批准一起被人确认。
取 `docs`/`investigation` 时机制不要求红绿，改要求该对象的每条验收项都有可消费证据（命令通过或人判决定）；
**只有批准规划的验收项显式声明 `"requires_tdd_evidence": true`（且该验收项有非空 `verification_ids`）时，Check/归档才逐项要求可采信红绿证据并覆盖每条此类验收项引用验证 id 之一**（未覆盖/无已采信证据阻断）；数组逐条采信，必需验收已覆盖时附带的无效/有效可选条目不否决；只选择 TDD 策略（`plan.tdd=true`）或未声明该验收要求时不强制，可选写了仍核引用，不可采信只记未采信事实、不阻断。**判"这个对象算不算代码"是你的判断**，写进块里由人批；机制只核声明与证据形状。

## 做法

1. 先写针对目标行为的断言，运行并确认**因行为缺失**而失败（不是环境启动失败）。
   要让这次失败成为**可消费的红证据**，用 `task-check --run-verification <验证 id>` 跑它：
   该入口只跑这一条、只记一次运行（验证 id + 定义摘要 + 退出码 + 日志），不产生 Check 结论——
   **不必为了留痕提前跑整轮 Check**。
2. 最小实现使其通过；再补边界用例。
3. 把证据写进 **review-notes 文件顶层**的 `tdd_evidence`（字段形状见 `wf help task-check` 的
   `inputs.--review-notes.tdd_evidence`；`task-check --review-notes-draft` 在验收项要求时已含该块；
   Check 只把已采信条目记入 `check.tdd_evidence`，未采信条目随 `tdd_evidence_problem`/`tdd_evidence_status` 记事实）。`tdd_evidence` 是**数组**（每条覆盖一个验证项，可提交多条）；骨架里的数组条目是占位块：未要求 TDD 且不打算写证据就整块删除；
   验收项显式要求时缺失/保留 TODO 会按不可采信阻断 Check。`red_command_ref` 取那条失败运行的身份（验证 id），
   绿仍取**最终 Check** 里同一验证的通过运行。
4. `properties` 逐项说明：可红、确定性、快速、可无人执行。

## 不做

- 不把开关当全局强制，也不按任务类型自行开启。
- 不用生成测试凑数；不伪造红/绿运行记录。
  这不算违反：真实的红运行（`red_command_ref` 指向真实失败）正是证据的一部分；开关关闭或文档/调查类任务按独立可观察产物验证。

## Check 失效重跑后

交付或规则变化使旧 Check 失效（`WF_CHECK_STALE`/审查采纳/扩面）需要重跑 Check 时：
`tdd_evidence` 的红绿引用**按历史合并判**——红（`--run-verification` 的失败运行）与绿
（最终 Check 的通过运行）都在 `check_history` 与 `verification_runs` 的并集里找，旧红证据
不因重跑失效、不必重新制造；你只需确认引用的 verification_id 与定义没变（变了才按新定义
重新红一次）。绿引用在每次新 Check 后指最新那次通过运行。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 来源与差异

| 项 | 值 |
|---|---|
| 来源 | 同作者的通用 skill `test-driven-development`（**非本仓库资产**，位于用户全局 skill 库；路径随机器而异，不以路径作基线） |
| 许可 | 跟随本仓库（内部私有源；同作者资产，无第三方 NOTICE 义务） |
| 基线 | 适配基线＝该上游 `SKILL.md` 的内容摘要 `sha256:dee1ce863c7c9ac61406e587b31f1f6650346f610e17f1ca468cb54eecf02da0`；本副本为唯一发行件，上游改动不自动流入。换机或上游更新时先按摘要核对差异，再决定是否吸收 |
| 差异 | 红/绿压缩成 Check 间可核的运行引用（机制稿 §3.5 的 `tdd_evidence` 结构），不引入上游的自动提交句 |
| 最近正例 | 同一 `verification_id` 先有历史失败运行、再有本次通过运行，两段引用各自指向真实运行 |
| 最近反例 | 把「已写测试」当通过；或用文件内容检查当红、`print(2)` 当绿凑出红绿（跨验证项拼凑已被拒） |
| 最近反例 | 文档类任务硬造一条假红运行；正确做法是在批准时把 `tdd_applicability` 声明为 `docs` |
