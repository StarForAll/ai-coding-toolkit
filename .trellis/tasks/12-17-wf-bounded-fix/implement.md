# 实施计划：wf 有边界修正一轮

> 基线：`HEAD e4d014eb`，tag `wf-v0.0.85`。不提交、不推送、不改版本、不手改 `docs/workflows/wf-release/`。
> 每批完成后先看 `git diff` 与目标测试，再进入下一批；任何失败先按六问判断。

## 0. 基线记录（改动前）

- [x] 记录 `git rev-parse HEAD`、`git status --short`、`git tag --list 'wf-v0.0.85'`。
- [x] 运行基线检查并保存输出（允许既有失败，但必须记录，避免把基线红算成本轮回归）：
  - `python3 scripts/validate-wf-docs.py`
  - `./scripts/validate-skills.sh`
  - `python3 scripts/validate-wf-design.py`
  - `python3 -m unittest`（wf 相关全量；若全量耗时过长，先记录命令与已知基线失败）
  - `python3 scripts/tests/wf_acceptance/run.py`
  - `python3 scripts/build-wf-release.py --verify-token-parity`
  - `python3 scripts/build-wf-release.py --verify`（基线应为绿；记录版本冻结后的预期变化）

## 1. 批 A：P1 + P7（发行资产与作者工具边界）

### P1
- [x] 复现/记录当前发行脚本暴露 `--nonce`/`--token-parity-check` 的事实。
- [x] `payload/bin/repair.py`、`payload/bin/uninstall.py`、`payload/install.py`：删除 `--nonce`、`--token-parity-check`、`PARITY_PREVIEW`、`token_parity_check`、`PreviewToken.issue` 的 `nonce` 参数及调用。
- [x] `scripts/build-wf-release.py`：`verify_token_parity` 改为作者侧行为检查（importlib 加载模块，比较 PreviewToken/preview_confirmation 输出），不再调用发行脚本测试旗标；保留/收紧 `verify_shared_blocks`。
- [x] 增加发行资产内部内容检查：核对资产摘要 + 禁止测试专用符号 + 不只查路径；在 `--verify` 或 `--verify-token-parity` 中执行并输出。
- [x] 更新 `scripts/tests/wf_runtime/test_preview_fingerprint.py`：去掉 parity 子进程测试，改为真实预览/确认行为；增加发行脚本无测试旗标断言。
- [x] 更新 `scripts/tests/wf_runtime/test_repair_restore.py`：去掉 `--nonce`，先取真实预览指纹再 apply；补错误指纹拒绝。
- [x] 更新 `docs/workflows/wf/README.md` §2/§4 与 `payload/workflows/maintenance-flow.md` 中 `--verify-token-parity`/`--nonce` 叙述。

### P7
- [x] `payload/lib/wflib/gates.py`：把 `required_step_specs`、`support_report` 移到作者侧（`scripts/wf_release_common.py` / `scripts/wf-dev-deploy.py`），删除运行时函数。
- [x] 更新 `scripts/wf_release_common.py:243`、`scripts/wf-dev-deploy.py:285` 及两条测试的导入/调用。
- [x] 删除 `repair.py` 未使用的 `maintenance_acquire`/`maintenance_release`/`maintenance_abort_marker` 死副本；保留 `maintenance_read`/`maintenance_write`。
- [x] 调整 `verify_shared_blocks` 与 `scripts/tests/wf_runtime/test_maintenance_marker.py`：只比较实际存在且被使用的共享块。
- [x] 在设计稿/机制稿/实现稿/索引登记 P7 评估结论（写者、消费者、失败出口、正反例）。
- [x] 运行 P1/P7 定向测试：`test_preview_fingerprint.py`、`test_repair_restore.py`、`test_maintenance_marker.py`、`test_w1_upgrade_path_identity.py`、`test_w3_hooks_sync.py`。

## 2. 批 B：P2 + P3 + P4（判定一致性与可观察性）

