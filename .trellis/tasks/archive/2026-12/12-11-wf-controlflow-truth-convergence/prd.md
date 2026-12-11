# wf 控制流真值收敛与减法（§1.1 / 审查 / 机制清理）

## Goal

让 wf 的**规范文本与实现事实一致**，并收掉没有消费点的机制与重复断言：AI 按文档执行时不再遇到"文档说有、实现没有"或"机制在替人做语义判断"的步骤；多会话并行时不再因为提醒类配置或验证环境清理而白跑；复杂任务的默认审查路径不再必然掉进人签缺口。技术方案见 [design.md](./design.md)，执行顺序见 [implement.md](./implement.md)。

## Background（已核实的当前事实）

证据基线：`docs/workflows/wf/`（0.0.63 源树）、`payload/lib/wflib` 关键模块、dogfood 四份会话导出（`/tmp/traffic_monitor_1..4.md`）、`analysis/round-history.md`。11-08 的 reviewer 侧日志与报告已不存在（`/home/xzc/.zcode/cli/log/zcode-2026-11-08.jsonl` 缺失，`/tmp/wf-review/...` 与目标项目任务目录已清理），reviewer 侧结论只作二手证据，已在阶段 A 报告中标注。

| # | 事实 | 证据 |
|---|---|---|
| 1 | 机制稿仍写"完整读取侧车/换会话必须重读" | `wf-framework-mechanism.md:1044`、`:1058`、`:1068`；反证：`wf-framework-design.md:580`、`payload/workflows/task-flow.md:36`、`tasks.py:1450` |
| 2 | 验证子进程清空所有 `WF_*`，wf 自身只注入 3 个名字 | `check.py:1150`；`bin/wf.py:418,438-480` |
| 3 | Check 锚点只排除 4 个配置键；`split/merge/review_*_hint` 与巡检/回收键只产提示 | `check.py:417-437`；`tasks.py:4392-4401,11683-11740` |
| 4 | `implement.md` 正文入批准摘要，进度勾选除外；无"进展写哪里"的指引 | `tasks.py:1057-1073`；`gates.py:646-651`；design:285 |
| 5 | 速查页要求规划前手动跑通验证命令，与 consume-at-check 冲突 | `payload/workflows/quick-reference.md:33`；`check.py:576,2682-2684` |
| 6 | 最小报告/最小复核缺 `axes` 时补成 `uncovered`，缺口要人签；skill 却说只填 verdict 也合法 | `review.py:96-101,1379-1386,6219-6232`；`skills/wf-review-action/SKILL.md` 步骤 2 |
| 7 | 报告 `excluded-scope` 必须覆盖敏感面，否则导入硬拒 | `review.py:438,643,4733-4757,4444-4456` |
| 8 | 材料身份 drift 在 import/decide 双向阻断 | `review.py:4466-4475,5718-5726,4996-5006` |
| 9 | 死代码/无消费点：writer 维护函数、lock 探活 API、`debug_repeat_triggers`、`paths_digest` 重复、`UnknownDomain` 未捕获 | `writer.py:28-140`；`gates.py:200-202`；`fingerprint.py:46-59`；`decisions.py:57-65` |
| 10 | 维护令牌经 stdout 输出；机制稿写 128 位 nonce，实现是 8 位短指纹 | `wf-framework-mechanism.md:932`；`install.py:1949,2623`；`repair.py:619` |
| 11 | 验证设施缺失时归档 `next` 只给"补设施/重新归档" | `tasks.py:9273-9277` |
| 12 | §1.1 混装运行时指引、人签清单、机制作者判据与维护协议 | `wf-framework-design.md:30-129`（主动触发约 242 汉字） |
| 13 | 索引表含已退役语义的消费列（侧车/换会话/绑定/槽位） | `wf-framework-design.index.md:18,55,86,107,148` |
| 14 | `control.*` 段落标题写成 "required 步骤" | `payload/workflows/review-flow.md:16`；`instance-flow.md:12`；design:265 |

## Requirements

### R1 机制稿 §11.2 真值（F1）
把 `task.spec-loaded` 的证据列、P 说明与后续段落改写为当前语义：策展条目 + 内容哈希可解析；机制不证明"读过"；不存在读取侧车；换会话不构成重读的机器事件。同步 §0.1 输入摘要。

