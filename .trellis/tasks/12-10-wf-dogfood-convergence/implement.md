# 执行计划：wf dogfood 收敛

> 顺序原则：先小后大、先修事实后删机制；每组改完立刻跑定向断言，最后跑全量与发行校验。
> 任何一步发现"实现与 PRD 冲突"，回 Plan 改 PRD 再继续，不带病往下做。

## 0. 基线与回退点

- [ ] 记录基线：`git status` 干净、`git rev-parse HEAD`、当前 `python3 scripts/validate-wf-design.py` 输出。
- [ ] 基线测试：`python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'`（单元层）
      记录既有失败（若有），后续只对比新增失败。
- [ ] 回退点：每组一个独立提交粒度（提交本身等用户授权）；未授权前用 `git diff` 分组复核。

## 1. G1 真值对齐（R1–R4 的机制部分）

- [ ] R1：改 `scope.contract_surface_condition` 的 `declared` 归一 + `tasks` 调用点错误码；
      新增/改写断言：`contract_changes: true` → facts `declared`、分级 complex；非法类型 → `WF_RECORD_INVALID`。
- [ ] R2：改 `payload/workflows/control-flow.md`、`skills/wf-continue/SKILL.md`；
      断言：两文件不再出现"记成 preexisting"的断言（文本断言测试或 doc-refs 检查）。
- [ ] R3：改 `authorize.py` 注释；删 `payload/protocol/redaction.baseline.json` 与
      `dev-manifest.json` 对应条目；跑 `scripts/wf-protocol-docs.py` 相关测试。
- [ ] 验证：`python3 -m unittest scripts.tests.wf_runtime.test_complexity_conditions`（或对应文件）
      + `python3 -m unittest scripts.tests.test_install_manifest`。

## 2. G2 减法：复盘与 attempts（R5–R6）

- [ ] R5：改 `gates.retrospective_triggers`（只留 rework）；改 `task-flow.md`、`knowledge-flow.md`、
      设计 §4.4/§6.5/§8.2；断言：`review_fail` 历史不再触发 required；返工仍触发。
- [ ] R6：改 `review.decide` 只写 `reviews.rounds[]`；删 `attempts` 写入与相关断言；
      旧记录读取兼容断言。
- [ ] 验证：`test_review_*`、`test_gates_*`、`test_retrospective*`（按实际文件名）。

## 3. G3 补足：TDD 推导与路径守卫（R10–R11）

- [ ] R10：改 `tasks` 的 `--review-notes-draft` 骨架（预填 red/green）；断言：有历史失败 → 预填；
      无历史失败 → TODO + 出口；`tdd_evidence_problem` 行为不变。
- [ ] R11：改 `cli.resolve_input_path` 与 `--out` 解析加 `.wf/tasks` 守卫；
      改 `session-flow` 三态段；断言：错目录拒绝、正确目录接受、无 `--task` 不启用。
- [ ] R12：改 `wf-review-action`/`wf-continue`/`review-flow` 的重复段；§1.1 默认规则补一句（与 R4 同批）。
- [ ] 验证：`test_review_notes*`、`test_path*`/`test_draft*`、`test_help_contract`。

## 4. G2 命令面：enable 与信封（R7–R8）

- [ ] R7：抽 `_doctor_facts`；`cmd_enable` 转发；删 `_enable_guards` 重复与 `check_platforms` 死分支；
      改 5 份文档的 enable 步骤句；断言：`enable`/`status` 的 doctor facts 同源。
- [ ] R8：删 `--envelope-last`/`--session`、缓存族、`remember_envelope`、`EXPLICIT_ENVELOPE_EXIT`、
      `explicit_session` 身份回退、`WF_HOST_ENVELOPE`；保留 stdin/`--envelope` 的 inputs；
      改 `session-flow`/`quick-reference`/help；断言：旧旗标 `WF_USAGE_INVALID`、inputs 仍可用。
- [ ] 验证：全量单元层（触面最大，必须全跑）+ `scripts/tests/wf_protocol`。

## 5. G2 清理：死代码（R9）

- [ ] 逐符号全域 grep（`payload`/`scripts`/`wf-cli`）→ 删除 → 跑全量看失败面 → 逐条判定
      "退役/改写/保留"（§17.6）。
- [ ] 明确保留：`writer.*` 维护面、`lock.holder_mark` 族（原因写进任务记录）。
- [ ] 验证：`python3 scripts/wf-dev-deploy.py --help`（导入不炸）+ 全量单元层。

## 6. G4 求值收敛（R13–R14）

- [ ] R13：改 `cmd_archive` 提交后段（identity+anchor 比对；`changes-persisted` + `nonstep` 照跑；
      不等即回退全量）；断言：正常归档 evaluate 只跑一次、内容在窗口内变化仍拒绝。
- [ ] R14（可选）：删 `step_anchor`/`anchor` 回显；若 `r79_tests` 或 once 重入语义依赖则回退并记录。
- [ ] 验证：`test_archive_*`、`test_terminal_release`、`r59`/`r75`/`r76` 套件。

## 7. G1 文档重写（R4）

- [ ] §1.1 四处表述修改；§4.3 结构拆分（逐句保留）；§1.6 重复句改指针。
- [ ] 同批更新 `wf-framework-design.index.md` 反查列；跑 `python3 scripts/validate-wf-design.py`。
- [ ] 若 `check_consume` 报缺项，逐行补语义消费点（不手填词面候选）。

## 8. 全量验收

```bash
python3 scripts/validate-wf-design.py
python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'
python3 -m unittest discover -s scripts/tests/wf_review -p 'test_*.py'
python3 -m unittest discover -s scripts/tests/wf_protocol -p 'test_*.py'
python3 -m unittest discover -s scripts/tests -p 'test_*.py'
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py        # 若存在
python3 scripts/build-wf-release.py --verify-token-parity
# 发行树不重建（版本/tag 由人 bump）；bump 前 --verify 预期失败，记入待发行项
WF_SUITES="<受影响套件>" bash scripts/tests/wf_runtime/full/run_all.sh
```

