# 执行计划：wf 控制流可用性收敛（阶段 B）

> 本文件是执行计划，不代表已开工。只有用户明确批准最终规划后，才运行
> `python3 ./.trellis/scripts/task.py start 12-11-wf-usability-convergence --allow-empty-context`。

## 0. 开工前检查

- [ ] 确认工作区状态：`git status --short`，保留用户未提交改动；
- [ ] 确认当前任务：`python3 ./.trellis/scripts/task.py current --source`；
- [ ] 读取相关规范：
  - `.trellis/spec/docs/index.md`
  - `.trellis/spec/docs/wf-design-revision-gate.md`
  - `.trellis/spec/docs/wf-delivery-discipline.md`
  - `.trellis/spec/scripts/index.md`
- [ ] 记录基线：`python3 scripts/validate-wf-design.py`、`python3 scripts/validate-wf-docs.py` 均通过；
- [ ] 清理可能干扰全量 runner 的 pyc：
  `find docs/workflows/wf scripts/tests \( -name "*.pyc" -o -name "__pycache__" \) -prune -exec rm -rf {} +`

## 1. R1 文档语义对齐

### 1.1 设计稿 §1.1 重写

- [ ] 读取 `docs/workflows/wf-framework-design.md` §1.1 全文与 §0.1 维护协议；
- [ ] 按 `design.md` §2.3 的目标结构重写 §1.1，一屏内；
- [ ] 把历史注记（`enable --new-session` 移除日期等）移到 `docs/workflows/wf/analysis/round-history.md`；
- [ ] 保留每条有效规则的输入、写者、消费点、失败出口；
- [ ] 在默认规则后补“形制类 `WF_SEMANTIC_DECISION` 先按 facts 自解”一句。

### 1.2 设计稿 §1.3/§4.1/§5.1/§5.4

- [ ] §1.3 `wf-spec-update` 行的“已启用会话内”改成不依赖 enable 的表述；
- [ ] §4.1 `start/continue/bootstrap/finish` 四行按 `design.md` §2.1 改写；
- [ ] 删除“bootstrap 与 finish 同样先确认本会话已调用 start”段中的旧前置；
- [ ] §5.1/§5.4 只保留“旧绑定只读/提示”，删除把绑定当事实前提的残句；
- [ ] 全局搜索并逐条判断：
  `rg -n "确认已启用|核对绑定|会话已绑定|已启用（绑定不阻止）" docs/workflows/wf-framework-design.md docs/workflows/wf/payload/workflows/control-flow.md`

### 1.3 `control-flow.md`

- [ ] 改写 `control.task.create` 的“那时会话已绑定这个不可开工对象”；
- [ ] 保留“普通任务创建时核自举前置”的机制语义，只去掉绑定话术。

### 1.4 验证

- [ ] `python3 scripts/validate-wf-design.py`
- [ ] `python3 scripts/validate-wf-docs.py`
- [ ] `git diff -- docs/workflows/wf-framework-design.md docs/workflows/wf/payload/workflows/control-flow.md` 人工复核语义未变。

## 2. R2 审查独立性指引收敛

- [ ] 统计重复点：`rg -n "换一个与实施不同的 agent/CLI|另一个 agent/CLI|不同的 agent/CLI" docs/workflows/wf docs/workflows/wf-framework-design.md`
- [ ] 保留完整论述：设计稿 §6.5 + `review-flow.md`「适用范围」；
- [ ] 其他位置改为一句判断 + 指针；
- [ ] 修改 `review.py` launch `next_`（`design.md` §3.2）；
- [ ] 在 `wf-review` 或 `quick-reference` 加“不要为找 CLI 反复探测”；
- [ ] 不改 `review-decide` 的人数判定与 `facts.advisory` 字段。

验证：

- [ ] `python3 scripts/validate-wf-docs.py`
- [ ] 定向检查 `wf help review-context` / `review-launch` 输出文案（若测试覆盖）。

## 3. R3 最小/全量复核指引分层

- [ ] 改写 `wf-review-action` 第 2 步为“默认最小形态 / 可选严格形态”两段；
- [ ] 默认路径移除 `reliance` 必填叙述；
- [ ] 严格形态保留 `reliance` 三档与“英文枚举”说明，并指向 `wf help review-decide`；
- [ ] 保留 blocking 关闭 `v:/p:/d:` 与锚点一致两条硬规则；
- [ ] 检查 `test_guidance_contracts.py` 是否锁定旧文案；只更新必要断言，不新增脆弱 prose 断言。

验证：

- [ ] `python3 -m unittest scripts.tests.wf_review.test_guidance_contracts -v`（路径以实际测试模块为准）
- [ ] `python3 scripts/validate-wf-docs.py`

## 4. R4 `carries_id` 出口强化

