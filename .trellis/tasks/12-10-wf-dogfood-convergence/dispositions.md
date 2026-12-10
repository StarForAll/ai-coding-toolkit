# 处置台账：wf dogfood 收敛（2026-12-10）

> 输入：`/tmp/traffic_monitor_1..4.md`、当前源码复核、两份外部审查报告（只作线索）。
> 判据：每条由主会话对照源码独立核验；"已过期"指报告描述的行为在当前代码里已不存在。

## 1. 外部审查结论裁定

| 结论 | 裁定 | 证据 |
|---|---|---|
| `scope-exceptions` 使 pass 判 fail | 已过期 | `review.py:4931` 缺口只由 `axes: uncovered` 承载 |
| 报告摘要锁迫使开新轮 | 已过期 | `review.py:4610-4625` 判定前允许 revision |
| 两轮上限/attempt 死锁 | 已过期 | 无 `MAX_ROUNDS`；`review-restart` 等命令不存在 |
| `states.json` 登记错命令 | 已过期 | 已改指 `task-rework`/`task-abandon` |
| 会话绑定指向归档任务必须换会话 | 已过期 | 无 `bind`，显式 `--task` |
| 工作区被 `.unipi/.gitignore` 阻断 | 已过期 | 无关外来默认忽略（`ignored_foreign`） |
| `--envelope` 只被 review-context 消费 | 不成立 | 它是 `inputs` 载体（`cli.py` `inputs()`） |
| 普通任务默认跑两遍验证 | 不成立 | 模板默认 `consume_at=check` |
| Trellis 应降级 / 实例应删 | 不采纳 | 与 2026-12-10 人裁冲突 |
| `--quote` 应删 | 不采纳 | K6 留痕载体；设计已声明不防伪 |
| `contract_changes: true` 被吞成"证据不可读" | **采纳** | 本地复现 `TypeError` |
| replan 后 `--include-preexisting` 指引与实现相反 | **采纳** | 实现复用首次快照 |
| 审查 fail 必复盘 / attempts / 回执链 / 死代码 | **采纳** | 见 PRD F4/F5/F8/R5/R6/R9 |
| TDD 红绿应机制推导 | **采纳** | 引用值就是 `verification_id` |
| `redaction.baseline.json` 零消费者 | **驳回** | `wf_protocol` 不变量⑥用它守护"只增不减" |

## 2. 删除/退役清单（含保留理由）

| 对象 | 处置 | 保留/删除理由 |
|---|---|---|
| `reviews.attempts[]` | 删除 | 返工是独立任务 R；历史失败由 append-only `reviews.rounds[]` 承载 |
| `review_fail` 复盘触发 | 删除 | finding/处置/重检已记录同一事实 |
| `enable` 独立 doctor 实现 | 删除 | 改为 `_doctor_facts`，`enable` 是 `status` 的兼容名 |
| `--envelope-last` / `--session` / 信封缓存 / `remember_envelope` | 删除 | 身份语义退役；`--envelope`/stdin 只承载 inputs |
| `WF_HOST_ENVELOPE` + `bin/wf.py` 宿主信封块 | 删除 | 全库无读者 |
| `installation.json.session_identity` + 平台表声明 | 删除 | 唯一消费者（宿主信封）已删 |
| `session.update_runtime_if_owned` / `new_instance_id` | 删除 | 零调用 |
| `judgments.py` 判断质量对照段（69 行） | 删除 | 全库零调用 |
| `check_platforms` 的 3 处 `if code:` 死分支 | 删除 | 函数恒返回 `None`；保留 doctor facts |
| `test_envelope_cache.py` | 删除 | 断言的信封缓存已退役 |
| `repro/envelope-cache-and-short.py` | 删除 | 同上；`coverage-baseline.json` 与计数同批更新 |
| `review-filename-identity` 的 host_id 回退 | 改写 | 新契约：`--as` 必填，缺它报身份错误 |
| `writer.initial_record/bump/save/release/maintenance_acquire` | **保留** | `scripts/wf-dev-deploy.py:395-496` 仍消费（维护面） |
| `lock.holder_mark/stat_fields/stat_record/proc_state` | **保留** | r75/r76 与 `test_writer_dead_reset` 仍断言锁语义 |
| `redaction.baseline.json` | **保留** | `wf_protocol` 不变量⑥ |
| `step_anchor` / receipt anchor 回显 | **暂不做** | `r79_tests` 与机制稿哈希域登记依赖；记待办 |

