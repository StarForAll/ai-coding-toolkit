# 控制流收敛轮 1（2026-12-13）：公开入口验收 + 四个已知案例的根因收敛

本轮目标不是"再修一批零散缺陷"，而是先把**独立的公开入口验收**建起来，再用它复现
四个已知样本、沿同一根因核对全部生产者/消费者/出口，最后交给既有回归兜底。

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 独立公开入口验收运行器 | 新增 `scripts/tests/wf_acceptance/`（8 个场景，不 import wflib、不碰内部记录、不用 wfdrive） |
| 案例 A（pass 后采纳 → next 仍要 review-launch） | 复现成功；根因两处，已修；有反证运行 |
| 案例 B（迟到且不可读的报告同时进两档） | 复现成功；根因一处（重复判据），已修；有反证运行 |
| 案例 C（完整视图缺 `conditions`、next 指向不存在的 `repair_scope.blocking`） | 复现成功；根因是两套投影，已收敛为同一实现；有反证运行 |
| 案例 D（`_run_next_text` 依赖退役的 `facts.binding`；`status` 不接受 `--run`） | 复现成功；整段实例下一步不可达，已修（新增 `status --run`）；有反证运行 |
| 同批一致性修复 | 部署提示指向退役命令；维护 README 记录退役前置；测试按 CWD 解析路径；help 幽灵旗标 |
| 回归 | T0 `scripts/tests` 全量 2975 例 OK（skipped 43）；`validate-wf-docs` / `check-doc-refs` / `validate-skills` / `validate-wf-design` 全绿 |
| 场景覆盖 | 第 1 轮 8 个 → 第 2 轮补到 objective §四 全部 16 个 → 第 3 轮 S17（`stop`）→ 第 4 轮 S18（规则文件）→ 第 6 轮 S19（两段式 Check + 复用）、S20（实例暂停/恢复/终止），**23 个场景全绿**（另含四案例） |

未做：版本推进、发行树重建、发布（按项目规则由人发起）。

## 1. 建立独立公开入口验收

`scripts/tests/wf_acceptance/`：

- `harness.py`：唯一基础设施。只做真实用户会做的三件事——准备业务项目与 Git、
  调用部署后的 `<项目>/.wf/bin/wf.py`、写下人的答复（决定草稿里人该填的语义字段）。
  **禁止**：`import wflib`、读写 `.wf/tasks/**` 推进状态、预先计算批准摘要、
  用 `wfdrive` 的自动补步骤能力。摘要一律取 CLI `--draft` 回显的值。
- `scenarios.py`：场景即完整操作链。每一步的下一个入口就是上一步 `next` 指向的入口
  （"推荐下一步必须真能执行"是被断言的东西，不是靠人工阅读）。
- `run.py`：`--list` / `--only` / `--deploy dev|release` / `--json`。

与 `scripts/tests/wf_runtime/full/` 的分工：后者是**机制回归**（知道内部形状、可补齐步骤），
前者是**可用性验收**（只认公开面）。两者互不替代。

## 2. 四个案例：证据 → 根因 → 修复

### A. 合法 post-pass-adoption 后下一步仍要求 review-launch

**证据**（真实项目，`--post-pass-adoption` 之后）：

- `status`：`repair_scope.conclusion.binding = False`、`binding_blockers = ["check_id_changed"]`，
  `exits` 给 `C4 relaunch_review`。
- `task-check` 回显：`复杂任务：先 review-launch 发起一轮审查…`。
- 采纳记录本身正确：`post_pass_adoptions[0] = {round 1, passed_anchor=sha256:ed33…, anchor=sha256:2373…}`，
  与当前 Check 锚点一致。

**根因一（判定看不见采纳）**：`gates._post_pass_adoption` 要求"采纳时刻晚于判定时刻"，读的是
`result.decided_at`——而 `result` 从来不含该键（判定时刻只写在 `rounds[].decided_at`）。
于是 `not decided_at` 恒真 → 任何采纳都被跳过，`review_binding` 永远不认 post-pass adoption。
这不是"next 文案错"，是 R9 采纳链**整体不生效**。

- 修复：判定时刻改从轮次台账取（唯一写入点），`result.decided_at` 只作历史回退。
- 反证：修复前 B/A 场景红；修复后绿。

**根因二（消费者自加判据）**：`tasks.check_next_hint` 在调用 `gates.review_binding` 之前先用
`result.anchor == check.anchor` 预筛了一遍。采纳场景锚点必然已变，于是核心判据根本没被调用。
违反"消费者不得在核心判据之前自行增加重复业务判断"。

- 修复：只要存在判定结论就直接调 `gates.review_binding`；"引用报告失效"那一档改用门禁给出的
  blocker token（`digest_mismatch` / `no_cited_reports` / `missing_round_record`）分流文案，
  不再另立判据。

### B. pass 后迟到且不可读的报告同时进两档

**证据**：`repair_scope.evidence_unavailable` 与 `repair_scope.undecided` 同时含
`{slot: reviewer-b, round: 1, cause: missing}`。`split_unverifiable` 对它判"未覆盖"是对的。

**根因**：`evidence_unavailable` 走了第二套判据——"该轮在 `passed_rounds` 里"，而不是
`split_unverifiable` 的 `covered_by_pass_decision`（判定当时它是否在冻结证据集合里）。
判定之后才导入的报告满足前者、不满足后者，于是两档同时命中，归档门禁既放行又阻断。

- 修复：`repair_scope` 里两档都取自同一次 `split_unverifiable` 调用（`decided` / `undecided`），
  删掉第二套判据与 `passed = passed_rounds(task)` 局部变量。

### C. `status` 完整视图与 `--short` 判据不同形

**证据**（Check pass 后改动交付文件，C1 失效）：

- `--short`：`repair_scope.conditions.C1_check_valid=false`、`repair_scope.blocking=[…]`、`exits=[rerun_check]`，
  `next = "检查已失效：先重跑 wf task-check…"`。
- 完整视图：`repair_scope` 里**没有 `conditions`、没有 `blocking`**（只有 `conclusion`/`launches`/`undecided`…），
  而 `next` 仍是 `in_progress/finish` 的位置文案——其中点名"先读 `repair_scope.blocking`"，
  并要求"没有缺项就 wf-finish 归档"，而 C1 已失效。

**根因**：两个视图各自组装 `repair_scope`。`_short_repair` 是真正的投影（条件/阻断/出口），
完整视图却把 `review.repair_scope()` 原样塞进去。同一个 `next` 文案被两个视图共用，
但文案引用的字段只在其中一个视图里存在；`finish_check_stale_next` 读 `conditions`，
在完整视图里永远读不到 → C1 失效分支在完整视图里不可达。

- 修复：`_short_repair` → `_repair_view`（**唯一**投影），新增 `_repair_scope_facts()`
  = 同一投影 + 明细（`conclusion`/`review_required`/`launches`/`undecided`）。
  两个视图共用它：允许详细程度不同，`conditions`/`blocking`/`exits`/`next` 必须同形同值。
- 同批更新 `wf-repair-loop` 的字段表说明与 `status` help（`--run`、`--short` 口径）。

### D. 实例下一步整段不可达

**证据**：

- `_run_next_text` 先读 `facts["binding"].object`；`cmd_status` 从不写该键（绑定/会话身份已退役）。
  在真实 `status` 输出中永远返回 `None`。
- `status` 的旗标集是 `{--short, --task, --deep}`，`--run` 被用法校验拒绝（`WF_USAGE_INVALID`）。
  于是"对象是实例"这一整支（`facts.run`、游标、当前任务事实、实例下一步）没有任何公开入口。
- `test_states_contract` 直接构造 `{"binding": {...}}` 断言这段逻辑——保护的形状没有公开生产者。

**收敛决定**：产品承诺是"对象由显式 `--task`/`--run` 给出"（机制稿 §0 启动校验第①项、
`session-flow` 运行约定第 1 条），实例的只读查询面必须有 `--run`。因此：

- `status` 接受 `--run <id>`（显式读 `args.value("--run")`，同时满足 help 契约的"幽灵旗标"检查）；
- `_run_next_text` 改为只读 `facts.run`（唯一投影面），删除已退役的 `facts.binding` 读取；
- `test_states_contract` 的夹具改构造真实形状，并新增"没有实例对象就没有实例下一步"。

## 3. 同批发现并修复的一致性缺陷

| # | 位置 | 事实 | 处置 |
|---|---|---|---|
| F1 | `scripts/wf-dev-deploy.py:498` | 部署成功的"下一步"是 `wf.py confirm-executor --scope system`，该命令已于 2026-12-05 退役，执行必得 `WF_USAGE_INVALID` | 改为 `/wf-start`（initialize / bootstrap 两档） |
| F2 | `scripts/tests/wf_runtime/full/README.md` | 把已退役的 TTY 执行器确认（`~/.wf/interpreters.json` + `confirm-executor`）写成宿主前置条件；`r1r2_tests.py` 那一行也仍称其为"交互闸门" | 按当前机制（解释器版本 + 配置键）改写；该行改为"退役断言" |
| F3 | `test_manual_digest_scope` | 模板路径按 CWD 解析：从 `scripts/tests` 跑必 `FileNotFoundError`，从仓库根跑必过——同一断言在不同 CWD 下结论不同 | 改为 `REPO` 相对路径 |
| F4 | `test_help_contract` | 新增 `status --run` 后报"帮助登记但实现不读取"的幽灵旗标 | 由实现侧显式读取 `--run`（不是改测试放宽） |
| F5 | `baseline-apply` 的 next | 回显"重新 Check"，未点名可执行入口 `wf-task-check` | 记为文案待收敛项（本轮验收按"重新 Check"别名通过，未改产品文案） |
| F6 | `status` 完整视图的 `facts.task` | 没有 `id`/`title`（`--short` 有）；实例视图只能用 `position.task_id` 拿 id | 记为视图不对称待收敛项 |

