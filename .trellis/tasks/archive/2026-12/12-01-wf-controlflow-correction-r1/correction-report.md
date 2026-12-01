# 修正报告：wf 控制流框架（r1）

## 1. 总览

- **已修 21 条**：R1-01（stat 解析漂移，含 repair/uninstall 镜像）、R1-02（人签项同名 id，r2 修正准入层）、R1-03（返工重试复活归档 R，r2 修正出口）、交接接收存活事实、机制稿 §4.2 口径同步、`wf-tdd` 引用前缀、台账转录对账（#11，r3 重开补来源）、坏字段形状崩溃（#12）、多词 id 不可表示（#13）、挂起任务的恢复出口（#14）、异名包含的人签 id（#22）、双状态 `next` 跳过恢复（#23）、一份决定只绑定一个对象（#25）、定义坏形状的结构化拒绝（#28，r8 重开补齐创建入口）、定义验证落点 id 镜像（#26，人裁后按落点解析）、返工谱系交付放行（#24，人裁 ① 实现）、谱系受验路径进入内容锚点（#30）、验收引用经落点解析（#31）、status 摘要与内容域一致（#32）、谱系受验范围限定触碰面（#33）、落点 id 类型贯通定义/批准/Check（#34）。
- **驳回 1 条**：`.wf/config.json` 被判 vendor（走查假阳性，反证见台账 #09）。
- **人裁 0 条（均已决）**：**#26**——2026-12-01 裁定以落点 id 为唯一 plan 侧引用；**#24/B2**——裁定 ① 谱系交付放行。两条均已实现并验收，台账状态 `已修`。
- **观察 12 条**：#05、#06、#10、#15–#21、#27、#29（体验/风格/已登记家族/判据族枚举建议），承载面写在台账。
- **转录对账（已按实际报告更正三次）**：报告条目 36 条（`pre-r1-codex` 4 + `r1-codex` 5 + `r1-zcode` 6 + `r2-codex` 6 + `r2-zcode` 1 + `r3-codex` 3 + `r3-zcode` 1 + `r4-codex` 1 + `r4-zcode` 0 + `r5-codex` 1 + `r5-zcode` 1 + `r6-codex` 2 + `r6-zcode` 0 + `r7-codex` 2 + `r7-zcode` 1 + `r8-codex` 2 + `r8-zcode` 0）；去重 27 条独立发现（02/03/#11/#26/#28 为重开/更新不新增，14 与 `r1-zcode #B1` 同一）；全部落账（并入 0），另有 2 条走查自查行；主表 28 行 + `## 下一批` 1 行 = 29 行。第一次更正（r2 #11）修正「收到 11 / 落账 11（并入 3）」的错标；第二次（材料复核）补入 `r1-zcode` 5 条与 `r2-zcode` 1 条 suggestion；第三次（r3 #11）把 `r2-codex #02/#03` 的重开来源补进 #02/#03 的来源列。
- **当前树**：可以继续使用。全量 runner 绿（run `1796123193551-10-2cd4e56ee9e3`，59 套件 / 5 流程 / 99 repro，fail=0、GATE-OK）；T0 2498 例 OK（skipped 43，`setsid --wait` 下）。
- **材料复核更正**：此前写「两份审查报告文件不存在」是工具环境误判——`bash` 工具的 `/tmp` 是每次调用独立的私有挂载，`read` 工具读的是宿主文件系统。四份报告实际都在宿主 `/tmp`：`wf-review-r1-codex.md`、`wf-review-r1-zcode.md`、`wf-review-r2-codex.md`、`wf-review-r2-zcode.md`，已按原文复核（快照 r1 两份均为 `1e1eb7ae…`，r2 两份均为 `33c2d10f…`，与各自审查时的树一致；当前树因本批修复已前进到 `eb4cf0d3…`）。r1 的结论最初从 `~/.codex/sessions/…/rollout-2026-12-01T17-52-34-*.jsonl` 与 `rollout-2026-12-01T11-26-42-*.jsonl` 恢复，与原文一致；`r1-zcode` 的 5 条 suggestion 与 `r2-zcode` 的 1 条 suggestion 已补落台账（#16–#21）。审查报告的 blocking 分档只决定是否阻断，不决定是否记账；本批按复现结果逐条处置。

## 2. 逐条

### 2.1 R1-01 活着的写权持有者被判 PID 复用（台账 #01，blocking）

- **复核**：成立。复现：给当前进程设含空格的 comm（`prctl(15, b"editor helper")`）后授予写权，`saved=211352380` 而 `lock.proc_state` 读到 `probed=0`，`probe_holder` 返回 `alive=False, reason="pid reused by another process"`。根因是两处 `/proc/<pid>/stat` 解析：`session.Probe.stat_of` 从最后一个 `)` 后切分（正确），`lock.proc_state` 整行按空白切分（comm 含空格时第 22 字段错位）；授予端与探测端读同一进程得到不同字段。
- **改动**：`lock.stat_fields` / `lock.stat_record` 成为唯一解析实现（从最后一个 `)` 后切分，字段不足抛 `ValueError`）；`proc_state` 与 `session.Probe.stat_of` 都消费它。层：机制（可观察事实：持有者存活）。档：D（授予端已有锚事实，探测端读错字段）。
- **影响面**：`writer.probe_holder` 的两个分支、`lock.verify_holder`、`holder_mark` 的写读；三态语义（running/gone/unknown）不变，判死白名单不变。
- **验证**：`python3 -m unittest scripts.tests.wf_runtime.test_writer_dead_reset`（含含空格 comm、`proc_state` 与 `Probe.stat_of` 对同一 pid 一致、短行不可判）；修后同一复现 `alive=True`。全量 runner 绿。
- **残留**：无。无边界锚环境仍回退授予进程 pid（机制稿 §4.1 已声明该回退的判死语义）。

### 2.2 R1-02 一份决定同时通过同名的人签项（台账 #02，blocking）