## 3. 新增/改写的行为

- `scope.declared_contract_changes`：bool/str/list 归一；非法类型 → `WF_RECORD_INVALID`。
- `check.tdd_red_candidate`：`--review-notes-draft` 预填红/绿引用。
- `cli._task_scoped_input_problem`：`.wf/tasks/<非当前任务目录>` 读入 → `WF_PATH_INVALID`。
- `cmd_archive` 提交后：`(check_identity, check_anchor)` 未变时只核 `changes-persisted` + `nonstep`。
- `gates.retrospective_triggers`：只保留 `rework`。
- `review.decide`：只写 `reviews.rounds[]`（逐轮 verdict），不新增失败轮次容器。
- `_doctor_facts`：`status` 与 `enable` 同源。

## 4. 基线失败（与本次改动无关，附证据）

| 项 | 证据 | 处置 |
|---|---|---|
| `wf_protocol` 的 `WF_NOT_ENABLED` 文档缺行 | HEAD worktree 跑同一测试同样失败 | 顺手补表行（retired 码），现绿 |
| `f1_candidate_smoke` 在 dev 源树失败（version=0.0.0-dev、rules_digest 不符） | HEAD worktree 同命令同样失败 | 该单元设计为"候选发行"批次跑；记待发行批次 |

## 5. 待办 / 观察项

- R14 回执 `step_anchor` 窄化：需同批改 `r79_tests` + 机制稿哈希域登记，单独批次。
- `workspace_exclusions` 的 `owner_task/release/claim` 双协议：无 dogfood 使用证据，暂不动。
- 审查槽位份数声明：独立性已 advisory，份数只剩暂存目录命名；低优先。
- 发行树重建与版本 bump：由人发起；`build-wf-release.py --verify` 在 bump 前预期差异。

## 6. 第三轮外部审查复核（2026-12-10 晚）

| 结论 | 裁定 | 证据/处置 |
|---|---|---|
| 归档快速路径漏验提交窗口内被改的 PRD | **采纳** | `check_identity`/锚点都不含 PRD；抽出 `_archive_state`（+`current_plan_version`），新增 `test_archive_state_guard.py` |
| TDD 草稿预填旧定义下的红引用 | **采纳** | `tdd_red_candidate` 按 `verification_digest` 筛；新增"保留 id 换命令"用例 |
| 面外新增测试跑绿但没交付、收工摘要不显示 | **采纳** | `_archive_draft` 输出 `unattributed_new`；摘要分"在提交里/不随提交"两档；新增摘要用例 |
| 治理面 `prefix-unexcluded` 把"无法排除"当命中 | **不改（设计权衡）** | 治理面命中是 2026-12-04 有意的强约束；`provably_disjoint` 无法证明时按宁高不低。可证明的特例（同目录单 `*` 不同后缀）需要新增判定器，误判会漏真命中；按设计 §4.3 的观察项与治理面 `paths` 旋钮处置 |
| `spec_output_codepoints` 进锚点使无关 Check 失效 | **采纳** | 加入 `CONFIG_ANCHOR_NON_JUDGMENT`；`test_config_anchor_digest` 增用例 |
| `knowledge-flow` 把预算截断写成门禁失败 | **采纳** | 改为"入口提示按需补读，不据此判 pass" |
| 机制稿四处仍是"审查失败触发复盘" | **采纳** | 620/1018/1033/1253 全部改为只由返工触发 |
| `failed_rounds` 只写不读 | **采纳（改为不写）** | 历史失败已由 `reviews.rounds[]` 逐轮 verdict 承载；删除 `failed_rounds` 写入/初始化/文档，测试改读 `rounds[]` |
| `writer.*` 一半是残骸 | **驳回** | `scripts/wf-dev-deploy.py:395-496` 消费 `initial_record/maintenance_acquire/save/bump/release`；§17.1 明确属维护面 |
| `maintenance.append` 零调用 | **驳回** | `scripts/wf-dev-deploy.py:486` 消费 |
| `templates.FORMATS` 零调用 | **驳回** | `scripts/wf_release_common.py:318` 与 `test_template_marker_manifest` 消费 |
| `LockMismatch` 别名死代码 | **驳回** | `scripts/wf-dev-deploy.py:375` 捕获 |
| `actions.ACTION_FIELDS` 零调用 | **采纳** | 删除 |
| `config.user_dir/global_config_path` 仅引导层 | **采纳** | wflib 副本零调用，删除；引导层/安装器各有自含实现 |
| projection 缓存核对分支无写者 | **采纳** | 删除 `cache_path` 与 `cached` 分支；测试改为只核纯函数等值 |
| lock 存活探测族仅测试消费 | **暂缓** | `proc_start` 是 repair/uninstall 维护面 `_proc_start` 的对拍基准；删除需同批重写该对拍与 r75/r76，归维护面批次 |
| 审查协议旧形态（槽位/材料五态/复核双形态） | **登记为下一收敛对象** | 属实现形态滞后于已定语义，改动面大，单独批次 |

