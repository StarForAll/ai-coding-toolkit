# B4 报告：减法（R3 / R9 / R10 / R14）

## B4.1 检查锚点配置键（R3）
- `check.py::CONFIG_ANCHOR_NON_JUDGMENT` 扩为 11 个键：4 个既有提醒键 + `split_*_hint`/`merge_line_hint`/`review_*_hint` + `inspection_every_tasks`/`spec_reclaim_tasks`。
- `verification_timeout_seconds` 仍在锚点（改变单条命令的通过/失败）。
- 测试：`test_config_anchor_digest` 增"提示/节奏键不改摘要""timeout 仍改摘要"两例（9 tests OK）。
- 文档：design §4.2 检查有效性改写；机制稿 §8.1 配置表加"不进锚点的键"行并注明 `verification_timeout_seconds` 参与。

## B4.2 死代码与无消费点（R9，按 D10 复核后收窄）
- 删除 `gates.debug_repeat_triggers`（桩函数、产品零调用）；`test_debug_threshold_lazy` 改核真实派生（`gates.retrospective_triggers`）。
- 合并 `fingerprint.touch_paths_digest` → `paths_digest`（同域同实现）；`check.py` 的 `touch_paths_digest` 键名保留，值改由 `paths_digest` 计算。
- `cli.main` 顶层捕获 `decisions.UnknownDomain` → `WF_RECORD_INVALID`（不再 traceback/exit 70）；新增 CLI 边界用例。
- **保留**（复核结论见 `research/d10-verification.md`）：`lock.stat_*`（`_holder_line` 活链）、`writer.initial_record/maintenance_acquire/bump/save/release`（`scripts/wf-dev-deploy.py` 消费）、`write_mark`（K9 写链核对）、`authorize.original_digest`（外发确认回退标签）、`waiver.attestation_digest`（豁免硬条件）。

## B4.3 维护预览确认（R10）
- `install.py`、`bin/repair.py`、`bin/uninstall.py` 各加 `--preview-digest <8 位>` 与唯一助手 `preview_confirmation(preview_digest=None)`；未给旗标时保持终端输入，非交互给出口。
- repair 的三处确认（处置 / 恢复 / 写者清理）全部走同一助手；预览文案改为"加 --preview-digest 或交互输入"。
- 文档：机制稿 §10.3（预览指纹，不再 128 位 nonce）、§12.3 D28、错误码表；design §1.4/§7.3；maintenance-flow；session-flow。
- 测试：`test_preview_fingerprint` 增 3 例（旗标/非 TTY/三脚本形状）；`build-wf-release.py --verify-token-parity` OK。

## B4.4 准备记录退役（R14）
- 删除 `runs.prepare`、`_end_preparation`、`_require_preparation_record`、`_prepare_action_done`、`preparation_path`、`PREPARATIONS_REL`；`definition` 子动作只剩 `validate`；`cli`/`gates` 的 `definition.prepare` 证据（control 步骤、帮助、旗标、只读值集）同批删除。
- `run finish` 的记录组与提交草稿不再读 `.wf/preparations/`；`--out` 不再允许写该目录。
- **保留 legacy 声明**：`protocol/project_data.json` 与 `scope.py` 仍把 `.wf/preparations/` 算项目数据（旧目录不被误报外来），加注"只读忽略"。
- 测试：`test_preparation_lifecycle` 重写为"命令已退役 + 校验不写记录 + 旧目录只读 + 记录组不含它"；`test_definition` 的 prepare 动作用例替换为退役契约；repro `prepare-authorization*.py`、`definition-static-check.py`、`_harness.prepare_*` 改为 `definition validate` 口径。
- 文档：instance-flow（`control.definition.validate` 取代 `control.definition.prepare`）、wf-start 第 4 步、design §5.7、机制稿 §7.2/§11.3/错误码表。

## 验证（截至 S2）
- `validate-wf-design.py` 退出 0（引用 599；新增检查通过）；`validate-wf-docs.py` OK；`validate-skills.sh` OK。
- `wf_review` 483 tests OK；`wf_protocol` 8 tests OK；`wf_runtime` 单元层全绿（B4 前一轮）；B4 目标用例（config anchor / decision domains / definition / run_* / preview / help / states / build release / install）逐项 OK。
- 工作区只含本任务路径；`docs/workflows/wf-release/` 与版本号未动；未提交、未推送。