- [ ] 在 `tasks.load_task` 抛 `RecordInvalid` 前挂 `error.task_dir = os.path.basename(path)`；
- [ ] 在 `cli.py` 的 `carries_id` 兜底 facts 增加 `task_dir` 与第二条 exit；
- [ ] 不改错误码、不改 `task_id` 身份、不做自动改写；
- [ ] 新增/扩展测试：
  - 记录 id 正常；
  - 目录名被拒时 facts 含 `actual_id`/`task_dir`；
  - 用 `actual_id` 重试成功；
  - 不存在 id 返回 `WF_TARGET_MISSING`；
  - 归档任务目录名同样给 `actual_id`；
- [ ] 更新 `wf-review` L30-L31 的提示，指向该出口。

验证：

- [ ] `python3 -m unittest scripts.tests.wf_runtime.test_task_lookup_alias -v`（新文件）
- [ ] 若测试放在 `test_explicit_object.py`：`python3 -m unittest scripts.tests.wf_runtime.test_explicit_object -v`

## 5. R5 死代码清理

- [ ] 删除前全仓 grep：
  `rg -n "_owner_ref|_runtime_current_task|_inherited_wip|_default_task_id|archive_unpersisted" docs/workflows/wf scripts`
- [ ] 删除 5 个零引用函数（`design.md` §6.1）；
- [ ] 不删除 `design.md` §6.2 列出的 authoring/test 消费者；
- [ ] 删除后重跑同一 grep，确认只剩历史注释/文档说明（若有，改为不误导的表述）。

验证：

- [ ] `python3 -m unittest discover -s scripts/tests -t .`
- [ ] `python3 scripts/validate-wf-design.py`
- [ ] `python3 scripts/validate-wf-docs.py`
- [ ] 如改动进入发行树：`python3 scripts/build-wf-release.py --version 0.0.64 --verify`（版本以 README 为准，不主动 bump）

## 6. 收口检查

- [ ] `git diff --stat` 与 `git diff` 逐文件复核：只含 R1-R5；
- [ ] 确认没有改 `charter`、`runs.py`、`instance-flow.md`、`scope.py`、锁生命周期、预览指纹交互；
- [ ] 确认没有新增原因码、记录字段、命令；
- [ ] 确认 Trellis 强阻断与实例子系统零改动；
- [ ] 运行项目要求的检查（至少 design/docs validator + 相关单测）；
- [ ] 报告验证结果与未运行项，不宣称未验证通过。

## 7. 风险文件与回滚点

| 文件 | 风险 | 回滚 |
|---|---|---|
| `docs/workflows/wf-framework-design.md` | §1.1 重写丢规则 | `git checkout --` 该文件（仅在用户授权下）；或按 diff 逐段恢复 |
| `docs/workflows/wf/payload/workflows/control-flow.md` | 误删机制语义 | 同上 |
| `docs/workflows/wf/skills/wf-review-action/SKILL.md` | 默认路径信息不足 | 同上 |
| `tasks.py` / `cli.py` | 异常属性/ facts 影响其他入口 | 局部回滚；跑 `test_explicit_object` 与全量单测 |
| 测试文件 | 断言过脆 | 只锁行为，不锁长句 |

## 8. 提交与收尾

- 本任务停在规划审批前；`task.py start` 需用户明确批准最终规划。
- 实施后按 `trellis-check` 验证；提交（Phase 3.4）与 `/trellis-finish-work` 需用户另行明确同意。
- 不推送、不创建 PR、不改写历史。

## 9. 执行记录（2026-12-11）

- R1–R5 全部落地；另按 design §2.3 补齐 §1.1 重写（主动触发行压缩、去日期注记，历史理由不入正文）。
- R4 偏差：精确目录 basename 已于上一轮由 `dispatch._normalize_task_alias` 归一（`test_mechanical_usability` 锁定），
  本轮保留归一，结构化出口落在**非精确形态**与 `load_task` 直调路径；`wf-review` 说明已按事实改正。
- 审查输入补强（非原 plan）：`task-attribute` 增加跨任务（含归档）归属唯一性（`attribution_owner` + 测试）；
  报告已完成/独立性 advisory 的旧“换不同 CLI”出口改为“换 agent 名或开新一轮”；最小复核的“默认全采信”写进 design §6.5 与 `wf-review-action`（默认不改，避免把可选表单变必填）。
- 发行树未重建：版本号只由人驱动，`wf-v0.0.64` 已打 tag；`build-wf-release.py --verify` 的源树差异属预期。
- 验证：`validate-wf-design.py` / `validate-wf-docs.py` / `validate-skills.sh` / `--verify-token-parity` 全绿；
  全量单测 2977 例 OK（45 skipped，exit 0）。

## 10. 第二轮审查输入处置（2026-12-11 夜）

- **归属唯一性的存量兼容（机制）**：`attribution_owner` 按"短号是全长前缀"（≥7 位）认存量记录，
  写侧仍只记全长；回归 `test_legacy_short_hash_owner_still_blocks`。精确相等只留在交付路径读取面。