## 7. 剩余待办执行（2026-12-10 晚）

| 待办 | 处置 | 证据/说明 |
|---|---|---|
| R14 回执 `step_anchor` 窄化 | **完成** | 删除 `gates.step_anchor`、回执 `anchor` 字段与 findings 回显；期次仍由 `occurrence`（+规则类 `rule_version`）决定。`r79` 改为断言期次/回执形状；机制稿哈希域表与回执 schema 同批删除 `wf-step-anchor-v1` |
| lock 存活探测族 | **部分完成** | 复核发现 `stat_fields/stat_record/proc_state/proc_start` 是**活代码**：`_holder_line()` 用 `proc_start` 写锁文件的持锁者事实，`WF_WRITER_BUSY` 靠它给诊断。只删测试专用的读口 `holder_mark`；r75/r76 改为直接读锁文件/`/proc`；`test_writer_dead_reset` 保留解析与 repair/uninstall 对拍（改写 docstring 去退役叙事） |
| 审查协议旧形态：槽位份数 | **完成** | `review-launch` 不再按 `reviewers` 造槽位（字段接受但忽略）；新轮 `slots=[]`，`review-context` 读本轮公共 `request.json`；`review-import` 无声明槽位时以 agent 名为身份；launch-time `single_reviewer` 通知删除（判定侧从已导入报告算 advisory）。`review-flow`/`wf-review`/help/设计稿/机制稿同批 |
| 审查协议旧形态：材料五态身份机 | **不删（复核后驳回）** | 它保护的是**证据完整性**（reviewer 读的字节 = 判定核对的字节；drift 阻断、legacy 采纳、unmaterialized 首物化），不是独立性时代的残留；最小报告本就不要求材料身份。删除会放行"材料物化后被改而无人知" |
| 审查协议旧形态：主会话复核双形态 | **不删（复核后驳回）** | `validate_main_review` 是**一套**实现：最小协议走一次归一（轴默认未覆盖、report_review 由导入补），全量五轴只是同一校验器的可选字段；不存在两套校验并存。`--strict-form` 是显式严格档，不是重复实现 |
| 发行树重建 / 版本 bump | **本地完成，推送待授权** | README 目标版本、`build-wf-release.py --version`、发行树重建、本地 tag 同一批；Forgejo 推送/release 上传属外部副作用，等明确授权 |
| `workspace_exclusions` 简化 | **登记为观察项，未改** | dogfood 无使用证据；删除会退回"要么接手要么 replan"，属需人裁的取舍，不在无证据时动 |
| 治理面 `paths` 旋钮 | **人所有，未改** | 治理面 `paths` 写在项目基线里、由人决定；框架侧只保留"命不中/可证不相交"的判定，不替目标项目改规则 |
