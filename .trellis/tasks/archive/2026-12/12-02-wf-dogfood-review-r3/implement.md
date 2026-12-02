# 执行计划：wf 第三轮 dogfood 修正

> 顺序按「先机制、后投影、再文档」；每步先加/改用例，再改实现，最后跑定向回归。
> 任一步发现设计假设不成立，先回 `design.md`/`prd.md` 修正，不带病往下写。

## 0. 开工前基线（只读）

- [ ] 确认工作树干净、基线 `96ea1b0a`：
  `git status --short && git rev-parse --short HEAD`
- [ ] 记录相关文件基线：
  `git diff --stat`（应为空）
- [ ] 确认测试入口可用：
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_step_artifacts.py'`

## 1. R1 必需产物

- [ ] 改 `runs.py::_step_outputs`：输出项增 `required`（缺省 true）。
- [ ] 改 `runs.py` 定义校验：`output.required` 出现时必须 bool。
- [ ] 新增 `runs.py::_missing_required_outputs(step, outputs)`。
- [ ] 改 `runs.py::advance`：任务正常归档后、写 `satisfied` 前调用；缺失抛 `WF_DEPENDENCY_UNMET`，不写结果/不移游标。
- [ ] 改 `runs.py::cmd_run_finish`：对 `kind=satisfied` 重算并核 required，缺失并入 `WF_SEMANTIC_DECISION` facts。
- [ ] 用例 `scripts/tests/wf_runtime/test_step_artifacts.py`：
  - 产物存在 → 通过；
  - 产物缺失 → `WF_DEPENDENCY_UNMET`；
  - `required=false` 缺失 → 不阻断；
  - `run finish` 对旧 satisfied 缺产物 → 阻断。
- [ ] 验证：
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_step_artifacts.py'`

## 2. R2 外部证据

- [ ] 改 `check.py::_ai_external_problem`：抽匹配运行筛选，取最新匹配；最新非 passed 直接拒绝，不回头找旧 pass。
- [ ] 用例 `scripts/tests/wf_runtime/test_external_ai_evidence.py`：
  - 先 pass 后 fail（同内容/定义/提交后）→ AI 证据拒绝；
  - fail 后重跑 pass → 通过；
  - 旧 pass 在不同内容/定义 → 仍拒绝（既有用例保持）。
- [ ] 验证：
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_external_ai_evidence.py'`

## 3. R3 动作略过与版本

- [ ] 改 `runs.py::_skip_problems`：抽 `_one_skip_problems`，步骤与动作共用；动作 required=false ⇔ skip。
- [ ] 改 `runs.py::step_contract`：动作初始项加 `result_plan_version: None`。
- [ ] 改 `check.py::check_step_contract`：
  - waived 一律要求 `skip`；
  - 历史 waived 无 skip → pending，不加入 `waived_actions`；
  - 历史 done/waived 的 `result_plan_version` 与当前版本不符 → pending。
- [ ] 改 `check.py::apply_action_results`：写 `result_plan_version`。
- [ ] 用例 `scripts/tests/wf_runtime/test_step_contract.py`：
  - `required=false` 无 skip 的 waived → `waived_requires_skip_declaration`；
  - 有 skip 的 waived → 通过且人判点可移除；
  - 动作结果带版本；replan 后旧结果 pending；
  - 带当前版本重下 → 通过。
- [ ] 用例 `scripts/tests/wf_runtime/full/repro/definition-static-check.py` 或相邻定义校验夹具：动作 required=false 无 skip 被静态拒绝。
- [ ] 验证：
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_step_contract.py'`

## 4. R4 验证身份

- [ ] 在 `check.py` 新增 `verification_identity_problems(...)`。
- [ ] 改 `tasks.py::step_verification_problems` 调用该函数，替换三段重复判断。
- [ ] 改 `check.py::check_step_contract` 在项目文件检查后调用同一函数，合并 `missing_verifications`。
- [ ] 用例 `scripts/tests/wf_runtime/test_step_acceptance.py` / `test_r8_fixes.py`：
  - 批准侧 invocation 不一致仍拒绝（既有）；
  - Check 侧同一不一致 → `declared_verification_not_in_plan`；
  - plan `required=false` → 两处都拒绝；
  - 一致 → 两处都通过。