### P2
- [x] 在 `spec.py` 抽单一策展摘要判定（优先 `substantive_digest`，缺失回退整文件 `digest`）。
- [x] `tasks.py` 开工侧策展核对改用该判定；保留现有 reason/出口。
- [x] `review.py::curation_changed`/`assertion_index` 改用同一判定；删除只读整文件 `digest` 的旧路径。
- [x] 新增跨阶段一致性测试：同一规则仅排版变化 → 开工/Check/审查同结论；实质变化 → 三处同判「变」。

### P3
- [x] 端到端复现记录恢复 `--json` 的 `TypeError` 与普通预览 `--json` 混文本；保存命令/输出到任务证据。
- [x] `repair.py`：新增 `_preview_facts` 剥离 `__` 前缀键；JSON 模式不输出人类文本；普通/恢复预览都走同一 JSON 层。
- [x] 测试：`repair.py --restore ... --json` 与普通 `--json` 均可 `json.loads`；无 `__fresh__`；错误确认返回结构化 blocker。

### P4
- [x] `scope.py::cross_task_conflicts` 改用 `iter_tasks(root, include_archived=False)`；保留 `rework_of` 祖先按需 `load_task`。
- [x] `runs.py::_content_identity_problems`：先算 blob 身份，匹配即跳过摘要；仅回退路径计算 `head_digest`/`current`。
- [x] 真实计时前后对比：构造含活动任务与大量归档任务记录的临时项目，记录 `cross_task_conflicts` 耗时；用大文件 + blob 匹配记录测 `_content_identity_problems` 前后耗时；保存输出。
- [x] 定向测试：范围冲突、归档祖先、`runs` 内容身份相关测试。

## 3. 批 C：P5 + P6（死码与退役语义收尾）

### P5
- [x] 全域 grep 复核每个符号的消费者，记录证据；`LockMismatch` 保留。
- [x] 删除 `runs.py` `ROUND`、`_run_id_or_binding` 的 `write`、`_decision_bound_to_run`/`_step_skip_decision` 的 `definition_digest` 链；更新全部调用点。
- [x] 删除 `review.py` `slot_assignment` 的 `launch`、`evidence_identity_problem` 的 `file_digest`、`report_skeleton` 的 `launch`、`launch_preview` 的 `supplied_scope` 死赋值；更新调用点与测试。
- [x] 删除 `install.py` `OBSERVATION_KINDS`、`inside()`；更新测试/文档（若有）。
- [x] 运行相关测试并全量 grep 确认无残留调用。

### P6
- [x] `write_mark` 两处写者只保留 `action_id`；更新测试/文档中字段描述；确认 `projection.py`/`_chain_trailer` 仍正常。
- [x] `require_held_for` 改名为直接表达动作来源的函数（建议 `action_holder(ctx)`）；更新全部调用点与测试 patch。
- [x] `bind_task_for_write` 改名（建议 `task_write_entry`），保留返回形状与 `write_scope` 核验；更新调用点与注释。
- [x] 清理 `_touch_overlap_facts` 等处「写权」门禁话术；不改 `write_scope` 判定。
- [x] 运行 `test_projection.py`、`test_write_scope_gates.py`、`test_review_write_scope.py`、`test_stop_ownership.py` 等相关测试。

## 4. 批 D：P8 + P9（文档与交互）

### P8
- [x] 压缩 `session-flow` 旧身份文件段、`quick-reference` 退役命令、`instance-flow` 0.0.82 令牌叙述、`wf-finish` `legacy_isolated` 段为一句历史指针。
- [x] 修正 `skills/wf-finish/SKILL.md` 第 55 行附近 `subject` TODO 描述，按 `tasks.py` 预填现状。
- [x] 修正 `check.py` 3126–3147 邻近矛盾注释。
- [x] 同步设计稿/机制稿/索引中对应旧叙述（若涉及）。

