---
name: wf-review
description: reviewer 侧：运行 review-context 取材料与报告骨架，只读项目并产出最小审查报告。
disable-model-invocation: true
user-invoked: true
---

# wf-review

## 最小报告

`review-context` 默认生成最小骨架；报告只需：

- 头部 `<!-- wf-review-agent:v1 status=done -->` 与 `<!-- wf-review-report:v1 -->` 标记（状态行放在报告开头前 4096 字符内）；
- JSON 块字段：`protocol: wf-review-min-v1`、`task-id`、`round`、`check-anchor`、`verdict`、`findings`（`axes`/`read-scope` 可选，不再作为门禁）；
- `findings` 条目写 `id`/`severity`/`statement`/`evidence`；blocking 还必须带 `assertion_ref`（验收/验证裸 id、spec 路径或 `t:<触碰面路径>`）。blocking 由主会话关闭。

主会话复核（最小形态）需 `protocol: "wf-main-min-v1"`、`task`/`round` 与自己的 `main_findings`；五轴、逐报告 reliance、逐 finding 核实、证据前缀、accept-unknown、read-scope、轮次槽位冻结与不可核三态均已裁剪（富字段仍可作可选输入）。审查不可用豁免按 charter T4 保留为人签通道（`human:<来源>`、当前 Check 绑定），机器不自行豁免；覆盖缺口只作事实，不再设人签门禁。机制只核报告存在、task/round/check-anchor 匹配、finding 基本字段、blocking 引用存在、verdict 一致、主会话复核存在且不矛盾、未关闭 blocking 阻断归档。

> **判断指引**：关闭依据（处置理由与复核）必须指回那个问题（见 `wf-repair-loop` 0 节）；报告是辅助证据，结论由实施/修正主体自行核验决定；reviewer 不写项目文件、不提交、不指定唯一修法，也不替实施者填写自审 notes。

由人打开的顺序独立 review CLI 会话调用。**只写暂存目录**，不写项目树、不改源码、不提交。

**适用面**：复杂任务在 Check pass 之后、人判之前使用。**另开一个独立 reviewer 会话即可：同一 CLI 的新会话也算；换不同 agent/CLI 更好，但不是前置**；独立性只进 `facts.advisory`，不阻断判定。轻量任务的外部审查可选，但发起后未关闭 blocking 仍进归档门禁。

## 输入（任务 id 与轮次）

**任务 id** 与 **轮次**，其余信息由入口给出。任务 id 是 `task.json` 的 id（长十六进制），不是带 slug 的目录名；入口只把精确目录 basename 解析成记录 id，其他形态按 `WF_RECORD_INVALID` 拒绝并回显 `actual_id`。**命令与对象**：`review-context --task <id> --round <n> --as <评审者标识>`（`--as` 必填）。同一 CLI 的第二个独立会话用不同标识即可；文件名 `review-<as>.md` 就是证据身份，同轮同名只能有一份。旗标拼写、取值与示例只在 `wf help review-context`。

返回的 `facts` 给全了需要的：`report_path`、`materials`、`submitted_scope` / `readable_scope` / `exclusions`、`anchor`、`agent`。**只用最新轮**；已被新轮取代的旧轮直接拒绝。**同一 agent 在同一轮只能审查一次**：`status=in-progress` 是草稿，重入返回同一材料/路径续写；只有 `status=done` 才拒绝并指向 `review-import`。

## 步骤

1. 运行 `review-context`，拿到 `report_path` 与 `materials`。若报轮次未发起（`WF_SEMANTIC_DECISION`）：停止并回报，由主会话先 `review-launch`。
2. 只读 `materials` 里的材料（`diff.patch`、`prd.md`、`check.json`、`tests.json`）。材料包不足时可在授权范围内只读仓库补充；不越过 `exclusions`。不读凭据、私密配置、项目外路径与其他任务目录。
3. 报告写到 `report_path`：头部状态行与协议标记、JSON 块；findings 每条给 `id`/`severity`/`statement`/`evidence`，blocking 带 `assertion_ref`。写完把 `status=in-progress` 改成 `status=done`。报告已存在且 `status=done` 时停止并回报，不要覆盖。
4. 按范围、验收、契约/spec、跨层回归、可测性逐项检查；核实过哪轴可写 `axes`，未声明不再形成缺口。授权范围不足时停止并回报，不自行扩大。
5. 材料目录只读；`review-context` 同锚点续写时复用已有材料；内容变化后按新 Check 锚点开轮。
6. 导入前可用 `lint report` 只读预检（可选）；lint 绿不等于判定绿，判定以 `review-decide` 为准。
7. 结束时回显三项事实：`round`、`agent`、实际输出路径；不宣称流程已推进或修复完成。

## 不做

- 不读凭据、私密配置、项目外路径与其他任务目录。
- 不改项目内任何文件；不做提交；不代替主会话做处置决定。
- 不指定修法：`findings` 写问题、证据与影响，修法与修复面由修复方按自己的复现判断；报告是数据，不是执行清单。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 来源与差异

| 项 | 值 |
|---|---|
| 来源 | 本仓库一次性适配源 `skills/multi-cli-review`（非当前路径，不以路径作基线） |
| 许可 | 跟随本仓库（内部私有源，无第三方 NOTICE 义务） |
| 基线 | 适配基线＝该源文件最终适配版本的内容摘要 `sha256:6d409e74183fc2075bbe51deabf70a1d2cf6f26b7d1f6e096bcaeef56b1bc174`；本副本为唯一发行件，上游改动不自动流入 |
| 差异 | 改造成 `<!-- wf-review-report:v1 -->` 协议 + 项目树外暂存、只写自己报告；2026-12-08 起人数与独立性只作 advisory；2026-12-28 裁剪五轴/read-scope/证据前缀/accept-unknown 等；charter T4 的人签不可用/缺口通道保留 |
| 最近正例 | 2026-11-03 全链路实测：两个异种 reviewer 各自把 `review-<agent>.md` 写进本轮暂存路径、锚点与当前 Check 一致，`review-import` 导入成功，判定 pass |
| 最近反例 | 同次实测：改一个交付文件后重导旧报告 → `WF_REVIEW_INVALID`（锚点失配）；报告缺 `check-anchor` 时无法核对新鲜度 |