- [ ] 验证：
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_step_acceptance.py'`
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_r8_fixes.py'`

## 5. R5 收工投影

- [ ] 改 `tasks.py::_archive_draft`：用一次 `classify_candidates` + `delivery_set` 算 pending；新增 `preexisting_in_scope`、`deferred_suggestions`。
- [ ] 改 `skills/wf-finish/SKILL.md` 步骤 1：呈现这两项，不阻断。
- [ ] 用例 `scripts/tests/wf_runtime/test_archive_draft_debug_projection.py` 增断言：
  - 草稿含 `preexisting_in_scope`（构造开工前既有路径）；
  - 草稿含 `deferred_suggestions`（构造 main_reviews 记录）。
- [ ] 验证：
  `/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_archive_draft_debug_projection.py'`

## 6. R6 文档

- [ ] `docs/workflows/wf-framework-design.md`：
  - §1.1 指令分工（路由边界）；
  - §1.1 人签清单（handover）；
  - §4.2 外部变更（新失败）；
  - §4.2 工作区边界（草稿投影）；
  - §5.7 验证消费边界（同一身份）；
  - §5.8 推进/略过（必需输出、动作 skip/版本）；
  - §6.5 主会话复核（deferred 消费）。
- [ ] `docs/workflows/wf-framework-mechanism.md`：
  - 单 reviewer 复用条件；
  - 7.3 satisfied/run finish 的必需产物；
  - 外部证据最新匹配运行；
  - 动作 skip/`result_plan_version` 字段；
  - 验证身份单一判据；
  - 归档草稿投影字段。
- [ ] `docs/workflows/wf/payload/workflows/task-flow.md`：压缩重读动作。
- [ ] `docs/workflows/wf/skills/wf-continue/SKILL.md`：路由表改写（命令看 `status.next`）。
- [ ] `docs/workflows/wf/skills/wf-finish/SKILL.md`：步骤 1 呈现两项。
- [ ] 同步 `docs/workflows/wf-framework-design.index.md`（若新增/改变定义与消费点）。
- [ ] 验证：
  `/softwares/python/bin/python3 scripts/validate-wf-design.py`

## 7. 全量定向回归

- [ ] 清 pyc（按交付纪律 §4c）：
  `find docs/workflows/wf scripts/tests \( -name '*.pyc' -o -name '__pycache__' \) -prune -exec rm -rf {} +`
- [ ] 定向单测集合：
  ```
  /softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'
  ```
- [ ] 若改动触及 `check.py`/`runs.py` 公共路径，追加：
  `WF_SUITES="r68_tests r70_tests r71_tests" bash scripts/tests/wf_runtime/full/run_all.sh`
  （按实际 suite 选择；若 suite 名/expect 不匹配，先读 `units.json` 再选，不猜。）
- [ ] 检查 release 树未被改动：
  `git status --short docs/workflows/wf-release/`（应为空）
- [ ] 复核最终 diff：
  `git diff --stat && git diff -- docs/workflows/wf scripts/tests`

## 8. 交付前人工门禁

- [ ] 汇总：修复项、被否定项及理由、测试结果、兼容影响（旧实例动作结果/必需产物）、未改项。
- [ ] 给用户看最终 diff 与验证结果；**在用户明确同意前不 commit、不 push、不 archive**。
- [ ] 用户同意后，才按任务收尾流程提交本任务路径；提交前再次核对只暂存本任务改动。

## 回滚点

- 代码与测试是一组；文档是一组。若机制改动导致不可接受回归，先回退该组代码+测试，保留文档复核结论并在任务记录说明。
- 不触碰发行树与版本号，回滚不涉及 tag/安装记录。

## 9. 后续轮次执行与验证（r3 二次至十次审查）

- 逐轮修正与判定：`research/review-round2.md` … `review-round10.md`。
- 每轮后的验证记录（定向单测、双模 repro、全量单测、设计机检）：`research/verification.md` 的对应小节。
- 最终验证口径：`scripts/tests/wf_runtime` 全量 1866 项（1 项基线既有失败 `test_w3_session_identity`）；`instance-task-phases` 双模 repro 通过；`validate-wf-design.py` 七项检查 + 覆盖率通过。
- 未重建发行树、未改 `README.md` 目标版本、未改 `dev-manifest.json`。