- **复核**：成立。复现：计划里 manual 验证 id=`export`、直接验收项（空 `verification_ids`）id=`export`，`validate_plan_block` 返回空，`_manual_command` 与 `_acceptance_results` 对同一条 subject=`export` 的决定都判 passed。
- **改动**：判据收敛到 `tasks.ambiguous_human_ids` 一处——直接验收 id 与任一 manual 验证 id 相同时返回冲突集。批准期 `validate_plan_block` 拒绝该形状；Check 执行段（`run_check_execute`）对遗留计划直接 `WF_SEMANTIC_DECISION`（facts 给冲突 id 与回 Plan 出口）；`_acceptance_results` 对同名项不消费决定并报 `ambiguous_decision`。机制稿 §2.3 的 `acceptance` 行同批补一句（A 档：把「人签项按 id 唯一识别」的既有要求写实）。层：机制（门禁）。档：D/A。
- **为什么不是「一条决定只消费一次」**：那样第二条同名项永远拿不到可区分的 subject，形成死路；歧义在计划层，应在批准期拒绝。
- **影响面**：argv 验证与验收项同 id 不受影响（argv 不消费决定）；正常 manual/直接验收路径不变；已批准但形状冲突的遗留任务会在 Check 期 fail-closed，出口是 `task-replan` 改 id 后重批。
- **验证**：`python3 -m unittest scripts.tests.wf_runtime.test_acceptance_identity`（6 例：拒绝、argv 同 id 不误伤、遗留计划拦截、不消费决定、正常路径）；`validate-wf-design.py` 通过。
- **残留**：无。

### 2.3 R1-03 返工重试复活已归档的 R（台账 #03，blocking）

- **复核**：成立。复现：T 的 `action.kind=task.rework` 已登记、R 已归档，重入 `task-rework` 后活动区出现同 id 的 `R-task`，`task_dir(R)` 抛 `duplicate task records for R: ['R-task','R']`，复评卡死。
- **改动**：重试分支先 `_archived_task_record` 找归档 R（同 id 多份仍按重复报错）；命中则复用记录、跳过发布，只补 T 的 prerequisites/suspended/handover/action done；结果 facts 增 `rework_archived`。层：机制（对象身份）。档：D。
- **影响面**：首次返工路径不变（无归档记录时照旧发布）；`_pending_rework` 语义不变；`task_dir` 的重复诊断保留。
- **验证**：`python3 -m unittest scripts.tests.wf_runtime.test_rework_retry_archived`（重试无重复、归档 R 原样、T 侧补完；首次返工仍发布 R）；全量 repro `task-rework` / `task-rework-handover` 绿。
- **残留**：无。

### 2.4 交接接收丢失存活事实（台账 #04，blocking，上一份报告）

- **复核**：成立。复现：`acquire → handover_begin → handover_accept` 后 holder 只有 `{kind,id,scope,generation}`，`probe_holder` 返回 `(None, "no process fact recorded")`；接收方崩溃后只能人工 repair。
- **改动**：`writer.attach_probe` 成为 holder 存活事实的唯一落点，`acquire` 与 `handover_accept(process_fact=...)` 共用；`cli._handover_accept` 传 `writer_mod.process_fact()`。层：机制（写权恢复链）。档：D。
- **影响面**：`probe_holder` 的 session_anchor/process 分支、`dead_holder_reset`、`status` 的 holder 投影；无事实时仍不可判（维持人工 repair），不变。
- **验证**：`test_writer_dead_reset` 的 `HandoverAcceptProbeTest`（接收后含 `session_anchor` 且探测 alive；无事实时不可判）；全量 repro `handover-two-stage` 绿。
- **残留**：无。

### 2.5 机制稿 §4.2 口径同步（台账 #07，suggestion→A 档）

- **复核**：成立。§4.1 已写执行边界锚，§4.2 `recover` 行仍写 `holder.process 判定`。
- **改动**：改为「优先 `holder.session_anchor`，无锚回退 `holder.process`」；§4.1 补一句「交接接收与 `acquire` 共用同一登记点」。
- **验证**：`validate-wf-design.py` 通过（749 行 / 定义命中 100% / 消费命中 100%）。

### 2.6 `wf-tdd` 引用缺所有者前缀（台账 #08，旁注）

- **复核**：成立（`check-doc-refs` 严格模式报 `SKILL.md:53 §3.5 缺所有者前缀`；审查会话旁注，未进最终报告）。
- **改动**：`§3.5` → `机制稿 §3.5`，`tdd_evidence` 加代码格式。
- **验证**：`check-doc-refs.py ...` 0 problem。

### 2.7 走查假阳性：`.wf/config.json` 被判 vendor（台账 #09，驳回）

- **反证**：真实项目配置是 `.wf/project-config.json`；`.wf/config.json` 是走查时按错误路径放下的产物。`scope.is_vendor_asset` 对 `.wf/**` 非项目数据按 K5 归 vendor 是既定设计（项目数据集合由 `protocol.project_data()` 声明）。不改。

## 3. 不采纳的发现

- **`wf-start` 交接四步（#05）**：走通，成本是人工转抄 key 与对象；机制没有错误出口。属体验面，按提示词不修，登记观察（承载面：下一次真实交接会话）。
- **`wf-start` 上下文偏大（#06）**：首次使用装载量大，属体验面；未证明会导致错误结论，登记观察（承载面：新 agent 冷启动 dogfood 会话）。
- **check 日志跨 clone 不可达（#10）**：归档输出已如实提示，属既有设计取舍（日志体积 vs 证据入库）；未改，登记观察（承载面：下一次跨 clone 复核 check 证据）。

## 4. 新发现

- 走查中未发现新的 blocking。走查路径：dev 部署 → `enable` → initialize 任务（含 replan、baseline-apply 两轮人批）→ Check → archive；普通任务 → Check → archive；实例 `run create` → `run advance` → 实例内任务四阶段 → `run advance` → `run finish`（含 `persist_pending` 重入补授权）。每一步的出口都指向可执行入口；两次走错路径（配置文件名、缺治理面机读块）都被门禁拦下并给出下一步。
- 环境事实：本机 DSH 会话无 l1 锚（`getsid(0)=0`），`enable` 自动身份模式按设计报 `WF_IDENTITY_UNRESOLVED`，走查用显式信封（provider=host）完成；这是机制稿 §1.4 已登记的边界，不是缺陷。