- [ ] 所有失败要么修掉，要么在任务记录写明"与本次改动无关的基线失败 + 证据"。
- [ ] `git status` 复核：只含本任务文件；发行树若重建，确认是 `--verify` 的字节复现而不是手改。
- [ ] 汇总 diff 自审：无调试残留、无 TODO、无未使用 import。

## 9. 收尾（等用户同意后）

- [ ] 更新 `.trellis/spec/docs/wf-delivery-discipline.md`（新增本轮的收敛契约，若适用）。
- [ ] 任务记录写处置表：采纳/驳回/已过期、删除符号清单与保留理由。
- [ ] 提交（仅用户同意后）+ `/trellis-finish-work`。

## 执行结果（2026-12-10）

已完成：R1–R13（R14 按预设回退条件不做，见 design.md）。验证：

| 检查 | 结果 |
|---|---|
| `python3 scripts/validate-wf-design.py` | OK（定义/消费 100%、输入摘要 4/4、二值 94/94、三档 13/13） |
| `wf_runtime` 单元层 | 2165 tests OK（skipped 45） |
| `wf_review` | 481 tests OK |
| `wf_protocol` | 8 tests OK（顺手补 `WF_NOT_ENABLED` 表行，HEAD 上该测试本就红） |
| `scripts/tests` 顶层 | 116 tests OK |
| `validate-skills.sh` / `validate-wf-docs.py` / `check-doc-refs.py` | OK / OK / 0 problems |
| `build-wf-release.py --verify-token-parity` | OK |
| flow 套件 `cp3/r70/r71/r79/p5_v1/f1_ordinary` | 全部 rc=0、GATE-OK |
| review repro 组（green） | 17/17 |

基线失败（与本次无关，已用 HEAD worktree 复现）：`f1_candidate_smoke` 在 dev 源树按设计需要"候选发行"批次跑；
`build-wf-release.py --verify` 在版本 bump 前预期差异（发行树不重建）。

待办：R14（step_anchor）、`workspace_exclusions` 简化、槽位份数、发行树重建（人发起版本 bump）。

## 第三轮外部审查复核后的修正与验证（2026-12-10 晚）

采纳并修正：归档快速路径补 PRD 状态（`_archive_state`）、TDD 红候选按定义摘要筛、
面外新增路径进收工摘要、`spec_output_codepoints` 移出检查锚点、`knowledge-flow` 截断口径、
机制稿四处旧语义、`failed_rounds` 改为不写（历史由 `rounds[]` 承载）。
安全清理：`actions.ACTION_FIELDS`、`config.user_dir/global_config_path`、
`projection.cache_path` 与缓存核对分支、`lock`/`actions` 未用 import。
驳回：`writer.*`/`maintenance.append`/`templates.FORMATS`/`LockMismatch` 有真实消费者
（审查只搜了 wflib）；治理面 `prefix-unexcluded` 维持设计权衡；lock 存活探测族暂缓
（`proc_start` 是 repair/uninstall 对拍基准）。

验证（本轮修正后重跑）：

| 检查 | 结果 |
|---|---|
| `wf_runtime` 单元层 | 2171 tests OK（skipped 45） |
| `wf_review` / `wf_protocol` | 480 OK / 8 OK |
| `scripts/tests` 顶层 | 116 OK |
| `validate-wf-design.py` / `validate-wf-docs.py` / `validate-skills.sh` / `check-doc-refs.py` | 全绿 |
| `--verify-token-parity` | OK |
| flow `cp3/r70/r71/r79/p5_v1/f1_ordinary` | 全部 rc=0、GATE-OK |
| review repro 组（green） | 17/17 |

一次非复现失败：`test_release_maintenance.CheckpointTest.test_bad_journal_manual_reset_then_rebuild`
在首轮全量中失败一次，单跑与随后全量重跑均通过；与本次改动无调用关系（release 维护 journal），
登记为 flaky 观察项，未改代码。

## 剩余待办执行结果（2026-12-10 晚）

- **R14**：`gates.step_anchor`、回执 `anchor` 字段与 findings 回显删除；`r79` 改为期次/回执形状断言；
  机制稿哈希域表与回执 schema 同批去掉 `wf-step-anchor-v1`。
- **锁**：只删测试专用读口 `holder_mark`（`proc_start` 等是锁文件持锁者事实的活实现）；r75/r76 改读锁文件/`/proc`，
  `r75` 的 expect 9→8；`test_writer_dead_reset` 保留解析与 repair/uninstall 对拍并改写 docstring。
- **审查协议**：取消份数声明（`reviewers` 接受但忽略、`slots` 仅旧请求兼容）；新轮 `slots=[]`、
  `review-context` 读本轮公共 `request.json`、`review-import` 以 agent 名为身份、删除 launch-time `single_reviewer`；
  材料五态与主会话复核双形态经复核**驳回删除**（前者是证据完整性、后者是一套校验器的可选字段）。
- **版本/发行树**：README 目标版本 → 0.0.60；`build-wf-release.py --version 0.0.60` 重建 74 个资产；
  `--verify` 字节复现通过；`verify-wf-release.py` 与 tag/推送留待提交授权后同批执行。
- **观察项**：`workspace_exclusions` 简化、治理面 `paths` 旋钮仍为人所有/无证据，未改。

验证（本轮全部改动后重跑）：`wf_runtime` 2171 OK、`wf_review` 480 OK、`wf_protocol` 8 OK；
`validate-wf-design` 绿；flow 套件与 review repro 见下。
