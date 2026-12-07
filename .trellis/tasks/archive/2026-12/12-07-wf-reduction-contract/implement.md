# 实施计划：wf 减法与契约收敛

> 执行模式：DSH inline（主会话实现 + 自查，不派发 implement/check 子代理）。
> 阶段纪律：本文件批准前不改 `payload/**`、`skills/**`、`workflow docs/**`、`scripts/tests/**`；只读检索与任务产物除外。
> 提交纪律：每个子阶段完成后只做本地自查与定向验证；最终提交/归档只在用户明确同意后执行。

## 0. 启动前（只读，一次性）

- [ ] 读 `.trellis/spec/docs/wf-design-revision-gate.md`、`.trellis/spec/docs/wf-delivery-discipline.md` 的 §15–§18、`.trellis/spec/guides/proposal-self-review.md`、`review-phase-discipline.md`。
- [ ] 确认基线：`git status` 干净；记录当前 HEAD（用于回滚 diff 判据）。
- [ ] 跑一次基线验证（只读/可重建前先记录现状）：`/softwares/python/bin/python3 scripts/validate-wf-design.py`、`/softwares/python/bin/python3 scripts/check-doc-refs.py`、`./scripts/validate-skills.sh`。
- [ ] 记录当前测试基线：`/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`（只记录失败集合，不在本步修）。
- [ ] 全域 `grep` 待删符号：`ctx.key`、`session_mod`、`identity_store`、`activation`、`session-bindings`、`materials_identity`、`round_materials_basis`、`repo_rules`、`identity_path`、`handover_next`、`input_refs`。输出到任务记录，作为每个子阶段的检查面。

## 1. 子阶段 S1：显式对象（身份/启用/绑定收敛）

**目标**：写命令显式 `--task`；无 `enable` 前置；旧绑定/activation 只读；`.wf-lock` 保留。

- [ ] 设计细化：列出 `ctx.key()` 的全部消费点，按“任务级动作 / 审查槽位 / 只读缓存 / 可删除”四类处置；形成一次性映射表。
- [ ] 命令面：写命令缺 `--task` 时 `WF_USAGE_INVALID` 并给 `status` 列任务出口；读命令无 `--task` 时列活动任务，不猜对象。
- [ ] `enable`：改为兼容 doctor（安装/Trellis/Git/平台检查），不写 activation、不阻断写命令；`--new-session` 提示退役；`bind` 只写非权威 `.wf/.runtime/last-object`（可丢弃）。
- [ ] 删除/停用 `session.py` 身份解析、`identity_store.py` anchors/attachments/host-map、`WF_HOST_ENVELOPE` 身份注入、`inflight_reuse` 写矩阵；保留旧记录读取为 `legacy_*` 事实。
- [ ] 任务级幂等：`task-new`/`task-start` 等原先依赖 session 侧车的 pending intent 改为任务记录 action id；重入只补未完成部分。
- [ ] 审查槽位：`review-context`/`review-import` 的 claim 由 `(task, round, agent)` + `.wf-lock` 承担，不依赖 session key。
- [ ] Skill/流程：重写 `wf-start`（去掉 enable/身份段，保留对象选择/初始化/bootstrap）、`wf-continue`、`wf-finish` 的并行/绑定段、`session-flow.md` 第 0–7 条；`quick-reference` 的启用/建对象/换会话行。
- [ ] 测试：新增“同终端两会话各做不同任务、显式 --task 不串对象”“无 enable 全流程”“旧 binding 只读”“旧 activation 不阻断”允许/拒绝断言；删除/改写依赖 session key 的夹具。
- [ ] 定向验证：`/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` 中 S1 相关模块；`/softwares/python/bin/python3 scripts/validate-wf-design.py`（若 S1 已动规范面）。
- [ ] 回滚点：本阶段只提交候选；回滚判据 `git diff <baseline> -- docs/workflows/wf/payload docs/workflows/wf/skills docs/workflows/wf/payload/workflows scripts/tests` 为空。

## 2. 子阶段 S2：审查最小协议

**目标**：保留三条机械核心；最小报告/主会话复核/人签收敛；**materials identity 与 `--register-only` 收敛为兼容入口**（不删除）。

> 2026-12-07 复核决定：框架设计原文是“不再要求”，不是“删除”；`--register-only` 仍承担“报告未到齐时只登记关闭”的显式入口，materials identity 仍承担材料完整性基线。删除会破坏旧报告读取与审查强度，故本阶段按“收敛为兼容入口”执行；理由见 §9/§10。