## 5. 未修清单

- 小事/体验：#05、#06、#10（观察，承载面见台账）。
- 人裁：无。
- 出批项：无（`## 下一批` 为空）。

## 6. 下一步

- 需你同意：提交本批改动（`git commit`）与 Trellis 任务归档；在此之前工作树保持未提交。
- 未验证项：`--repro both` 的 red 面全量（本轮新断言在修复前均手工复现为红，未跑整批 red 注入）；真实外部 reviewer CLI；真实宿主压缩/`/clear` dogfood。
- 版本号未 bump、发行树未重建（按边界等人）。

---

# 第 2 轮增量（r2）

## 总览

- r2 报告 6 条：02、03 重开（各第 1 次），11–14 为新/补落账。全部已修，无新增人裁、无出批项。
- 材料：`/tmp/wf-review-r2-codex.md` 与 r1 两份报告文件同样丢失；r2 正文从审查会话痕迹（`rollout-2026-12-01T17-52-34-*.jsonl` 的 11:13–11:18 UTC 段）恢复，首行快照 `33c2d10f…` 与当前树复算一致（`33c2d10f…`，同一命令）。
- 验证：T0 2510 例 OK（skipped 43，`setsid --wait`）；全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796124780869-10-00cc46e43e04`；`validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 逐条

### 02（重开 1）遗留规划恢复路径没有兑现

- **复核**：成立。`parse_plan_block` 调 `validate_plan_block`，而新判据放在后者里，导致遗留规划的 `current_plan_version` 解析失败：门禁报 `WF_TEMPLATE_INCOMPLETE`，`task-replan` 也报同一码，Check 守卫根本到不了。用合法 PRD 复现：`parse_plan_block` 返回错误而非块。
- **改动**：解析器回到纯结构校验；`ambiguous_human_ids` 只做**批准期准入**（`task-approve --draft` 的 problems 与正式批准入口），Check 执行段的守卫保留。层：机制（门禁位置）。档：D。
- **影响面**：新规划仍在批准期被拒；遗留规划的 `task-replan`/门禁恢复可读；Check 守卫给出回 Plan 出口（改 id 属语义变更，机械修订不覆盖——出口文案已同步去掉那条不可行路径）。
- **验证**：`test_acceptance_identity` 的 `LegacyPlanRecoveryTest`（真实 PRD + 已批准版本 → 门禁 satisfied → 守卫 `WF_SEMANTIC_DECISION`；`task-replan` 对同一遗留规划返回 `WF_OK`）；`ApprovalDraftReportsAmbiguity`。

### 03（重开 1）找到归档 R 后仍返回新建返工的后续动作

- **复核**：成立。重试已复用归档 R，但 `paused_for_handover` 仍按普通返工释放写权，`next` 仍写「换会话后 bind R」——绑定归档 R 必被拒，且白换一次会话。
- **改动**：`paused_for_handover = not same_instance and not archived_rework`；`next` 在 `rework_archived` 时指向本会话 `task-reassess --task <id>`（实例路径指向复评后 `run advance`）；输出保留 `rework_archived` 事实。层：机制输出的指引。档：D。
- **验证**：`test_rework_retry_archived`（归档 R → next 含 `task-reassess`、不含 `bind R`、`released=false`；未归档 R 仍引导绑定 R）。

### 11 转录对账报齐，缺少仍未修的外审 blocking

- **复核**：成立。r1 有两份同快照报告（codex + zcode），我只落了会话里看得到的 codex 部分；11:26 的 pre-r1 报告被标成 `r1-codex-0`，其三条 suggestion 被记到 r1-codex 名下；`r1-zcode #B1` 与 `r1-codex #S2` 未落账。
- **改动**：按份重标来源（台账 #04/#05–#07/#08），补落 #15（r1-codex #S2）与 #14（r1-zcode #B1），对账数按报告条目 16 / 去重 13 复算。层：记录。档：A。
- **验证**：台账自检（编号唯一、状态四值、观察有承载面、已修有验收命令）+ 来源列逐份可对。

### 12 合法 JSON 的字段类型错误退化为内部异常

- **复核**：成立。`ambiguous_human_ids` 对 `invocation: "manual"` 调 `.get` 抛 AttributeError，主入口归为内部错误 70；原树返回结构化字段问题。
- **改动**：helper 只认 dict 形状的 `invocation`；非对象形状不参与歧义判定，原字段错误照常返回。层：机制（schema 校验）。档：D。
- **验证**：`test_acceptance_identity` 的 `bad_invocation_shape`（返回 `invocation kind must be argv|manual`，不抛异常）。

### 13 合法规划仍能生成永不匹配的决定草稿

- **复核**：成立。id `csv totals` 通过批准，但 `subject_mentions` 按 token 相等判定，草稿 subject 被切成两个 token，永远 `not_run`。
- **改动**：`decisions.subject_mentions` 改为「分隔符（空白与 `,，;；、|`）边界内的整段匹配」：多词 id 可匹配，`api` 仍不覆盖 `api-docs`、`a1` 不覆盖 `a10`；数组形态同样支持。层：机制（决定绑定）。档：D。
- **验证**：`test_acceptance_identity` 的 `MultiTokenIdTest`（含 manual 决定对多词 id 判 passed）。

### 14（源 r1-zcode #B1）挂起任务的 Check 指向无法清除挂起的 resume

- **复核**：成立。暂停与挂起合报 `task-resume`，而它只清 `paused`；R 归档后 T 仍挂起，照出口重跑 Check 仍被拦回。
- **改动**：`tasks.pause_suspend_refusal` 单一实现——挂起先 `task-reassess`、暂停再 `task-resume`；四个入口（task-start、task-check、run-verification、baseline-apply）共用。层：机制输出的指引。档：D。
- **验证**：`test_pause_suspend_route`（挂起/仅暂停/两者、run-verification 同路由、helper 单点）。

