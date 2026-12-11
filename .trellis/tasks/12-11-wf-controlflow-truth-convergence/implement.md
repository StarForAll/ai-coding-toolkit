# 执行计划：wf 控制流真值收敛与减法

> 上游：[prd.md](./prd.md)、[design.md](./design.md)。本文件只排执行顺序、验证命令与回滚点。
> 纪律：[Review-Phase Discipline](../../../.trellis/spec/guides/review-phase-discipline.md)（批准前只写文档）、[Proposal Self-Review](../../../.trellis/spec/guides/proposal-self-review.md)、[wf Delivery Discipline](../../../.trellis/spec/docs/wf-delivery-discipline.md) §15（零消费者删除前逐符号 grep）。

## 0. 前置与停点

1. 本规划经你审阅并明确批准后，才执行 `python3 ./.trellis/scripts/task.py start 12-11-wf-controlflow-truth-convergence --allow-empty-context`。
2. **停点 S0**：本文件写完即停，不改实现、不跑实现级验证。
3. **停点 S1**：B1 完成（机制低风险批）后停一次，报告 diff 与目标测试，等你确认再继续。
4. **停点 S2**：B4 的最高风险项（D11 维护脚本、D14 准备记录）逐项完成后停一次，报告三脚本 diff 与 `run_*` 测试，等你确认。
5. **停点 S3**：全部改完、全量验证通过后停，报告结果与未核实项；**提交与归档只在你明确同意后执行**。

## 1. 批次与顺序

### B0 基线（只读，5 分钟）

- 记录：`git status --short`、`git log -1 --oneline`、`python3 scripts/validate-wf-design.py`（保存输出）、`python3 scripts/validate-wf-docs.py`、`./scripts/validate-skills.sh`。
- 目的：出现回归时能区分"本来就有"与"本次引入"。
- 产出：任务记录 `research/b0-baseline.md`（只读事实，含命令与摘要行，不贴全文）。

### B1 机制低风险（R2 / R11）

| 步骤 | 文件 | 动作 |
|---|---|---|
| B1.1 | `payload/lib/wflib/check.py` | 新增 `VERIFICATION_INJECTED_ENV` 常量与 `clean_verification_env()`；只移除三个注入名 |
| B1.2 | `payload/lib/wflib/tasks.py` | 开工验证复用同一函数（唯一实现） |
| B1.3 | `payload/lib/wflib/tasks.py`、`check.py` | `WF_VERIFICATION_UNREADY` 三处产生点共用出口文案（补设施 / 收窄（人签）/ 暂停或异常归档） |
| B1.4 | `scripts/tests/wf_runtime/` | 新增 `test_verification_env.py`；扩 `test_optional_verification_readiness.py` 断言三条出口 |

**验证**：
```bash
python3 -m unittest scripts.tests.wf_runtime.test_verification_env
python3 -m unittest scripts.tests.wf_runtime.test_optional_verification_readiness
python3 -m unittest scripts.tests.wf_runtime.test_check_prepare_next
```

**回滚点**：B1 前的补丁 `/tmp/b1.patch`；回退用 `git apply -R`。

### B2 审查最小路径（R6 / R7 / R8）

| 步骤 | 文件 | 动作 |
|---|---|---|
| B2.1 | `payload/lib/wflib/review.py` | 缺口分支补 `uncovered_axes`/`covered_by`/`next`；`--main-review-draft` 的 next 文案 |
| B2.2 | `payload/lib/wflib/review.py` | 移除 `excluded-scope` 必填与 `exclusion_gaps` 两处调用；保留 read-scope 校验 |
| B2.3 | `payload/lib/wflib/review.py` | drift/stale 不再进 blockers/raise；导入记录写 `materials` 事实；context drift 时重建并记事实 |
| B2.4 | `payload/lib/wflib/tasks.py` | 归档前 `_materials_stale` 大段提示收敛为一行事实 |
| B2.5 | `skills/wf-review-action/SKILL.md`、`skills/wf-review/SKILL.md`、`payload/workflows/review-flow.md` | R6/R7/R8 的指引同步（只写判断 + 后果 + 指针） |
| B2.6 | `scripts/tests/wf_review/`、`wf_runtime/` | 更新 `test_review_minimal`、`test_main_review_draft_axes`、`test_report_boundary`、`test_material_baseline`、`test_lint_report`；新增"无 excluded-scope 可导入""drift 不阻断"两例 |