## 4. 本轮验收场景（16/16 + 四案例）

| 场景 | 覆盖 | 状态 |
|---|---|---|
| S01 | 新项目初始化（`initialize` 闭环） | 通过 |
| S02 | 存量项目接入（`bootstrap` 闭环） | 通过 |
| S03 | 轻量 Bug 修复 | 通过 |
| S04 | 普通功能开发（多文件、多验证项、验收项共用验证） | 通过 |
| S05 | 复杂功能开发及审查（complex → 双轴 notes → 外发确认 → 审查轮 → pass → 归档） | 通过 |
| S06 | Check 失败后修复（失败如实判红、不迁移阶段、exit 指向重检） | 通过 |
| S07 | blocking 修复和重新审查（fail → 修 → 重查 → 新一轮 → `v:` 证据关闭 → pass → 归档） | 通过 |
| A01（=⑧） | pass 后采纳 suggestion：绑定成立、下一步指向收工 | 通过 |
| S09 | 中断及跨会话恢复（不靠绑定，靠 `status` 找对象） | 通过 |
| S10 | 执行期间扩大范围并重新批准（面外改动先只作事实 → 扩面确认 → 进交付并提交） | 通过 |
| S11 | 无关未提交改动（不阻断、不入交付、不被提交、不被删除） | 通过 |
| S12 | 多会话并行独立任务（互不阻断，各自只提交自己的面） | 通过 |
| S13 | 暂停、放弃与恢复 | 通过 |
| S14 | spec 更新及知识回流 | 通过 |
| S15 | 用户定义工作流实例（定义 → create → advance → 任务四阶段 → 末步结案 → `run finish`） | 通过 |
| S16 | 归档提交失败及安全重试（记录段失败停在可续做态；重入走续做提交、无重复提交） | 通过 |
| S17 | 收工处置改动与保留 WIP 恢复（`stop` 分组 commit/keep → 暂停 → `task-resume` → Check → 归档） | 通过 |
| S18 | 规则文件与提交授权同口径（正例通过 / 排除规则文件的提交授权被拒） | 通过 |
| S19 | 两段式 Check（`--prepare`/`--finalize` 不重跑验证）与已有成果 `--reuse` | 通过 |
| S20 | 实例暂停 / 恢复 / 异常终止（含记录组补授权续做） | 通过 |
| B01 | 案例 B：迟到且不可读的报告只进一档 | 通过 |
| C01 | 案例 C：完整视图与 `--short` 一致 | 通过 |
| D01 | 案例 D：`status --run` 可达 | 通过 |

运行：

```bash
python3 scripts/tests/wf_acceptance/run.py            # 全部场景（约 85s）
python3 scripts/tests/wf_acceptance/run.py --only B01 --keep
python3 scripts/tests/wf_acceptance/run.py --deploy release
```

## 5. 仍缺的验证面（不是 16 个场景的缺口）

- `--deploy release` **已跑通**（第 3 轮）：它用 `docs/workflows/wf-release/install.py --source` 把
  发行根装进临时项目，再只走公开 CLI。用当前已发布的 `wf-v0.0.67`（tag 指向 HEAD、发行树未改）实测：
  `S01` 通过 → 发行安装路径本身可用；`C01` 与 `S13` 在 0.0.67 上**按预期失败**
  （next 引用不存在的 `repair_scope.blocking`；恢复后回「继续当前阶段」）→ 验收层对**已装机版本**
  也有区分力，修复不是空转。
- 仍未做的是 objective §七.9 要求的那一步：在**下一次人发起版本 bump 后重建的冻结候选**上跑同一套
  `--deploy release`。发行树落后于源码是当前事实（版本推进由人发起），所以本轮的候选级 dogfood
  只能等 bump；这不是验收层的缺口。
- Trellis 迁移/共存、维护写者（repair/upgrade/uninstall）、真实压缩后的跨会话接续、多宿主并行写
  同一文件，仍只在机制回归层（`wf_runtime/full/`）覆盖，本层没有对应场景。

## 5.1 第 2 轮补齐场景时新查出的三处「下一步」缺陷（同根因：位置表盖过了可计算事实）

补齐 16 个场景的过程本身又抓出三处同类问题，全部按"下一步必须是可执行入口、且必须有事实变化"
收敛：

| # | 事实 | 缺陷 | 修复 |
|---|---|---|---|
| G1 | `task-resume` 成功 | next 是「继续当前阶段」——不是入口，普通 agent 只能猜（应指 `task-check` 等位置入口） | 改为与 `status` 同一张位置表（`protocol.states().next_for`），批准口径同 `_is_approved_plan` |
| G2 | 归档在**记录段**失败（业务提交已落、记录组未提交） | 对象已是 `archived`，`status --task` 说「对象已终态：直接 task-new」——把 AI 送离未完成的提交，记录组会一直留在工作区 | 新增 `cli.archive_pending_next`（判据复用 `tasks.archive_persisted`），在两个视图的 next 链里优先于位置表 |
| G3 | 实例末步已结案（所有步骤都有结果） | `status --run` 说「run advance（生成/结案当前步骤）」，而 `run advance` 自己说「所有步骤已记录结果：run finish」；照 status 执行是一次**没有事实变化**的重复操作 | 新增 `runs.steps_all_recorded`（与 `finish` 同一"步骤面是否都有结果"口径）；`facts.run.all_steps_settled` 进入 `_run_next_text` |

G1/G2/G3 都由场景断言锁住（S13 / S16 / S15），且都是"先红后绿"（修复前分别红在
「恢复后的下一步应为 task-check」「停在待提交态时下一步应指向归档续做」「末步完成后应指向 run finish」）。

### 登记为边界（不改）

- **未确认的面外改动**（如任务改了 `tests/**`，而批准触碰面只有 `src/**`）在分类上落**外来桶 `c`**：
  它只作事实（`unattributed_new`），既不阻断 Check，也不进交付/提交。理由是机制无法把"未提交的
  面外改动"归给本任务（`owned` 只来自提交 trailer/触碰面/expand），而 S12 的并行语义要求外来改动
  不得阻断本任务。产品出口是**先 `authorize record choice=expand` 再改**（S10 用同一份内容前后对比锁住）。
  这条是 2026-12-02 已裁的既有口径，本轮不改，只在验收里显式覆盖。
- `review-decide` 在新一轮的 `finding_review` 里引用旧轮 finding 会报
  "main review finding_review references an unknown finding"，而正确做法是用提出该 finding 那一轮的
  复核 + 新一轮的 `--plan`（`recheck_by` + `v:` 证据）关闭。行为正确，但错误文案没点出这条出口——
  登记为文案观察项（S07 的注释里留了口径）。

## 5.2 第 3 轮：测试负债清理与处置出口（同一"下一步必须是入口"根因）

### 测试里保留的已退役语义（objective §六）

逐项判断后处置（保留"证明退役有效"的断言，删掉/改写"把退役机制当活机制"的部分）：

| 位置 | 事实 | 处置 |
|---|---|---|
| `scripts/tests/test_project_runtime_independence.py` | 夹具先往 `~/.wf/interpreters.json` 写一条 system 确认元组（2026-12-05 已退役） | 删除该夹具并重跑：6/6 仍绿 → 证明没有消费者，退役是真的 |
| `wf_review/test_report_variants.py` | 拒判后断言 `reviews.attempts` 里没有 fail 条目（`attempts` 2026-12-10 退役，容器恒空 → 恒真） | 改为断言 `attempts` **没有被写出来**（有区分力） |
| `wf_runtime/test_round_decisions.py` | 基准记录带 `attempts[]` 与 `launches[].slots` 份数声明（均已退役） | 从基准记录删除，只留当前会写的字段 |
| `wf_runtime/test_review5_mechanisms.py` | 假清单带已退役的 `delivery_round` 能力键 | 删除该键 |
| `wf_runtime/test_prd_digest_single_source.py` | 假 ctx 带 `activation=lambda: None`（activation 已退役） | 删除死属性 |
| `wf_runtime/test_help_contract.py`、`test_install_python_choice.py` | docstring 仍称"绕开 `_needs_activation`""转交 confirm-executor" | 改写为当前机制 |
| `wf_review/test_dogfood_round3.py` | 用例名叫 `test_preview_carries_materials_identity`，实际断言的是仍在用的 test_results 预览 | 改名并写明材料身份已退役 |

**保留**的退役断言（不是负债，是边界证明）：`test_review_write_scope`（旧绑定文件存在也不影响判定）、
`test_combined_replan`（旧 `debug_declaration` 输入不被采纳）、`test_review5_mechanisms` 的
`holder/generation` 建形断言（写权退役后不应再被读取）。

### G4：`stop` 的成功出口不是入口名（S17 抓到）

`stop` 成功后回「同对象恢复需核真实 WIP 与批准范围」——那是判断，不是命令。收工把任务置为
暂停，恢复入口是 `task-resume`；已改为 `wf task-resume（…）`，并在 `control-flow` 的
`control.session.stop` 出口写明"成功出口是 `task-resume`"，以及 `keep` 只适用于批准触碰面内、
归属明确的路径（面外草稿不能靠 `keep` 留档）。

### 码表出口的退役残留

`protocol/codes.json` 的 `WF_EXECUTOR_UNCONFIRMED.exit` 仍写"人用 `wf help` 核对当前解释器
（能启动即通过）"——那是 TTY 确认时代的动作。已改为与 `session-flow`「执行器」节同口径：
修正配置键或安装 Python>=3.11 后重跑同一条命令，不换解释器重试。

### 人裁记录：Q1（2026-12-13，已执行）

**人裁**：承认现状（提交面不再需要 K6 第 2/5 类的第二份确认），但必须用 **retire-mark + 同批修复可见性**
的完整形态——不允许只把不可达的 raise 删掉。

