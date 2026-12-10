# 执行计划：wf 后续候选——debug-ruling 历史 schema 清理

## 0. 开始前

- [x] 读取 `.trellis/spec/docs/index.md`、`.trellis/spec/docs/wf-design-revision-gate.md`、`.trellis/spec/docs/wf-delivery-discipline.md` §6/§15/§17。
- [x] `git status` 记录：本任务目录未跟踪，工作区无其他未提交改动。
- [x] 确认本批只做 R2；R1 五项与 R3 版本 bump/发行树重建不触碰。
- [x] 记录基线：`python3 scripts/validate-wf-design.py` 与 `scripts/validate-wf-docs.py` 当前通过。

## 1. 机制稿正文清理（R2.1/R2.2）

- [x] §1.3：保留 `execution.debug_declarations` 的失败计数 schema 与三源合并口径；删除 `debug-ruling` 裁定/倍数/Decision/覆盖语义/Execute 兜底裁定段；正文用一句“旧记录只读，历史 schema 见 §13.2”收口。
- [x] §0.1：两行契约登记去掉“不含 debug-ruling 裁定条目”“裁定转正为触发事实”等当前机制表述。
- [x] §3.5：`check_history` 段改为三源合并，并写明只服务诊断提醒。
- [x] §7.1：局部 id 保留前缀只留 `plan-q-`；删除 `debug-ruling-<verification_id>-<multiple>` 的拼接理由。
- [x] §8.1：`debug_repeat_threshold` 只描述诊断提醒、`unavailable` 降级与重建来源；删除裁定/倍数/严格校验。
- [x] §11.2：`task.retrospective-done` 的 gate 行与 P 行只留 rework/review_fail；删除 debug 裁定/倍数/转正/兜底段。
- [x] §12.2/§12.4：计数场景行与最小验证第 5 项改为诊断口径，不再写倍数/裁定。
- [x] §13：新增 `13.2 debug-ruling 裁定与倍数（2026-12-07 前）`，登记旧 schema、覆盖语义、`facts.debug_ruled_different`、严格阈值、保留前缀与唯一只读兼容读取。

## 2. 相邻过期引用（R2.2/R2.3）

- [x] `payload/protocol/thresholds.json`：consumer 删除“裁定倍数校验仍严格拒绝”。
- [x] `payload/lib/wflib/gates.py`：计数段注释改为“§1.3 计数合并、§8.1 阈值”。
- [x] `payload/lib/wflib/tasks.py`：`retrospective_evidence_problems` 文档串/注释标明旧记录只读兼容。
- [x] `skills/wf-repair-loop/SKILL.md`：归档门禁清单删除“debug 未裁”。
- [x] `wf-framework-implementation.md`：输入通道表的“声明与裁定”改为“声明（失败计数）”，落点只留 `execution.debug_declarations`。

## 3. 测试与断言（R2.3）

- [x] 新增文档回归断言：机制稿正文（§13 之前）不得出现未标“退役”的 `debug-ruling`。
- [x] 确认既有断言仍绿：`test_debug_threshold_lazy`（`debug_repeat_triggers` 为空、`debug-ruling` 不消费、Check 不读严格阈值）、`test_archive_draft_debug_projection`（无 `debug_ruled_different`）、`test_decision_domains`（`debug_ruling` 域已不在登记表）。
- [x] 如 `retrospective_evidence_problems` 的旧记录测试因文档改动需要措辞调整，只改断言说明，不改判定。

## 4. 验证命令

- [x] `/softwares/python/bin/python3 scripts/validate-wf-design.py`
- [x] `/softwares/python/bin/python3 scripts/validate-wf-docs.py`
- [x] `./scripts/validate-skills.sh`
- [x] `/softwares/python/bin/python3 -m unittest scripts.tests.wf_runtime.test_debug_threshold_lazy scripts.tests.wf_runtime.test_archive_draft_debug_projection scripts.tests.wf_runtime.test_decision_domains scripts.tests.test_wf_docs_consistency scripts.tests.test_validate_wf_design`
- [x] 相关 full 套件：`r79_tests`、`r80_tests`、`r85_tests`、`r86_tests`、`p5_v5`（按 `run_all.sh` 的 pyc 纪律先清缓存）
- [x] `git diff` 逐文件复核；确认未混入 R1/R3 改动，未改发行树。

## 5. 收尾

- [x] 更新任务记录：R2 完成情况、验证记录、R1/R3 待决项。
- [x] 按 `trellis-update-spec` 判断是否需要把“退役机制正文清理 + 历史附录”的可复用规则写入 `.trellis/spec/docs/`。
- [ ] 提交与推送等待人明确授权；本批不 bump 版本、不重建发行树。