### 材料复核补录（r1-zcode / r2-zcode）

- **r1-zcode #B1**（= 台账 #14）：与 r2-codex #14 同一发现，已修。该报告列出的 6 处出口位点中，四个 `tasks.py` 位点已收敛到 `pause_suspend_refusal`；`check.py` 的 `resume_side` 是**报告方处置 WIP 后的恢复链**，报告方在该路径上必为未暂停/未挂起（前置的 paused/suspended 拒绝在范围核对之前），因此不加挂起分支（会成不可达代码）；`gates.py` 的无 exits 变体是 `backlog-controlflow-round1.md` §9 已登记的家族（#18），按审查意见不重开。
- **r1-zcode #S1–#S5**：任务 id/目录名易混、`ready` 的返工来源展示、gates 无 exits、机制稿长句、sampling 提示噪音——均非阻断；落台账 #16–#20（观察，承载面各自写明），本批不改。
- **r2-zcode**：无新 blocking；它对 B1 的「未修」判断基于快照 `33c2d10f…`（本批修复前），当前树已修。其唯一 suggestion（`_acceptance_results` 重复调用同判据）落台账 #21（观察）。该报告的「本批可停」是审查方判断；收敛判据按台账未闭合项，停不停由人定。

## 覆盖声明外的同根因修正

- r2 覆盖声明指出 `payload/bin/repair.py`、`uninstall.py` 的 `_proc_start` 仍把含空格 comm 的活进程误报复用。两入口按独立性约束不导入 wflib，各自修正解析（从最后一个 `)` 后切分），并有真进程对照测试（`test_writer_dead_reset` 的 `StandaloneProcStartTest`）。台账并入 #01（同根因，不另占行）。

## 未修清单（r2）

- #15 `wf-bootstrap` 手抄 `proposal_digest`：观察，承载面为下一次 bootstrap dogfood 会话。
- 人裁：无。出批项：无。

---

# 第 3 轮增量（r3）

## 总览

- 两份报告：`tmp/reviews/wf-review-r3-codex.md`、`tmp/reviews/wf-review-r3-zcode.md`，快照均为 `b720dd2b…`，与当前树复算一致。
- 处置：#11 重开（第 1 次）已修；#22 新 blocking 已修；#23 suggestion 已修；B2 为相邻面既有 blocking，需人裁方向，登记在 `## 下一批` #24（不计入本批未闭合项）。
- 无新增人裁以外的待决项；`## 下一批` 1 条。

## 逐条

### #11（重开 1）来源列无法逐份复算

- **复核**：成立。`r2-codex` 的 #02/#03 重开只在处置文本里写「r2 修正」，来源列仍是 `r1-codex #R1-02/#R1-03`，按来源逐份数只能数到 5 条（11/12/13/14/21），与声明的 7 条不符。
- **改动**：来源列补 `；r2-codex #02（重开）` / `#03（重开）`；#11 自身标注重开 1 次。台账仍 24 行（主表 23 + 下一批 1）。
- **验证**：`awk -F'|' '/^\| [0-9][0-9] / && $3 ~ /r2-(codex|zcode)/ {print $2}' ledger.md` 得 `02 03 11 12 13 14 21`（7 行）；台账自检全过。

### #22 异名包含的人签 id 共用一份决定

- **复核**：成立。`regional csv totals`（manual）与 `csv totals`（直接验收）都合法且不同名，但 `subject_mentions` 的分隔符边界匹配让一份 subject 同时覆盖两项；准入判据只拒完全同名。
- **改动**：`tasks.ambiguous_human_ids` 从「跨命名空间同名」推广为「全部人签项 id 两两互相包含（含同名）」，批准准入（草稿 + 正式）与 Check 守卫共用；机制稿 §2.3 的 `acceptance` 行同批改写为「不得互相包含」。层：机制（人签对象绑定）。档：D。
- **影响面**：`api`/`api-docs` 这类非边界包含不受影响；`#02` 的同名拒绝与 `#13` 的多词 id 忠实转录保留（测试覆盖）。
- **验证**：`test_acceptance_identity`（重叠 id 的准入拒绝、守卫、非重叠对照）；复现输出由 `planning: [] []` 变为 `ambiguous: ['csv totals','regional csv totals']`、守卫 `WF_SEMANTIC_DECISION`。

### #23 双状态 `next` 跳过恢复

- **复核**：成立。`pause_suspend_refusal` 的 `next` 只写「先 task-reassess 复评，再重跑」，复评保留 `paused`，照做会再撞一次暂停拒绝。
- **改动**：`next` 按状态给完整次序（两者都有时「复评 → 恢复 → 重跑」），出口列表不变。
- **验证**：`test_pause_suspend_route` 的双状态用例断言 `next` 含两段且次序正确。

### B2 / 台账 #24（人裁，下一批）

- **复核**：成立，属相邻面既有缺陷（本批改动未触及 `work_satisfied_fact` 与 `attributed_paths`），按出批规则归下一批。
- **事实**：返工来源 T 在 R 交付归档后，`task.work-satisfied` 只认 e 桶（归属 T 的提交 + 工作区脏路径），R 的交付带 R 的 trailer、归档后工作区干净 → T 的 Check 必报 `no delivered artifact`（无 exits）；`task-attribute` 拒绝带他人 trailer 的提交；T 唯一可达终态是 `task-abandon`（abnormal），记录语义失真。
- **待裁**：T 的终态语义三选一——① work-satisfied 增返工谱系模式；② 契约明确「返工的 T 以 abandon 收尾」并补出口；③ 维持现状只补指引。两侧条款与不裁后果见台账 #24。
- **本轮不动判定**，等裁。

## 验证

- T0 2512 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796128580147-10-1f41a0e2998c`。
- `validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单（本批新增 + 仍待决）

