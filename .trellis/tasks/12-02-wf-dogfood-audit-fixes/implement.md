# Implement — wf dogfood 审查修正

## 0. 前置

- [ ] 读 `.trellis/spec/docs/wf-design-revision-gate.md` 与 `wf-delivery-discipline.md`（已读，执行时复核）。
- [ ] 确认工作区只有本任务规划文件；不携带用户未提交改动。
- [ ] 基线 T0 已通过（2026-12-02，exit 0）。

## 1. 控制流修复（代码优先）

- [x] `runs.py`：新增 `_step_skip_point` / `_step_skip_decision`；`_applicability` 支持 `deferred`；`creation_problems` 允许省略步骤；`advance` 按判点与选项分支；`step_contract` 排除步骤 skip 判点；`_human_id_conflict_problems` 加入步骤 id。
- [x] `runs.py`：human 步骤 satisfied 前调用 `_require_upstream_outputs`。
- [x] `check.py`：新增 `verification_input_paths` 与 `verification_inputs_digest`；`anchor_parts` 接入。
- [x] `fingerprint.py`：`check_anchor` keys 增加 `verification_inputs_digest`。
- [x] `cli.py`：`_load_decision` 接受 `run:<id>`；`wf help run` 的 `--decision` 与 `--creation.steps` 说明同步；`--creation-draft` 不再强制全步骤（如实现生成骨架，按新契约预填必需步骤/可略步骤可选）。

## 2. 指引与文档

- [x] 设计稿 §1.1 默认规则段改写（阻断作用域 + 决定消费），不新增条目。
- [x] 机制稿 §3.2/§3.5 登记 `verification_inputs_digest`；§7.2/§7.3 登记可选步骤后移与判点消费；§11.2 锚点键集合同步（如引用）。
- [x] 设计稿 §5.7/§5.8 的创建输入/略过语义同步；§8.2 场景表“人判与略过”“准备定义与自举”行补新正反例。
- [x] 设计索引 `wf-framework-design.index.md` 回写新消费点/词面候选。
- [x] `wf-review/SKILL.md` 单 reviewer 复用条件补 `plan_version`。
- [x] `wf-start/SKILL.md` 未绑定分支补“只启用/只读调查”出口。
- [x] 目标项目模板/流程文档若复制创建输入说明，同批同步（`payload/workflows/instance-flow.md`、`templates/user-workflow.md` 等，按实际命中）。

## 3. 测试

- [x] `scripts/tests/wf_runtime/test_run_advance.py`：判点匹配、选项、deferred、创建复用/冲突。
- [x] `scripts/tests/wf_runtime/test_creation_steps.py`：省略步骤通过、必需步骤不可 skipped、未知/坏值仍拒。
- [x] `scripts/tests/wf_runtime/test_step_contract.py`：任务 `human_points` 排除步骤 skip 判点；动作判点不变。
- [x] 新增/扩展 human 步骤产物缺失用例（可放 `test_run_advance.py` 或 repro）。
- [x] `scripts/tests/wf_runtime/test_anchor_workflow_snapshot.py`（按现有文件名）：输入文件变化使旧 Check stale；无输入时锚点稳定。
- [x] `scripts/tests/wf_runtime/test_help_contract.py` / `test_help_domains.py`：run help 文本与 `run:<id>` 形态。
- [x] 决策加载器公开入口回归：`_load_decision` 接受 `run:<id>`，拒绝非法形态。
- [x] 回退注入等价断言：新增负例分别覆盖旧实现的失败点（按步骤 id 匹配、deferred 无答复、human 步骤缺产物、锚点无输入身份、加载器拒 run:<id>）；未实际改回旧字节，故不宣称做过回退注入。

## 4. 验证顺序

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
/softwares/python/bin/python3 scripts/validate-wf-design.py
/softwares/python/bin/python3 scripts/check-doc-refs.py
./scripts/validate-skills.sh
```

- [x] T0 全绿（2026-12-02，`unittest discover -s scripts/tests -t .`，exit 0）。
- [x] 设计闸门 100%/100%、doc-refs 0、skills 全过。
- [ ] 发行树未重建（本轮不 bump 版本、不发布）；`build-wf-release.py --verify` 预期因源树领先发行树而失败，按仓库约定不在源码轮执行。

## 5. 风险与回滚点

- 高风险文件：`runs.py`（状态机/游标）、`check.py`（锚点/指纹）、`cli.py`（决定加载/帮助）、设计稿/机制稿/索引。
- 回滚点：每个代码文件独立可回退；文档与代码同批回退；R3 锚点键回退后旧 Check 重新按旧键判定。
- 不在本轮做：发行清理、外发目的地分级、三 CLI 降级、WIP 单选、逐次提交授权。

## 6. 收尾

- [x] 复核最终 diff，确认没有任务外改动。
- [x] 更新 `.trellis/spec/`（本轮无新增可复用契约，未改 spec）（如产生可复用契约）。
- [x] 运行 `trellis-check` 等价检查（inline 模式）。
- [ ] 停止在提交前；等待用户明确同意后再执行 commit / finish-work。

## 7. 验证实况（2026-12-02）

- T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache setsid --wait /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` → `Ran 2688 tests ... OK (skipped=43)`。本 sandbox 的 `/proc` 无会话 leader，直接跑会让 3 个身份锚点用例失败；按 `wf-delivery-discipline` 的既有说明用 `setsid --wait` 建立可验证会话。
- 设计闸门：`scripts/validate-wf-design.py` → 定义命中 100% / 消费点命中 100% / 七项检查通过。
- 文档引用：`scripts/check-doc-refs.py` → 0 problems。
- Skill 校验：`./scripts/validate-skills.sh` → 25 skills 全过。
- 全量 runner/repro：本机 sandbox 对 `~/.cache` 只读，`repro/run.sh` 在 `release-prepare` 阶段因 `Read-only file system` 失败；未把它当作通过，也未改测试缓存路径绕过。相关行为由 T0 的单元/夹具用例覆盖。
- 未提交、未推送、未归档；等待用户明确同意收尾。