执行的形态（同批完成，一次做完）：

1. **retire-mark**：`protocol/codes.json` 里 `WF_DELETE_NOT_AUTHORIZED` / `WF_REPO_RULES_NOT_AUTHORIZED`
   两条**保留条目**并加 `retired` 说明（与 `WF_ACTION_PENDING`/`WF_IDENTITY_UNRESOLVED`/`WF_NOT_ENABLED`
   同一先例："码表只增不改义"，退役只加标记不删码），`exit` 改写成当前真实出口。
2. **判据去重**：`tasks._commit_gate_problems`（只能返回 None）与 `_deleted_paths_in_scope` 删除，
   三个调用点（`_commit_scope_violation`/`stop`/`task-abandon`）去掉委托；`authorize.delete_paths` 删除
   （最后一个消费者随之消失）。提交面只剩两条判据：`uncovered_commit_paths`（未覆盖 → `WF_WIP_UNRESOLVED`）
   与 `scope.vendor_assets`（框架资产 → `WF_SCOPE_VIOLATION`）。
3. **可见性（同批）**：
   - `archive --draft` 的 `irreversible` 投影不再产出 `missing_authorizations`/`repo_rule_files`/`deleted_paths`
     （会承诺一个不会发生的门禁），只保留审查独立性提示；`archive_draft_summary` 不再渲染「K6 缺确认」；
     草稿 `next` 不再提示补 `authorize record choice=delete|repo_rules`。
   - `quick-reference`「收工」行去掉这两枚码与"收工仍走 K6（删除/规则确认缺失即拒）"，改为"提交授权必须覆盖
     本次提交的每个路径"。
   - `wf-continue` 的 `.gitignore` 段、`wf-finish` 的摘要清单去掉 K6⑤ 的说法。
   - 机制稿 §8.1（K6 段）与 §11.1（码表两行）、设计稿 §4.6/§6.5 的 K6 段、实现稿 D29、项目侧
     `.trellis/spec/docs/wf-delivery-discipline.md` 同步 retire-mark（机制稿 §0.1 的设计稿输入摘要按新字节更新）。
   - 测试：`test_commit_authorization_gate` 重写为"授权覆盖边界 + retire-mark"；`test_dogfood_round3` 的
     码存在性断言改为 retire-mark 断言；`DeletedPathTest` 与两处 `_deleted_paths_in_scope` 断言删除
     （它们保护的是已退役的判据）；`test_residue_r2`/`test_stop_ownership` 去掉对已删函数的 mock。
   - 验收：`S18` 增断言——草稿 facts 不再有 `missing_authorizations`/`repo_rule_files`，摘要不再有
     「K6 缺确认」；规则文件仍在提交授权内即通过、缺授权即拒。

### 登记待办（第 7 轮收口后）

| # | 位置 | 内容 | 状态 |
|---|---|---|---|
| B1 | `scripts/tests/wf_runtime/full/`（13 个文件） | `wfdrive.envelope()` 写出已退役的 `session.identity`/`activation`/`instance_id`；`run(envelope)` 的 `activation`/`instance_id` 形参已无消费者 | **已完成**（§5.6） |
| B2 | K6 第 2/5 类（`delete` / `repo_rules`） | 两个安全边界没有公开入口场景 | **已由人裁 Q1 退役该两档**（§5.2 Q1）；S18 锁住剩下的"提交授权覆盖每个路径" |
| B3 | 冻结候选 dogfood | objective §七.9 | **已完成**（§5.9：0.0.68 上两个独立 agent；修复后源码上第三次冷启动） |

### 5.3 冷启动实测（不读源码的独立 agent，第 3 轮）

把 `/tmp/wf-cold/p1`（已部署、有业务代码与测试）交给一个**只允许用公开命令 + 部署后文档**的独立 agent，
要求走「存量接入 → 轻量 Bug 修复 → 归档」两条链，并禁止读实现源码。结果：**两个任务都归档成功**，
全程只出现一次 `WF_*` 阻断（它自己在改代码前先跑 Check → `WF_CHECK_FAILED`，按 exit 真去改后通过），
未读源码、未 import wflib、未改内部记录。这直接支持 objective §七.2（不需要读源码才能推进）。

按它的报告逐条复核（报告是假设，先复现再改）：

| 报告项 | 复核结果 | 处置 |
|---|---|---|
| `baseline-apply --preview` 的 next 缺 `--files` | **不成立**：实测 next 为 `baseline-apply --task … --files "<同一串>" --decision …`，`--files` 在（报告漏读长行） | 不改 |
| `baseline-apply` 成功后 next 说"重新 Check（基线与配置变化会使旧检查失效）"，而本次根本没有旧 Check | 成立（`next` 断言了不存在的因果） | 改成点名入口：有旧 Check 时说"重跑 `wf task-check`（…会使旧检查失效）"，首次则说"在批准触碰面内完成实施后运行 `wf task-check`" |
| `gate --due before_check` 缺口为空时 next 是「继续当前步骤」，且 `step_id` null | 成立（不是命令名） | 改为位置表的下一步（与 `status` 同表）；S01/S02 增断言锁住 |
| `baseline-apply` 的决定文件没有 `--from-draft/--quote`，`--files` 要原样重敲，文档没写全 | 成立（机制如此，缺的是说明） | `quick-reference`「初始化/接入任务实施后」行补两条完整命令，注明本命令无 `--from-draft`、`--files` 必须逐字重复 |
| 「自举必须先 baseline-apply 再 Check」只写在 initialize 的阻断格 | 成立 | 同批把该行改为 **initialize 与 bootstrap 都需先 baseline-apply** |
| `python_executable` 该不该在接入时写、写什么形态没有文档 | 部分成立（skill 有"可以不写"，但 executor 的唯一论述位没写） | `session-flow`「执行器」补一句：骨架没有该键，不写即走系统 `python3`，只在人要指定时才提案 |
| TDD 警告与 help 表面矛盾（每次都报"未由人确认" vs "只在偏离缺省时写"） | 成立但**不能按报告改法改**：「未由人确认」是设计稿 §4.3 / 机制稿 §3.1 要求的来源可见性，删掉等于降低承诺（本轮实测：改法会让两条既有断言失效） | 保留原措辞并补"（缺省即定值，不需要再确认；要偏离缺省才写）"——承诺不减，歧义消除 |
| 存量接入没有独立叙述，骨架产物只能从 `task-new` 的 next 反推 | 不成立：`wf-bootstrap` skill 列了触碰面，`task-new --kind bootstrap` 的 next 逐条点名三个 spec 文件 | 不改 |
| pyc / 未跟踪框架资产该不该进 `.gitignore` | 属目标项目安装期卫生（安装清单已写明"框架骨架建议由人提交为首个 HEAD"），不是 wf 的控制流承诺 | 登记为边界，不改 |

### 5.4 第 4 轮：`next` 文案的系统收敛 + 一处重复判据 + 两枚不可达码

#### (1) 「下一步」不再由各处手抄位置表

`status`、`task-resume`、`gate`、`task-knowledge`、`task-retrospect`、`task-approve`（等价衔接/机械修订）
六处各自抄了一遍 `states().next_for(status, phase, paused, suspended, approved)` 的五个实参，
还有几处干脆只写「继续当前步骤 / 继续 Finish / finish 前核对」这类**空转文案**。现统一到
`protocol.next_for_task(task, approved=…)` 一个投影；`gates.evaluate_cli`、`cli.cmd_status` 两处分支
也改为调用它。审计脚本（AST 扫 `next_=` 常量）从 145 条"不含命令名"降到只剩事实型/幂等型，
剩下的都是"按 facts 修"这类本来就不该给命令名的。

同批改掉的空转文案（每条都是"照它做只能再问一次"）：
- `task-attribute` → 「重跑 `wf task-check` 让本次归属进入检查面」
- `inspect` → 「按报告逐项处置；需要修记录时先 `wf repair` 预览」
- `task-replan`（缺当前批准）→ 「`task-approve`：先重新批准规划」
- `baseline-apply`（覆盖缺口）→ 「补齐 `baseline-apply` 覆盖范围后重跑 `wf task-check`」
- `run locate` → 「用 `status --run <id>` 看位置与下一步」（第 2 轮补的实例只读入口）

#### (2) K6 第 2/5 类提交前置：两份实现合成一份

`_commit_scope_violation`（归档路径）与 `_commit_gate_problems`（stop/abandon 路径）各写了一份
`repo_rule_paths` / `delete_paths` + `covers` 的判据与文案。现 `_commit_scope_violation` 只保留
"授权覆盖 → vendor → **委托** `_commit_gate_problems`"，两处文案不会再各自漂移。

#### (3) 登记：两枚码在当前接线下不可达（**需人裁**，本轮不删）

`WF_REPO_RULES_NOT_AUTHORIZED` / `WF_DELETE_NOT_AUTHORIZED` 在三个公开提交入口
（`archive`、`stop` 的 commit 去向、`task-abandon` 的提交授权）上**推不出可达路径**：

1. 每个入口都先用通用判据"提交授权必须覆盖每个路径"（`uncovered_commit_paths` /
   `WF_WIP_UNRESOLVED` / `WF_COMMIT_NOT_AUTHORIZED`）；
2. 之后 `repo_rule_paths(paths, granted)` / `delete_paths(paths, granted)` 会把"已被本次授权覆盖"
   的路径**过滤掉**——而第 1 步已经保证 `paths ⊆ granted`；
3. 两步联立 ⇒ 两个特化判据的结果恒为空。

这与 2026-12-07 人裁一致（"已被同一份提交授权精确覆盖的规则文件不再单列"、"K6 删除收窄到无历史数据"），
但码表、机制稿 §11.1、`quick-reference`「收工」行的"常见阻断"列、以及
`test_commit_authorization_gate`（直接调 `_commit_gate_problems`，不是走公开入口）仍在描述它们。

