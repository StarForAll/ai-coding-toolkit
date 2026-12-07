# 实施清单：S1 显式对象（S1a）

## 1. 代码

- [ ] `payload/lib/wflib/cli.py`
  - [ ] `Context` 增加 `_stateless_object()` / `_stateless_session()`；`session()` 在 auto 失败后用 stateless；`require_activation()` 对 stateless 返回其 activation。
  - [ ] `_can_default_task()` 返回 `False`：写命令必须显式 `--task`。
  - [ ] `_load_or_fail()` 在 `task_id` 为空时报 `WF_USAGE_INVALID`（`requires --task`, `exits` 指向 `wf status`）。
  - [ ] `cmd_stop` 的 `--draft`/默认分支：无 `--task` 且无 stateless/旧 binding 时给用法错误，不抛裸身份错误。
  - [ ] `--help`/help 文本补一句“写命令必须显式 --task；enable 可选”。
- [ ] `payload/lib/wflib/session.py`
  - [ ] `check_platforms`：`provider=="wf"` 且 `source in ("auto","stateless")` 放行。
  - [ ] `load_binding`：文件不存在且 key 为 `task:<id>`/`run:<id>` 时返回合成绑定（object/instance_id/identity）；`project` 返回原值（None）。
- [ ] 不改 `identity_store.py`/`anchors`/`attachments`/`host-map`；S1b 再删。
- [ ] 不改 `.wf-lock`/writer 业务判定。

## 2. 技能/流程

- [ ] `skills/wf-start/SKILL.md`：`enable` 改为可选 doctor；对象选择用显式 `--task`；无 enable 的 `task-new` 流程；旧 binding/activation 只读。
- [ ] `skills/wf-continue/SKILL.md`：删除“有默认指针可省 --task”；所有写命令示例带 `--task`；并行段改为“各带显式 --task”。
- [ ] `skills/wf-finish/SKILL.md`：显式 `--task`；enable 可选；旧 binding 只读。
- [ ] `payload/workflows/session-flow.md`：第 0–7 条改为“显式对象；enable 可选；旧身份兼容”；保留旧记录读取说明。
- [ ] `payload/workflows/quick-reference.md`：启用/建对象/换会话行改为显式 `--task`；`enable` 标注可选。
- [ ] `wf help` 的 `--task` 描述/示例同步（`COMMAND_HELP` 中相关条目）。

## 3. 测试

- [ ] 新增 `scripts/tests/wf_runtime/test_explicit_object.py`（或同目录现有 harness 风格）：
  - [ ] 无 `enable`：`task-new` 成功，返回 id。
  - [ ] 无 `enable`：`task-approve --task`/`task-start --task` 可执行（用最小夹具或直接调 handler）。
  - [ ] 缺 `--task`：`task-approve`/`task-start`/`task-check`/`archive` 报 `WF_USAGE_INVALID`。
  - [ ] 两个任务同终端：各自 `--task` 不串；`status` 无 `--task` 列两个活动任务。
  - [ ] 旧 `enable`/`bind` 仍可运行；旧 activation 缺失不阻断显式 `--task`。
- [ ] 更新依赖 `WF_NOT_ENABLED` 的旧测试：保留“显式 enable 后仍检查 activation”的用例，新增“无 enable + 显式 task 放行”。
- [ ] 定向运行：`/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`；失败先分类（旧期望/真回归）。

## 4. 文档校验

- [ ] `./scripts/validate-skills.sh`
- [ ] `/softwares/python/bin/python3 scripts/check-doc-refs.py`
- [ ] 若改设计稿/索引：`/softwares/python/bin/python3 scripts/validate-wf-design.py`（S1 只改流程/skill，暂不动设计稿正文；S4 统一重写）。

## 5. 回滚

- 只改 `cli.py`/`session.py`/skills/flow/quick-reference/tests；`git diff <baseline> -- <paths>` 为空即回滚完成。
- 不回退数据；旧记录读取路径不变。

## 6. 完成判据

- PRD A1–A6 有对应断言/命令输出。
- 不出现“必须 enable 才能写”的 skill/流程文案。
- 旧 `enable`/`bind` 仍可用，但不作为前置。
- `git status` 只含本任务路径；未提交。

