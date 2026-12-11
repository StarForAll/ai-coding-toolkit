# 执行记录 — 12-11-wf-phase-b-reduction（批次 A/B/C 实际结果）

基线：`1fd7b3fc chore(wf): release 0.0.62`（分支 `main`，开发轮未 bump 版本、未重建发行树）。
执行形态：DeepSeek Harness inline（主会话直接实现与验证，未派 implement/check 子代理）。

## 基线（执行前，只读）

| 命令 | 结果 |
|---|---|
| `python3 scripts/validate-wf-docs.py` | OK |
| `python3 scripts/validate-wf-design.py` | OK（定义命中 100% / 消费点命中 100% / 输入摘要 4/4） |
| `./scripts/validate-skills.sh` | OK（25 skill） |
| `python3 scripts/check-doc-refs.py` | 0 problem(s) |
| `unittest discover -s scripts/tests -t .` | 2893 例 OK（skipped 43） |

## 批次 A（P0）：提交一致性 + 归属证据 + stop 显式对象

| 要求 | 落点 | 结果 |
|---|---|---|
| R1 提交内容一致性 | `tasks.delivery_content_digest`（工作树/提交树两源、与 `fingerprint.content_digest` 同口径）、`post_commit_edits`、`_commit_paths(expected_digest=…)`（提交前拒绝 + 提交后兜底）、`changes_persisted_fact(ctx, task, commit_result)`（按实际提交路径判持久化）、`_content_only_delta`（只有内容摘要变才走快速通道） | 通过 |
| R1 归档后置 | 记录组提交后的 `uncommitted_paths` 命中不再报 `WF_PERSISTENCE_FAILED`，改为 `post_commit_edits` 事实 | 通过 |
| R2 归属证据 | `review.materialize_delivery` 每条片段加 `diff_digest`；`tasks.delivery_evidence`（`path/diff_digest/in_scope/preexisting/shared_path/other_task_pending/other_task_approved/unattributed_new`）+ `_other_pending_by_task`（与 `archive_overlap_shared` 共用）；`archive_draft_summary` 渲染"逐路径归属"行；`wf-finish` 五件事、`wf-continue` 一句"输入不是判决" | 通过（未新增门禁） |
| R3 stop 显式对象 | `cli._stop_requires_explicit_task`：`--draft`/`--preview` 不再从 `session-bindings` 取对象；`WF_USAGE_INVALID` + `status`/`--task` 出口；正式 `stop_work` 不变 | 通过 |
| A4 验证 | 见下"最终验证"；批次 A 全绿后才进入 B | 通过 |

新增用例：`test_archive_commit_consistency.py`（14 例，含 AC1/AC2 的入口级断言）、
`test_archive_delivery_evidence.py`（7 例）、`test_stop_explicit_object.py`（4 例）。

## 批次 B（P1）：C3 降为事实 + 处置枚举改名 + repo_rules 路径授权

| 要求 | 落点 | 结果 |
|---|---|---|
| R4 C3 降为事实 | `gates.final_gate_nonstep` 不再阻断，返回 `evidence_unavailable`；`archive_precheck`/`cmd_archive`/`archive --draft` 三处投影；摘要新增"判定后报告不可核"行；`_short_repair.conditions` 去掉 C3 条件并附 `evidence_unavailable`；`exits_for` 删 C3 出口与终态档；`wf-review-accept-unknown` 收窄到"判定时刻"；`wf-finish` 明说判定后丢失不是未核实项 | 通过（`review-decide` 的判定时可读要求一行未动） |
| R5 处置枚举 | `review.disposition_value`（唯一映射）/`is_closing_disposition`/`disposition_choices`；`resolved`/`invalid` 关闭，`deferred`/`rejected` 不关闭；旧 `accepted`→`resolved`、`amended`→`deferred`；`open_findings`/`verified_closure_problems`/`main_review_revision_problems(…, closed, …)`/`decide` 的 closing 集合/`not_closing` 同口径；help 取值域由 `disposition_choices()` 生成 | 通过（旧记录不迁移、只读兼容） |
| R6 repo_rules | `authorize.record_authorization` 只对 `delete` 写 `content_digests`/`content_bound_patterns`；`covers` 对 `repo_rules` 只做路径覆盖（旧字段只读忽略、不追溯失效）；字面声明路径在删除后仍覆盖；`delete` 内容绑定不变 | 通过 |
| B4 验证 | 见下"最终验证"；批次 B 全绿后才进入 C | 通过 |

