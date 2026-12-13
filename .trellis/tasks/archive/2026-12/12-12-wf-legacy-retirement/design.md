# 设计：退役 wf 旧兼容层并修正 R9 采纳缺陷

## 1. 设计基线

- 产品源：`docs/workflows/wf/`；判据：charter/design/mechanism/index/implementation；运行态：`payload/`。
- 当前版本 0.0.66，未正式使用；本任务按“预发布无旧记录”处理，不做旧数据迁移。
- 用户决策：charter T2 改写；旧协议/旧报告不再可读；不需要单写者保护。
- 约束：charter T7.2/T7.3/T7.5；设计稿 §0 维护协议（重写当前语义，不叠补丁）；`wf-delivery-discipline.md` §15/§17/§29/§30/§31；§30 要求已登记原因码保留 retired 说明、不删码表项。

## 2. 总体结构

把当前“对象键 + 旧绑定”“journal + writer 双写”“最小报告 + 旧协议双读”“draft + 直批双通道”收敛为四条单一路径：

| 领域 | 目标单一事实源 | 删除的旧路径 |
|---|---|---|
| 对象 | 显式 `--task`/`--run` → `ctx.key()` 对象键 | `load_binding`、`session-bindings`、`activation`、`instance_id`、`session_key` |
| 维护回执 | `.wf/install/maintenance.jsonl` | `writer.json`、4 类 disposition、`repair --dispose`、前缀匹配 expected |
| 审查 | `wf-review-min-v1`/`wf-main-min-v1` | `wf-review-v1`、旧槽位导入、`slots` 声明、`implementation_clis`、`legacy_unverifiable` |
| 人的决定 | `--draft → --from-draft`（入口填摘要/路径） | `--seen-digest`/`--seen-paths`/`--seen-plan-version`、`--approve`/`--commit-delivery`/`--accept` 直批 |

不新增层级、不新增 skill、不新增门禁；`stop` 位置语义是命令内收敛，不是新机制。

## 3. 对象键与 session 层

### 3.1 契约

- `Context.key()` 只返回 `task:<id>`、`run:<id>` 或 `project`；不再有 provider/identity/activation 合成。
- 新增/保留 `Context.object_ref()`：`{"kind": "task|run", "id": ...}` 或 `None`；`stop`、`runs`、`gates`、`check`、`bind_task_for_write` 用它替代 `load_binding`。
- `session.py` 只保留侧车：`load_runtime/update_runtime/pending_action/stop_request`，键仍是对象键；删除 `session_key`、`check_platforms`、`load_binding`。
- `status` 不再投影 `binding`/`instance_id`；`ready` 删除 `writer_snapshot`；`inspect` 不再扫描 `session-bindings`。
- `repair` 不再恢复 `.wf/session-bindings/`；`scope._is_control_record` 删除该前缀；`wf_release_common.GITIGNORE_MANAGED` 删除该行。
- `WF_IDENTITY_UNRESOLVED` 不再产生；缺对象统一 `WF_USAGE_INVALID`。码表项保留 `retired` 说明（§30）。

### 3.2 为什么不是“再留一个薄绑定”

`load_binding` 现在只是把 `task:<id>` 合成为带 `identity/instance_id/stateless` 的旧形状；消费者只用 `object`。保留它会让文档、巡检、修复继续围绕一个不存在的概念生长。改成 `object_ref()` 是同一信息的直接表达，不改变对象选择语义。

## 4. writer.json 退役与 journal 唯一

### 4.1 数据模型

`maintenance.jsonl` 每行：

```json
{"operation":"install-<uuid>","kind":"install","preview_digest":"...","head_before":"<sha>","changes":[{"path":"...","before":...,"after":{"digest":"..."}}],"receipt_git_state":{"head":"<sha>","tracked_paths":0},"result":"applied_pending_commit","at":"..."}
```

- `operation` 由入口生成；`changes` 的 `after` 是该路径的期望摘要；`receipt_git_state` 记录提交前 HEAD。
- 派生状态只保留 `persisted` / `applied_pending_commit`：`persisted` 由 `maintenance_persisted_probe` 按提交树可达/内容核对给出；否则 `applied_pending_commit`。删除 `disposed`/`pending_check` 的 4 类人工处置状态机。
- `task_receipts(root)` 只读 journal；`expected` 从 `changes[].after` 取；`vendor_dirty` 用当前工作树与 expected 比较。
- `repair` 只处理维护标记、锁、损坏记录；删除 `--dispose`、`_repair_writer`、`dispose_plan/preview`。
- `wf-cli` 的 `repair` help 删除 `--dispose`；README/design/mechanism 同步。

### 4.2 各入口