- [ ] 报告契约：新增 `wf-review:v1` 最小头（task/round/check/anchor/agent/verdict）+ findings（id/severity/statement/evidence）；解析器容忍额外正文；旧协议块兼容读取。
- [ ] `review-launch`：材料 + `submitted_scope` + `check_anchor`；外发确认改为 `--export-ok --quote --source` 一次记录；不再生成独立 export 授权文件。
- [ ] `review-import`/`review-decide`：只核报告存在、头字段、check_anchor、blocking 处置、主会话复核摘要；`materials_identity`/`round_materials_basis`/`materials.state`/`coverage_conflicts`/`deferred_suggestions`/`--register-only` **收敛为兼容入口**（当前协议不再要求，旧报告读取与完整性检查保留）。
- [ ] 单 reviewer：`--single-reviewer-acceptance --quote --source` 一次记录；与 finish 残余风险接受合并；不再独立文件。
- [ ] `review-status`：只读当前轮/槽位/报告/判定；materials 身份分支收敛为兼容入口（只留旧报告与完整性检查），不再多页文案分叉。
- [ ] Skill/流程：重写 `wf-review`（最小模板，不写五轴 schema）、`wf-review-action`（采信/blocking 处置/一批修订）、`wf-continue` 审查段、`wf-finish` 的 materials/deferred 段、`review-flow.md`、`quick-reference` 审查行。
- [ ] 测试：旧报告兼容、最小报告 pass/fail、check_anchor 失配拒、blocking 未关闭拒、单 reviewer 人签一次生效、材料重出同 Check 不失效；materials 状态机夹具收敛为兼容/完整性断言（不删旧报告读取覆盖）。
- [ ] 定向验证：review 相关套件 + `wf_runtime/full/run_all.sh --full`。
- [ ] 回滚点：同 S1；只回退 review 相关文件与段落。

## 3. 子阶段 S3：纪律门降级 + 机械洞

**目标**：spec 读取、内部双轴、K6 规则文件、目录 input_refs、草稿、handover、identity_path、Trellis、timeout。

- [ ] spec：保留 `curation_matched`/frontmatter 校验/spec 版本进 Check 锚点；删除“本会话读全”`WF_SPEC_INCOMPLETE`；`spec --matched` 仍可读。
- [ ] 内部双轴：`task-check` 接受 `--self-review` 内联；复杂/行为变更仍要求；轻量默认 not_required；`--review-notes` 兼容。
- [ ] K6：已批准 `touch_paths` 内规则文件不再要 `repo_rules` 授权；越面走 `expand`；`authorize` 写任务记录 `authorizations[]`；旧文件读取合并。
- [ ] `verify resolve` 并入 replan/approve 决定；`--include-preexisting` 只在预览列出时使用；`status` 指引先 `--short`。
- [ ] `input_refs` 只接受文件；目录/缺失在 start 前报明确出口。
- [ ] 草稿：`.wf/.runtime/<name>.json` 自动加 task 子目录；文档示例同步。
- [ ] `handover`：只进 facts，不抢 `next`。
- [ ] `identity_path`：删除键/校验/默认；旧配置忽略。
- [ ] Trellis：`trellis_disabled_confirmed` 且未加载时 `blocks` 降 warning；已加载仍阻断。
- [ ] 超时：验证项 `timeout_seconds` 可选；缺省回退全局；非法值报错。
- [ ] 测试：每个洞一对允许/拒绝断言；spec 未读不再阻断；轻量任务无 notes 通过；已批准规则文件无额外授权；目录输入拒；草稿不互撞；handover 不影响 next；旧配置不报错；Trellis 残留可启用。
- [ ] 定向验证：check/tasks/config/scope 相关套件 + 全量 runner。
- [ ] 回滚点：按洞分组回退；不跨组。

## 4. 子阶段 S4：规范面重写与同批回扫

**目标**：设计稿/机制稿/实现稿/索引/README/skill/help 与当前语义一致；无“退役提示 + 旧正文”双口径。