**本轮只去重、不改可达性、不删码**：码表"只增不改义"、机制稿是冻结判据来源，删两枚码或恢复一个
更强的判据（规则文件即使被提交授权覆盖仍要单独的 `repo_rules` 记录）都属产品承诺变更，需人裁。
两条可选处置写在 §7 的人裁清单里。

### 5.5 第 4 轮：S18（规则文件与提交授权同口径）

新增场景 `S18`：规则文件（`requirements.txt`）进交付并被提交授权覆盖时，`archive --draft` 不报缺确认、
执行也通过（正例）；把同一路径排除在提交授权外时必须被拒并给出口（负例）。这条把 2026-12-07 人裁的
"一份授权即够"与 K6 的"缺授权即拒"两侧同时锁住，也顺带证明上面的 (3)：负例实际返回的是
`WF_WIP_UNRESOLVED`（通用判据先命中），而不是 `WF_REPO_RULES_NOT_AUTHORIZED`。

### 5.6 第 5 轮：机制回归夹具不再模拟退役协议（B1 完成）

`wfdrive` 此前仍在**写出并转发**已退役的会话身份：`envelope()` 产出
`session.identity/activation/instance_id`，`run(...)` 与四个辅助函数（`write_notes`、
`review_notes_skeleton`、`content_digest`、`freeze_sampling`）都带 `sid`/`activation`/`instance_id`
形参，`_binding_instance()` 还去读旧 `.wf/session-bindings/`。产品自 2026-12-05 起把
`--envelope`/stdin 当"只承载 inputs"，所以这些字段既不被消费、又让读代码的人以为协议还在。

本轮清理（**只改夹具层，不动产品**）：

- `envelope(inputs=None)` → `{"inputs": …}`；删除 `_binding_instance()`；
  `run(args, inputs=None, show=True)` 与四个辅助函数同步删参；`_auto_task`/`_auto_declare_no_specs` 也只剩实际用到的参数。
- 46 个套件的转发点用一次性脚本清理（`wfdrive.run(..., sid=/activation=/instance_id=)`、
  `wfdrive.envelope({}, "sess-x")`、`write_notes(..., sid=...)`），并按每个套件自己的语义
  修掉 3 处需要改断言的调用（cp2 的 activation 断言、r74 的位置参数、r67 的 `instance_id` 匹配）。
- 仍保留两处**历史自建信封**：`repro/_harness.py`（repro 独立驱动）与 `d1_tests.py`/`d1_wf_tests.py`
  （README 已标注为历史清单）。它们只在 `run_all.sh --repro`/手工下跑，产品忽略退役字段；
  要清理需单批重跑 repro 全集，登记为后续。

**验证（新夹具 + 先跑 `f1_init` 再跑目标套件，逐个独立夹具）**：`f1_init`/`f1_ordinary`/`cp1`/`cp2`/`cp3`/
`cp4`/`cp5_b12`/`cp5_b345`/`p5_v1`/`p5_spec`/`r7r15`/`r17r24`/`r31r34`/`r58`/`r64`/`r66`/`r67`/`r74`/
`r75`/`r76`/`r77`/`r81`/`r82`/`r90` 全部 exit=0、无 FAIL、无 traceback；`r69_tests` 需要候选运行器的
`WF_RELEASE_REPO`（单跑显式报错，属托管环境专用）。

**过程中确认的两条环境事实**（写进 `full/README.md`，避免后来者把这些红当成缺陷）：
1. 夹具只部署、不建基线：任何套件都要"新夹具 → 先跑 `f1_init.py` → 再跑自己"，否则 `task-new` 报
   `WF_CAPABILITY_UNAVAILABLE`（缺基线/配置）；
2. 本目录**不能与 `unittest` 全量并发**：两边共用 `~/.cache/wf-test-run` 与 `/tmp/wf-fixtures`，
   并发时 `test_fixture_scope`/`test_template_cache` 会把对方刚写的条目判成"无主结果"。串行后全绿
   （本轮先并发跑出 4 红、串行复跑 0 红，已确认与代码无关）。

### 5.7 第 6 轮：补上批量 B/E 里没被验收覆盖的两条真实路径

**S19 两段式 Check 与成果复用**（batch B「结果复用」）：
- 负例先行：没有 `--prepare` 直接 `--finalize` → `WF_ACTION_INCOMPLETE` 并给出口；
- `--prepare` 只跑验证、不迁移阶段（`phase` 仍是 execute）；
- `--finalize` 的复用判据是**同一份运行证据**（`commands[].evidence_ref` 指向同一 `check-logs` 目录）——
  若真的重跑，会写出新日志目录并换掉 evidence_ref。断言按这个身份比对，不按时间戳"看起来像"；
- `--reuse`：成果在开工前已存在时，用 `{paths, reason, by}` 声明复用即可过 `task.work-satisfied`，
  Check 仍按验收/验证逐条核。

顺带登记一处**导出形状不对称**（不改，属事实）：`--prepare` 的 `facts.commands` 是精简形态
（`verification_id`/`status`/`evidence_ref`），`--finalize` 的是完整运行记录（含 `started_at`/`invocation`）。
两个阶段不是同一投影，比对时要用 `evidence_ref` 作身份。

**S20 实例暂停 / 恢复 / 异常终止**（batch E 的三个控制步骤）：
- `run pause` 必须**一并冻结当前任务**（`facts.paused_task` + `status --task` 的 `paused=true`），
  否则任务轴可以绕过实例暂停；`status --run` 的下一步是 `run resume`；
- `run resume` 默认解除本次暂停的当前任务，下一步指向 `run advance`；
- `run terminate --preview` 给 `mode=abnormal` 与任务清单；`--plan` 是**数组**、`decision_ref` 是
  **内联 Decision**（choice=放弃|保留）——`wf help run` 的 `--plan` 段已写明，我第一版写错是因为没读那一段；
- 无记录组授权时如实停在 `persisted=false` 并给"补授权重入"；补 `--decision`（commit，subject 覆盖
  记录 + 定义快照 + 定义源）后重入完成，`status --run` 转 `run locate`，被处置任务落终态。

### 5.8 第 6 轮：第二次冷启动（当前候选，含复杂审查链）

把当前候选（当轮源码开发态部署）交给另一个**只许用公开命令 + 部署后文档**的独立 agent，跑三条链：
存量接入（bootstrap）→ 轻量修复 → **复杂功能 + 故意让 Check 先失败 + 完整审查**。三条都走到归档，
全程只撞 3 个 `WF_*`（一个故意红、一个草稿覆盖、一个 `sources` 取值），均按 `exit`/`facts.problems` 一次修正通过，
**未读源码**（它自述"`facts.problems[].reason` 已足以定位字段"）。

采纳并修复的（都是文档/help 面，不改任何业务判定）：

| 报告项 | 复核 | 处置 |
|---|---|---|
| `next` 让你调 `wf-finish`/`/wf-review`，但 `.wf/` 下没有 skills，8 份工作流文档不提技能落点 | 成立（安装把技能落到 `installation.json.roots`：`.agents/skills`、`.claude/skills` 等） | `quick-reference` 顶部加"技能落点与降级入口"：`wf-finish`→`archive`、`wf-review`→`review-context`+`review-import` |
| 失败/待决时 `next` 为 null，只有 `exit` 可用 | 成立（机制稿 §11.1 的分工，缺的是**可发现性**） | 同段加一句：失败/待决读 `exit`/`facts.problems`，`next` 只在 pass 面 |
| `review-decide --main-review` 的 `axes[].sources` 取值不可发现（只认 `main` 与已导入槽位名） | 成立 | help 的 `inputs.axes` 与 `review-flow` 的 `control.review.decide` 都写明取值域与"留空=未覆盖" |
| 同路径二次落草稿默认拒绝，`next` 不提 `--force` | 部分成立（`WF_USAGE_INVALID` 的 next 已点名 `--force`，缺的是流程文档） | `session-flow`「草稿/输入的路径解析」补一条：重检/重批重出骨架需 `--force` 或换文件 |
| `baseline.md` 治理面注释没说明"paths 为空时 reason/decided_by/decided_at 仍必填" | 成立 | 模板注释补明（模板是发行资产，下次 bump 生效） |

登记为观察/不改：
- `authorize record --draft` 固定吐四类确认骨架，只要一类时要手删条目——是"骨架"的本意，删条比猜字段安全。
- `--main-review-draft` 的骨架不含"哪轴可留空=未覆盖"的提示——help 与 `review-flow` 都写了，不再往 JSON 里塞注释键。
- 它自己承认把 A/B 的提交原话沿用到 C（对象扩大了），属使用方判断，不是机制缺陷。

### 5.9 第 7 轮：冻结候选 dogfood（0.0.68）与它抓出的运行期缺陷

人发起的 0.0.68 bump 让 `docs/workflows/wf-release/` 与源树逐字节一致（`build-wf-release.py --verify`：
`source→release verified`），objective §七.9 的"冻结候选上做真实项目 dogfood"因此可执行。做法：

- 先跑 `--deploy release`（发行根 `install.py --source` 安装到临时项目）：**23 个既有场景全绿**——发行安装
  链路与候选运行时本身可用。
- 再把两个**只许用公开命令 + 部署后文档、禁止读源码**的独立 agent 放到用 0.0.68 部署的真实业务项目上：
  `alpha` 走「存量接入 → 修 bug → 复杂功能 + 完整审查」，`beta` 走「存量接入 → 修 bug 到一半后中断」。
  两个项目分别从 `docs/bug-report.md`、`docs/feature-request.md` 出发；人的决定由 agent 以门店经理/主管身份
  模拟，摘要一律取 CLI 的 `--draft`。