### R2 验证子进程环境（F2）
验证/开工验证只移除 wf 自己注入的环境变量，保留项目自己的 `WF_*` 变量。删除面不得大于注入面。

### R3 Check 锚点配置键（F3）
只影响提示、节奏、回收观察的配置键移出锚点；`verification_timeout_seconds` 仍参与（它改变验证结论）。设计稿与机制稿同批写明排除类与理由。

### R4 执行期进展落点（F4）
明确"进展/偏差写任务记录（judgments/progress）或只勾选 `implement.md` 的复选框；改正文等于改批准快照"。设计稿补一句契约，`wf-continue` 补收敛动作。

### R5 速查验证命令指引（F5）
速查页改为"规划期核 argv/cwd 形态与依赖归属；就绪在消费时点核"，删除"必须先手动跑通/否则只能重批或扩面"的表述。

### R6 最小审查缺口（F6）
最小报告与最小复核的文档不得再暗示"只填 verdict 也合法"；判定侧缺口出口必须点名两条路（主会话补轴 / 人签缺口）；骨架与 facts 让缺口后果在填写时可见。判定门禁本身不放宽。

### R7 报告排除面字段（F7）
报告不再要求 `excluded-scope`；本轮排除面由 launch/导入记录承载。`read-scope` 仍必须有、必须仓库相对、不得与本轮排除面交叠。旧报告带该字段仍可导入（忽略）。

### R8 材料身份 drift（F8）
材料物化后被改动只作事实（`materials_drift`/`materials_stale`），不再阻断 import/decide；锚点新鲜度仍是硬门禁。保留材料身份记录供审计。

### R9 死代码与无消费点（F9）
删除零消费者函数与重复实现；`write_mark`、`original_digest`、`attestation_digest` 等字段按逐符号复核结果处置：参与核对/绑定的保留（`write_mark` 进 K9 写链、`original_digest` 作外发确认回退标签、`waiver.attestation_digest` 是豁免硬条件），只记录不复验的（排除声明 `attestation_digest`）标注为审计事实。删除前逐符号全仓 grep，产品路径（含 `scripts/`）零命中才删；`lock.stat_*` 与 `writer.*` 经复核为活实现/开发工具消费者，**不删**。

### R10 维护预览确认（F10）
维护应用接受显式 `--preview-digest` 绑定预览；交互输入保留给人。三份自含脚本与令牌一致性校验同批更新，文档口径与实现一致。

### R11 验证未就绪出口（F11）
`WF_VERIFICATION_UNREADY`（归档/开工/Check）的 `next`/`exits` 并列三条出口：补设施、回 Plan 收窄验收（人签）、暂停或异常归档。

### R12 §1.1 重构（F12）
§1.1 只保留运行时 AI 指引；机制作者判据移到 §0.1，人签清单与例外表移到 §4.6；修正所有指向"本地 spec 契约/分支边界/双轴例外/人签清单"的旧指针。

### R13 控制步骤标题与重复断言（F13/F14）
`review-flow`/`instance-flow` 的控制步骤标题改为"控制步骤（不进 gate）"；"报告是辅助输入""独立性只进 advisory""写命令带 `--task`""fail 后重跑 Check 再开新轮"四项各保留一个完整论述位，其余压成一句 + 指针。

### R14 准备记录（B5）
删除 `definition prepare` 的准备记录与 `--end`；定义校验只走 `definition validate`。遗留 `.wf/preparations/` 目录只读忽略、不写、不作为门禁。

### R15 索引与机检同步（D15）
修正索引中已退役语义的消费列；`validate-wf-design.py` 增加：§11.2 退役句断言、§1.1 不再拥有人签清单且含 §4.6 指针、索引禁用词断言；新增/迁移定义行按闸门登记。机检输出必须自报新增检查。

## Acceptance Criteria