- [ ] 重写 §1.1 固定流转清单、§1.3、§4.4、§5.2/§5.3/§5.4、§6.5；删除 :12 全局退役提示。
- [ ] 机制稿/实现稿：同步命令、字段、原因码、失败出口；删除 session/anchors/materials_identity/authorize 多文件协议的当前描述；保留旧记录读取说明。
- [ ] 索引：按 `wf-design-revision-gate` 第 3/8 条做词面候选与语义消费点双列回扫；新增/删除条目同批登记；不建墓碑。
- [ ] README/skills/quick-reference/help：命令、旗标、inputs、示例同步；13 个 skill 中不再出现 enable/身份矩阵/材料身份/deferred。
- [ ] 验证：`/softwares/python/bin/python3 scripts/validate-wf-design.py`（全绿 + 覆盖率 ≥ 阈值）、`/softwares/python/bin/python3 scripts/check-doc-refs.py`、`./scripts/validate-skills.sh`。
- [ ] 回滚点：文档批量回退到 S3 后基线；不影响代码。

## 5. 子阶段 S5：维护面/锁（可后置）

- [ ] `writer.json` 维护协议收敛为 `.wf/.runtime/maintenance.json` 标记 + `.wf-lock` + `maintenance.jsonl` 回执；删除 generation/preview/checkpoint。
- [ ] install/repair/uninstall 共用同一维护入口；旧 writer 只读。
- [ ] 锁生命周期：移入 `.wf/.runtime` 或允许 uninstall 在确认无进程后删除；去掉“人工清理”常驻步骤。
- [ ] 测试：维护中断恢复、并发安装、卸载保留 WIP、锁缺失/损坏三态。
- [ ] 回滚点：仅维护面文件；不影响业务路径。

## 6. 全量验证（每阶段结束/最终）

```bash
/softwares/python/bin/python3 scripts/validate-wf-design.py
/softwares/python/bin/python3 scripts/check-doc-refs.py
./scripts/validate-skills.sh
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
bash scripts/tests/wf_runtime/full/run_all.sh --full
/softwares/python/bin/python3 scripts/build-wf-release.py --verify
```

- 任一失败先诊断，不盲目重跑；失败命令、关键错误、影响、下一步写入回显。
- `build-wf-release.py --verify` 若因源树改动失败，按 README 的生成流程重建发行树（生成物，不手改）；是否把重建结果纳入本任务提交，等用户确认。
- 全量 runner 通过后核对 `git status`，确认没有运行态/临时文件混入。

## 7. 最终交付检查

- [ ] PRD A1–A7 逐条有证据（命令输出/测试名/文档行号）。
- [ ] 每阶段 `git diff` 自审：无无关重构、无顺手改、无未登记字段。
- [ ] 规范面与代码一致；没有“写着已实现但代码没有”的句子。
- [ ] 旧记录读取路径保留；没有静默迁移/删除历史。
- [ ] 用户明确同意后才执行提交与归档；提交只暂存本任务路径。

## 8. 执行记录（2026-12-07）

### S2 最小审查路径（已交付，旧协议保留只读兼容）

- `review-context --minimal`：生成 `wf-review-min-v1` 最小骨架（task/round/check-anchor/verdict/findings；findings 只写 id/severity/statement/evidence）。
- `review-import`：最小报告走独立输入校验，跳过 materials identity/assertion_ref 旧要求；锚点仍核。
- `review-decide`：`protocol: wf-main-min-v1` 的简短复核文件自动补成内部五轴/采信视图；旧五轴文件仍可读。
- `review-launch --export-ok --quote --source`：一次记录人的外发确认，不再要求先 `authorize record`。
- 新增 `test_review_minimal.py`（5 例）与端到端手工验证（两 reviewer 最小报告 → import → minimal main review → decide pass）。
- 未删除旧 materials identity 状态机/single-reviewer 文件流：它们作为旧报告兼容读取保留，待后续发行窗口再瘦身。

### S3 机械洞批 1（部分）

- `.wf/.runtime/<name>.json` 裸草稿自动落到 `.wf/.runtime/<task-id>/<name>.json`。
- `identity_path` 旧配置不再报错，读取端按 P1 兼容忽略。
- `trellis_disabled_confirmed=true` 且 `trellis_loaded=false` 时，Trellis 托管块降为 warning；已声明加载仍阻断。
- 未完成：spec 读取侧车阻断降级、内部双轴 `--self-review`、K6 repo_rules 合并、verify resolve 合并、input_refs 目录校验、timeout_seconds。

### S2 追加（单 reviewer 一次性接受）

- `review-decide --single-reviewer-acceptance-quote <原话> --single-reviewer-acceptance-source <来源>`：
  入口合成 `by/at/quote/source/residual_risk/round/task`，不需要预先写接受文件；`source` 归一为
  `user-declared`，`by` 保留人的来源（如 `human:test`）。
