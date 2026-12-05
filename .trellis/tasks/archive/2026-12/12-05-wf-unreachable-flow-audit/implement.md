# 执行计划：wf 控制流可达性审计与规则

## 0. 前置

- [ ] 确认工作区现状：`git status --short` 记录用户已有改动基线（66 项），全程不覆盖、不回退。
- [ ] 确认只读边界：不改 `docs/workflows/wf/payload/**`、`dev-manifest.json`、`docs/workflows/wf-release/**`。

## 1. 静态清点（机械化，先出矩阵再读代码）

- [ ] 1.1 码表矩阵：`protocol/codes.json` × 源码 `raise *Error("<CODE>")` / 返回 / 消费 / 测试引用；输出 `research/audit/out/codes.json`。
- [ ] 1.2 命令矩阵：`cli.COMMANDS` × `cmd_*` 定义 × 子命令分派 × 测试引用；输出 `out/commands.json`。
- [ ] 1.3 状态写入矩阵：`status/phase/terminal/paused/suspended/execution.*` 写入点 × `states.json.transitions`；输出 `out/states.json`。
- [ ] 1.4 配置键矩阵：`thresholds.json`/`repo_rules.json`/`tournament*`/`redaction*.json` 键 × 读取方 × 产生方；输出 `out/keys.json`。
- [ ] 1.5 文档步骤矩阵：`payload/workflows/*.md` 声明的步骤/可略条件/替代 × `runs.py` 的类型与校验；输出 `out/steps.json`。

## 2. 逐层人工核（按 L0→L5，每层产出候选清单）

- [ ] 2.1 L0：41 个码逐个定性；无 raise 的码区分"结果码/文档码/死码"。
- [ ] 2.2 L1：48 个命令 + 子命令逐个核 handler 与前置门禁；找出被前置改成恒假的分支。
- [ ] 2.3 L2：`gates.py`/`actions.py`/`decisions.py`/`scope.py` 的分支与档位；`unknown/pending` 是否有产生方。
- [ ] 2.4 L3：迁移可达性；`phase=check`、`keeps_position`、`terminal.abnormal` 三条重点核。
- [ ] 2.5 L4：恢复/交接/终止/升级/卸载/repair 路径；与 `analysis/backlog-controlflow-round1.md`、`dogfood-*` 交叉。
- [ ] 2.6 L5：文档与模板声明 vs 运行时消费；技能指令里的死出口。

## 3. 证据固化

- [ ] 3.1 每条 C/D 项：`file:line` + 守卫 + 调用方清单 + 反例尝试（最小场景或排除该场景的条款）。
- [ ] 3.2 每条 D 项在报告中写"已检查调用方"清单；调用点不可穷举时自动降 E。
- [ ] 3.3 抽 3–5 条最硬的 D/C 项做运行时复核（只读：跑现有夹具/构造临时项目在 `/tmp`，不写工作区）。
- [ ] 3.4 汇总：按档计数、按层分布、按影响面排序。

## 4. 报告

- [ ] 4.1 写 `docs/workflows/wf/analysis/controlflow-unreachable-audit.md`：摘要 → 清点表 → 逐项判定 → 待裁项 → 边界与未覆盖。
- [ ] 4.2 报告附重跑命令与输出路径；写明行号可能漂移的基线提交。
- [ ] 4.3 待裁项只登记（结论/证据/建议/影响面），不落实现。

## 5. 规则

- [ ] 5.1 在 `.trellis/spec/docs/wf-delivery-discipline.md` 末尾按既有体例新增一节（Scope/Trigger、Contract、边界矩阵、Good/Base/Bad、可机检点）。
- [ ] 5.2 在 `.trellis/spec/docs/index.md` 的 `wf 模块交付纪律` 条目登记该节。
- [ ] 5.3 自查与 charter T4/T5/T6 的一致性：列"不受本条约束的必要控制面"，附一个"不得用本条删异常出口"的反例。

## 6. 验证

- [ ] 6.1 `git status --short`：确认 `payload/**`、`dev-manifest.json`、`wf-release/**` 零改动；用户原有改动未被动。
- [ ] 6.2 `git diff --stat` 与 `git diff` 逐行复核新增文档。
- [ ] 6.3 跑文档相关校验：`python3 scripts/validate-wf-design.py`（若存在且只读）、`python3 trellis-library/cli.py validate --strict-warnings`（若不涉及库资产则记录未跑理由）。
- [ ] 6.4 重跑 `research/audit/*.py` 确认报告数字与输出一致。
- [ ] 6.5 报告自检：没有把"测试未覆盖"写成"不可达"；D 档均有调用方清单。

## 7. 回退点

- 报告与规则均为新增/追加文本；如结论被否，删除任务目录与新增节、撤销 index 登记即可，不涉及代码回退。