**验证**：
```bash
python3 -m unittest scripts.tests.wf_runtime.test_review_minimal
python3 -m unittest scripts.tests.wf_runtime.test_main_review_draft_axes
python3 -m unittest scripts.tests.wf_review.test_report_boundary
python3 -m unittest scripts.tests.wf_review.test_material_baseline
python3 -m unittest scripts.tests.wf_review.test_lint_report
```

**注意**：先跑现有用例确认红/绿基线，再改；每改一处跑对应文件。不得顺手改审查判定阈值。

### B3 文档真值与 §1.1（R1 / R4 / R5 / R12 / R13 / R15 前半）

顺序固定，避免指针互相踩：

1. **B3.1 R1**：重写机制稿 §11.2 `task.spec-loaded` 行、P 表行、后续段落与 §0.1 摘要（D2 口径）。
2. **B3.2 R12**：在 design 新增 §0.1「修订判据（唯一定义）」与 §4.6「人签与交人判据（唯一定义）」；按 design D1 映射表搬家；同步改所有指针（枚举清单见 §2）。
3. **B3.3 R4/R5**：design §4.2 一句、`wf-continue` 实施段一条、`quick-reference` 规划行改写。
4. **B3.4 R13**：两个流程标题；四项断言去重（保留唯一完整论述位，其余一句 + 指针）。
5. **B3.5 R15 前半**：索引新增两行、修正退役消费短语五行、按闸门第 8 条列 back-scan 清单并回写；`validate-wf-design.py` 加三项检查并在输出中自报。

**验证**：
```bash
python3 scripts/validate-wf-design.py
python3 scripts/validate-wf-docs.py
./scripts/validate-skills.sh
python3 -m unittest scripts.tests.test_validate_wf_design
```
（`test_validate_wf_design` 需先加上三个注入用例；B3.5 一并做。）

**回滚点**：§1.1 搬家单独一个补丁；索引与机检另一个补丁。若 checker 因新定义行失败，先修索引/定义标签，不放宽阈值。

### B4 减法（R3 / R9 / R10 / R14）

| 步骤 | 文件 | 动作 | 风险 |
|---|---|---|---|
| B4.1 | `check.py`、design §4.2、机制稿 §3.2/§8.1 | 扩 `CONFIG_ANCHOR_NON_JUDGMENT`（D4 清单） | 低 |
| B4.2 | `writer.py`、`gates.py`、`fingerprint.py`、`check.py`、`decisions.py`、`cli.py` | 删 `gates.debug_repeat_triggers`；`check.py:393` 改用 `paths_digest` 并删 `fingerprint.touch_paths_digest`；`cli.main` 捕获 `UnknownDomain` → `WF_RECORD_INVALID`。`lock.stat_*`、`writer.*`、`write_mark`/`original_digest`/`waiver.attestation_digest` **保留**（复核结论见 design D10） | 中 |
| B4.3 | `install.py`、`bin/repair.py`、`bin/uninstall.py`、机制稿 §10.3、`maintenance-flow.md`、design §7.3 | `--preview-digest` + 终端输入二选一；口径统一 | 中高 |
| B4.4 | `cli.py`、`runs.py`、`wf-start`、`instance-flow`、`session-flow`、design §3/§5.7、机制稿 §7.2、`protocol/project_data.json`、`scope.py` | 删除 `definition prepare` 与准备记录；legacy 目录只读声明 | 高 |

**验证**：
```bash
python3 -m unittest scripts.tests.wf_runtime.test_config_anchor_digest
python3 -m unittest scripts.tests.wf_runtime.test_decision_domains
python3 -m unittest scripts.tests.wf_runtime.test_lock
python3 -m unittest scripts.tests.test_build_wf_release
python3 -m unittest scripts.tests.wf_runtime.test_run_create
python3 -m unittest scripts.tests.wf_runtime.test_run_finish_skip
python3 -m unittest scripts.tests.wf_runtime.test_run_disposable
```
（B4.3 若 token parity 用例在 `test_build_wf_release.py`/`test_install_wf.py`，一并跑；B4.4 的 `test_preparation_lifecycle.py` 删除或改写成 legacy 忽略。）