- 手工端到端：单 reviewer 最小报告 + 最小 main review + 一次性接受 → `verdict=pass`。

### S3 机械洞批 2（部分）

- `input_refs`：`consume_at=start` 的 `from: project` 输入必须是可读**文件**；目录/缺失在开工前 `WF_VERIFICATION_UNREADY`。
- `timeout_seconds`：验证项可声明正整数（0=无上界）；非法值 `WF_RECORD_INVALID`，Check 与开工共用。
- K6：已批准 `touch_paths` 内的 `repo_rules` 文件不再单独要求 `authorize record choice=repo_rules`。
- 未完成：spec 读取阻断降级、`--self-review`、`verify resolve` 合并、materials identity/`--register-only` 收敛为兼容入口。

### S3 追加（spec 读取降级）

- `spec_read_state`：`not read in this session` 不再进入 missing；curation/frontmatter/摘要变化仍阻断。
- 保留 `curation_matched`、spec 版本/哈希进 Check 锚点；`WF_SPEC_INCOMPLETE` 只因策展/规则本身不可用产生，不再因“本会话没读”产生。

### S3 机械洞批 3（2026-12-07 本轮）

- **双轴降为指引（A3）**：`plan.complexity != "complex"` 时 `task-check` 不再要求 notes 文件。
  - `--self-review "<一句自评>"`：内联合成两轴 `pass` + basis，绑定本次 `check_anchor`/`content_digest`，记 `internal_review.mode=inline`。
  - 两者都不给：记 `internal_review.mode=not_required`，`validate_check_result` 不再按缺失轴拒绝。
  - 复杂任务仍要求 notes 文件；复杂任务传 `--self-review` 直接 `WF_USAGE_INVALID`；notes 与 self-review 互斥。
  - 新增 `scripts/tests/wf_runtime/test_check_light_review.py`（8 例，含 finish 门禁口径）。
- **`authorize` 最小记录（A5）**：`authorize record` 成功后同时向任务记录追加 `authorizations[]` 条目，字段严格 `action/paths/content_digest/quote/at/by`，值一律取脱敏副本；`authorize show` 的 facts 增加 `entries`。授权原件（`authorization-<action>.json`，脱敏）仍是审计凭证，旧文件读取不变。新增 `authorize.minimal_entry()` 与 2 个单测。
- **`identity_path` 真正删除（A6）**：从 `protocol/thresholds.json`、`config.DEFAULTS`、`value_of`、`Context.identity_path` 中移除；旧配置含该键时按未知键忽略、不报错。协议不变量测试与设计闸门同步。
- **`verify resolve` 合并（设计 §1.3）与 `--register-only`/materials identity 收敛为兼容入口**：verify resolve 已合并；兼容入口保留，见下“兼容面与后置项”。

### S2/S4 收尾（2026-12-07 本轮）

- 最小报告成为当前协议：`wf-review:v1` 头 + findings；机制稿新增“最小报告协议（当前）”，旧协议段落标注只读兼容；`wf-review`/`wf-review-action` skill、`review-decide`/`review-context`/`review-status` 帮助同步；材料身份只在旧协议路径核对。
- 设计稿 §1.1/§1.2/§1.3/§4.4/§5.2/§5.3/§5.4/§6.5/§7.1/§8.2 重写为显式对象语义：删除全局退役提示，定义改为“显式对象选择/最近对象提示/对象定位缓存/对象内定位”，旧绑定/activation/anchors 标为只读。
- 机制稿 §1.4 重写为“显式对象协议 + 旧记录只读”；移除请求信封/身份四态/host-map/activation 的当前规则描述；§8.1 配置表删 `identity_path`；`task.spec-loaded`/D14/§11 验收项同步。
- 实现稿 §2.2 由“请求信封与自动身份”改为“请求信封已退役”；`enable` 行、`run advance`、状态短视图、V1/G07/D14 交付表同步。
- 索引表：`会话身份→显式对象选择`、`会话绑定→最近对象提示`、`活动任务指针→对象定位缓存`、`绑定内定位→对象内定位`；机制稿二值场景映射同步；设计/索引输入摘要已更新。
- 验收夹具：会话绑定/身份相关行改为显式对象与旧绑定只读。

### 兼容面与后置项（2026-12-07 第二轮修正后）

