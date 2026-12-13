# 退役 wf 旧兼容层并修正 R9 采纳缺陷

## Goal

在 wf 尚未正式使用的前提下，删除只为旧版本/旧协议/旧记录存在的 writer、session 身份、审查协议与命令兼容面；修正当前已确认的 R9 采纳、错误码、`assertion_ref` 与知识草稿缺陷；同批把 charter/设计稿/机制稿/索引/机检/流程文档/技能/测试收敛到当前语义。

目标不是新增能力，而是把“当前代码只应有一条路径”落实：对象由显式 `--task`/`--run` 给出，维护回执只读 journal，审查只读最小报告，人的决定经 draft/决定文件绑定（入口填摘要/路径，不再直批），机制只核可计算事实。

## Background（已核实）

- wf 当前版本 0.0.66，`docs/workflows/wf/README.md` 声明尚未正式使用；没有需要保留的正式旧记录。
- 2026-11-08 traffic_monitor dogfood 已证明：旧绑定/写权/代次/信封、旧审查槽位与两轮上限会把真实开发拖进“换会话/改框架/补协议”的返工；多数问题已在 12-04/12-11/12-12 收敛，但旧读取面与旧命令面仍大面积存活。
- 阶段 A 审查（2026-12-12）确认：`writer.json` 状态机、`session-bindings` 巡检/修复、`enable`/`confirm-executor`/`dep --op`/`review-context --full`/`review-import --slot/--report`、`accepted/amended`、`external_pending_unchecked`、旧知识形状、旧审查协议/`slots`/`implementation_clis`/`legacy_unverifiable` 等仍是活路径或活文档。
- 已确认的当前缺陷（P1）：
  1. `gates.review_binding` 命中 `post_pass_adoption` 后 early return，绕过报告摘要与“最新已发起轮”核对；`task-check` 在 Check 失败时也写采纳并消耗“每轮一次”；采纳只绑 `check_id`，同内容复检会失效。
  2. 缺 `writer.json` 时 `tasks.startup_check` 把 `{}` 当不可解析记录，`status` 误报 `records: blocked`；`task_receipts` 在 writer 缺失时直接返回空，不读 journal。
  3. `assertion_ref` 只在 `lint_report` 强制，import/decide 走 `report_input_problems` 不核；最小报告骨架与 `wf-review` 又只写五个 finding 字段。
  4. 用法错误大量报 `WF_PATH_INVALID`（review 缺 `--task`、未知子命令、缺参数值、`tdd` 非布尔、`run create` 缺 `--creation`）；`WF_IDENTITY_UNRESOLVED` 标 retired 却仍产生。
  5. `task-knowledge --changes-draft` 仍产出 legacy `{action,path}`，与受形状 `{operation,old_paths,new_paths}` 不一致。
- 用户已确认的两项决策：
  - charter T2 按 T7.3 改写为：对象由显式 `--task`/`--run` 指定，跨会话接续由任务记录承载；不设持久会话绑定、会话身份或项目写入权记录。
  - 旧审查协议/旧报告接受“不再可读”：`wf-review-v1`、旧槽位导入、旧 writer/session-bindings 记录只作历史文件，不再被新代码解析。

## Requirements

### R1 charter 与当前真值同批

- 按 T7.3 改写 charter T2 归类句；保留四个目标、边界、T4 不可削减项不变；按 T7.5 交未参与修订的会话复审。
- 同批重写设计稿 §1.1/§1.3/§2.1/§4.4/§5.3/§5.4/§5.5/§5.6/§8.1/§8.2 中 writer/绑定/旧协议段落；机制稿 §0.1 输入摘要、§1.3 debug 残留句、§1.4/§5.2/§5.4/§5.5/§10、§13 历史章；索引对应消费点。
- `wf-framework-implementation.md` 的旧 writer/acquire/bind/slots 段落按“历史文档”标注并移出当前判据来源，或以当前语义重写；不得只用横幅盖住旧正文。
- `validate-wf-design.py`、`validate-wf-docs.py` 的退役词/消费点/摘要检查同批更新。

### R2 对象键与 session 层退役

- 删除 `session.load_binding`、`session_key`、`check_platforms`、`activation` 合成分支；`Context.session()`/`key()` 收敛为对象键（`task:<id>`/`run:<id>`/`project`）。
- 删除 `.wf/session-bindings/` 的读取、巡检、修复、控制面与 gitignore 行；`inspect` 不再报 `bindings_present`；`status` 不再回显 `binding.instance_id`。
- `stop`、`runs.*`、`gates`、`check`、`tasks.bind_task_for_write` 改用 `object_ref`，不再用合成 binding。
- `session.py` 仅保留对象键侧车（`pending_action`/`stop_request`），不承载宿主身份。