1. **#24 / B2**：返工来源 T 的终态——谱系豁免（正常归档）/ abandon 收尾（补出口）/ 仅补指引。两侧：设计稿 §5.6 返工流程未定义 T 终态；§6.3 替换节明确原任务异常归档。不裁的后果：每次返工收尾留一个无出口失败，AI 只能猜到 abandon 或做无意义改动骗门禁。裁定后的验收见台账 #24。

---

# 第 4 轮增量（r4）

## 总览

- 两份报告：`tmp/reviews/wf-review-r4-codex.md`、`tmp/reviews/wf-review-r4-zcode.md`，快照均为 `ad298490…`，与当前树复算一致。
- 处置：#25 新 blocking 已修；#24/B2 维持人裁、下一批；r4-zcode 无新发现，确认 #22/#23 闭合。
- 对账：新增 r4-codex 1 条，r4-zcode 0 条；报告条目 27 / 去重 23 / 主表 24 + 下一批 1 = 25 行。

## 逐条

### #25 一份决定同时签认两个对象

- **复核**：成立（两段证据均复现）。A：`regional csv totals`（manual）与 `totals sign-off`（直接验收）互不包含，准入放过；subject `regional csv totals sign-off` 同时命中两项，Check 把两项都记 passed。B：plan 的 manual `csv review` 与实例步骤人判点 `review` 重叠，批准草稿返回 `WF_OK`；一份只核对 CSV 的决定同时被步骤人判消费，`missing_human_points` 消失。
- **根因**：决定绑定只按「subject 命中目标 id」判定，而 subject 是自由文本；对象集合也只含 plan 项，未含实例步骤的 human_points/actions。准入的两两包含判据只覆盖「id 互相包含」，覆盖不了「一个 subject 同时提到两个不互相包含的 id」。
- **改动**：`tasks.human_object_ids`（plan 的 manual/直接验收 + execution 的 human_points/actions）成为唯一对象集合；`check._decision_binds` 要求一份决定**恰好命中一个对象**，命中多个时 manual 记 `not_run`、直接验收 `pending`、步骤人判保持 `missing_human_points`，并报 `ambiguous_decision`（targets + 拆分出口）；批准准入按同一集合（含 execution）拒绝包含关系；机制稿 §2.3 同批写实。层：机制（人签对象绑定）。档：D。
- **影响面**：草稿（subject=id）在无重叠时照常通过；`api`/`api-docs` 非边界包含不受影响；#02 同名拒绝、#13 多词 id、#22 既有规划回 Plan 均保留。
- **验证**：`test_acceptance_identity`（单决定双对象不绑定、拆分决定通过、步骤点重叠准入拒绝）；复现输出由 `passed/passed` 变为 `not_run/pending` + `ambiguous_decision`，B 的批准由 `WF_OK` 变为 `WF_TEMPLATE_INCOMPLETE` 并列出 `['csv review','review']`。

### #24 / B2（维持人裁）

- 未改动，台账 `## 下一批` 的登记、三条候选与裁定后验收不变；r4-zcode 复核确认无退化。

## 验证

- T0 2515 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796129664121-10-28155ed81ba9`。
- `validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单（仍待决）

1. **#24 / B2**：返工来源 T 的终态——谱系豁免（正常归档）/ abandon 收尾（补出口）/ 仅补指引。两侧条款、不裁后果与裁定后验收见台账 #24。

---

# 第 5 轮增量（r5）

## 总览

- 两份报告：`tmp/reviews/wf-review-r5-codex.md`、`tmp/reviews/wf-review-r5-zcode.md`，快照均为 `2aa10de8…`，与当前树复算一致。
- 处置：#26 新 blocking 已修；#24/B2 维持人裁、下一批；r5-zcode 无新 blocking，其判据族枚举建议落 #27（观察，已加矩阵测试作为承载面）。
- 对账：新增 r5-codex 1 条、r5-zcode 1 条（流程建议）；报告条目 29 / 去重 25 / 主表 26 + 下一批 1 = 27 行。

## 逐条

### #26 固定定义通过校验后任务无法批准

- **复核**：成立。步骤动作 `confirm` 与步骤人判点 `confirm` 同名，`runs.validate_definition` 返回 `[]`；实例固定后任务批准报 `ambiguous_human_ids=['confirm']`，出口「先修 PRD」改不掉定义拥有的 id；改 PRD 后仍拒，只有改定义所属 id 才通过。
- **根因**：定义静态校验只核各列表内 id 唯一，未核步骤内 `human_points` 与 `actions` 之间；任务侧准入是第一个能看见该冲突的入口，且出口没有按字段归属分档。
- **改动**：`runs._human_id_conflict_problems` 把同一判据（`decisions.subject_mentions` 两两）接到定义静态校验（`definition validate`/`run create` 共用）；`tasks.definition_human_ids` 标出执行契约拥有的 id；批准草稿/正式批准/Check 守卫的出口按字段归属分档——定义冲突指向「改定义后 prepare/run create，已固定实例先 `run terminate` 再重建」，不再说「先修 PRD」；机制稿 §7.2 同批登记。层：机制（定义准入/出口）。档：D。
- **影响面**：正常唯一定义不受影响；`definition validate` 与 `run create` 的拒绝面新增一条；已固定冲突实例有可执行处置出口。
- **验证**：`test_acceptance_identity`（定义校验拒绝、定义归属出口、守卫点名 `run terminate`）；复现输出由 `definition validation: []` 变为带 `ids: ['confirm']` 的问题，批准出口变为定义级指引。

### #27 判据族枚举建议（观察）

- r5-zcode 建议对人签绑定判据族做一次系统性枚举（对象来源 × 匹配语义 × 消费点）。已加 `BindingMatrixTest`：对象集合来源、六组匹配矩阵、步骤人判消费点各一例；无产品改动，承载面即该测试。

### #24 / B2（维持人裁）

- 未改动；r5-zcode 复核确认无退化。

## 验证

- T0 2521 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796130552220-10-f709009cd593`（产品代码；其后仅新增测试）。
- `validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单（仍待决）