- **`materials_identity` 状态机、`--register-only`**：保留为旧报告兼容路径，不是当前协议；帮助与机制稿已标注“旧协议兼容”。删除会破坏 PRD 要求的旧报告可读性，故不删。
- **`verify resolve`**：已并入 `task-replan`/`task-approve` 的 `resolutions[]`（一次人签），单独入口保留；详见 §9。
- **R6 维护面收敛（S5）**：PRD 明确可后置、不阻塞 R1–R5；代码与文档一致，另立任务。

### 全量验证（2026-12-07 本轮实测）

| 检查 | 命令 | 结果 |
|---|---|---|
| 单测全量 | `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` | `Ran 2628 tests ... OK (skipped=43)` |
| 设计闸门 | `/softwares/python/bin/python3 scripts/validate-wf-design.py` | OK：定义 100% / 消费 100% / 二值 93/93 / 三档 14/14 / 输入摘要 4/4 |
| 文档引用 | `/softwares/python/bin/python3 scripts/check-doc-refs.py` | 0 problem(s) |
| skills | `./scripts/validate-skills.sh` | OK（25 skill + spec 交叉检查） |
| 全量 runner | `bash scripts/tests/wf_runtime/full/run_all.sh --full`（`WF_RESULTS_DIR` 指向可写临时目录） | `GATE-OK`：147 执行单元 / 57 套件 / 5 流程 / 85 repro，fail=0 |
| 发行树 | `/softwares/python/bin/python3 scripts/build-wf-release.py --verify` | **红（按预期）**：`docs/workflows/wf-release/` 仍是 0.0.46 快照，本轮源码变更属于下一发行批次；重建与否需人决定（同版号换内容=发行身份冲突） |

### PRD 验收对照（A1–A7）

- A1/A2 显式对象：`test_explicit_object.py`（stateless key/binding、task-new 无 enable、写命令缺 `--task` 拒、绑定不注入默认）；全量 runner 的 `parallel-sessions`、`bind-instance-mismatch`、`bind-run`、`envelope-cache-and-short` 绿。
- A3 轻量不停：`test_check_light_review.py` 8 例；spec 读取降级（批 2）保持。
- A4 一次审查可走通：`test_review_minimal.py` 5 例 + 最小报告协议写入机制稿/skill/help；`review-legal` 旧路径保留只读。
- A5 K6 最小记录：`authorize.minimal_entry()` 六字段 + 脱敏单测；已批准触碰面内规则文件不再要额外授权（批 2）。
- A6 机械洞正反例：目录 `input_refs` 拒、草稿分任务落点、`identity_path` 删除、Trellis 残留降 warning（批 1/2 + 本轮 `identity_path` 真删除与协议不变量）。
- A7 文档一致：三项文档闸门绿；`wf-release --verify` 见上表（待人决定发行批次）。

## 9. 复核修正（2026-12-07 第二轮：对“S4/S5 残留”判断的质疑与修正）

### 9.1 对判断逐条的核对结论

| 判断 | 核对结果 | 处置 |
|---|---|---|
| 设计稿 :678 仍写“稳定会话身份/持久绑定” | **成立**（原文确有此句） | 改为“显式对象与旧绑定只读” |
| 机制稿 §9.2 保留整段旧 materials identity 协议，与 S2 删除目标冲突 | **部分成立**：不是“删除目标”未做，而是 §9.1 的字段表把旧协议写成当前协议、§9.2 又重复一段最小协议；规范面自相矛盾 | 重写 §9.1 为“当前最小报告 + 旧协议只读兼容”两段，§9.2 删重复段、旧协议段落明确标注，并说明最小报告导入仍登记材料身份 |
| 实现稿/机制稿多处 writer.json 维护面（S5） | **成立但不属本任务缺陷**：PRD R6 明确“可后置、不阻塞 R1–R5”，代码与文档一致 | 不改；S5 另立任务 |
| S5 基本未开始，需实现 maintenance.json + 锁三态测试 | **成立**，但属 PRD 明确后置项 | 不做；见上 |
| 删除 `--register-only` 及分支/测试（判断原文） | **判断过强**：PRD R2 只说“不再要求”，未要求删除；它是旧报告登记路径，删除会破坏旧记录读取 | 保留为兼容入口，帮助与机制稿标注“旧协议兼容” |
| 删除 materials identity 状态机、只保留旧记录读取（判断原文） | **自相矛盾**：旧记录读取正需要该状态机（导入/判定核身份、drift/stale 判定）；PRD 兼容约束要求旧报告可读 | **收敛为兼容入口，不删除**：最小报告不声明/不要求身份，旧报告读取与完整性检查保留 |
| `verify resolve` 并入 replan/approve 决定 | **成立，是真实缺口**（PRD R3） | 已实现：`resolutions[]` 可随 `task-replan`/`task-approve` 决定同批提交，复用 `projection.apply_resolutions`；单独入口保留 |
| `scripts/tests` 最近一次 2618 tests | **不准确**：当前为 2633 tests | 以本轮实测为准 |