### P9
- [x] 统一草稿路径解析：框架草稿默认 `.wf/.runtime/drafts/<task-id>/`；裸文件名/读取回退按 design §10.1；`facts.path` 绝对回显；更新 `_draft_output_path`、`_resolve_review_notes`、`resolve_input_path` 与测试。
- [x] 更新 `session-flow`/`quick-reference`/`wf-continue`/`wf-finish`/相关 help：用相对路径/裸文件名与 `facts.path`，删除绝对路径强制措辞。
- [x] 预览确认：TTY 可输入 `y`/`yes` 或 8 位指纹；非 TTY 仍必须 `--preview-digest`；共享 `preview_confirmation` 与三份脚本同步；更新测试与维护文档。
- [x] 审查体验：`review-context` next 与 `wf-review`/`wf-review-action`/`review-flow`/`quick-reference` 改为写完报告直接 `review-import --task <id>`，lint 可选；导入校验不变。
- [x] 更新 `test_path_resolution_20261203.py`、`test_preview_fingerprint.py`、审查相关测试。

## 5. 全量验证（批 E）

- [x] `python3 scripts/validate-wf-docs.py`
- [x] `./scripts/validate-skills.sh`
- [x] `python3 scripts/validate-wf-design.py`
- [x] `python3 -m unittest`（wf 相关全量）
- [x] `python3 scripts/tests/wf_acceptance/run.py`
- [x] `python3 scripts/build-wf-release.py --verify`
- [x] `python3 scripts/build-wf-release.py --verify-token-parity`
- [x] 发行资产内部内容检查（作者侧新增检查）单独运行并记录。
- [x] 复核最终 `git diff`（含文档/测试/生成物状态），确认未提交未推送、未改版本、未手改发行树。
- [x] 若 `--verify` 因源树领先于冻结的 0.0.85 发行树而失败，按事实报告命令、错误、影响与下一步（需人决定升版/重建），不修改发行树或 tag 掩盖。

## 6. D1–D8 呈报（只读，不实施）

- [x] 逐项整理证据、影响、两向出口：
  - D1 旧版任务/实例记录兼容；
  - D2 跨克隆违规来源证明；
  - D3 第二笔失败事实提交；
  - D4 Trellis 迁移退出日常运行时；
  - D5/D6 正常完成人调 finish / 任务级授权自动归档；
  - D7 复杂任务内审/外审职责等效合并；
  - D8 知识无更新自动记录持久化。
- [x] 不修改产品代码与设计稿来预判裁决；人裁后才按 T7 同批更新设计稿/机制稿/索引/验收行并实施已裁部分。

## 7. 风险文件与回滚点

- 高风险：`payload/bin/repair.py`、`payload/bin/uninstall.py`、`payload/install.py`、`scripts/build-wf-release.py`、`payload/lib/wflib/tasks.py`、`review.py`、`scope.py`、`runs.py`。
- 回滚点：每批完成后保留 `git diff` 输出；如发现方向错误，使用反向补丁或手工恢复该批改动，不使用会丢弃用户工作的强制 git 命令。
- 任何重命名（P6）与函数迁移（P7）先更新测试与调用点，再删旧符号；不做兼容别名。

## 8. 完成判据

- P1–P9 全部满足 PRD AC1–AC10。
- D1/D4 已按 2026-12-17 人裁实施；D2/D3、D5–D8 保持不变。
- 所有验证命令已运行并如实记录；最终 diff 已复核。
- 未提交、未推送、未改版本、未手改发行树。

## 9. D1：旧版任务/实例兼容退役（人裁）

- [x] `tasks.py` / `runs.py` 定义当前 schema 版本 2；新任务/新实例写入 2。
- [x] 增加 `task_legacy_problem` / `run_legacy_problem`，在 `write_scope` 与实例写入口拒绝旧 schema；只读 status/inspect 标 `legacy`。
- [x] 删除 P2 `substantive_digest` 缺失回退；更新 `test_spec_matched_curation.py` 为当前 schema only。
- [x] 删除 `_task_commit_plan` 的 `action.commit_plan` 回退、旧记录组身份/旧强制日志兼容、0.0.82 committer 令牌兼容；审查/实例入口按 task/run schema 拒绝。
- [x] `codes.json` 只更新 `WF_RECORD_INVALID` 的 legacy 出口说明（不新增/删除码）；设计稿 §5.3/§7.2、机制稿 schema、索引、验收场景同批更新。
- [x] 旧记录测试改为 legacy 拒绝/只读；新增写拒绝与只读标记断言。