- [ ] AC1（R1/R12/R15）`python3 scripts/validate-wf-design.py` 退出 0，定义/消费命中率 ≥90%，输出列出新增检查项；机制稿 §11.2 不再出现"完整读取侧车""换会话或哈希变化必须重读""侧车缺失则重读"。
- [ ] AC2（R12/R15）`wf-framework-design.md` 中"需要人签的封闭清单"只出现在 §4.6；§1.1 含指向 §4.6 的指针；"判据句"定义只在 §0.1；所有"本地 spec 契约/分支边界"指针指向 §1.6。
- [ ] AC3（R15）索引表不再出现 `（换会话重读）`、`（当前会话重读）`、`（侧车）`、`（bind）`、`槽位声明` 等退役消费短语；新增定义行六列完整、核对状态合法。
- [ ] AC4（R2）单测证明验证子进程能看到 `WF_TEST_MODE`，看不到 `WF_PROJECT_ROOT`/`WF_BOOTSTRAP`/`WF_PROJECT`；开工验证同口径。
- [ ] AC5（R3）单测证明改 `split_line_hint`/`inspection_every_tasks` 不改变 `config_digest`；改 `verification_timeout_seconds` 仍改变锚点；未知键仍参与。
- [ ] AC6（R4/R5）`wf-continue` 与 `quick-reference` 含新的收敛句；文档中不再有"必须先手动跑通验证命令，否则只能重批/扩面"的表述；`validate-wf-docs.py` 通过。
- [ ] AC7（R6）夹具：最小报告 + 最小复核都不写 axes → `review-decide` 返回 `WF_SEMANTIC_DECISION` 且 facts 列出五轴缺口与两条出口；主会话复核写满 axes 后同一轮可判 pass。
- [ ] AC8（R7）夹具：不带 `excluded-scope` 的最小报告可导入；`read-scope` 命中本轮 exclusions 仍被拒；带旧字段的报告仍可导入。
- [ ] AC9（R8）夹具：材料 manifest 漂移后 import/decide 不被拒，facts 报 `materials_drift`；换 Check 锚点的报告仍被拒。
- [ ] AC10（R10）install/repair/uninstall 三份脚本都能用 `--preview-digest` 应用同一预览；令牌一致性校验通过；机制稿/维护流程不再写"128 位 nonce/安装也要令牌"的矛盾口径。
- [ ] AC11（R11）归档时验证程序缺失的返回 facts/next 同时列出补设施、收窄（人签）、暂停/异常归档三条出口。
- [ ] AC12（R14）`wf help definition` 不再有 `prepare`/`--end`；`definition validate` 可完成静态校验；`.wf/preparations/` 不再被写入；旧目录存在时不影响任何门禁。
- [ ] AC13（R9）被删符号（`debug_repeat_triggers`、`touch_paths_digest`）产品路径零命中（`grep -rn '<symbol>' docs/workflows/wf/payload scripts | grep -v '/tests/'`）；`lock.stat_*`/`writer.*` 保留且复核证据留档；`write_mark`/`original_digest`/`waiver.attestation_digest` 的判定角色不变；相关单测更新后全绿。
- [ ] AC14（全量）`scripts/tests/wf_runtime`、`scripts/tests/wf_review`、`scripts/tests/wf_protocol` 相关套件通过；`git status` 只含本任务规划/实现路径；`docs/workflows/wf-release/` 与版本号未改；未提交、未推送。

## Out of Scope

- **不改 charter 正文**（只允许因指针迁移而改引用；charter 条目与边界裁决不动）。
- **不改 Trellis 硬阻断**（2026-12-10 人裁）；**不删 `.wf-lock`**（记录原子性，非单写者）；**不收窄 K6 五类确认**；**不动实例子系统**（2026-12-10 人裁非删除候选）。
- **不改 `verification_timeout_seconds` 的判定语义**；**不改提交授权/`--quote`/`--seen-digest` 的逐次口径**。
- **不新增 skill/层级/命令族**；不新增人签点。
- **不重建发行树、不改版本号、不打 tag、不发布**；**不提交、不推送**（提交需另行同意）。
- 不在目标项目重跑 dogfood；不在本任务内修 `.trellis/` 或平台集成文件。

## Open Questions

无。阶段 A 的 F1–F14 与两个审查 agent 的裁定已把范围收敛为 R1–R15；技术上仍需拍板的三处（R7 是否保留字段、R8 drift 降级强度、R14 删除方式）已在 [design.md](./design.md)「Key Decisions」写明推荐与取舍，随本规划一起请你审。