同时退役/改写的旧契约用例（同批，非删除检查）：`test_repair_scope`（C3 事实、三条件、`test_07` 新枚举）、
`test_dogfood_round2_mechanization`（repo_rules 路径级覆盖）、`test_dogfood_round3`（绑定字段不再写）、
`test_review_gates`（取值域文案）、`test_changes_persisted`（后置核验调用形状）。

## 批次 C（P2）：文档与指引收敛

| 要求 | 落点 | 结果 |
|---|---|---|
| C1 排除说明 + §1.1 | `wf-continue` 排除去留改为两步判（先内容摘要、后归属），与 `scope.exclusion_states` 一致；设计稿 §1.1 "检测到变化"限定为"实质改变目标/验收/授权边界或需承担残余风险"，AI 判无影响时记录依据继续 | 通过 |
| C2 退役概念 | 删设计稿 §8.2 `项目标识生命周期` 验收行（并同批删机制稿 §12.2 场景映射、实现稿 §7.2 标注退役）；设计稿 `~/.wf/interpreters.json` 段压缩为当前语义 + 历史指针；实现稿两处"当前数据位置/核对"改为退役标注；`quick-reference` 去掉 `project_id` 括注；`check.py`/`runs.py` 里 `writer release` 的"当前指引"改为现存出口 | 通过 |
| C3 lint report | `lint_report` 在 `verdict=pass` + 未覆盖轴时给 `warnings`（"这份报告不能单独产生 pass"），CLI `next` 原样带出；`ok` 语义不变（报告仍可导入/判定） | 通过 |
| C3 日常/维护分页 | `quick-reference` 只留日常闭环（status/task-new/approve/start/baseline-apply/实施/spec/check/review/knowledge/archive/pause/stop/恢复/下一对象/交接），新增「不在此页导航的命令」一节（install/upgrade/repair/uninstall、Trellis 迁移、实例、退役兼容名）指向 `wf help` 与流程文档；命令本身未删 | 通过 |
| C4 收口 | 机制稿 §9.2 增「提交一致性与归属事实」登记段（三处同口径 + 三个只读投影 + 消费点）；机制稿 §0.1 输入摘要按新设计稿字节重算；`build-wf-release.py --verify` 只报差异、未重建发行树；`--verify-token-parity` OK | 通过 |

