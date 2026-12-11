# B5 报告：收口（逐符号 grep / back-scan / 全量 / 自审 / spec）

## 1. 逐符号 grep（零消费者删除的验收）

`grep -rn '<symbol>' docs/workflows/wf/payload scripts --include=*.py | grep -v '/tests/'`

| 符号 | 结果 |
|---|---|
| `debug_repeat_triggers` | 零命中（已删） |
| `touch_paths_digest` | 仅锚点**键名**（`fingerprint.check_anchor` 的键列表）与 `check.py` 的赋值行；函数已删，值改由 `paths_digest` 计算 |
| `exclusion_gaps` / `read_scope_problems` / `SENSITIVE_SURFACES` | 零命中（已删） |
| `preparation_path` / `PREPARATIONS_REL` / `_end_preparation` / `_prepare_action_done` | 零命中（已删） |
| `prepare_definition` | 只余退役注释（域已从 `decisions.DOMAINS` 删除，无调用点） |
| `prepare` | 只命中无关函数 `tasks.prepare_next_text` |

保留（复核过、spec 正确）：`lock.stat_*`、`writer.initial_record/maintenance_acquire/bump/save/release`、`write_mark`、`authorize.original_digest`、`waiver.attestation_digest`（证据见 `d10-verification.md`）。

## 2. 枚举 back-scan

- 设计稿内 `§0.1` 3 处、`§4.6` 4 处、`§1.1` 1 处（指针句）：逐条确认是当前语义。
- 全仓 `§1.1` 指针：代码注释/机制稿/skill 里指向已搬走的判据句、人签清单、本地 spec、分支边界的 11 处，已改到 §0.1/§4.6/§1.6（含 `check.py`×4、`review.py`×2、`scope.py`、`cli.py`、`wf.py`、`wf-bootstrap`）。
- 索引：`指令分工` 定义行迁 §0.1；17/26/64/104 行词面列补 §4.6；5/26/76/139/140/141 行语义列改到新落点；5 个退役短语清零。

## 3. 全量验证（本机、最终一轮）

| 命令 | 结果 |
|---|---|
| `validate-wf-design.py` | 退出 0；引用 599；二值 93/93；三档 13/13；输入摘要 4/4；定义 876 行；索引 147 行；定义/消费命中 100%；**新增检查通过并自报** |
| `validate-wf-docs.py` | OK |
| `validate-skills.sh` | OK（25 skills） |
| `test_validate_wf_design` | 24 tests OK（含 4 个新检查注入用例 + 自报用例） |
| `test_wf_docs_consistency` | OK |
| `wf_protocol`（discover） | 8 tests OK |
| `wf_review`（discover） | 483 tests OK |
| `wf_runtime`（discover，单元层） | 全绿（exit 0） |
| `build-wf-release.py --verify-token-parity` | OK |
| 范围 | `git status` 只含本任务规划/实现路径；`docs/workflows/wf-release/` 空 diff；目标版本仍 `0.0.63` |

## 4. 自审十条（proposal-self-review §2）

| # | 检查 | 结论 |
|---|---|---|
| 1 | 每个字段唯一产生函数 | **发现 1 处**：`facts.materials_drift` 有两个写者（manifest 漂移 / 报告绑定漂移，后者覆盖前者）→ 已收敛为 `_materials_drift_facts()` 单一形状 `{manifest, report}` |
| 2 | 反向规则 | 收窄出口不解除阻断（要 `task-replan`+`task-approve`）；`--gap-acceptance` 只接受缺口、不产生 pass |
| 3 | 身份域 | `covered_by` 的值域与 `sources` 同源（`main`/槽位名）；`session_key` 写明只是 `task:<id>`/`run:<id>` 派生键 |
| 4 | 三态 | import 同摘要幂等；`review-context` 重建可重复（同 Check 身份复现）；预览指纹同输入同值 |
| 5 | 事实归属 | 材料身份状态在 `result.materials.state`，漂移明细在 `facts.materials_drift`；两者分工已写进 spec §29 |
| 6 | 出口可解除 | `WF_PREVIEW_STALE` → 重新预览或带正确指纹；`WF_VERIFICATION_UNREADY` → 补设施/收窄/暂停三出口 |
| 7 | 阻断作用域 | 材料漂移不阻断判定；锚点仍是硬门禁；缺环境不停摆 |
| 8 | 读取健壮归因 | `round_materials_identity` 加 ctx 守卫；lint 在 ctx 缺失时跳过实体检查；机制稿缺失时新检查不崩栈 |
| 9 | 旧记录迁移 | 旧报告带 `excluded-scope` 忽略；`.wf/preparations/` 只读忽略（不回写）；旧 `prepare_definition` 决策无消费者（域已删） |
| 10 | 数字与引用 | 876/147/56+7/3 项新检查与输出一致；§ 引用由机检保证 |

自查发现 1 处，已修 1 处（`facts.materials_drift` 的双写者）。

## 5. 剩余风险（如实登记）

1. 删除 `prepare_definition` 判定域后，若有旧记录回放按该域取域会得到 `UnknownDomain`；当前无调用点，恢复只需加回一行登记。
2. `materials_drift` 的细节只在 import/decide 的 facts 与 `review-status` 投影里；`check_next_hint` 只给一行摘要（有意收敛，细节靠 facts）。
3. `wf-framework-implementation.md` 是历史实现计划，本轮只改了 §577 的排除面口径；文件其余旧叙事不在交付路径内，未整体回写。
4. 全层 repro（`run_all.sh` 候选审计/发行批次）未在本轮跑；PRD AC14 只要求三个单元套件，全层由发行批次执行。

## 6. 第二轮外部审查处置（2026-12-11）

外部审查的 a1/a2/a3 经核成立（设计稿准备/令牌半批、states 旧命令提示），a4 部分不成立（`writer.*` 有 dev 工具消费者；三份副本是发行约束）。详见 `review-followup.md`。

- 设计稿从「准备通道」统一改为「定义校验通道」，清掉准备记录/准备授权/准备进度与预览令牌的全部当前态表述；§8.2 场景名同步机制稿映射；索引 10 行回写。
- 机制稿 §1.2/§1.4/§2.2/§4.3/§7.2/§9.1/§12.1/§12.2/§12.3 同批改到当前语义；`instance-flow` 的“控制步骤”误标折回入口小节。
- states.json 空会话 next 改为 `definition validate` → `run create`。
- 新增机械守卫：设计/机制禁退役词（§13 历史豁免）、states 子命令存在性、三份自含脚本共享块源文本一致（`--verify-token-parity` 自报）。
- 修正中顺带修掉：§5.7 去重、ObjectRef legacy、修复恢复路径确认通道统一为“旗标或 TTY”（测试改用 `--preview-digest`）。

最终验证：`validate-wf-design`（含 4 类新增检查）/`validate-wf-docs`/`validate-skills` 全绿；`test_validate_wf_design` 26、`test_wf_docs_consistency`、`test_build_wf_release` 全绿；`wf_review` 483、`wf_protocol` 8、`wf_runtime` 全绿（exit 0）；token parity + 共享块 parity 通过。