**停点 S2**：B4.3 与 B4.4 各自完成后逐项报告 diff 与测试，等你确认再进 B5。

### B5 收口（R9 残留 / R15 收尾 / 全量）

1. 逐符号 grep（零消费者删除的验收）：
   ```bash
   for s in maintenance_acquire holder_ref initial_record debug_repeat_triggers touch_paths_digest; do
     echo "== $s"; grep -rn "$s" docs/workflows/wf/payload scripts | grep -v '/tests/' || echo "(none)"
   done
   ```
2. 枚举 back-scan：`grep -n "§0\.1\|§4\.6\|§1\.1" docs/workflows/wf-framework-design.md`，逐条确认是当前语义；索引两列同批核对。
3. 全量：
   ```bash
   python3 scripts/validate-wf-design.py
   python3 scripts/validate-wf-docs.py
   ./scripts/validate-skills.sh
   python3 -m unittest scripts.tests.test_validate_wf_design
   python3 -m unittest scripts.tests.wf_protocol.test_invariants
   python3 -m unittest discover -s scripts/tests/wf_runtime -t . -p 'test_*.py'
   ```
   （最后一条耗时较长；按仓库既有 runner/并行纪律执行，不独占夹具时再并行。）
4. 自审十条：按 [Proposal Self-Review](../../../.trellis/spec/guides/proposal-self-review.md) 报"发现 N 处、修了 X/Y/Z"，并列出剩余风险。
5. `git status` 核对：只含本任务规划/实现路径；`docs/workflows/wf-release/`、版本号、tag 未动。
6. **停点 S3**：报告结果，等提交授权。

## 2. §1.1 指针迁移枚举（back-scan 清单，执行时逐条勾）

| 位置 | 现指向 | 应指向 | 原因 |
|---|---|---|---|
| design §1.6 固定流转程序化 | §1.1 判据句/复审义务 | §0.1 | 判据句搬家 |
| design §2.2 能力边界 | §1.1 本地 spec 主路径 | §1.6 | 本地 spec 契约定义位 |
| design §3 存量 bootstrap | §1.1 本地 spec 契约 | §1.6 | 同上 |
| design §4.3 双轴例外 | §1.1 已登记例外 | §4.6 | 例外表搬家 |
| design §4.3 降级人签 | §1.1 人签清单 | §4.6 | 清单搬家 |
| design §4.4 只读观测 | §1.1 | §1.6 | 分支边界定义位 |
| design §5.4 只读观测 | §1.1 | §1.6 | 同上 |
| design §6.3 知识变更 | §1.1 本地 spec 契约 | §1.6 | 同上 |
| design §7.1 安装路径 | §1.1 分支边界 | §1.6 | 同上 |
| design §8.2 表行 | §1.1 分支边界 | §1.6 | 同上 |
| design §1.3 / §8.1 等 | §1.1 人签清单性质 | §4.6 | 清单搬家 |
| index 第 4/41/85/86/92/133 行等 | 退役消费短语 | 当前语义 | R15 |

## 3. 验证矩阵（交付前逐格）

| 维度 | 命令/证据 | 通过标准 |
|---|---|---|
| 设计机检 | `validate-wf-design.py` | 退出 0；≥90%；输出含新检查 |
| 文档一致性 | `validate-wf-docs.py` | 0 issues |
| skill 结构 | `validate-skills.sh` | 全部通过 |
| 机制行为 | B1/B2/B4 目标用例 | 全绿；红→绿有记录 |
| 全量回归 | `wf_runtime`/`wf_review`/`wf_protocol` | 无新增失败 |
| 范围 | `git status` | 只含计划路径 |
| 版本/发行 | `git diff --stat docs/workflows/wf-release` | 空；README 目标版本未变 |
| 索引 | 新增检查 + 人工枚举 | 无退役短语；定义行齐全 |

## 4. 明确不做（执行时防止顺手）

- 不改 charter 正文、Trellis 阻断、`.wf-lock`、K6、实例子系统。
- 不改 `verification_timeout_seconds` 的判定语义，不改提交授权/`--quote`/`--seen-digest`。
- 不新增 skill/层级/命令族/人签点。
- 不重建发行树、不改版本、不提交、不推送。
- 不顺手重构无关模块；每批 diff 只含本批 R 项。