| 入口 | 变化 |
|---|---|
| `install.py` | 不创建 writer；`_first_install_takeover`/`clear_legacy_writer_state` 删除；维护标记 + journal；预览行去掉 writer |
| `bin/uninstall.py` | 不读 writer state；删除 `writer_observation`/block/idle 回写；维护标记 + journal |
| `bin/repair.py` | 预览不再有 writer；删除 `--dispose` 与 writer 置 idle；保留维护标记/锁/记录修复 |
| `scripts/wf-dev-deploy.py` | 用维护标记 + journal；删除 `wf_writer` 依赖；自检失败用 marker 的 abort 事实，不写 checkpoint |
| `cli.py` | 删除 `writer_snapshot`/`writer()`/`writer_record_facts`/`require_held` 的 writer 部分；`status` 只投影 journal 维护事实 |
| `tasks.py` | `task_receipts` 读 journal；`startup_check` 第②步核对象记录，不核 writer；`owner_ref` 从 `writer` 移到 `actions` |
| `scope.py` | 控制面去掉 `.wf/writer.json`/`.wf/session-bindings/`；保留 `.wf/.runtime/`、`.wf/install/`、`.wf/workflow-runs/` |
| `inspect` | writer 回执改读 journal；删除 `bindings_present` |

### 4.3 风险与取舍

- 旧 writer 的 `maintenance_results` 不再读；wf 未正式使用，不存在需要保留的正式回执。
- 4 类 disposition 删除后，维护变更的“去向”由 Git 提交/回退/任务记录本身表达；不再维护第二套人工状态机。若将来出现“维护后路径被后续工作改动仍需证明”的真实场景，按 T5 缺口重新立项，不预先保留状态机。
- 删 writer 必须与 `task_receipts` 改 journal 同批，否则 `vendor_dirty`/回执会静默为空（这是本次的强制依赖）。

## 5. 审查协议与命令面

### 5.1 最小报告

- 只接受 `protocol=wf-review-min-v1` 与 `wf-main-min-v1`；`PROTOCOL=wf-review-v1`、`REPORT_FIELDS`、非 minimal `report_skeleton` 删除。
- 报告身份仍是 `review-<agent>.md`；`slot` 字段保留为身份键（`slot == agent`），但文档统一叫“报告标识/agent”，不再说“槽位声明”。
- 删除 `excluded-scope` 兼容读、旧 `submitted_scope.diff` 布尔/legacy、字符串 exclusions、`reviewer-id`/`source-cli`、`implementation_clis`、launch `slots: []`、`legacy_unverifiable`、旧 `wf-review-v1` 报告导入。
- `read-scope` 仍必填、仓库相对、不得与本轮 launch 排除面交叠；这是自述边界，不是机器读取证明。
- `assertion_ref`：blocking finding 必填；`finding-refs` 并入 `report_input_problems`，lint/import/decide 共用；最小骨架尾注与 `wf-review` 写明。
- `review-launch` 仍要求 `authorize export`（reviewer 模型调用会离开本机）；不提供“本地审查免签”旁路。

### 5.2 删除的命令/旗标

| 面 | 删除 | 保留 |
|---|---|---|
| 会话/维护 | `enable`、`confirm-executor`、`dep --op` | `status`、`dep add/rm`、install/upgrade/repair/uninstall |
| 审查 | `review-context --full`、`review-import --slot/--report`、旧协议 | `review-context`（最小）、`review-import`（发现式）、`review-decide` |
| 人的决定 | `--seen-digest`/`--seen-paths`/`--seen-plan-version`、`--approve`/`--commit-delivery`/`--accept` | `--decision`、`--draft`、`--from-draft`、`--decision-draft` |
| 其他 | `--strict-form`、legacy knowledge `{action,path}`、`external_pending_unchecked` | `--restore`、`--register-only`、`--preview-digest`、`--envelope`（本任务暂留） |

### 5.3 直批删除后的路径

- `task-approve`：`--draft --out` 生成含 `object_digest`/`artifacts`/complexity/TDD 的骨架 → 人填 reason/quote → `--from-draft --quote --source`；或手写 `--decision`（高级路径，入口仍核对）。
- `archive`：`--draft --out` 生成 finish/commit 条目 → `--from-draft`；`--decision` 保留给多条目组合。
- `task-check`：`--decision-draft`/`--decision` 提交人工验收；无验证项的验收项不再有 `--accept` 直批。
- 这样“绑定语义”仍是机制（入口绑内容），但“转录摘要/路径”不再是人/AI 的职责。

## 6. R9 采纳修正

记录形状：

```json
{"round":1,"passed_check_id":"...","passed_anchor":"sha256:...","check_id":"...","anchor":"sha256:...","finding_ids":["f1"],"basis":"...","by":"ai","at":"..."}
```

- `task-check` 只在 `check.result == "pass"` 时写；失败不写、不消耗额度。
- `_post_pass_adoption` 匹配：`round` 相同、`passed_anchor == result.anchor.check_anchor`、`anchor == current check.anchor.check_anchor`、`at` 晚于 `decided_at`；不再要求 `check_id == current`。
- `review_binding`：命中采纳后设置 `adopted=True`，继续执行报告摘要核对与“最新已发起轮”检查；最后 `binding = same_content or adopted`。不 early return。
- 同一轮可重记录/合并（同一锚点）；不再“每轮只一条”硬拒。
- 回归：新轮已发起、报告被替换、首次 Check 失败、同内容复检。