## 最终验证（本树）

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
# Ran 2909 tests — OK (skipped=43)
python3 scripts/validate-wf-docs.py        # OK: wf docs consistent with CLI/help surface
python3 scripts/validate-wf-design.py      # OK：七项 + 覆盖率；输入摘要 4/4
./scripts/validate-skills.sh               # OK: validated 25 skill(s)
python3 scripts/check-doc-refs.py          # 0 problem(s)
/softwares/python/bin/python3 scripts/build-wf-release.py --verify            # 报差异（16 个文件），按设计不重建
/softwares/python/bin/python3 scripts/build-wf-release.py --verify-token-parity  # OK token parity
```

## 已知缺口 / 未运行项

- **全量 runner（`scripts/tests/wf_runtime/full/`）未运行**：它按发行树（`WF_RELEASE_TREE`）跑部署副本，
  而本轮是源树先行、未重建发行树（版本 bump 由人发起）。因此"源改动 → 部署面"的端到端只在单元层
  （`scripts/tests` 2909 例）验证；`build-wf-release.py --verify` 的差异清单即待发版内容。
  发版时需按既有流程重建发行树并重跑定向 runner 子集（归档/stop/check 相关）与候选审计。
- **`--verify` 差异是预期**（`wf-release.json` + 7 个 lib + 7 个 skill/workflow 文件）；未手改 `docs/workflows/wf-release/`。
- 旧 disposition 值不迁移：活动任务里已有的 `accepted`/`amended` 按映射读取（`resolved`/`deferred`），
  下一轮写入只产生新值。
- 旧 `repo_rules` 授权记录里的 `content_digests`/`content_bound_patterns` 不删除也不再生效（只读忽略）；
  事后核对面是 `record_log`、提交授权与 `repo_rule_paths` 合并判据。

## 复审响应（2026-12-11 第二轮，外部审查 a/b 逐条核实）

原则：先复现再改；能归到"这件事本来就是机械判定"的才进机制，其余留指引或登记为候选。
全部修正在三处收口（代码 + 测试 + 机制/规范文本），不做补丁式叠加。

### 已复现并修正（3 项，均为本轮引入或本轮未闭合的真实缺陷）

| # | 审查意见 | 复现 | 修正 |
|---|---|---|---|
| 1 | 归档拒绝会清掉用户已暂存的内容 | `git add` 后改文件再拒绝 → `git show :a.txt` 从 `v2-staged` 变回 `v1` | R1 核对移到**任何 `git add` 之前**（`_require_expected_delivery`），拒绝路径不再写索引；facts 增加 `index_untouched` 与"索引未被 reset"出口。既有暂存实测保留 |
| 2a | 校验后仍可能先提交再报失败 | 摘要读取与 `git commit` 之间写入 → HEAD 已推进 | 声明边界写入机制稿/规范/代码 docstring：提交前核对 + 提交后由 `_archive_state` 报 `WF_CHECK_STALE`（记录不进终态）；不伪造"提交前原子拦住" |
| 2b | `.gitattributes text eol=crlf` 导致正确提交被判失败 | 实测：提交成功但 `commit content does not match` → `WF_PERSISTENCE_FAILED`，HEAD 已推进 | 删除"提交树 blob vs 工作树字节"比对（过滤器使两者天然不同）；`post_commit_edits` 改用 `git status --porcelain`（过滤器感知），`delivery_content_digest` 只保留工作树一种来源 |
| 3a | 复杂任务 pass 后报告丢失仍被 `review_binding` 拒 | 删报告后 `review_binding` → `binding=False ['digest_mismatch']` | `review_binding` 只核**记录级**身份（`result_digest == 记录的导入摘要`），文件现状不再判 binding；文件事实统一投影为 `evidence_unavailable` |
| 3b | 轻量任务报告丢失后未处置 blocking"消失" | 实测：报告在 → `WF_UNRESOLVED_BLOCKING`；报告丢 → 门禁 `True` | C3 改为按**记录**分两档（`review.passed_rounds` / `split_unverifiable`）：已 pass 轮 → 保管事实；未判定/非 pass 轮 → 仍阻断（`WF_REVIEW_INVALID`，给恢复原字节/重新判定/人裁放行出口）。草稿增 `unverifiable_evidence_pending` 与摘要行 |
| 3c | `wf-finish` 同时给"只作事实"和"找人签放行" | 文本冲突 | `wf-finish`/`wf-repair-loop`/`wf-review-accept-unknown` 三处收敛为"按该轮是否已判定 pass 分档"，单一说法 |

同时把 `WF_EXECUTOR_UNCONFIRMED` 的默认出口写成可执行路径（本任务批准触碰面没覆盖 `project-config.json` 时先开只碰该路径的小任务；或删键回落全局键），避免"环境小故障 → 无从下手"。

### 核实为"非缺陷/不进本任务"（登记理由，不静默丢弃）

- **共享文件仍进默认提交清单**：这是 R2 的设计边界（"人签提交集合含明确属他人且未处置的路径时，入口必须给可执行出口，不能静默提交"）。AI 不能单方面把一条路径从交付面移除——缩面要走人签 `--workspace-exclusion`（或对方处置）。改它等于把"归属判断"从人手里拿走，超出 R1–R7 授权；草稿已给 `shared_path`/`other_task_pending` 与摘要行作为输入。
- **WIP 的 d 档出口顺序**：出口清单已含最轻的 `--workspace-exclusion` + `owner_task`，顺序是 2026-12-08 评审调过的；重排会改 `next` 指向，收益不明 → 不改，登记为观察项。
- **`.proto` 注释即提 complex / `AGENTS.md` 读不到保守判变**：属复杂度分级模型（`unknown → 提议复杂 + 降级需人签`），改它要动 charter T4 相邻判据与人签口径 → 单独立项，本任务不动。
- **返工复盘必须补**：D4 明确"返工复盘硬门禁不可移出 required" → 不改。
- **spec-update 被 touch_paths 卡住**：属机制级授权面（`.wf/` 控制面写权限），需要设计闸门与人裁 → 登记候选，本任务不做。
- **执行器解析与宿主规则冲突、Trellis 强阻断、双轴 notes 摘要绑定**：分别属跨项目规则面、D3 有意强阻断、防陈旧设计 → 登记，不改。
- **清理债（writer 兼容层、`WF_NOT_ENABLED` 等）**：原因码是只增不改的注册表（发布后语义不动），"写权已退役"句子是**当前**指引（告诉 AI 没有释放动作可做），不是残留 → 保留；真死码按"删前全域 grep"另行处置。

### 本轮修正后的验证

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
# Ran 2911 tests — OK (skipped=43)
validate-wf-docs.py / validate-skills.sh / validate-wf-design.py / check-doc-refs.py   # 全绿
```