这轮 dogfood 的价值在于它抓到了验收层**没覆盖**的运行期缺陷（不是"再修零散 bug"）：

| # | 事实（真实项目证据） | 根因 | 修复与反证 |
|---|---|---|---|
| R1 | 含**直接验收项**（`verification_ids: []`）的 PRD：`task-approve --from-draft` 返回 `internal error: 'str' object has no attribute 'get'`（exit 70，无 `code`/`next`/`facts`），但批准**已经落盘**；重试还会重复写 `task.plan-approved` 回执（一次实测累计 10 条、`revision=27`） | `cmd_task_approve` 把直接验收项先投影成 id **字符串**列表，紧接着对条目调 `.get("observation_allowed")`——两个投影混用 | 保留条目本身（`_direct_items`），预警文案从条目取 id；新增 `S21`（含直接验收项的批准 + Check 提交 `ai:observation`）与单文件复现：0.0.68 崩溃、源码树 `WF_OK` |
| R2 | 归档后 `status --task` 把 `review/round-2/review-dsh-b.md` 报成 `cause=missing`（文件随目录移到 `.wf/tasks/archive/…` 后真实存在）；`launches[].blocked` 同时出现 `report_invalid` | `reviews.imported[].report_path` 记录的是归档前路径，`read_imported_report` / `status_of_round` / `review_report_problems` / `consume_recovered` 都直接 `join(root, path)` | 新增 `review.imported_report_path`（唯一解析：用归档唯一写入的 `moved_from` 换前缀），所有读报告的地方带 `task` 传入；`S05` 增两条断言（归档后 `evidence_unavailable=[]`、`launches[].blocked=[]`）。0.0.68 上两条都红，源码树绿 |
| R3 | 内容变化后旧 `ai:observation` 决定失效，`task-check` 报 `WF_CHECK_FAILED`，`next=null`、`exit` 只有通用「修复后重跑未通过的检查项」 | 失败 facts 里有 `acceptance[].stale_decision`，但命令面没有把"重出决定骨架"写成出口 | `check.run_check_finish` 在检出 `stale_decision` 时补 `facts.exits`：重出 `task-check --decision-draft`、按新 `content_digest` 重填后重跑 |
| R4 | 判定前采纳 reviewer 建议（改了两处内容）→ `review-import` 锚点失配；agent 只能从 `review-flow` 推断"报告作废、要开新一轮" | `review-import` 的 `check-anchor mismatch` 错误 facts 没有 `exits`；文档只写"pass **之后**采纳不要求新轮"，没写"判定前改动会作废本轮" | 该错误补两条出口；`review-flow` 与 `wf-review-action` 各补一句"发起后、判定前不要改交付内容；采纳放在 pass 之后" |
| R5 | `wf-continue` / `quick-reference` / 设计稿都写"执行期进展写任务记录（`judgments`/progress）或勾 `implement.md`"；实际 `judgments.KINDS` 无"进展"，轻量任务也没有 `implement.md`；`handoff` 的 `progress` 字段 2026-12-07 已删除、无读写 | 退役字段留在三份消费者里（机制稿 schema 行没同步） | 机制稿 §1.3 的 `handoff` 行改为 `{pending, wip}` 并登记退役；同句改为"进度勾选不替代判定记录、进展不落字段"；设计稿 §4.2 同批改写并按新字节更新 §0.1 输入摘要；`wf-continue`/`quick-reference` 改为 `judgments` 的真实 kind + 被打断用 `task-pause --reason` |
| R6 | 草稿占位不统一：`baseline-apply --preview`、`run finish --draft` 的 `commit_entry`、manual/直接验收骨架的 `source` 是 `human:<来源>`（**不带 TODO**），而 `task-approve`/`archive` 是 `TODO human:<来源>`；前者可原样通过 `--decision` 校验（`source` 只核 `human` 前缀） | 同一"人签来源"占位有两套形态，其中一套不被现有"TODO 占位一律拒"的校验覆盖 | 五处草稿骨架统一成 `TODO human:<来源>（…）` / `TODO ai:<来源>（…）`；校验规则不动（不改变人签边界，只让占位真的被拒） |
| R7 | pass 后采纳 f1/f3，`archive --draft` 的 `deferred_suggestions` 仍列 f1/f2/f3，摘要仍写"主会话未核实的非阻塞建议: 3 条" | 草稿直接把每轮 main review 的 `deferred_suggestions` 并起来，不读采纳判据 | `gates.adopted_finding_ids` 复用 `_post_pass_adoption` 的同一条件（round + passed_anchor + 当前 anchor + 时间），草稿按它扣除；`A01` 增断言（采纳后草稿 `deferred_suggestions=[]` 且 Check 回显 `post_pass_adoption.finding_ids`）。0.0.68 红、源码树绿 |
| R8 | `run terminate` 记录组未提交时 next 只写"补授权后重入续做"，不点名命令 | 文案漏入口名 | 改为点名 `run terminate --run <id> --decision <授权文件>`；`S20` 断言收紧为要求出现该入口 |

同批收紧的验收断言（objective §六"没有区分能力的断言"）：`baseline-apply` 的"重新 Check"别名、
S05 审查 pass 的 `"pass"` 松散匹配、S07 fail 的 `"blocking/处置"`、S09 无对象下一步的 `"任务/对象"`、
S15 `"finish"`/`"advance"` 宽松匹配、S16 `"归档/archive"`、S20 `"授权"`/`"结束"`——现在都要求
**可执行入口名**。测试注释里对"已知文案漂移 F1"的引用同步删除（该漂移已不存在）。

**当前源码上的第三次冷启动**（`gamma`，dev 部署）：另一个只许用公开命令的独立 agent 走完
「存量接入 → 修 bug（先红后绿）→ 复杂功能 + 审查 pass + 采纳建议 → 归档」，三个任务均 `terminal=normal`、
业务与记录提交成对、24 tests OK，**没有 internal error、没有读实现源码**。它提出的观察按"报告是假设、
先复现"处置：

| 报告项 | 复核 | 处置 |
|---|---|---|
| 归档草稿仍列已采纳建议 | 成立（R7） | 已修 + `A01` 锁住 |
| 内容失效的决定没有定向出口 | 成立（R3） | 已修 |
| `task-check --post-pass-adoption` 回显看不到采纳了哪几条 | 成立 | Check 成功 facts 增 `post_pass_adoption`（原样回显采纳记录） |
| `task-new` 的 `directory` 回显无 slug | **不成立**：实测回显 `.wf/tasks/<id>-<slug>`，与真实目录一致 | 不改 |
| `review-decide` 的 verdict 在 `facts.result` 而不是顶层 | 成立但属既定记录形状（`facts.result` 就是结论记录） | 登记观察，不改 |
| 复杂度提议对所有任务都是 `light`（含新增模块 + 对外 CLI 契约） | 预期：提议只算机械条件；"改对外契约判复杂"是 AI/人的语义判断，`confirmed_source=decision` 会记录 | 不改 |
| `launches[].blocked` 与 `C4=true` 并列（采纳换了锚点） | 两条都是事实：`blocked` 是历史标签、`conditions`/`conclusion` 是当前结论；文档已声明前者不是分数 | 登记观察 |
| 接入生成的 spec `verified_at: extracted` 让每次 Check 带 `stale_curated` | 治理面变更要复杂分级/扩面，属既定承诺；事实面不阻断 | 登记边界 |
| 同机子代理审查仍需 export 确认 | K6 外发确认是既有承诺（机制不核接收方是否出边界） | 登记边界，不改 |
| 草稿 `--quote` 覆盖 `reason`、`baseline-apply` 的 `before` 是提案时工作树摘要 | 既定语义（help 已写 `--quote` 即原话） | 登记观察，不改 |
| 中文标题的任务目录回落 `-task` | 目录 id 唯一且 `directory` 回显真实路径；slug 只影响可读性 | 登记边界，不改 |
| 无显式对象时 `next` 不提示已有在途任务 | 在途对象已在 `facts.active_tasks` 列出；`next` 只给"显式选择对象"的入口 | 登记观察，不改 |

**一处产品行为可见的变化**（按 objective §七单独说明）：R6 让五处草稿的 `source` 占位带 `TODO`。
此前把 `human:<来源>` 原样提交的决定可以过校验（`source` 只核前缀），现在会被"TODO 占位一律拒"
退回。这不是新增人工确认，也不是改人签规则——只是让既有"占位不得照抄"的规则覆盖到全部草稿。

### 5.10 第 8 轮：0.0.69 冻结候选 dogfood（两个独立 agent）与失败面收敛

0.0.69 的发行树与源树逐字节一致（`build-wf-release.py --verify` → `OK byte reproduction (0.0.69, 73 assets)`，
HEAD 即 `wf-v0.0.69`），objective §七.9 的候选级 dogfood 因此可在**已发布的冻结候选**上做。做法：

- 先在 0.0.69 上跑 `--deploy release`：既有 **24 个场景全绿**（发行安装链路与候选运行时可用）。
- 再把两个临时业务项目（`alpha`/`beta`，各自 `git init` + 业务代码/测试 + release 安装）交给两个
  **只许用公开命令 + 部署后文档、禁止读实现源码**的独立 agent；人的决定由项目内 `HUMAN-INPUTS.md`
  记录的原话/署名转录（批准、复杂分级、外发、收工、扩面、放弃）。agent 全程未改内部记录、未 import
  `wflib`、未读 `/home/xzc/projects/personal/ai-coding-toolkit`。