- **最小复核的采信回到 AI 手里（机制）**：`wf-main-min-v1` 新增 `adopt`（`all`/`none`/槽位数组）；
  不写 = 不采信，报告轴不贡献覆盖，未声明轴走缺口通道；`report_review` 仍优先。
  骨架、`wf help review-decide` inputs、设计稿 §6.5、`wf-review`/`wf-review-action` 同批；
  回归 `test_review_minimal.py`（7 例）与 `test_main_review_draft_axes` 的 adopt 占位断言。
- **小残留清理（机制）**：删 `projection.attribution.unattributed_paths`（恒空、无生产者无读者）、
  删 `judgments.DECISIONS`（死常量）；`WF_ACTION_PENDING` 按码表规则**不删**，在 `codes.json` 标 `retired`
  并在机制稿码表行注明"当前入口不产生、按 `WF_ACTION_INCOMPLETE` 处置"。
- **核后不改**：`review-status` 的 `stale_cause` 是状态输出解释（AI 读它判断报告为何失效），不是死写；
  `--quote`/`--source`、维护预览指纹属人签接口与独立 UX 决策（PRD out of scope）；
  `stop` 的 commit/keep 分区选择本身是人的决定，机制已核重叠/遗漏/触碰面，不替人选。
- 验证：`validate-wf-design.py`、`validate-wf-docs.py`、`validate-skills.sh` 全绿；
  全量单测 2984 例 OK（45 skipped，exit 0）。中途一次 `test_two_shared_checks_coexist` 失败经核实为
  本人在该套件运行期间改动源码导致的缓存身份竞态（meta=旧、current=新），非产品缺陷；无并发编辑后复跑全绿。

## 11. 第三轮审查输入处置（2026-12-11 深夜）

- **`stale_cause` 核后保留**：它是 `review-status` 槽位的输出解释（report/anchor/restored-historical/materials），
  读者是拿到状态页的 AI/人，不是"写后无读者"；在 `test_review_status` 增加输出断言钉住，避免下次按 grep 误删。
- **spec 历史节的状态横幅（作者侧文档）**：§11/§16/§17 的契约写成可执行签名后，`writer release`/`bind`/
  `archive_unpersisted` 退役使旧签名变成"可调用但不存在"的指引；已加节首状态横幅 + 就地退役标注与当前替身，
  不重写历史；契约写进 §30。
- **`--as` 是评审者标识而非 CLI 名（指引）**：同轮同名只能一份报告是身份规则；同一 CLI 第二个独立会话用不同标识
  （如 `codex-b`）即可，不必换 CLI、也不必谎称另一个 CLI。`wf-review`、`wf help review-context --as`、
  `review-context` 的 done 出口文案同批；机制不变（自报身份、advisory 不参与判定）。
- 验证：两个 validator + skills 校验全绿；定向 85 例 OK（全量另行复跑）。

## 12. 第四轮审查输入处置（2026-12-11 深夜）

- **launch 粘贴提示与身份规则对齐（输出文案）**：`review-launch` 的 `_as_hint` 不再写"就是真实 CLI 名、不要换名冒充"，
  改为"`--as <评审者标识>`：默认本会话 CLI 名；同一 CLI 的第二个独立会话用区分标识（如 `codex-b`）即可，
  仍是同一 CLI，不算冒充；同轮同名只能一份"。`participant_cli` 的文档串/错误文案同批；
  `test_launch_mechanized` 增加提示断言（含 `codex-b`、不含"不要换名"）。
- **历史记录加超代指针**：`analysis/revisions-mechanism.md` 的 P4 旧裁定（"不要换名"）就地注明 2026-12-11 修订与当前权威面，
  避免历史结论与现行指引互相打脸；不重写历史。
- **核后不改**：报告身份仍由文件名承载、同轮同名只允许一份；不放宽为覆盖/重名（会破坏证据唯一性与 advisory 计算）。
- 验证：design/docs/skills 校验与 token parity 全绿；全量单测 2984 例 OK（45 skipped，exit 0）。

## 13. 第五轮审查输入处置（2026-12-12 凌晨）

- **最小报告字段说明统一（文档）**：`wf-review` 开头"报告只需 protocol…findings"与后文"填 axes 才进覆盖"矛盾。
  现统一为"字段至少含 …；`axes` 可选——核实过哪轴就填 pass/fail + basis，不填按未覆盖（机制不替你补 pass）"，
  步骤 3 的"只需"改为"至少"，两处指向同一规则。
- **机制核后不改**：最小报告缺 `axes` → 入口补 `uncovered` 是 2026-12-08 盲审 P4 的刻意决定（机制不编造覆盖），
  设计稿 §6.5 也写明"axes 可选、未声明按未覆盖"；不能改成"verdict=pass 就默认覆盖"，那是用输入推语义。
- 验证：skills/docs/design 校验与相关 36+57 例定向测试通过（文档改动，未触及代码路径）。