新增/改写的用例：`test_archive_commit_consistency.py`（含"拒绝保留暂存""CRLF 不误报"）、
`test_repair_scope.py`（C3 两档正反例、`review_binding` 记录级、`repair_scope` 新投影）、
`test_archive_delivery_evidence.py`、`test_stop_explicit_object.py`、`test_help_domains.py`。

## 复审响应（2026-12-11 第三轮，外部审查 a/b）

结论先说：**b 的 3 条确认项全部复现并修正**（其中 2 条是上一轮修法留下的真缺口），a 的条目仍按"机制 vs 指引"
逐一裁定，未处置项都写清了原因与下一步。

### 已复现并修正

| # | 审查意见 | 复现 | 修正 |
|---|---|---|---|
| b1 | 提交前核对与 `git commit` 之间仍可被改写，归档返回 `WF_OK` | 上一轮摘要在 `state_before` **之后**取：预检→状态快照之间的改动既不触发预检、也不进比对；`.wf/baseline.md`/`project-config.json` 缺失时 `_archive_state` 连内容摘要都算不出（实测 `current_check_anchor` 返回 error） | ① 内容身份改为 **git blob 身份**（`delivery_blob_ids` = `git hash-object`，与 `git add` 写入同一对象、过滤器已应用）；② 取在 `archive_precheck` **之前**；③ 提交后再按**提交树 blob** 兜底（带提交号、记录不进终态），并用专门用例把"最后几毫秒"这条边界钉住 |
| b2 | `git commit` 失败后索引被 `git add` 改过，用户分块暂存丢失 | 实测：hook 失败后 `git show :a.txt` 从 `v2-partial` 变成 `v3-full` | `_index_snapshot`（提交前快照）+ `_restore_index`（`update-index --index-info` 写回原 blob、`--force-remove` 移出新增项）只在提交失败时执行；失败如实报 `index_restored`/`index_restore_detail` |
| b3 | 判定之后才导入的迟到报告：可读时阻断归档、删掉后放行 | 实测两端（`WF_UNRESOLVED_BLOCKING` ↔ 通过） | 分档判据从"该轮有 pass"收紧为"**被 pass 判定覆盖**"（`covered_by_pass_decision` ← 该轮判定当时固定的证据集合 `frozen_evidence_for` 的 `slots`/`image`）；迟到报告两侧一致：可读→阻断、不可读→按未判定阻断（开新一轮纳入或人裁放行）。旧记录没有可核证据集合时按已判定处理（声明边界） |
| b4 | 返工后复盘仍是硬门禁 | 属实 | **不改**：D4 明确"返工复盘硬门禁不可移出 required"。代码注释/速查说"由 AI 判断"指的是**复盘内容**与触发判断，不是"可以不做" |

### 核实后仍不进本任务（含上一轮已裁定项，避免重复提出）

- **spec 沉淀被 `touch_paths` 卡住**（已核实：`cmd_spec_update` 的目标路径必须被 `touch_paths` 或 `expand` 覆盖）。
  这条摩擦是真的，但最小修法不只一个 `if`：`.wf/spec/**` 目前走"记录/知识面"的分类与提交口径，放开授权要同批
  改交付分类、归档提交面、设计稿 §4.2/§6.3 与验收行——属设计闸门级改动。**建议单独立项**，探针方案：
  `spec-update` 的 `.wf/spec/**` 目标列为"固定职责路径"（与任务记录同级），保留 `validate_changes` +
  knowledge 记录 + Check 策展核对作为事后核对面，并同批补 §8.2 验收行。
- **执行器解析与宿主/用户级 Python 规则冲突**：跨项目规则优先级属安装面/人裁，本任务不动；`WF_EXECUTOR_UNCONFIRMED`
  的默认出口已改成可执行路径（上一轮）。
- **`AGENTS.md` 读不到即保守判变 → 复杂分级**：与 `.proto`/OpenAPI 注释同一族——复杂度模型问题（unknown → 提议
  复杂、降级需人签）。已连续两轮核实为"方向可议、改动属 charter T4 相邻判据"，**建议单独立项**，本任务不改。
