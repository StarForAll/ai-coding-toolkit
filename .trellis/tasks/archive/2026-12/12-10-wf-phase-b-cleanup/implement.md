# 执行计划：wf 控制流阶段 B

## 0. 开始前

- [x] 读取 `.trellis/spec/docs/wf-delivery-discipline.md` §1/§2/§4/§4b/§5/§5b/§17/§24 与 `.trellis/spec/docs/wf-design-revision-gate.md` 全文。
- [x] 读取 `.trellis/spec/scripts/index.md` 与相关脚本规范；确认 `validate-wf-design.py`/`validate-wf-docs.py` 的调用方式。
- [x] `git status` 干净；记录当前 HEAD。
- [x] 确认本任务不包含 R6：`stop` 混合、`archive` preexisting 默认、review gap acceptance、runs 裁剪、Trellis 硬阻断。
- [x] 若需要改 payload，先确认发行树重建与提交是单独步骤，不混在文档提交里。

## 1. 事实性契约修正（R1）

- [x] `docs/workflows/wf-framework-design.md`：§4.1/§4.4/§8.2 删除 `bind`/`last_object` 表述，改为显式 `--task`/`--run`。
- [x] `docs/workflows/wf-framework-design.md`：§1.3 删除“`run create` 仍写 legacy binding”与当前代码不符的句子。
- [x] `docs/workflows/wf/payload/lib/wflib/cli.py`：`envelope` 出口、`review-context --as` 帮助、`facts.envelope` 去掉自动身份模式；`--as` 明确必填。
- [x] `docs/workflows/wf/README.md` §3 与设计稿 §1.1 的 0.1.x/tag 事实按 `git tag --list 'wf-v*'` 重写；README §6 计数按实际文件数更新。
- [x] `check.py` reuse 注释与代码对齐；`task-new`/`runs.py` 删除 `bind` 注释。

## 2. 机制正确性（R2）

- [x] `tasks.py::spec_loaded_fact`：旧记录无 `substantive_digest` 时不得 `continue`；至少用整文件 digest 比较并报变化。
- [x] `tasks.py::cmd_task_check`：移除 `_apply_debug_inputs(..., ctx.debug_threshold)` 的严格求值；保留 `debug_repeat` tolerant 事实。
- [ ] 新增/扩展测试：
  - [x] 旧策展记录 + 规则 `check`/active `clauses` 变化 → 阻断/要求重新策展。
  - [x] 非法 `debug_repeat_threshold` → `task-check` 仍可完成，`debug_repeat.unavailable` 可见。
  - [x] `review-context` 默认 minimal / `--full` 旧协议 / 旧报告导入。
  - [x] `help` 文案与实现同源（`--as`、envelope、`--form-tolerant` 不存在）。

## 3. 无消费点/空操作清理（R3）

- [x] `wip_history`：删除写入与读取；新增 `stop` 的 `replace_previous` 保护（已有未处置 `handoff.wip` 时无该字段 → `WF_SEMANTIC_DECISION`，facts 回显上一次去向）。
- [x] `session.py`：删除 `save_binding`/`archive_binding`；保留 `load_binding`/`binding_owners` 并补“只读历史/合成提示”docstring。
- [x] `cli.py`：删除 `--form-tolerant`（help/注册表/解析器）；保留 `--strict-form`。
- [x] `single_reviewer_acceptance`：删除专用旗标、handler、draft/revoke/quote/source、专用 schema 写入；保留 `facts.advisory.single_reviewer`；旧记录只读忽略。
- [x] 扩展 `test_help_contract`/`DeadValueTest`：空操作旗标、无读取字段、帮助与实现同源。

## 4. 审查默认与指引结构（R4）

- [x] `review.py::context` 默认 `minimal=True`；新增 `--full`（或 `--legacy`）生成旧骨架；`review-import`/`review-decide` 兼容旧报告。
- [x] `wf-review`/`review-flow`/`quick-reference`：默认路径改 minimal；旧协议缩到兼容段。
- [x] `wf-start`：删除定义/实例完整步骤与重复“旧会话兼容/enable”段，保留指针到 `instance-flow`/`wf help`。
- [x] 审查独立性：完整论述只留设计稿 §6.5；`wf-review`/`review-flow`/`quick-reference`/`wf-review-action` 各留一句 + 指针。

## 5. 结构性重写（R5）

- [x] 机制稿：把 `bind`/`acquire`/`generation`/`activation`/`debug-ruling`/旧五轴规范段移到 `## 13. 历史机制（已退役，不适用）`；正文只留当前语义与只读兼容句。
- [x] 设计稿 §1.1：拆出 `### 1.6 机制契约（定义位）`（执行器/命令启动/分支边界/固定流转/实现件约束/本地 spec 契约）；更新所有 `§1.1 ...` 引用为 `§1.6 ...`。
- [x] §1.1 三处“已登记例外”合并为一张表（触发/消费点/失效条件/日期）。
- [x] 更新 `wf-framework-design.index.md` 的定义/语义消费列；按 revision gate 第 8 条列反向回扫清单并逐项确认。
- [x] 更新 `scripts/validate-wf-design.py` 的章节/指针/覆盖率断言；确保七项检查与覆盖率达标。

## 6. 验证

- [x] `python3 scripts/validate-wf-design.py`
- [x] `python3 scripts/validate-wf-docs.py`
- [x] `./scripts/validate-skills.sh`
- [x] 目标单测：`scripts/tests/wf_runtime/test_debug_threshold_lazy.py`、curation/help/review/stop 相关用例。
- [x] 若 payload/发行树变化：`python3 scripts/build-wf-release.py --verify`；必要时按 §5 登记链重建发行树。
- [x] 全量：`bash scripts/tests/wf_runtime/full/run_all.sh --full`（先清 `__pycache__`/`*.pyc`，见 §4c）。
- [x] `git diff` 逐文件复核；确认没有 R6 人裁项混入；确认没有临时文件。

## 7. 风险文件与回退点

- 高风险：`tasks.py`（Check/curation/stop）、`review.py`（默认协议/旧协议）、`cli.py`（help/旗标）、`session.py`（绑定残骸）、设计稿/机制稿/索引/检查器。
- 每个高风险文件改完立即跑对应目标用例；结构重写后跑 `validate-wf-design.py`。
- 回退点：按文件组回退（docs/help、payload、tests、index/checker），不使用 `git reset --hard`；保留用户未提交工作。

## 8. 收尾

- [x] 更新任务记录与 journal；按 `trellis-update-spec` 把本次可复用规则写入 `.trellis/spec/docs/`。
- [ ] 提交前单独向用户确认提交范围与提交动作；不自行推送（等待人确认）。
- [ ] 若发行树需要重建，单独提交并在提交说明中写清“生成物”（本任务未 bump 版本，发行树待 release 重建）。