1. **#24 / B2**：返工来源 T 的终态——谱系豁免（正常归档）/ abandon 收尾（补出口）/ 仅补指引。两侧条款、不裁后果与裁定后验收见台账 #24。

---

# 第 6 轮增量（r6）

## 总览

- 两份报告：`tmp/reviews/wf-review-r6-codex.md`、`tmp/reviews/wf-review-r6-zcode.md`，快照均为 `14ea1559…`，与当前树复算一致。
- 处置：#26 重开（第 1 次）按三段反证补齐；#28 新 blocking 已修；#24/B2 维持人裁、下一批。
- 对账：新增 r6-codex 2 条（#26 重开、#28）、r6-zcode 0 条；报告条目 31 / 去重 26 / 主表 27 + 下一批 1 = 28 行。

## 逐条

### #26（重开 1）定义准入、批准和 Check 对同一对象边界的判定仍不一致

- **复核**：三段反证均成立。A）步骤直接验收 `confirm`（空 `verification_ids`）与动作 `confirm` 同名时定义校验放过，镜像到 PRD 后批准才拒，改 PRD 验收 id 又违反镜像；B）固定人判点 `release-ok` 与 PRD 自增 manual `csv release-ok` 是混合归属，出口却按「定义 id 交集非空」引导 `run terminate`，实际只改 PRD id 即可；C）遗留固定实例的正常 `task-check` 先被 `task.work-satisfied` 的 pending action 挡住，终止出口只在执行段出现。
- **改动**：① 定义冲突集合补上步骤直接验收 id（空 `verification_ids`）；② 出口按「冲突对」的来源分档（`tasks.ambiguity_pairs`：定义/规划/混合）——双方都来自定义才走 `run terminate`，混合归属允许只改 PRD、保留实例；③ 正常 `task-check` 在动作/交付门禁之前先报冲突，首个阻断即含可执行处置；机制稿 §7.2 同批补验收 id。层：机制（准入与出口）。档：D。
- **验证**：`test_acceptance_identity`（定义验收 id 重叠拒绝、混合归属只改 PRD、正常 Check 先报冲突）；复现输出由「定义校验 `[]` / 出口 `run terminate` / 正常入口 pending action」变为「定义校验报 `confirm` / 混合出口指向改 PRD / 正常入口首报冲突 + `run terminate`」。

### #28 定义静态校验遇到坏的动作人判数组时没有结构化结果

- **复核**：成立。`actions[0].human_points = 7` 使 `_human_id_conflict_problems` 迭代 int 抛 TypeError，`definition validate --json` 退出 70。
- **改动**：定义校验对 `human_points`/`actions` 做数组形状检查并给字段位置（`steps[0].actions.human_points`）；CLI 回到 `WF_DEFINITION_INVALID` + JSON。层：机制（schema）。档：D。
- **验证**：`test_acceptance_identity`（形状拒绝）；CLI 探针输出 `WF_DEFINITION_INVALID`、`problems[0].location=steps[0].actions.human_points`，无内部错误。

### #24 / B2（维持人裁）

- 未改动；r6-zcode 复核确认无退化。

## 验证

- T0 2525 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796131728117-10-2aa1f9d67a67`。
- `validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单（仍待决）

1. **#24 / B2**：返工来源 T 的终态——谱系豁免（正常归档）/ abandon 收尾（补出口）/ 仅补指引。两侧条款、不裁后果与裁定后验收见台账 #24。

---

# 第 7 轮增量（r7）

## 总览

- 两份报告：`tmp/reviews/wf-review-r7-codex.md`、`tmp/reviews/wf-review-r7-zcode.md`，快照均为 `72bbdf74…`，与当前树复算一致。
- 处置：#26 第 2 次重开（来源归属按声明判）、#28 第 1 次重开（形状预检前移）均已修；#24/B2 维持人裁、下一批。
- 对账：新增 r7-codex 2 条（两条重开）、r7-zcode 1 条（判据族矩阵补面建议，观察 #29）；报告条目 34 / 去重 27 / 主表 28 + 下一批 1 = 29 行。

## 逐条

### #26（重开 2）来源归属按 id 反推，同名跨来源判反

- **复核**：两条反证成立。A）定义人判点 `release-ok` + PRD 自增同名 manual `release-ok`，按 id 集合成员反推会把两处都判成定义 → `run terminate`，实际只改 PRD 即可；B）固定动作 `confirm` 与定义直接验收 `delivery confirm` 被报成 `mixed`（只改 PRD），但直接验收 id 来自定义、改 PRD 会违反镜像。
- **改动**：来源归属改为按**每一处声明**判（`_human_id_entries`）：plan 的 manual 项若来自步骤验证声明记定义、直接验收若来自步骤验收声明记定义，其余记规划；执行契约的人判点/动作记定义。`definition_human_ids` 补步骤直接验收 id，新增 `definition_verification_ids` 供 plan manual 归属。同名跨来源因此记 `mixed`（只改 PRD），双方都来自定义才走 `run terminate`。机制稿 §7.2 同批补「来源按每一处声明判」。
- **验证**：`test_acceptance_identity`（同名跨来源 → 混合 + 改 PRD 出口；固定验收 + 动作 → 定义归属 + `run terminate`；原有异名/同名/正常 Check 用例保留）。

### #28（重开 1）新验收扫描破坏结构化字段拒绝

- **复核**：成立。`acceptance: 7` 在 `_human_id_conflict_problems` 迭代时抛 TypeError，`definition validate --json` 退出 70；旧规范检查本可返回字段问题，但校验没有在第一个消费点之前短路。
- **改动**：新增 `runs._shape_problems` 并在 `validate_definition` 最前执行——`steps`/`actions`/`human_points`/`acceptance`/`verifications` 的非数组值直接返回字段级问题并短路，后续消费者只看到可迭代值。层：机制（schema）。档：D。
- **验证**：`test_acceptance_identity`（三个字段的形状拒绝）；CLI 探针 `acceptance: 7`/`actions: 7`/`human_points: 7` 均返回 `WF_DEFINITION_INVALID` + 对应字段位置，stderr 为空。