### 9.2 复核中额外发现并修正的问题（判断未列出）

- **`if False` 死代码 ×2**（`review.py` 导入 drift 守卫、判定 materials stale 守卫）：上一轮为让最小报告通过而静默禁用，导致旧报告材料变化不再被拒。已恢复原判据；最小报告由“导入时登记身份 + 判定核变化”承担，不靠禁用守卫。
- **`definition`/`run create` 仍要求信封身份**：与“写命令显式对象、无 enable/信封前置”矛盾。已改为 project 键 stateless；`EXPLICIT_CONTEXT_COMMANDS` 仅保留 `review-context`（无 `--as` 时的署名回退）。
- **机制稿 §1.4 表仍把 `session-bindings` 写成 start 首次绑定写入**、**line 159 仍写“首次绑定建立 instance_id”**、**设计稿 §1.2 仍写“活动指针与持久绑定证明启用”**、**实现稿运行态表写“只能由持久绑定重建”**：均已改为“旧记录只读/可丢弃提示”。
- **机制稿 §9.2 仍写“人数至少两份”**、设计稿/实现稿多处写“两个异种 CLI 会话”：与单 reviewer 人签接受路径不一致。已统一为“默认两个；只有一个时一次人签接受”。
- **`run create` 仍写 legacy 绑定提示**：保留（非权威、不参与判定），文档明确标注，不再声称“旧绑定完全不写”。

### 9.3 本轮验证

- `scripts/tests`：`Ran 2633 tests ... OK (skipped=43)`。
- 全量 runner：147 执行单元（57 套件 + 5 流程 + 85 repro），`fail=0`，`GATE-OK`。
- `validate-wf-design.py`：定义/消费 100%，二值 93/93，三档 14/14，输入摘要 4/4。
- `check-doc-refs.py`、`validate-skills.sh`：通过。

## 10. 第三轮复核（2026-12-07）：对“S2/S5 未完成”判断的裁决

### 10.1 判断核对

| 判断 | 核对 | 处置 |
|---|---|---|
| `--register-only` 仍在（cli/review/测试） | **事实成立** | 保留；框架设计原文是“不再要求”，不是“删除”。它是“报告未到齐时只登记关闭”的显式意图入口，删掉会让该能力要么消失、要么变成隐式（更危险）；帮助与机制稿已标“旧协议兼容” |
| materials identity 状态机仍在 | **事实成立** | 保留；它是材料完整性基线（防导入后被篡改），删除会降低审查强度，与 PRD“审查不削减”冲突。任务设计原“删除”一句已按实际契约改写为“最小报告不声明/不要求，导入登记基线、判定核变化” |
| 机制稿 §9.2 “导入仍登记身份并核变化”不是只读兼容段 | **事实成立** | 已补“这是防篡改检查，不是报告字段要求”，与当前实现一致 |
| handover 仍抢 next | **事实成立** | 已修：`next` 链不再引用 `handover_next`；提示改为 `facts.legacy_handover_hint`；`_run_next_text` 去掉该参数；补 `test_handover_hint_is_a_fact_not_next` 与 `test_handover_does_not_suppress_run_next` |
| S5 未完成 | **事实成立，但属 PRD 后置项** | 不做；PRD R6 原文“可后置、不阻塞 R1–R5、不与日常路径改动混批”，另立任务 |
| 测试数 2618 | **不准确** | 本轮实测 2634（含新增用例） |

### 10.2 本轮额外修正

- 机制稿错误码表 `WF_BINDING_MISMATCH` / `run.locate` 仍写“目标与持久绑定不一致”→ 改为“目标与对象记录不一致”。
- `--short` 视图补 `legacy_handover_hint` 事实（提示可见但不抢 next）。
- 任务设计 §1.2/§1.5 的材料与机制稿表述按实际契约改写，消除“设计说删除、代码保留”的矛盾。

### 10.3 验证

- `scripts/tests`：`Ran 2634 tests ... OK (skipped=43)`。
- 设计/文档引用/skills 三门禁通过。
- 全量 runner：147 执行单元（57 套件 + 5 流程 + 85 repro），`fail=0`，`GATE-OK`。