## 10. D4 B：Trellis 迁移退出日常运行时

- [x] `trellis.py` 增加 `minimal_gate`；`cli.main` 改用 `minimal_gate`。
- [x] 完整 `gate`/`detect(deep=True)` 仅保留给安装、升级、`status --deep` 与一次性维护。
- [x] 更新 `session-flow`/`quick-reference`/skill/设计稿/机制稿/实现稿与验收行。
- [x] 新增测试：`.trellis/` 存在时日常写返回短 `WF_FLOW_CONFLICT`；`status --deep` 仍做完整检测；无 `.trellis/` 时日常写不调用完整迁移检测。

## 11. R1 第三轮审查修正

- [x] 修复纯文档规则 `substantive_digest: None` 被判旧记录；删除死参 `current_file_digest`；补纯规则回归。
- [x] D1 闭合：`verify resolve`/`authorize record`/`judgments add` 接 `write_scope`；`write_scope` 核关联 run schema；依赖/归档身份/旧步骤结果/旧 TDD/短号归属/旧结案边界清理；旧记录组函数移出 payload。
- [x] Check 锁边界：`run_check_scope`/`run_check_finish` 移出锁，回锁核对记录身份与全量摘要；更新结构测试与实现稿。
- [x] `run create`：显式 `--request-id` 幂等；裸创建同内容新建独立实例；更新帮助/机制稿/instance-flow/实现与测试。
- [x] 退出文案改具体复制/移走动作；补验证输入缺失/TDD/测试路径指引；记录未采纳的产品提议。

## 12. R2 第四轮审查修正

- [x] `write_scope` 拒绝已归档/终态普通任务；`verify resolve`/`authorize record`/`judgments add` 入口测试；保留原操作恢复入口。
- [x] `spec._active_dependencies` 跳过所有已归档/终态与旧 schema 任务；补异常归档依赖测试。
- [x] 修正 §1.1 “必须先 /wf-start”与“单人长期使用”；删除 `run create` 合成 `binding` 输出与帮助词面。
- [x] 修正 `closing.objects` 空列表/缺字段语义；更新机制与测试。

## 13. R3 第五轮审查修正

- [x] 字面触碰路径免全仓扫描；通配超限保留字面相交；旁系记录损坏列 unreadable。
- [x] 实例写当前任务前校验 schema（pause/resume/keep/finish/terminate/advance）。
- [x] `commits_since` 读取失败返回 None，`external_changes` 报 unreachable。
- [x] 纯文档 spec Check 锚点改用 `rule_digest`，与策展/审查统一。
- [x] 更新 session-flow/task-flow 指引边界并补回归测试。

## 14. R4 第六轮审查修正

- [x] 修复“当前任务展开成功、旁系展开失败”时返回空相交；保留字面相交并输出 `unexpanded` 未知事实。
- [x] 记录旧 schema 分支不删除的理由（D1 人裁），等待单独决定。

## 15. R5 第七轮审查修正

- [x] 更新 `record_versions` 为 task/run=2、installation/config/spec=1，删除 retired binding/preparation/writer。
- [x] 同步机制稿/实现稿并补发行构建测试。
- [x] 记录旧 schema 只读分支不删除的理由（D1 人裁）。

## 16. R6 第八轮审查修正

- [x] 明确 `record_versions.read` 与 legacy 只读诊断的语义边界，并同步机制稿/实现稿。
- [x] 审计旧 review 字段回退；记录当前输入依据，不按假设删除。
- [x] 记录旧 schema 只读展示仍按 D1 保留。