## 7. 用法码、`assertion_ref`、知识草稿

- `WF_USAGE_INVALID`：`review-*` 缺 `--task`、未知子命令、`--key` 缺值、`tdd` 非布尔、`run create` 缺 `--creation`、非法枚举。
- `WF_IDENTITY_UNRESOLVED`：删除产生点；码表保留 retired。`WF_NOT_ENABLED`/`WF_ACTION_PENDING` 保留 retired，不删码表项（§30）。
- `report_input_problems` 增加 blocking `assertion_ref` 检查；`lint_report` 复用，不再另写一套。
- `knowledge_changes_problems` 只接受 `operation`；`--changes-draft` 骨架改为 `operation/old_paths/new_paths/reason`；`knowledge_changes_from_activity` 已是该形状。

## 8. `stop` 语义与术语

- `stop_work` 不再把 `decisions[0]` 特殊化为“提交子集”，也不把后续 `keep` 当唯一保留组；每条按 `choice` 解释：
  - `commit`：该条 `subject` 是提交授权路径；
  - `keep`：该条 `subject` 是保留路径；
  - `reverse`/`transfer`：整任务去向，不接受 keep 组；
  - 重叠（commit∩keep）仍拒；`subject` 仍是字面路径。
- `cmd_stop --draft` 预填不再写“第一条/后续”说明；每条只写自身 choice/subject。
- 术语：文档/技能/help 的“写权/绑定/槽位未到/旧五轴可读/旧绑定只读”改为当前语义；“候选唯一性”改“执行候选事实（多候选合法）”；报告身份叫“报告标识/agent”。字段 `slot`/`session_key` 本任务不改名，只改文档口径，避免测试大迁移。

## 9. 兼容与迁移

- 旧 `writer.json`/`session-bindings`/旧报告：保留原文件不删、不读；`status` 只报告“运行态残留/不可读证据”事实。用户已接受旧报告不再可读。
- `.gitignore` 托管段：删除 `/.wf/writer.json`、`/.wf/session-bindings/`；旧项目升级会因托管段与清单不一致而 conflict。本任务不做通用迁移；发布说明要求重装或人工按清单替换托管段（wf 未正式使用，唯一 dogfood 项目手工处理）。
- `wf-framework-implementation.md`：按 `wf-delivery-discipline.md` §30 的“历史契约节状态横幅”处理，明确不再对应当前机制；不把旧签名当可执行指引。当前判据只认设计稿/机制稿/`wf help`/流程文档。
- `wf-delivery-discipline.md` §29/§31 中“旧报告带 retired 字段仍可导入”“writer.maintenance_acquire 不是死代码”需按本次决策更新：旧协议明确拒绝；dev-deploy 改 journal 后 writer 辅助删除。spec 更新在 Phase 3 同批完成。
- 码表：不删已登记 retired 码（§30）；只更新过时 exit 文案，避免 AI 按“写权/交接”找不存在的动作。

## 10. 验证与回滚

- T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`
- T1：`bash scripts/tests/wf_runtime/full/run_all.sh --list --changed` 看建议；`WF_TAGS=review bash .../run_all.sh`；必要时 `WF_SUITES="r68_tests r70_tests"`。
- T2：`bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green`；`build-wf-release.py --verify-token-parity`；`validate-wf-design.py`；`validate-wf-docs.py`；`check-doc-refs.py`；`validate-skills.sh`。
- `build-wf-release.py --verify` 只在人同意重建发行树/版本后作为发行门禁；源树改动未重建发行树时，`--verify` 的差异是预期事实，不作为本次失败，也不手工改发行树。
- 行为测试：安装无 writer；status 无 writer；journal 回执/vendor_dirty；R13 拒绝矩阵；R9 四例；assertion_ref 三入口一致；用法码；knowledge draft；stop 混合收件。
- 回滚：按批次保留 diff；任何批次失败先回退该批，不跨批堆补丁；不删用户工作；不 `git reset --hard`/`checkout --` 丢弃未提交工作。最终提交由人授权后单独执行。

## 11. 设计取舍

- **一个任务而不是父子任务**：writer→journal、session→object key、docs/index/checker 是同一条事实链，拆开会产生“writer 删了 journal 没接上”“charter 改了 design 没改”的中间破态；用 implement.md 的批次和回滚点控制风险。
- **不新增 vendor 硬门禁**：dogfood 的“任务内改框架”已由 `paths` 的框架资产拒绝 + touch_paths 守卫覆盖；再加 archive 门禁属新控制，缺 T4 依据。保留 `vendor_dirty` 事实与 `wf-continue` 指引。
- **不删 review export 授权**：reviewer 是 AI CLI，材料会进入模型服务，属离开本机的外发；K6 授权是真实控制。
- **不删 `--preview-digest`**：apply 重算只证“预览未变”，不证“人看过”；它是唯一人确认信道。
- **不删 `--restore`/未知字段容忍/缺键合并/persist_pending**：这些是当前恢复/健壮性，不是旧版本兼容。