结果：`alpha` 的 4 个任务（存量接入 → 轻量 bug → 普通功能 → 复杂功能 + 完整审查 + 采纳建议）
与 `beta` 的 6 个对象（接入、中断恢复、扩面重批、暂停/恢复、放弃、无关未提交改动、归档提交失败重试）
全部 `terminal=normal/abnormal` 且记录持久化；业务测试全绿；两项目都只有**一次**真正的 `WF_*`
（`alpha` 的 `WF_COMMIT_NOT_AUTHORIZED` 是 `status` 的授权缺项、按草稿一次解决；`beta` 的
`WF_PERSISTENCE_FAILED` 是自造 hook，修好后一次重入成功）。两份报告的原文要点记录在本轮临时项目
（`/tmp/wf-dogfood-069-*`，未入库），交付报告已按条复核。

这轮抓到的**验收层没覆盖**的失败面缺陷（按"报告是假设、先复现"逐条处置）：

| # | 事实（真实项目证据） | 根因 | 修复与反证 |
|---|---|---|---|
| T1 | 归档**记录段**提交失败：`WF_PERSISTENCE_FAILED` 的 `next=null`、`exit` 只有码表通用「报告命令、影响与读回/恢复出口」、`facts` 没有失败阶段/已落地提交；恢复指令只在另一条 `status --task` 里 | `_commit_paths` 只知道自己跑了一次 `git commit`，调用方（archive 业务段/记录段、abandon 改动段/记录段、stop 收工提交）不补阶段语义 | 新增 `tasks._commit_stage_failure`（唯一实现）：补 `facts.stage`、`facts.committed`、具体 `facts.exits`（点名重入同一命令、幂等、不重复提交；内容类失败保留自己的出口不叠加"拿已变内容重试"）。七个提交点同批接入（archive 业务/首轮记录/续做记录、abandon 改动/记录/续做记录、stop 收工）；`stop` 的 `finally` 里补 `commit_result` 初值（提交失败且记录被并发改写时不再 `UnboundLocalError`）。`S16` 增业务段/记录段/续做段断言（stage/exit/committed + 各 2 次提交不重复）；`test_archive_commit_consistency` 增 2 例。反证：0.0.69 上 `S16` 红在 `stage=archive.record 实际 None`，源码树绿 |
| T2 | `review-import` 成功后的 next 写「用 `review-decide --round 2 --main-review-draft` 生成复核骨架」，而 help 明确该旗标**必填一个输出路径**——照抄缺参 | `import_next_text` 漏了 `<文件>`（其它入口的 next 已写 `<file>`） | 改为 `--main-review-draft <文件>` 并写明回显 `facts.path` 即落点；`--main-review <同一文件>` |
| T3 | `--main-review-draft` 的 `facts.path` 是**相对路径**，而 `--review-notes-draft`/决定草稿是绝对路径；换 cwd 后读入端解析不到 | `review.main_review_draft` 原样回显调用方给的 `path` | 回显 `os.path.abspath(target)`，与其它草稿同形 |
| T4 | 首次 `baseline-apply` 的 `written=[]`，同一批路径同时出现在 `skipped` 与 `unchanged`；文档只解释 `unchanged`，成功与漏做在回显上难区分 | 工作流是"先把内容写到目标路径再 apply"，所以幂等 apply 必然零写入；`facts.unchanged = skipped` 是同一列表 | `quick-reference` 写清：一致的文件进 `skipped`（= `unchanged`）不重复写；**首次 `written` 为空是幂等结果，不是漏做** |
| T5 | 无 `--preview` 的 `review-launch` 会**发起新一轮**并取代未决旧轮；agent 为读上一轮 facts 重跑了一次，第 1 轮作废 | help 的 purpose 只说"发起一轮"，没提示"正式调用即新轮"与只读入口 | `review-launch` 的 purpose 补"正式调用即新一轮；只读现状用 `review-status`，核对请求用 `--preview`" |
| T6 | `task-check --post-pass-adoption` 的 help 没说能否与 `--review-notes` 同批；复杂任务采纳后重跑 Check 仍必须交 notes | help 只列文件形状，未写组合语义 | 该旗标说明补"可与 `--review-notes` 同批提交（复杂任务采纳后重跑 Check 仍需双轴 notes）" |
| T7 | `authorize` 的 `materials` 合法取值（`diff`/`requirement`/`test_results`）只在 `--draft` 骨架里可见，help 不列 | help 输入说明缺枚举 | help 补取值与拒码（`WF_SEMANTIC_DECISION`，facts 列合法值） |
| T8 | 放弃（`task-abandon`）的出口只出现在 `WF_VERIFICATION_UNREADY` 等少数出口的散文里；`status` 的 next 在"已批准未开工"时只指 `task-start` | 放弃是人的决定，不是正常步骤；导航表缺这一行 | `quick-reference` 的时刻表增"放弃 / 无法完成"行（`--draft` 预填停止决定与逐项去向）；`task-abandon --draft` 的 note 写清"**本任务交付面内**的未提交改动"才进骨架（面外/外来改动不算） |

**驳回/维持（报告里的观察项）**：

- `task-resume` 成功后 next 指向 `task-check`：`in_progress/execute` 的位置表就是 `task-check`，机制
  不存进展字段（2026-12-10 已退役）；next 是**位置**不是"现在该做什么"，文档已写"对象稳定且范围合法
  后执行检查"。维持。
- "放弃不在 next 里"：放弃由人决定，不是每个任务必经步骤；S13 已验证 `task-abandon` 的出口可执行，
  本轮只在导航表补可发现性。维持。
- `authorize record --draft` 固定四类骨架、`combined_replan` 需手拼、`--quote` 覆盖 `reason`：均为此前
  登记的人裁/观察项，本轮不改。

**冻结候选状态**：本轮修复只落在源树，发行树仍是 0.0.69（版本 bump 由人发起）；0.0.69 上的
`--deploy release` 因此对**新增的 S16 断言**按预期红（旧运行时没有 `facts.stage`），其余 23 个场景仍绿。
这不是候选回归，而是回归锁具有区分力；下一次人发起 bump 后重建发行树即可。

### 5.11 第 9 轮：0.0.70 冻结候选 dogfood 与文档面收口

人把第 8 轮修复提交（`wf 完善-by-dsh`）并发布 **0.0.70**（`build-wf-release.py --verify` →
`OK byte reproduction (0.0.70, 73 assets)`，HEAD 即 `wf-v0.0.70`）。在这份**已发布的最终候选**上重做
候选级 dogfood：

- `--deploy release`：**24 个场景全绿**，包括第 8 轮新增的 S16 阶段断言（0.0.69 上该断言曾按预期红）。
- `alpha`（4 个任务）：存量接入 → 轻量 bug → 普通功能 → 复杂功能 + 外审 + pass 后采纳建议 → 归档；
  四个任务 `terminal=normal`、`archive_persisted.persisted=true`，业务测试 12 例全绿。
  第 8 轮三条修复的实测回执：
  - 首次 `baseline-apply` 的 `written=[]`、`skipped`/`unchanged` 同为 5 条路径（文档解释成立）；
  - `review-import` 的 next 为「`review-decide --round 1 --main-review-draft <文件>`（**必须给输出路径**，
    回显 `facts.path` 即落点）」；
  - `--main-review-draft` 传相对 `.wf/.runtime/...` 路径时，`facts.path` 回显**绝对路径**；
  - 采纳建议后 `status --short` 的 next 只指向收工，不再要求 `review-launch`。
- `beta`（7 个对象）：接入、中断恢复、扩面重批、无关未提交改动、暂停/恢复、放弃、归档提交失败重试；
  全部终态且记录持久化，README 的未提交笔记始终未被带入提交。第 8 轮限定的失败面实测：
  - 记录段首发失败：`stage=archive.record`、`committed.head=3ce3551`（业务提交已落地）、
    `facts.exits` 点名 `status --task <id>` 核对 + `archive --task <id>` 续做；
  - 保持 hook 重入（续做分支）：`stage=archive.record`、`committed.committed=false`
    （`skipped="record-only resume..."`），出口点名重入同一 `archive`；
  - 删 hook 重入：`persisted=true`、`resumed_commit=true`，自首次失败前 HEAD 起**恰好 2 次提交**
    （业务 + 记录，无重复）；
  - 业务段失败：`stage=archive.business`、无 `committed` 字段（业务未落地）、出口点名重入 `archive`；
    删 hook 后重试成功，恰好 2 次提交。

**本轮新抓到的文档/help 残留**（均在源树修复，属公开说明面，不改机制）：

| # | 事实 | 处置 |
|---|---|---|
| D1 | `wf help archive` 的 `--draft` 写「不要求写权与**绑定**；`--out` 落盘要求**已绑定**」，`--out` 又写「不核**绑定**，未绑定用不带 `--out` 打印」——绑定已于 R12 退役，实际只认显式 `--task` | 两处改为「对象只由显式 `--task` 给出，没有会话绑定可核」；`--decision` 标明"正式执行必填；--draft 期间可免" |
| D2 | `wf help task-new` 的「后续写命令带 --task（**绑定只是提示**）」同样残留绑定概念 | 改为「对象只由命令行给出，没有绑定/默认对象」 |
| D3 | `wf help baseline-apply --preview` 写「不落盘」，但同段又说 `--out` 会写骨架——字面冲突 | 改为「不带 `--out` 时不落盘；`--out` 只写决定骨架，不写提案/业务文件」 |
| D4 | `wf help review-decide --main-review-draft` 只说"必填输出路径"，未给路径解析归属（其它 draft 有） | 补「裸文件名按任务目录、带目录相对路径按 cwd、`.wf/` 前缀按项目根；回显绝对路径」 |
| D5 | `wf help task-check --decision` 写 `plan_version`/`content_digest` 取 `status --json`，但无对象的 `status` 没有 `facts.task`/`facts.delivery` | 改为 `status --task <id> --json` |
| D6 | `wf help task-abandon` 的 `object_digest` 只说"规划批准的对象摘要"，未给取值出处（beta 为此多跑一次 `status`） | 补「取 `status --task <id> --json` 的 `facts.task.prd_digest`」 |
| D7 | `quick-reference`「实施」行仍写「规则文件 K6⑤ 先取得人同意」，与 `wf-continue`「K6⑤ 已于 2026-12-13 退役、不再需要 `authorize record choice=repo_rules`」矛盾 | 改为「规则文件没有第二份归档确认（K6⑤ 已退役）——提交授权覆盖该路径即可；`repo_rules_hits` 只作提前可见」 |
| D8 | `quick-reference` 草稿落点写 `.wf/.runtime/drafts/<task-id>/`，而任务目录名是 `<id>-<slug>`；同页又说别自己拼目录 | 标注「`<task-id>` 只是占位；目录名是 `<id>-<slug>`，以 `--out` 回显的 `facts.path` 为准」 |
| D9 | `wf-review` skill 写「判定只读报告开头前 4096 字符」，实际只是头部状态行在其中查找，正文/JSON 块不截断 | 改为「只在开头前 4096 字符内找头部状态行；正文与 JSON 块不受此限，但请放最前」 |