### #24 / B2（维持人裁）

- 未改动；r7-zcode 复核确认无退化。

## 验证

- T0 2529 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796132797196-10-400dac0e0994`。
- `validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单（仍待决）

1. **#24 / B2**：返工来源 T 的终态——谱系豁免（正常归档）/ abandon 收尾（补出口）/ 仅补指引。两侧条款、不裁后果与裁定后验收见台账 #24。

---

# 第 8 轮增量（r8）

## 总览

- 两份报告：`tmp/reviews/wf-review-r8-codex.md`、`tmp/reviews/wf-review-r8-zcode.md`，快照均为 `eba1a1c7…`，与当前树复算一致。
- 处置：#26 第三次出现，按规则不再重开、转人裁（待裁问题与裁定后验收已登记）；#28 第 2 次重开（创建入口短路）已修；#24/B2 维持人裁、下一批。
- 对账：新增 r8-codex 2 条（#26 第三次出现、#28 重开）、r8-zcode 0 条；报告条目 36 / 去重 27 / 主表 28 + 下一批 1 = 29 行。

## 逐条

### #26（第三次出现，转人裁，不重开）

- **复核**：成立（机制稿两侧条款冲突）。定义验证声明的 `id`（如 `v1`）与 `stored_in.verification_id`（如 `pv1`）不同时：§600 要求 plan 镜像声明 id，§557/§562 的 Check 又按落点 id 消费；当前归属只把落点 id 记定义，plan 的声明 id 被记规划 → 草稿指示「改 PRD」，改名后正式批准又因缺声明 id 拒绝，同一固定定义在两种批准入口之间走不通。
- **处置**：按第三次出现规则不再重开；台账 #26 改 `人裁`，重开次数保持 2。待裁问题：两者不同时，批准必须镜像声明 id（保留 §600，冲突 id 归定义、走实例处置），还是以落点 id 作为唯一计划验证引用（改 §600）？裁定后按所选侧修同一机械判定，验收见台账 #26。
- **不裁的后果**：接手者改稿、重批、再被要求恢复触发冲突的 id。

### #28（重开 2）创建入口丢弃已算出的步骤形状拒绝

- **复核**：成立。`run create --creation-draft` 与 `--creation` 在定义校验不通过后仍枚举 `doc["steps"]`，坏形状导致退出 70、stdout 无 JSON。
- **改动**：创建草稿在校验不通过时不再枚举 steps/inputs，直接输出 `validation.ok=false` + 字段问题；正式创建在定义问题非空时跳过 `creation_problems`，返回 `WF_DEFINITION_INVALID` + 字段诊断。层：机制（schema 消费次序）。档：D。
- **验证**：`test_acceptance_identity`（创建草稿 `validation.ok=false`、正式创建 `WF_DEFINITION_INVALID`）；CLI 探针 `steps: 7` 下两个创建入口均无内部错误，正常定义草稿仍 `WF_OK`。

### #24 / B2（维持人裁，下一批）

- 未改动；r8-zcode 复核确认无退化。

## 验证

- T0 2530 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796133886042-10-686fc1720646`。
- `validate-wf-design` 100%/100%、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单（新增 + 仍待决）

1. **#26（本批，第三次出现）**：定义验证的声明 id 与落点 id 不同时，批准必须镜像声明 id（保留 §600），还是以落点 id 作为唯一计划验证引用（改 §600）？两侧：机制稿 §557/§562（落点消费）vs §600（声明 id 镜像）。不裁的后果：同一固定定义在草稿与正式批准之间走不通。裁定后验收见台账 #26。
2. **#24 / B2（下一批）**：返工来源 T 的终态——谱系豁免（正常归档）/ abandon 收尾（补出口）/ 仅补指引。裁定后验收见台账 #24。

---

# 第 8 轮人裁后的实现（同日）

## ① #26：以落点 id 为唯一 plan 侧引用（改 §600 侧）

- **实现**：`tasks.step_verification_problems` 改为经落点解析——每条声明取 `stored_in.verification_id`（缺省为声明 id 自身），核存在性与 `consume_at` 一致；声明 id 是定义侧身份，不要求在 plan 中重现。机制稿 §7.2 同批改写；冲突识别、Check 消费、批准镜像三处同规则。
- **验收**：`test_step_acceptance`（落点镜像正反例：声明 `v1` + 落点 `pv1`，plan 只有 `pv1` 通过；plan 只有 `v1` 报缺 `pv1`；`consume_at` 按落点核）；r8 探针改名后草稿、正式批准、Check 一致认 `pv1`，不再出现「补回 `v1`」的出口；r7 两条跨来源回归保留。
- **契约**：机制稿 §7.2「声明 id 是定义侧身份，不要求在 plan 中重现」；`analysis/revisions-mechanism.md` 同批记录。

## ② #24：返工谱系交付放行（人裁 ①）

- **实现**：`tasks._rework_lineage`——返工集合全部归档、R 的 `attributed` 交付路径覆盖 T 的批准触碰面（`paths.subsumes` 可证包含，§3.4 同算法）、T 无自身交付时，`work_satisfied_fact` 返回 `{mode: "rework-lineage", covering_reworks, covered_paths}`，T 的 Check 通过并正常归档；部分覆盖拒绝，facts 带 `lineage.uncovered` 与恢复出口；R 未全部归档拒绝并说明。Check 其余门禁照跑（T 的验证命令在 R 修复后的代码上执行）。
- **契约**：设计稿 §5.6、机制稿 §6.2 各补终态定义；`analysis/revisions-mechanism.md` 同批记录；机制稿 §0.1 设计稿摘要同步。
- **验收**：`test_rework_lineage`（全覆盖通过并记谱系、部分覆盖拒绝带 `uncovered` 与出口、R 未归档拒绝）；`task-abandon` 通道未改动。

## 验证（人裁后）

- T0 2534 例 OK（skipped 43）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796134851568-10-bd115ae4cf46`。
- `validate-wf-design` 100%/100%（输入摘要 4/4）、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单