## 7. S1a 完成记录（2026-12-07）

- 代码：`cli.py` stateless 对象会话/`require_explicit_task`/`status.active_tasks`；`session.py` 合成绑定与 stateless 平台检查；`tasks.py` `_load_or_fail` 与 `stop_work` 显式对象。
- 技能/流程：`wf-start`/`wf-continue`/`wf-finish`/`session-flow`/`quick-reference` 改为“显式 --task；enable 可选”。
- 测试：
  - 新增 `scripts/tests/wf_runtime/test_explicit_object.py`（6 例，通过）。
  - `test_task_default.py`、`test_inflight_reuse_guard.py` 改为新契约（通过）。
  - `test_help_contract.py` 13 例通过；`test_wflib_session.py` 31 例通过。
  - `scripts/tests` 2760 例：仅 `test_template_cache` 14 例受已知隔离/并发脆弱性影响（单跑 36 例通过；台账已登记该 flake）；其余通过。
  - `validate-wf-design.py` 全绿（定义/消费 100%/100%、93/93、14/14、4/4）；`validate-skills.sh`、`check-doc-refs.py` 通过。
- 端到端 smoke（临时项目 dev-deploy）：无 enable `task-new` → WF_OK；`task-pause --task` → WF_OK；缺 `--task` → WF_USAGE_INVALID；`status` 列 active_tasks；`task-start` 到达业务门禁（非 WF_NOT_ENABLED）。
- 未完成：S1b（删除身份机器）已建 child `12-07-wf-identity-cleanup`，保持 planning；全量 runner 的剩余旧身份用例随 S1b 收口。
- 未提交：等待用户同意后再暂存/提交。

### 7.1 收口修正（同日）

- `wfdrive.review_notes_skeleton` 支持 `task_id`，无绑定时只有“唯一活动任务”才推断；`f1_init`/`cp2` 显式传 task。
- `require_explicit_task` 对混合命令做子命令级判定：`authorize record`/`judgments add`/`verify resolve` 要 task，`judgments show` 不要。
- `units.json` 的 cp2 期望值 17→16（A3 的重复启动用例已并入“显式 --task 开工”一条）。
- 复跑：`scripts/tests` 2761 例 OK（43 skipped）；`run_all.sh --subset` 的 cp2（16/16）与 r74（9/9）GATE-OK；`validate-wf-design`/`validate-skills`/`check-doc-refs`/`git diff --check` 全绿。

### 7.2 最终收口（同日，全量 runner）

- 全量 runner：`run_all.sh --full` = 57 套件 + 5 流程 + 90 repro，`fail=0 bad=0`，GATE-OK；representative 同绿。
- 补充契约（由旧套件暴露、均服务于“显式对象”）：
  - `status --task <id>`：无绑定时也能看指定任务；无对象时列 `active_tasks`（帮助/注册表/消费断言同步）。
  - `gate --task/--run`：只读门禁支持显式对象；无对象时仍报 `bound:false`。
  - `spec --file` 不要求会话身份；`--task` 存在时读取回执按对象归属，无 key 时只返回正文。
  - `bind --run` 的 stateless 侧车按 `run:<id>` 写；刷新绑定也带 `inherited_wip`；已有绑定重入仍核对象资格（结束态拒绝）。
  - `spec_loaded_fact` 对无会话的只读调用不再 `KeyError`；`Context._first_positional` 用 `Args.positional()` 统一取子命令。
- 旧套件适配：`wfdrive` 只在“唯一活动任务”时补显式 `--task`（夹具兼容，不替代产品拒绝）；其余套件按 S1 契约显式传对象或改期望（p5_v1 不再默认绑定；r67 1c 平台未在册不再阻断显式任务）。
- 标准单测：`scripts/tests` 2761 例通过（43 skipped）；`test_repro_case_helpers` 兼容 `runtime_record` 的 host session 与 stateless key。
- 校验：`validate-wf-design.py`、`validate-skills.sh`、`check-doc-refs.py`、`git diff --check` 通过。
- 未完成/边界：`build-wf-release.py --verify` 因 payload 已改、发行版本仍是人类掌握的 0.0.46（tag 已存在）而不一致；按仓库规则不在本任务 bump 版本，待人工发行批次重建发行树。
