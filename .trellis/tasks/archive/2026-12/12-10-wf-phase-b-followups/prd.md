# wf 后续候选：R6 人裁项、debug-ruling 残留与发行重建

## Goal

承接 `12-10-wf-phase-b-cleanup` 已明确登记但未实施的事项；每项单独取得人裁后再改，不与阶段 B 清理混批。

## Background

阶段 B 已完成事实/帮助/死代码/结构重写，验证通过；以下事项被明确排除或登记为后续，不在阶段 B 内改：

- `stop` 的“部分提交 + 部分保留”混合去向（需改 wip schema；2026-11-30 人裁维持单选）。
- `archive` 对 `preexisting_in_scope` 的默认提交口径（当前内容已变默认进 commits，文件粒度不可拆；改为默认阻断/显式接手会改变 2026-12-07 口径）。
- 审查缺口接受（`--gap-acceptance`）的收窄（只对承诺相关轴要求人接受缺口；涉及审查强度）。
- `runs.py` 实例子系统的冻结/裁剪（charter T2 目标，需 T6 使用数据）。
- Trellis 硬阻断的放宽（2026-12-10 人裁，属分发边界）。
- `debug-ruling` 在机制稿 §1.3/§11.2 表格与场景行中的历史 schema 残留（当前代码已不产生这些条目；彻底迁移需与失败计数表同批重写）。
- 下一版发行树重建与 `build-wf-release.py --verify`（阶段 B 未 bump 版本；源树先行提交，发行树待 release 重建）。

## Requirements

### R1 人裁项（逐项决定，不默认实施）

- R1.1 `stop` 混合去向：是否允许 per-path 处置（部分 commit + 部分 keep）；若允许，给出 wip schema 变更、决定文件形状、Check/归档消费点与回滚。
- R1.2 `archive` preexisting 默认：是否改为“内容已变默认阻断/要求显式 `--include-preexisting`”；给出对 2026-12-07 口径的影响与迁移说明。
- R1.3 review gap acceptance：是否只对 `acceptance`/`contract` 等承诺相关轴要求人接受；其余轴由主会话补证或标 advisory。
- R1.4 runs：是否冻结功能、只修 bug；以实际使用次数/步骤数/失败恢复次数为 T6 复审数据。
- R1.5 Trellis 硬阻断：是否维持 2026-12-10 人裁；若 wf 对外分发，是否需要安装前提示/迁移出口。

### R2 debug-ruling 历史 schema 清理

- R2.1 把机制稿 §1.3 的 `debug-ruling` 裁定/倍数段、§11.2 的 retrospective 触发与场景行中的历史描述，移到 §13 历史附录或删除。
- R2.2 正文只保留 `debug_declarations` 的 `{verification_id, failures}` 失败计数与 `debug_repeat` 诊断提醒；不产生裁定/倍数/复盘 required。
- R2.3 更新相关测试与场景断言；确认 `debug_repeat_triggers` 仍返回空、`cli.py` 仍拒绝 debug-ruling 决定。

### R3 发行重建

- R3.1 由人发起版本 bump（README 目标版本、build `--version`、release tag 同批）。
- R3.2 `python3 scripts/build-wf-release.py --version <new>` 重建发行树；`--verify` 逐字节通过。
- R3.3 `python3 scripts/verify-wf-release.py --version <new> --ref refs/tags/wf-v<new>` 七项核对通过；系统命令/附件按 release 流程处理。
- R3.4 不在本任务内推送或发布，除非人明确授权。

## Acceptance Criteria

- [x] A1 每个 R1 项都有明确的人裁结论（实施/拒绝/继续观察），并记录理由与影响；未获人裁的项不实施。
- [x] A2 机制稿正文不再把 debug-ruling 当当前机制；历史 schema 只在 §13 或只读兼容段出现。
- [x] A3 `validate-wf-design.py` 七项 + 覆盖率通过；相关 `wf_runtime`/`wf_review` 用例通过。
- [ ] A4 版本 bump 后发行树逐字节可复现；`build-wf-release.py --verify` 与 `verify-wf-release.py` 通过。（R3 由人手动执行；本任务不 bump、不重建，故不在归档前完成）
- [x] A5 未混入阶段 B 已归档任务的范围；提交已按授权执行，未推送。

## Out of Scope

- 不恢复会话写权/绑定/代次门禁。
- 不删除复杂任务审查、必要验证、人签完成门禁（charter T4）。
- 不在未获人裁时改 `stop`/`archive`/review 强度/runs/Trellis。

## Notes

- 本任务目前只登记候选，未进入设计/实施；`design.md`/`implement.md` 待 R1 人裁结论后再写。
- 阶段 B 证据与验证记录见归档任务 `.trellis/tasks/archive/2026-12/12-10-wf-phase-b-cleanup/`。

## Decisions（2026-12-10，人确认）

按 2026-12-10 指令“执行该任务后续操作，版本 bump 和重建发行树都由人手动执行”，R1 五项均按建议维持现状，不实施变更：

- **R1.1 `stop` 混合去向：拒绝实施。** 维持 2026-11-30 人裁的单选边界；改 wip schema 的收益没有真实使用证据支撑，成本与收工语义风险更高。
- **R1.2 `archive` preexisting 默认：拒绝实施。** 维持 2026-12-07 口径（内容已变默认进 commits）；改为默认阻断会改变近期口径并给每个含面内既存改动的任务增加摩擦。若需安全提示，另以事实/警告处理，不改默认。
- **R1.3 review gap acceptance 收窄：继续观察。** 维持现状；收窄会改变审查强度，先收集“非承诺轴缺口被用来放行”的证据，再单独立项。
- **R1.4 runs 冻结/裁剪：继续观察，冻结功能。** 只修 bug，不裁剪；以实例数/步骤数/失败恢复次数作为 T6 复审数据，暂不改代码。
- **R1.5 Trellis 硬阻断：维持 2026-12-10 人裁。** 若 wf 对外分发，安装前提示/迁移出口另立任务，不在本任务内改。
- **R3 版本 bump 与发行树重建：由人手动执行。** 本任务不 bump 版本、不重建发行树、不推送；`build-wf-release.py --verify` 的当前差异由该手动发行流程收口。

## Progress（2026-12-10）

- R2 已完成：机制稿正文只保留 `debug_declarations` 失败计数与 `debug_repeat` 诊断提醒；旧裁定/倍数 schema 收进 §13.2；相邻过期引用（`thresholds.json`、`gates.py` 注释、`tasks.py` 只读兼容说明、`wf-repair-loop`、实现稿输入通道表、`acceptance-fixtures.md` 场景行、设计稿 §4.4 复盘句）同批对齐。
- R2 验证：`validate-wf-design.py`、`validate-wf-docs.py`、`validate-skills.sh`、目标单测与 full 套件 `r79_tests`/`r80_tests`/`r85_tests`/`r86_tests`/`p5_v5` 通过；`build-wf-release.py --verify` 因未 bump 版本仍报预期差异（R3）。
- R1 五项按 2026-12-10 人确认维持现状（见 Decisions）；未实施变更。
- R3 未实施：版本 bump 与发行树重建由人手动执行；本任务未推送。