**需人裁（本轮不改机制）**：`authorize record choice=repo_rules` 仍被 `authorize.py`/帮助列为四类之一，
`scope.py` 对 `.gitignore` 仍用它作为"本任务范围"的证据（`_repo_rules_ok`），而 K6⑤ 的归档门禁已退役、
`wf-continue` 又说"不再需要"。两条路线都超出纯文档修改：①彻底退役该 choice 与 `.gitignore` 特例；
②保留并把它写成"规则文件的路径声明（非门禁）"。这会改变人工决策/范围判据，按 objective §七需要单独裁决；
本轮只把矛盾记在这里，不单方面选边。

### 5.12 第 10 轮：`authorize record choice=repo_rules` 彻底退役（人裁执行）

2026-12-13 人裁选定 §5.11/§7 的路线①：**彻底退役**，而不是保留为"非门禁的路径声明"。
执行形态（同批，28 个文件，147+/536-）：

| 面 | 处置 |
|---|---|
| `authorize.py` | `ACTIONS` 只留 `delete/export/expand`；删除 `is_repo_rule`、`repo_rule_paths`；`covers()` 去掉全部 `repo_rules` 分支（含"任务级路径集合覆盖"与"声明路径已删仍算覆盖"两条特例）；模块 docstring 说明退役 |
| `scope.py` | 删除 `.gitignore` 的 `_repo_rules_ok` 特例：规则文件不再有"不经触碰面/expand 也算本任务范围"的通道，归属只由触碰面/expand/spec-owned 决定 |
| `check.py` | `WF_SCOPE_UNRESOLVED` 的出口不再建议 `authorize record choice=repo_rules`；改为"纳入触碰面/expand + 本次提交授权逐条列出"或还原 |
| `tasks.py` | 删除 `_repo_rules_hits` 与 `task-start` facts 的 `repo_rules_hits`（K6⑤ 的提前可见面随机制一起退役）；提交守卫注释同批更新 |
| `judgments.py` | 删除 `repo_rule_files` 事实与 `[规则文件]` 预览段（不再承诺"缺确认看 irreversible"） |
| `protocol.py` / `protocol/repo_rules.json` / `dev-manifest.json` | 删除 `repo_rules()` 加载器、清单资产与清单条目（73→72 assets） |
| `cli.py` | `authorize` 的 purpose/choice/paths 与草稿骨架自动收敛为三类（草稿由 `ACTIONS` 生成）；`--draft` 不再产出 repo_rules 条目 |
| `codes.json` | `WF_REPO_RULES_NOT_AUTHORIZED` 保留 **retire-mark**，说明 choice/记录/清单/预览已删除；不删码（只增不改义） |
| 公开说明 | 设计稿 §4.6/§6.5、机制稿 K6 登记段与 §11.1 码表行、实现稿 §8、定义索引、`quick-reference`、`wf-continue` 同批改为"规则文件没有单独确认；提交授权覆盖即可" |
| 测试 | 删除 12 个保护已退役机制的用例（`RepoRuleSetTest`、`RepoRulesPathAuthorizationTest`、`repo_rules` 合并/内容绑定/预览段/导出范围等）；新增退役断言：`authorize.ACTIONS` 无 repo_rules、`record_authorization("repo_rules")` 被拒、`is_repo_rule`/`repo_rule_paths` 不存在、预览无 `[规则文件]`、S18 的 `authorize record --draft` 只出三类、旧 `authorization-repo_rules.json` 不再让 `.gitignore` 归本任务 |

**兼容与安全边界**：

- 旧项目里的 `authorization-repo_rules.json` 只是历史运行态：不读、不迁移、不再出现在
  `authorize show`；带 `choice=repo_rules` 的新决定文件被 `WF_PATH_INVALID` 拒绝（facts 的
  `known` 列出三类）。
- 这是人裁的**确认通道退役**，不是提交门禁放松：`commit` 条目的 `subject` 仍必须覆盖本次提交的
  每个路径（未覆盖 `WF_WIP_UNRESOLVED`），K5（框架资产）不变；规则文件不再有第二份确认，
  但其改动仍受触碰面、Check、审查与提交授权约束。
- 退役后 `.gitignore` 等规则文件若在触碰面外修改，分类回到外来桶（`c`/`d`），出口是
  纳入触碰面/expand 或还原，不再有"补一条 repo_rules 记录"的第三条路。

**验证**：T0 **2964 例 OK**（skipped 45；比上轮少 12 例、另加 1 例"旧 repo_rules 记录不再让 `.gitignore` 归本任务"的退役证明）；
验收 **24 个场景全绿**（S18 增 `authorize` 草稿三类断言）；`validate-wf-docs` / `check-doc-refs` /
`validate-skills` / `validate-wf-design` / `check-wf-analysis` 全绿。

**0.0.72 发布后复验**：人发布 0.0.72（发行树 72 assets、`OK byte reproduction`）后，`--deploy release`
**24 场景全绿**；release 安装的 `.wf/protocol` 已无 `repo_rules.json`，`wf help authorize` 显示三类动作。
发布后 smoke 又抓到 help 文本残留：`--file`/`--draft` 仍写"四类"、26 处 `--task` 仍写"不再从绑定补默认"、
多处 `--out` 仍写"不核绑定"（绑定概念已退役）。已同批修源树（三类 + "对象只由命令行给出"），
并由人发布 **0.0.73** 重建发行树：release 部署 **24 场景全绿**；安装项目 `.wf/protocol` 无
`repo_rules.json`，`help authorize` 显示三类、`--task`/`--out` 文案已是新口径。

### 5.13 第 11 轮：0.0.73 独立 agent dogfood（接入→bug→复杂审查+采纳→归档）

在 0.0.73（发行树 72 assets、`OK byte reproduction`）上新建真实项目，按 objective §七.9 再做一次
独立 dogfood：agent 只许用公开命令 + 部署后文档、禁止读源码/改内部记录/import `wflib`；人的决定由
项目内 `HUMAN-INPUTS.md` 的原话转录。

结果：3 个任务（存量接入 → 轻量 bug → 复杂功能 + 外审 + 采纳 suggestion）全部 `terminal=normal`、
`archive_persisted.persisted=true`，最终 `Ran 9 tests ... OK`。**退役专项观察全部成立**：

- `wf help authorize` 只有三类动作；`authorize record --draft` 的 `facts.draft[].choice` =
  `["delete","expand","export"]`；
- 任务 2/3 的 `task-start` facts 键里**没有** `repo_rules_hits`；
- `requirements.txt`（仓库级规则文件）没有出现任何 `repo_rules` 提示，随批准触碰面 + 提交授权
  正常进入 `commit` 条目与业务提交；
- 用 `choice=repo_rules` 的决定文件调 `authorize record` 被拒，`facts.known` 只有三类。

**本轮新抓到的缺陷/文档缺口**（均先复现、再修，纯文本或输入校验，不改判定机制）：

| # | 事实 | 根因/影响 | 处置 |
|---|---|---|---|
| E1 | PRD 的 `input_refs` 写成裸字符串（`["expenses.py", ...]`）时，批准通过、Check 的 `verification_inputs` 全空——声明被**静默忽略** | `validate_plan_block` 只核 `verification` 其他字段；`verification_input_paths` 对非 dict 项直接 `continue` | 批准期校验 `input_refs` 必须是对象数组（`from` ∈ project/secret_ref/input/step/action，按类型核必填字段）；裸字符串/未知 `from` 给字段级错误；PRD 模板补对象形状示例；新增单测 |
| E2 | `authorize record` 的已退役动作（`repo_rules`）被拒时 `code=WF_PATH_INVALID`，`exit` 是路径类通用文案，真正原因只在 `facts.reason`；照 exit 会去改路径 | 未知动作与路径错误共用码 | 改 `WF_USAGE_INVALID`，facts 带 `known` 三类与"repo_rules 已彻底退役"的 `exits`；S18 增公开入口断言 |
| E3 | `review-decide --main-review-draft` 只回 `facts.path`，不像其它草稿回 `facts.draft`，调用方要再读文件才知道字段形状 | 输出形状不一致 | `review.main_review_draft` 增回 `draft`；单测断言与文件内容一致 |
| E4 | `baseline-apply` 没有 `--quote` 通道，help 也没说人的原话写哪里；agent 只能写进 `reason` | 文档缺口（记录字段本就有 `quote`，但骨架/帮助未声明） | help 的 `--decision` 明确"本命令没有独立 `--quote`；人的原话写进 `reason`" |
| E5 | `task-approve --draft --complexity complex` 的 `facts.complex_artifacts=[]` 与 `facts.draft[0].artifacts` 含三件套并列，名字易被读成"产物清单" | 字段名语义不明 | help 注明它是 design/implement 的**逐项问题清单**（`[]` = 无问题） |
| E6 | `review-context --as` 要求"本会话真实 CLI 名"，子代理/无宿主标识时无可取值 | 环境边界 | help 补"没有可辨识 CLI 名时用稳定自拟标识（如 reviewer-a）" |