### R3 writer.json 退役，journal 唯一

- 安装不再创建 `.wf/writer.json`；install/upgrade/repair/uninstall/dev-deploy 不读不写该文件；gitignore 托管段删除该行。
- `maintenance.jsonl` 为唯一维护回执；`task_receipts` 只读 journal；`vendor_dirty` 的期望摘要从 `changes[].after` 派生；不再有 `receipt_expected_digests` 的 operation 前缀匹配。
- 删除 4 类处置状态机（commit/reverse/transfer/uninstall）、`repair --dispose` 与 `writer.require_supported`/`initial_record`/`maintenance_acquire`/`release`/`bump`；`owner_ref` 移到 `actions`。
- `status` 启动第②步不再核 writer；缺 writer 只作历史事实；无对象时可 skipped。

### R4 旧命令/旧协议/直批通道

- 删除 `enable`、`confirm-executor`、`dep --op`、`review-context --full`、`review-import --slot/--report`、`accepted/amended` 映射、`external_pending_unchecked`、legacy knowledge `{action,path}`。
- 审查只接受最小协议（`wf-review-min-v1`/`wf-main-min-v1`）；删除 `wf-review-v1` 旧报告、旧三槽导入、`slots` 声明、`implementation_clis`、`legacy_unverifiable`、旧 diff/exclusions 形状、正文 `reviewer-id`/`source-cli`。
- 删除直接 `--seen-digest`/`--seen-paths`/`--seen-plan-version` 及 `task-approve --approve`、`archive --commit-delivery`、`task-check --accept` 直批入口；保留 `--decision`、`--draft`、`--from-draft`/`--decision-draft`，由入口生成并核对摘要/路径。
- 删除 `--strict-form`；默认 tolerant 不变。
- `task-knowledge --changes-draft` 改为 `{operation,old_paths,new_paths,reason}`；`--changes` 只接受该形状。
- 用法错误统一 `WF_USAGE_INVALID`；`WF_IDENTITY_UNRESOLVED` 不再产生，码表保留 retired 说明；已登记 retired 码不删除（按 `wf-delivery-discipline.md` §30），只更新过时 exit 文案。

### R5 R9 采纳修正

- 采纳记录只在 `check.result == "pass"` 时写；记录 `round`、`passed_check_id`、`passed_anchor`、`check_id`、`anchor`、`finding_ids`、`basis`、`by`、`at`。
- `review_binding` 不再 early return；采纳只是“继续成立”的一个条件，之后仍核报告摘要与最新已发起轮。
- 采纳按锚点/轮次/时间匹配，不仅按 `check_id`；同内容重跑 Check 保持绑定；同一轮可重记录/合并（不再“每轮一次”硬拒）。
- 覆盖四条回归：采纳后新开轮、报告被替换、首次 Check 失败、同内容复检。

### R6 assertion_ref 与用法码一致

- `finding-refs` 检查并入共享 `report_input_problems`，lint/import/decide 同判据；最小报告骨架与 `wf-review` 写清 blocking 必填 `assertion_ref`。
- 修正 `cli.py`/`tasks.py`/`runs.py` 中把用法错误报成 `WF_PATH_INVALID` 的路径；`review-*` 缺 `--task`、未知子命令、缺参数值、非法枚举统一 `WF_USAGE_INVALID`。
- `WF_IDENTITY_UNRESOLVED` 不再由入口产生；码表保留并标 retired。

### R7 `stop` 语义与术语收敛

- `stop` 决定取消“第一条 commit 的 subject 是提交子集、后续 keep 是保留子集”的位置语义：每条只按自身 `choice` + `subject` 解释；`commit` 是提交授权，`keep` 是保留子集，`reverse`/`transfer` 不与 keep 组混用；重叠仍拒。
- `--draft` 预填不再依赖位置含义；文档与 `wf help stop` 同步。
- 文档/技能/help 中“写权/绑定/槽位未到/旧五轴可读/旧绑定只读”改为当前语义；“候选唯一性”改为“执行候选事实（多候选合法）”；报告身份统一叫“报告标识/agent”；`task-check` help 按模式分组（不改机制）。

### R8 证据、测试与收尾