- 无待决项；#26 与 #24 均已按裁定实现并验收。

---

# 第 9 轮增量（r9）

## 总览

- 两份报告：`tmp/reviews/wf-review-r9-codex.md`、`tmp/reviews/wf-review-r9-zcode.md`，快照均为 `4980af63…`，与当前树复算一致。
- 处置：#30（谱系内容未进锚点）、#31（验收引用未按落点解析）两条新 blocking 已修；#26/#24 人裁实现经两方复验闭合；#24 维持已修。
- 对账：新增 r9-codex 2 条、r9-zcode 0 条；报告条目 38 / 去重 29 / 主表 31 + 下一批 0 = 31 行。

## 逐条

### #30 谱系交付支撑 T 的 Check，归档前核不到内容变化

- **复核**：成立。`work_satisfied_fact` 用 R 的路径让 T 的交付门禁成立，但 `object_paths`/内容指纹/检查锚点仍只取 T 的 `delivery_set`（空）；R 交付后再有提交改文件，锚点不变，`task.check-passed` 仍通过。
- **改动**：`check.content_paths` = 交付集合 + `tasks.rework_lineage_paths`（谱系放行时的 R 受验路径），`anchor_parts` 与 `object_content_digest` 改用它；R 的提交归属与 T 的提交面不变（`delivery_set` 不动）。机制稿 §6.2 同批登记。
- **验证**：`test_rework_lineage`（内容域含谱系路径、文件变更后锚点变化）；r9 探针同路径复验锚点变化。

### #31 结构化验收仍以定义声明 id 比对已改用落点 id 的计划

- **复核**：成立。定义验收 `a1` 引用声明 `v1`、落点 `pv1`；plan 只写 `pv1` 时草稿 `WF_OK`、正式批准 `WF_SEMANTIC_DECISION`（`verification_ids not covered`），要求把 `v1` 写回计划。
- **改动**：`tasks._declaration_landing_map` 成为声明→落点的唯一映射；`step_acceptance_problems` 与 `step_verification_problems` 共用，验收引用先解析再比对。机制稿 §7.2 同批登记。
- **验证**：`test_step_acceptance`（落点引用正反例）；r9 探针单落点 `pv1` 时草稿与正式批准均 `WF_OK`，Check 消费 `pv1`。

### #26 / #24（人裁实现复验）

- 两方复验闭合：r9-zcode 沙箱全链走通 T 的谱系放行 → Check pass → 正常归档；r9-codex 复验 #26 原反例与 #28 原命令。无退化。

## 验证

- T0 2536 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796136337417-10-f794bfd6f71a`。
- `validate-wf-design` 100%/100%（输入摘要 4/4）、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单

- 无待决项。

---

# 第 10 轮增量（r10）

## 材料与轮次标识

- 两份报告：`tmp/reviews/wf-review-r10-codex.md`、`wf-review-r10-zcode.md`，快照均为 `8862a359…`，与当前树复算一致。两份首行轮次按派发模板字面写 `r9`（文件名与内容为第 10 次复审，zcode 报告 §9 已注明）；按文件名记为 r10，来源列用 `r10-*`。仓库路径一致，快照一致，按内容采信。

## 逐条

### #32 status 与 Check 对同一谱系任务给出不同的人签摘要

- **复核**：成立。`status` 的 `delivery.content_digest` 与分项摘要取 `check.object_paths`（T 自身交付，谱系任务为空），Check/草稿取 `content_paths`；分项成员判定把谱系路径报成缺失并回退。用 status 转录的正确决定被拒；只改另一路径也会让分项人签失效。
- **改动**：`cli._delivery_facts` 的全任务摘要与 `check._verification_content_digest` 的成员判定改用 `content_paths`；机制稿 §3.5 同批登记。
- **验证**：`test_rework_lineage`（status 摘要与 `object_content_digest` 一致、分项 scope 无缺失）；r10 探针 status/草稿摘要一致、Check 通过、另一路径变化时分项摘要稳定。

### #33 R 的范围外交付会让 T 的 Check 失效

- **复核**：成立。`_rework_lineage` 的 `covered_paths` 取 R 全部归属路径，范围外交付也进 T 的内容域；后续只改该路径，T 的锚点变化、归档前 Check 报 `WF_CHECK_STALE`。
- **改动**：受验路径只取 T 批准触碰面内的 R 交付（`paths.subsumes` 过滤）；机制稿 §6.2 同批登记。
- **验证**：`test_rework_lineage`（`docs/unrelated.md` 不进内容域、变更不影响锚点）；r10 探针复验。

### #34 数值落点通过定义与批准、Check 却退回声明 id

- **复核**：成立。`stored_in.verification_id = 17` 在 `existing_project` 分支不核类型、批准侧 `str()` 转换后通过，Check 只认字符串并回退声明 id → `declared_verification_not_in_plan`。
- **改动**：`runs._verification_problems` 对所有来源核落点 id 必须是非空字符串；`tasks._declaration_landing_map` 只接受字符串（坏值回退声明 id，与 Check 同判据）；批准/Check 对旧快照坏值补实例处置出口。机制稿 §7.2 同批登记。
- **验证**：`test_acceptance_identity`（数值拒绝、字符串通过）；r10 探针数值在定义入口报字段问题，字符串 `"17"` 三处通过。

### #30 / #31（复验闭合）

- 两方复验：r10-zcode 源码级核对 `content_paths` 消费链与落点映射；r10-codex 原探针重跑闭合。无退化。

## 验证

- T0 2539 例 OK（skipped 43，`setsid --wait`）。
- 全量 runner 163 单元（59 套件 / 5 流程 / 99 repro）fail=0、GATE-OK，run `1796137312587-10-45d13aa59d70`。
- `validate-wf-design` 100%/100%（输入摘要 4/4）、`check-doc-refs` 0、`wf-protocol-docs` 0、`validate-skills` 25。

## 人裁清单

- 无待决项。