**观察/不改**：E1 也解释了本轮 `verification_inputs` 为空——是输入形状问题，不是提交事实漏报；
`requirements.txt` 故意不在治理面，故"规则文件进治理面是否触发复杂分级"未验证；reviewer `f2` 建议
未采纳（`deferred_suggestions`），属正常取舍。

**验证**：T0 **2965 例 OK**（skipped 45；较上轮 +1 为 E1 形状单测）；验收 **24 场景全绿**
（S18 增 E2 断言）；`validate-wf-docs` / `check-doc-refs` / `validate-skills` / `validate-wf-design` /
`check-wf-analysis` 全绿。发行树保持 0.0.73；本轮修复只落源树，待下一次人发起 bump（0.0.74）重建。

## 6. 验证记录

- `python3 -m unittest discover -s scripts/tests -t . -p 'test_*.py'`：**2975 例 OK**（skipped 43）。
- 反证运行（临时把修复回退成修复前形状，跑对应场景必须红）：
  - C01 → 红：`完整视图的 next 引用了不存在的 repair_scope.blocking`。
  - B01 → 红：`evidence_unavailable` 与 `undecided` 同时含 `reviewer-b`。
  - A01/D01 → 修复前分别在"绑定成立"与"`status --run` 被拒"处红（D01 的首个失败点为
    `WF_USAGE_INVALID`，A01 为 next 仍指向 review-launch）。
- 验收套件（六轮累计）：**23 个场景全绿**（约 100s）；`--deploy release` 在 0.0.67 上：S01 绿、
  C01/S13 按预期红（区分力证据）。
- 冷启动实测（两次）：不读源码的独立 agent 分别走完「存量接入 + 轻量修复」（§5.3）与
  「接入 + 修复 + 复杂审查（含故意 Check 失败）」（§5.8）三条链，均以归档收尾。
- `validate-wf-docs` / `check-doc-refs` / `validate-skills` / `validate-wf-design` / `check-wf-analysis`：全绿。

**第 7 轮（0.0.68 冻结候选 + 修复后源码）**：

- 冻结候选（0.0.68，发行树与源树逐字节一致）：`--deploy release` 上既有 **23 个场景全绿**。
- 两个独立冷启动 agent 在 0.0.68 部署的真实项目上走完四件事：alpha「接入 → 修 bug → 复杂功能 +
  完整审查」、beta「接入 → 修 bug 到一半中断」；报告见 §5.9。
- 修复后的验收套件（源码树，dev 部署）：**24 个场景全绿**（新增 S21；A01/S05 增断言；多处断言收紧）。
- 修复后源码上的第三次冷启动（gamma）：接入 → 修 bug → 复杂功能 + 审查 pass + 采纳建议 → 归档，
  三个任务 `terminal=normal`、无 internal error、未读源码。
- 反证（把新增/收紧的断言跑回 0.0.68 上）：整套 **20 通过 / 4 未通过**，四处红都对应已修的事实——
  S05（归档后报告被报成证据丢失）、A01（采纳记录/草稿未核实建议）、S20（`run terminate` 的 next 不点名入口）、
  S21（含直接验收项的批准 exit 70）；其余 20 场景在 0.0.68 上照常通过，说明收紧没有把正常行为误判为红。
- T0 `python3 -m unittest discover -s scripts/tests -t . -p 'test_*.py'`：**2973 例 OK**（skipped 45）。
  （第 1 轮记录的 2975/43 是当轮口径；本案前后两次全量分别为 2973/45 与 2973/45。）

**第 8 轮（0.0.69 冻结候选 dogfood + 失败面收敛）**：

- 冻结候选（0.0.69，`build-wf-release.py --verify` → `OK byte reproduction (0.0.69, 73 assets)`）：
  `--deploy release` 上修复前 **24 个场景全绿**。
- 两个独立 agent 在 0.0.69 部署的两个真实项目上完成 §5.10 的任务链；四个/六个对象全部终态、记录持久化，
  全程未读源码、未改内部记录、未 import `wflib`；业务测试分别 12/6 例全绿。
- 修复后验收（源码树，dev 部署）：**24 个场景全绿**（S16 增业务段/记录段两半）。
- 反证：把新的 S16 断言跑回 0.0.69（`--deploy release`）：整套 **23 通过 / 1 未通过**，唯一红是
  `S16` 的 `记录段失败的阶段事实: 期望 'archive.record'，实际 None`；其余 23 个场景在旧运行时上照常通过，
  说明新增断言没有把正常行为误判为红。
- T0（修复后）：**2975 例 OK**（skipped 45）——比上一轮多 2 例，即
  `test_archive_commit_consistency.CommitStageFailureTest` 的两条阶段事实用例。
- 机制回归子集（改动面）：`WF_SUITES="f1_ordinary r7r15_tests r17r24_tests r31r34_tests
  r35r37_tests r66_tests r67_tests r70_tests r71_tests" run_all.sh --subset` → **9 个执行单元全 ok、
  fail=0、GATE-OK**（`r17r24` 30/30、`r7r15` 38/38、`r31r34` 10/10、`r35r37` 9/9、`r66` 11/11、
  `r67` 13/13、`r70` 6/6、`r71` 6/6、`f1_ordinary` rc=0）。
- `validate-wf-docs` / `check-doc-refs` / `validate-skills` / `validate-wf-design` / `check-wf-analysis`：全绿。

**第 9 轮（0.0.70 冻结候选 dogfood + 文档面收口）**：

- 0.0.70 发行树与源树逐字节一致（`OK byte reproduction (0.0.70, 73 assets)`）；`--deploy release`：
  **24 个场景全绿**（含 S16 的阶段断言）。
- `alpha` 4 个任务、`beta` 7 个对象全部终态且记录持久化；第 8 轮三条修复的实测回执与失败面
  a–d 的原始字段见 §5.11。
- 源树文档/help 收口 D1–D9（纯文本，不改运行期逻辑）：T0 **2975 例 OK**（skipped 45）；
  `validate-wf-docs` / `check-doc-refs` / `validate-wf-design` / `check-wf-analysis` 全绿。
- 因 D1–D9 只改 help/workflow 文本，源树的运行期行为与 0.0.70 相同；发行树落后仅限这些文本，
  下一次人发起 bump 后重建即可。

**第 10 轮（`authorize record choice=repo_rules` 彻底退役）**：

- 人裁 2026-12-13：路线①彻底退役（§5.12）。
- T0 **2964 例 OK**（skipped 45；较第 9 轮少 12 例 = 删除的退役机制测试，另加 1 例旧记录不参与归属的退役证明）；验收 **24 场景全绿**
  （S18 增 `authorize --draft` 三类断言）；`validate-wf-docs`/`check-doc-refs`/`validate-skills`/
  `validate-wf-design`/`check-wf-analysis` 全绿。
- 0.0.72 由人发布后复验：发行树 **72 assets**、`OK byte reproduction`；`--deploy release`
  **24 场景全绿**；release 项目 `.wf/protocol` 无 `repo_rules.json`。发布后 smoke 发现的 help 文本残留
  （四类/绑定措辞）已修源树。
- **0.0.73** 由人发布后复验：`OK byte reproduction (0.0.73, 72 assets)`；`--deploy release`
  **24 场景全绿**；安装项目 `help authorize` 显示三类、`--task`/`--out` 文案已新口径，
  `.wf/protocol` 无 `repo_rules.json`。T0 2964 例 OK（skipped 45）。

**第 11 轮（0.0.73 独立 agent dogfood）**：

- 3 个任务（接入→bug→复杂审查+采纳）全部终态持久化，9 例测试全绿；退役专项观察全部成立（§5.13）。
- 修复 E1–E6：`input_refs` 对象形状批准期校验、`authorize` 未知动作改 `WF_USAGE_INVALID`、
  `main-review-draft` 回 `facts.draft`、三处 help/模板说明。
- T0 **2965 例 OK**（skipped 45）；验收 **24 场景全绿**（S18 增未知动作断言）；五套文档校验全绿。

## 7. 边界与未验证

- **发行树当前落后于源树**：0.0.73 已发布并与当时的源树逐字节一致（第 10 轮删码已随它发布，72 assets）；
  第 11 轮的 E1–E6 修复只落源树（`input_refs` 校验、未知动作码、`facts.draft`、help/模板文本）。
  `build-wf-release.py --verify` 现在会报差异，这是"版本 bump 由人发起"的预期状态；下一次 bump（0.0.74）
  重建发行树后，需在 release 部署上再跑一次 24 场景（源码树已全绿）。
- **`authorize record choice=repo_rules` 的去留已由人裁落定**（§5.12）：彻底退役；旧的
  `authorization-repo_rules.json` 不读、不迁移，带该 choice 的新决定被 `WF_USAGE_INVALID` 拒绝
  （`facts.known` 只列三类）。
- 审查独立性、人数、署名仍只作 advisory（2026-12-08 人裁）：本轮没有改动这条口径。
- 第 8 轮 dogfood 的 reviewer 报告由同一进程以独立会话标识填写（框架如实记 `facts.advisory:
  single_reviewer`），**不是真正的第二个 CLI**；跨 CLI/多人审查的真实独立性仍未验证。
- 外发确认只落盘、没有实际外发（与既有 K6 边界一致）；真实压缩后的跨会话接续、多宿主并行写同一文件、
  维护写者（repair/upgrade/uninstall）仍只在机制回归层覆盖，本层没有新场景。
- 本轮没有新增命令、持久状态机或兼容层；`status --run` 是既有承诺（显式对象）的补齐，
  不是新机制。