- 更新受影响的 `scripts/tests/wf_runtime/**`、`full/**` 套件与 `candidate-audit.json`；新增 R2/R3/R5/R6/R7 回归。
- T0/T1/T2、`validate-wf-design.py`、`validate-wf-docs.py`、`scripts/check-doc-refs.py`、`validate-skills.sh` 通过；`build-wf-release.py --verify-token-parity` 通过。
- `build-wf-release.py --verify` 只在人同意重建发行树/版本后作为发行门禁；未同意时记录“源树领先发行树”的预期差异，不伪造通过。
- 不 bump 版本、不提交、不推送；提交收尾只在人明确同意后执行。

## Acceptance Criteria

- **AC1 旧面清零**：`docs/workflows/wf/payload/**` 与当前 `docs/workflows/wf/skills/**`、`docs/workflows/wf/payload/workflows/**` 不再出现 R4 列出的命令/旗标/字段/旧协议分支；历史分析、归档任务与 `analysis/**` 可保留，但不得被当前入口读取。
- **AC2 writer 退役**：全新安装后不存在 `.wf/writer.json`；删除该文件后 `status` 不报 `records: blocked`；维护回执与 `vendor_dirty` 从 journal 派生；`repair --dispose` 与 4 类处置状态机不存在。
- **AC3 对象键**：所有写命令仍需显式 `--task`/`--run`；不存在 `.wf/session-bindings` 读取/巡检/修复；`status` 不投影 `instance_id`；实例 `write_scope` 门禁不变。
- **AC4 旧协议拒绝**：旧 `wf-review-v1` 报告、旧槽位导入、旧 `accepted/amended`、legacy knowledge 形状均被明确拒绝（不是静默忽略）；`review-context --full`/`--slot`/`--report` 不再接受。
- **AC5 直批清零**：`--seen-digest`/`--seen-paths`/`--seen-plan-version` 及 `--approve`/`--commit-delivery`/`--accept` 不再存在；draft/from-draft 路径能完成批准、验收、归档，且摘要/路径由入口填。
- **AC6 R9**：四条回归全绿；采纳后新开轮不能绑定旧 pass；报告被替换不能绑定；失败 Check 不消耗采纳；同内容复检仍绑定。
- **AC7 assertion_ref**：lint/import/decide 对“blocking 缺 assertion_ref”给同一结论；最小报告骨架与 skill 写明该字段。
- **AC8 用法码**：R6 列出的入口全部返回 `WF_USAGE_INVALID`；`WF_IDENTITY_UNRESOLVED` 无产生点且码表标 retired。
- **AC9 知识草稿**：`--changes-draft` 产出 `operation/old_paths/new_paths`，原样提交被接受。
- **AC10 文档/机检**：charter/design/mechanism/index/implementation/流程/技能/help 同批一致；`validate-wf-design.py`、`validate-wf-docs.py`、`check-doc-refs.py`、`validate-skills.sh` 全绿。
- **AC11 测试/构建**：T0/T1/T2 通过；`build-wf-release.py --verify-token-parity` 通过；`--verify` 仅在人工同意重建发行树后作为发行门禁；套件断言与机制同批改写，未靠放宽断言换绿。
- **AC12 收尾边界**：未 bump 版本、未提交、未推送；最终 diff 经人审后才进入提交阶段。

## Out of Scope

- 不新增 wf 能力、门禁、层级、skill 或单写者保护；不改 charter 四目标、边界、T4 不可削减项。
- 不改 Trellis 互斥/迁移、实例子系统、bootstrap 门禁、`workspace_exclusions` 语义、审查独立性 advisory、外发授权（reviewer 模型调用仍是离开本机的外发，保留 `authorize export`）。
- 不改 `--preview-digest` 人确认信道；不改检查锚点的 baseline/config 参与范围。
- 不重命名 `slot` 字段、`session_key` 字段；不改 `--out` 三态路径规则；不删 `complexity_hints`/`--envelope`；不改 Check 锁内扫描范围；不处理 release 清理 vs 恢复边界。上述列入后续观察/独立任务。
- 不做目标项目数据迁移；dogfood 项目的旧 writer/session-bindings/旧报告按“不再可读”处理，需在发布说明写清。
- 不 bump `README` 目标版本、不生成发行树、不提交/推送（除非人另行同意）。

## Deferred / Follow-up（不在本任务验收）

- `--out` 路径统一为 cwd + 默认 drafts；`complexity_hints` 五键；`--envelope` 删除；`workspace_exclusions` 的 owner/release 简化；Check 锁内只读扫描移出；release 保留数与独立恢复边界；`session_key`/`slot` 字段重命名；`severity` 别名归一化。每项在完成后登记去向，不假装已解决。

## Open Questions

无阻塞问题。已确认的决策：charter T2 措辞、旧协议/旧报告不再可读、单写者不需要。`stop` 语义与 R8 套件改写属本任务已定范围。