- **双轴 notes 逐字符摘要绑定**：防陈旧方向正确；每轮本来就要重写 `verdict`/覆盖轴，`--review-notes-draft` 是入口
  生成的骨架，"重出骨架"是正常流程而非缺陷 → 不改。
- **Trellis 常驻写门禁**：D3 有意强阻断，改动需 charter T7 人审 → 不改。
- **清理债**（writer 兼容层、`WF_NOT_ENABLED` 等）：原因码表发布后只增不改；"写权已退役"句是**当前**指引；
  repair 的死分支要先做"全域 grep + 消费点核对"的独立审计，不在本任务内顺手删。

### 第三轮验证

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
# Ran 2917 tests — OK (skipped=43)
validate-wf-docs.py / validate-skills.sh / validate-wf-design.py / check-doc-refs.py   # 全绿
```

新增断言：`test_archive_commit_consistency.py`（提交失败恢复索引、预检后改动静默拒绝、**add→commit 窗口**的
提交后兜底、CRLF 不误报）、`test_repair_scope.LateReportBoundaryTest`（迟到报告可读/不可读两侧同阻断、被引用报告
丢失仍为事实）。`test_09_c3_two_tiers` 改写为按"判定当时证据集合"分档。

## 第四轮：用户裁定实施的两项（R8 spec-update 固定职责 / R9 复杂度提示降级）

用户裁定在本轮一并做掉这两项，均按"机制只做机械判定、语义交 AI + 人"落地，并同批改设计稿/机制稿/索引表/用例。

### R8 知识面写入 = `spec-update` 固定职责

**问题**：`cmd_spec_update` 要求目标路径被批准 `touch_paths` 或 `expand` 覆盖——"这次学到了什么"无法在 Plan 期
预告，忘了写 `.wf/spec/**` 就只能人签扩面或回 Plan 重批，实施期学到的规则被逼成 `task-knowledge --no-update`。

**设计**（定义在 design §6.1「知识写入口径」，机制登记在 mechanism §8.4 的 spec-update 行）：
- `.wf/spec/**`、`.wf/out-of-scope/**` 是**固定职责**写入面：不需要写进批准触碰面。范围由知识通道自己的校验
  承担（可写类别 `paths.write_target_allowed`、项目边界、引用冲突、结构/元数据、三段同步）；事后面对人是
  收工/归档的提交签名与 Check 的**规则版本锚点**（改规则会让旧 Check 失效、必须重跑）。
- 非知识面目标（基线/配置）仍要批准触碰面或 `expand`——那条路本来就不该由 spec-update 顺手走。
- **归属只认本任务实际写过的路径**：`knowledge_activity` 的 old/new paths + 三段结构文件
  （`scope._spec_update_paths` 唯一实现）。并行会话各自改的规则互不认领（没有该记录就不认领）。

**落点**：`paths.knowledge_target_allowed`（新）；`tasks._spec_update_scope_problem`（逐路径唯一判定）；`scope.classify_candidates`
的 `_sync_owned` 改为按记录归属；`wf-continue` 删掉"把 `.wf/spec/**` 写进 touch_paths"的提醒；`wf help spec-update` 注释。
**用例**：`test_spec_update_fixed_duty.py`（9 例：知识面放行、非知识面仍要覆盖、expand 仍生效、三件套归属、
他人知识改动不被认领、无记录不认领）。

### R9 复杂度：路径形态与"证据不可读"只作提示

**问题**：`*.proto`/`openapi*`/`schema.sql`/`migrations/**` 这类**文件名**命中就 `unknown` ⇒ 直接提议 complex；
`AGENTS.md` 托管块读不到时保守判"变了" ⇒ 同样提议 complex。环境/路径形态被转成整套复杂手续。

**设计**（design §4.3 条件②改写）：
- 文件名形态 → `hint`（`contract-surface-hint`，记入 `plan.complexity_hints`）：由 AI 看实际 diff 判断是否改调用方
  契约；声明 `contract_changes` 才按契约面判。**收集提示不早退**（同一计划既有 `x.proto` 又有真契约面时不得漏判）。
- `AGENTS.md` 托管块三态（`_agents_block_state`）：可证变 → `true`；可证未变 → `false`；**读不到/无 HEAD → `hint`**
  （`agents-block-unavailable`），不判"变了"。"HEAD 无该文件、工作树新增托管块"仍按可证变。
- 治理面（条件①）与"已证实的契约面"（`.wf/**` 框架契约）仍按复杂——真正改变承诺的证据没有降级。

**落点**：`scope.contract_surface_condition` / `_agents_block_state`（删掉仅作兼容的 `_agents_block_changed`）；
`wf-continue` 的 replan 说明、`quick-reference` 的环境前提各补一句"文件名只是提示"；design §4.3 / 机制稿 spec-update 行。
**用例**：`test_complexity_conditions.py`（`openapi`/`api/**`/`db/migrations` 均为 hint、`.proto` 提案 light + 提示、
`.wf/lib` 仍 complex、hint 不遮蔽真契约面、无 HEAD 的 AGENTS.md 为提示、新增托管块仍判变）。

### 收口

- 设计索引表新增 `知识写入口径 · §6.1` 行，并把 §6.1 补进 `任务归属` 的词面列（机检要求逐节登记）；
  机制稿 §0.1 输入摘要按新的 design/index 字节重算（4/4）。
- `build-wf-release.py --verify`：20 个文件与发行树不同（源树先行、未重建、未 bump 版本，预期）。

### 第四轮验证

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
# Ran 2931 tests — OK (skipped=43)
validate-wf-docs.py / validate-skills.sh / validate-wf-design.py / check-doc-refs.py   # 全绿
```

## 复审响应（2026-12-11 第五轮，外部审查 a/b）

b 的 3 条全部复现并修正（其中 b2/b3 是 R8 落地后的连带缺口）；a 的条目按"机制 vs 指引"裁定。

### 已复现并修正

| # | 审查意见 | 复现 | 修正 |
|---|---|---|---|
| b1 | 归档校验漏掉可执行权限变化 | `chmod +x` 只改 git 模式、不改 blob；只比 blob 时"Check 后改权限"随提交落库仍 `WF_OK` | 内容身份改为 `<mode>:<sha>`（工作树按可执行位映射 100644/100755、符号链接 120000；提交树用 `_tree_entries` 的 mode+blob）；实测：Check 时 0644 → 改 0755 → **提交前拒绝**（`expected 100755 / actual 100644`），HEAD 不前移 |
| b2 | 固定职责与 Check 治理面门禁冲突 | 基线模板把 `.wf/spec/**` 声明为治理面时：spec-update 可写、`task-check` 报 `WF_SCOPE_UNRESOLVED` | `scope.declaration_violations(..., fixed_duty=…)`：本任务**实际写过**的知识面路径不算"未声明的治理面改动"（判据仍取记录 `_spec_update_paths`，不是整类目录）；`wf-spec-update` 开头的"只能在当前任务批准范围内执行"改成固定职责口径；设计稿 §6.1 与机制稿 spec-update 行同步 |
| b3 | 并行会话的共享索引跨任务提交 | A 的归档提交了含 B 新规则链接的 `index.md`，但不含 B 的规则文件 | 归档草稿与归档结果新增事实 `shared_knowledge_index`（结构文件清单只取 `spec.SPEC_STRUCTURE_FILES`）+ 摘要行："整文件提交会带上对方未提交的条目，确认对方规则也会提交或等对方先归档"；不新增门禁 |

### 核实后仍不改（含已裁定项）

- **执行器与宿主规则冲突**：机制上已是"项目配置优先 + 报告实际解释器"，缺的是**作用域**说明——已在
  `session-flow`「执行器」补一句：本节只约束项目命令，AI 自己跑的验证/构建按宿主与项目工具规则；两者不一致时
  如实说明哪一档跑的，不为对齐改配置键。
- **双轴 notes 的摘要绑定**：notes 绑的是 `check_anchor` + `content_digest`（就是本轮对象本身），骨架由
  `--review-notes-draft` 生成并预填。放宽到"锚点输入集合不变即可"会让"内容变了的结论"被复用，是防陈旧的
  反向削弱；重出骨架是一条命令的成本 → 不改。
- **清理债**（writer 兼容层/`WF_NOT_ENABLED`/repair 死分支）：原因码表发布后只增不改；"写权已退役"句是**当前**
  指引；死分支需要独立的"全域 grep + 消费点核对"审计，不在本任务顺手删。

### 第五轮验证

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
# Ran 2937 tests — OK (skipped=43)
validate-wf-docs.py / validate-skills.sh / validate-wf-design.py / check-doc-refs.py   # 全绿
build-wf-release.py --verify   # 22 个文件差异（源树先行、未重建、未 bump，预期）
```

新增断言：权限变化属内容身份（提交前拒绝）、固定职责路径不构成未声明治理面改动（三例正反）、
共享索引并行写者事实（两例）。
