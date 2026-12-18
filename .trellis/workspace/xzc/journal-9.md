# Journal - xzc (Part 9)

> Continuation from `journal-8.md` (archived at ~2000 lines)
> Started: 2026-12-11

---



## Session 442: wf phase-b：提交一致性、C3 分档与三项减法收口
<!-- trellis-session: v=2 fp=3cd5b50914af93b4 -->

**Date**: 2026-12-11
**Task**: wf phase-b：提交一致性、C3 分档与三项减法收口
**Branch**: `main`

### Summary

按用户四轮回审判定执行：批次 A（归档内容身份 mode+blob 三处同口径、拒绝不动索引、提交失败按快照恢复、逐路径归属证据、stop 显式对象）、批次 B（C3 按 pass 判定覆盖分档 + 迟到报告 fail-closed、处置枚举 resolved/invalid/deferred/rejected、repo_rules 任务级路径授权）、批次 C（排除说明/§1.1/退役概念/lint warning/速查分页）；并按人裁补 R8 spec-update 知识面固定职责（含 Check 声明门禁同口径豁免）与 R9 复杂度提示降级。验证：unittest 2937 例 OK，四个验证器全绿，发行树未重建（--verify 报 22 文件差异）。

### Git Commits

| Hash | Message |
|------|---------|
| `a51fde74` | fix(wf): 归档提交一致性与 phase-b 减法收口 |

### Status

[OK] **Completed**


## Session 443: wf 控制流真值收敛与机制退役（12-11）
<!-- trellis-session: v=2 fp=313b8596898c07bb -->

**Date**: 2026-12-11
**Task**: wf 控制流真值收敛与机制退役（12-11）
**Branch**: `main`

### Summary

完成 12-11-wf-controlflow-truth-convergence：审查最小路径（材料漂移只作事实、报告去 excluded-scope、缺口两出口）、验证未就绪三出口与验证环境只清注入面、预览指纹并接通系统命令、准备记录/definition prepare 退役、§1.1 拆分为 §0.1/§4.6、机制稿 §11.2 真值与索引/机检同步；新增退役词/所有权/索引/states 子命令/共享块同源机检。verify: validate-wf-design/docs/skills rc=0；wf_cli 58、wf_review 483、wf_protocol 8、wf_runtime 全量 OK(skipped=43)；token parity OK。

### Git Commits

| Hash | Message |
|------|---------|
| `723e4db7` | fix(wf): 控制流真值收敛与机制退役（R1–R15） |

### Status

[OK] **Completed**


## Session 444: wf 控制流可用性收敛（阶段 B）
<!-- trellis-session: v=2 fp=f72e30049ab34ffc -->

**Date**: 2026-12-12
**Task**: wf 控制流可用性收敛（阶段 B）
**Branch**: `main`

### Summary

完成 R1–R5：文档 enable/bind 语义对齐、审查独立性收敛与最小/严格复核分层、任务目录名结构化出口、五个零引用函数清理；补齐 §1.1 形态、归属唯一性（含存量短号）、最小复核 adopt 采信、launch 身份提示与历史 spec 节超代指针；validators 全绿、全量单测 2984 例 OK。

### Git Commits

| Hash | Message |
|------|---------|
| `e4f0cf06` | fix(wf): 控制流可用性收敛（阶段 B，R1–R5） |

### Status

[OK] **Completed**


## Session 445: wf 机制减法与审查轮次语义收敛（阶段 B，R1–R12）
<!-- trellis-session: v=2 fp=9732be0f8c03dc22 -->

**Date**: 2026-12-12
**Task**: wf 机制减法与审查轮次语义收敛（阶段 B，R1–R12）
**Branch**: `main`

### Summary

按 12-12-wf-mechanism-subtraction 执行 R1–R12：删除无消费点机制（人工调试声明链、材料身份子系统、份数/槽位声明、write_release 事实）；修死路与反人类步骤（run create 中断续做先于判重、终态重入不编造补释放、plan-q 只要求唯一、task-resume 保留 WIP 变化只作事实、run resume 默认恢复本次暂停任务、裸 task-new 按内容身份续做）；repair_scope 增 C3 出口与 final_gate 同源；pass 后采纳不再强制新轮；旧读取面删除或 fail-closed 收紧。同批改写设计稿/机制稿/实现稿/workflows/skills、full 套件与 repro 夹具，并扩展两个校验器的退役词面。R13 未纳入；宽 glob 归属与返工复盘 required 步骤判为需人裁的决策项。验证：T0 2980 通过、T2 与基线 FAIL 集合一致、四校验器全绿。

### Git Commits

| Hash | Message |
|------|---------|
| `55a44333` | fix(wf): 机制减法与审查轮次语义收敛（阶段 B，R1–R12） |

### Status

[OK] **Completed**


## Session 446: 退役 wf 旧兼容层并收敛审查采纳
<!-- trellis-session: v=2 fp=ac00081280c080c3 -->

**Date**: 2026-12-13
**Task**: 退役 wf 旧兼容层并收敛审查采纳
**Branch**: `main`

### Summary

退役 writer/session/旧协议兼容面，收敛审查采纳与维护回执；T0 2975 通过，全量 --full --repro 82/82 GATE-OK，设计/文档/技能校验全绿。

### Git Commits

| Hash | Message |
|------|---------|
| `0027809e` | fix(wf): 退役旧兼容层并收敛审查采纳与维护回执 |

### Status

[OK] **Completed**


## Session 447: wf bounded fix: schema, check, run, scope and release metadata
<!-- trellis-session: v=2 fp=f59bbf31910f469e -->

**Date**: 2026-12-18
**Task**: wf bounded fix: schema, check, run, scope and release metadata
**Branch**: `main`

### Summary

完成 wf 有边界修正：D1/D4、纯文档规则策展/Check 锚点、Check 锁边界、run create 请求身份、归档/终态冻结、spec 依赖、触碰面展开与旧 schema 边界、record_versions 对齐；单测 3107 OK、验收 100/100、full-runner 9/9 GATE-OK、文档/技能/设计/令牌一致性校验通过。未升版本、未改发行树、未推送。

### Git Commits

| Hash | Message |
|------|---------|
| `dda95e97` | wf: bound schema, check, run and scope fixes |
| `e12381f2` | docs: align wf design, mechanism and guidance |
| `63890295` | chore(trellis): record wf bounded fix task |

### Status

[OK] **Completed**
