# 设计：wf 控制流收敛

> 上位判据：`docs/workflows/wf-framework-charter.md`（要不要做、边界、何时停）与
> `docs/workflows/wf-framework-design.md`（怎么做、如何验收）。本文件只写本任务的
> 技术设计与证据链，不复制产品规则。

## 1. 证据链与逐条裁定

### 1.1 版本断层（决定一切的前提）

| 事实 | 来源 |
|---|---|
| dogfood 实测 `0.0.7`，安装于 2026-11-25 | `traffic_monitor/.wf/install/installation.json` |
| 四个 dogfood 会话发生在 2026-11-08 | `~/.codex/sessions/2026/11/08/rollout-2026-11-08T{16-12-24,17-00-01,17-10-22,17-16-56}*.jsonl`（705+168+68+1969 行） |
| 当前目标版本 `0.0.39`（2026-12-05） | `docs/workflows/wf/README.md` §「目标版本」 |

**推论**：dogfood 的每条指控都必须先在 0.0.39 上复核。下表是复核结果。

### 1.2 dogfood 指控复核

| # | dogfood 现象 | 会话证据 | 0.0.39 状态 | 处置 |
|---|---|---|---|---|
| S1 | `task-approve` 被 `WF_GENERATION_STALE` 拒，须手抄代次 | 会话1 助手原话"请求未携带当前代次；当前代次是入口返回的 3" | **已修**（代次退役，`cli.py` 不读 `inputs.generation`） | 无 |
| S2 | 用户说"不要改 `.wf/`" → wf 无法启用 → 任务在框架外完成 | 会话2 全程 | 指引已修（`wf-start`「启用无法建立时」三出口） | 无 |
| S3 | 新会话仍绑已归档任务，`task-new` 返回旧任务重试结果 | 会话3、会话4 开头各烧一轮 | **代码已修**（`tasks.py:2364-2368` `_bound_paused` 含 `archived`；`cli.py:384` 终态不算在途）；**skill 未修** | R5/G1 |
| S4 | 用户被迫自己改框架才能继续（新增 3 个 review 命令） | 会话4 逐轮原文 | **代码禁止且无替代出口** → 硬死锁 | R6 |
| S5 | 审查报告格式 4 连拒（状态行位置→轴格式→excluded-scope→摘要锁） | 会话4 第1轮 | 已修（骨架内嵌契约 + `wf lint report` + 400 字符窗口） | 无 |
| S6 | 两 reviewer 五轴全 pass，却被 6 条 `scope-exceptions` 判 fail | 会话4 第2轮 | **已修**（`review.py:4695-4698` 缺口只认 `axes: uncovered`） | 无 |
| S7 | `task-rework` 返回 `WF_CAPABILITY_UNAVAILABLE`，任务死锁 | 会话4 | **已修**（0.0.39 已实现 `cmd_task_rework`） | 无 |
| S8 | `.unipi/`、`.gitignore` 被归为"其他任务改动"挡住 Check | 会话4 两轮 | 已修（无关外来进 `c` 桶 = `ignored_foreign`，不阻断） | 无 |
| S9 | 归档决定缺 `object_digest`，须读源码才知补什么 | 会话1 | 已修（`--draft` 预填） | 无 |

**结论**：dogfood 的 9 条中 7 条已修；未修的 2 条是 S3（指引落后）与 S4（无出口）。二者都在本任务范围。

### 1.3 两轮独立审查结论的逐条裁定

| 主张 | 裁定 | 决定性证据 |
|---|---|---|
| 通配符触碰面把他人新文件纳入交付 | **部分成立，结论过时** | `scope.py:869-875` 命中即进 `e` 桶，但真正的问题不是归属，而是 `preexisting_in_scope` 被 `--draft` 默认排除、又被 `WF_WIP_UNRESOLVED` 阻断（`tasks.py:7750`），形成"既不算交付又挡住归档"的死角。**本轮不改**：`--include-preexisting` 已是显式出口，且 §8.2 有验收行；改动会动已批准契约，收益不抵风险 → 记入 §8.3 候选 |
| `writer.json` 状态机应整体去除 | **成立** | R1；`writer.py:117` 仍 `state != idle → raise`；`run create` 无守卫覆盖（`runs.py:2127-2132`） |
| `instance-flow` 写权叙述漂移 | **成立** | R3/B5 |
| `maintenance` "核无人正在执行"无可执行语义 | **部分成立** | 该叙述仍有意义（升级要避开脏工作区），但判据应是 Git 事实而非 writer 记录 → 随 R1 同批改写为"核工作区差异 + 锁"，不删该段 |
| `.wf-lock` 永不删除应简化 | **不同意直接删** | 删除会制造文档化的双锁窗口（设计稿 §4.4）。可简化的是"永久 ignore 行 + 三步人工清理"的**叙述**，不是安全属性 → 本轮只压缩叙述，**不删锁**（记 §8.3 候选） |
| 执行器六元组确认记录过度设计 | **成立，且性质更糟：悬空** | R3/B1：全仓无写者 |
| 会话身份机制投入过大 | **部分不同意** | `host_establish`/`inflight_reuse` 是 S3 的直接修复。可压缩的只有"在途期内 /clear 不可区分"这类**永远兑现不了的承诺声明** → 本轮只删该声明句，不动解析次序（§16 明确"不得改写"） |
| 双轴"先写后跑"应机械化 | **不同意** | 机械版只能是"notes mtime < check 完成时间"，可被 `touch` 绕过 → 违反 §1.1「强度如实声明」。`--prepare`/`--finalize` 已把"跑"与"写"分开。改为删掉"按这个预算排期"的仪式化措辞，保留纪律 |
| 已到位不应加码（复用既有码、复杂度分级、知识默认、Trellis 只读核对） | **同意** | `--form-tolerant` 已把 sources/finding_refs/reliance 降为 warning |
| 源码树 `__pycache__` 被提交 | **不成立（事实错误）** | `git ls-files docs/workflows/wf \| grep -c pycache` = **0**；`.gitignore:12-13` 已覆盖；`build-wf-release.py:216,221` 已排除 |
| reviewer 身份用文件名违反护栏① | **不成立** | 设计稿 §1.1 明文：自报字段"只核名称、文件名与差异" |

### 1.4 我独立确认、两个审查 agent 都未提的问题

| # | 问题 | 证据 |
|---|---|---|
| I1 | `review` 四入口不核会话绑定，而 `task-check` 核 | `tasks.py:5973` 调 `write_scope`；`review.py:2949/4250/5089/5276` 只调 `require_held_for`（scope 空 → 不做作用域核对） |
| I2 | 归档"Check 日志已强制入库"是假话，且 `quick-reference.md` 恰好推荐直收工 | `tasks.py:7744`/`8018` vs `7601-7637` |
| I3 | 开工验证 manual 项恒判过期，锁内整组重跑 | `tasks.py:4015-4018` 无 `definition_digest`；`tasks.py:4648` 全量比对 |
| I4 | `attempts[]` 无增长路径：`task-rework` 建新任务而非新 attempt | `review.py:3020` 只读 `attempts[-1]`；`tasks.py:9420+` 不写 attempts |
| I5 | `writer.maintenance_acquire`/`checkpoint`/`handover` 零调用 | `grep` 计数 0 |
| I6 | 人签清单与 K6 段重复定义 5 条 | 设计稿 §1.1 vs §6.5 |

## 2. 三个决策点的人裁与本设计的执行边界

### 2.1 §2.1 框架缺陷出口（人裁：同意方向，收窄）

**实现形态：可恢复隔离态，四要素缺一不可**

```
触发者    ：绑定该任务的会话，经 task-quarantine（已存在命令，现承接"因框架缺陷无法完成"）
前置事实  ：① 阻塞源证据：可指名的框架资产/缺陷对象（文件 + 症状），且不在本任务交付面
            ② 偏离已导出：patch + 清单落在项目树外（复用 upgrade --export-deviations 的形态）
            ③ 人的确认决定（choice=quarantine，subject 含任务 id + 隔离原因）
触发动作  ：写隔离态标记（不是 terminal），保留任务记录与全部历史
预期出口  ：可从隔离态 ① 恢复原任务（人签）② 转异常归档（人签）
```

**边界（不得扩大）**
- 隔离态 ≠ 终态：`status` 仍为 `in_progress`，加 `quarantined` 标记；不释放历史、不移动目录。
- **不得**宣称任务完成；`status`/`next` 如实报隔离原因与两个出口。
- **不**提供"免人签进入/解除"的路径。
- 措辞：唯一**能收口**的解法（不是"唯一解法"）。

**为什么不是放开 `.wf/lib/**` 可写**：那会让业务任务把框架偏离混进交付面与提交面，正是 0.0.39
用 `paths.framework_asset_touch_errors` 修掉的缺陷。隔离态把"阻塞"与"修框架"分开：
阻塞被如实登记并可恢复，修框架仍须走 `export-deviations → 源仓库 → 发版 → upgrade`。

### 2.2 §2.3 writer.json（人裁：同意结构性处置 + 门禁先迁）

**迁移顺序（不可颠倒）**

```
第 1 步  把 require_held_for 的 run 分支六项门禁在 write_scope 上补齐等价断言
         （实例归属 / 结案冻结 / 暂停冻结 / 终态 / 游标聚焦 / 实例标识匹配）
         —— 正反例各一，回退注入证明断言非空跑
第 2 步  所有写判定字段的入口改调 write_scope（含 review 四入口）
第 3 步  会话本地意图统一走侧车：run create 增加 pending_run_create（对齐 task-new 的
         pending_task_create），删除两处 _skip_writer_write 分支
第 4 步  删除状态机：writer.acquire/release/checkpoint/maintenance_acquire/handover、
         WRITER_STATES 的 held/recovering、generation 代次、handover/recovering 字段
第 5 步  writer.json 降为 {schema_version, revision, maintenance_results[], checkpoint?}；
         保留 receipt_state / receipt_expected_digests / owner_ref / load / save
第 6 步  删除 control.writer.release 步骤、gates.CONTROL_OPERATIONS 条目、
         COMMAND_SUBS["writer"]、COMMAND_HELP["writer"]、cli 的 _writer_release 路径
```

**关键不变量（删完后必须仍成立）**
- 维护回执可核对（A2 断言）。
- 会话侧车是"本会话意图"的唯一载体；他人残留不阻断本会话（与现状一致）。
- `.wf-lock` 仍保护所有记录文件的原子读改写。

**兼容**：旧 `writer.json` 含 `state`/`holder`/`generation` 时，读取侧忽略未知字段
（设计稿 §5.3「读未知字段保留 + 写回不丢未知字段」）；`repair` 不再尝试"复位代次"。
`legacy_handover` 事实保留只读投影一版，下个发行移除（记 §8.3）。

### 2.3 §3 人签清单（人裁：半采纳）

- 5 条 K6 项（删除/外发/单点扩面/环境级规则变更/提交授权）改为指向 §6.5「K6 不可逆确认通道」，
  **同批**更新 `wf-framework-design.index.md` 的消费点与 `wf help authorize`/`wf help archive`。
- 「工作流定义的准备范围授权」「实例创建时对确切版本/哈希/输入值的确认」**保留在清单**。
- 判断标准（写进设计稿，防再犯）：清单条目是否可移出，看它是否改变**目标/承诺/授权边界或需人承担
  残余风险**，不看"是否已有门禁承载"——每项都有门禁承载，那不是移出标准。

## 3. 边界、权衡与不做

| 项 | 决定 | 理由 |
|---|---|---|
| `preexisting_in_scope` 与 `WF_WIP_UNRESOLVED` 的死角 | **不做**，记 §8.3 候选 | `--include-preexisting` 已是显式出口；改动动已批准契约 |
| `.wf-lock` 生命周期 | 只压缩叙述，不删锁 | 删除制造双锁窗口 |
| 会话身份解析次序 | 不动 | `.trellis/spec/docs/wf-delivery-discipline.md` §16 明定"不得改写"；S3 的修复依赖它 |
| 双轴"先写后跑" | 保留纪律，删仪式化措辞 | 机械版可被 `touch` 绕过 |
| `attempts[]` | 降为 `rounds[]` 的派生投影，不新增写入 | 无增长路径，属零消费者 |
| 新增 skill / 层级 | **不做** | 设计稿 §1.1「指引就地、不成层」 |
| 第三方依赖 | **不做** | 设计稿 §1.1 实现件约束 |

## 4. 影响面清单（同批义务的枚举面）

### 4.1 代码

| 文件 | 改动 |
|---|---|
| `lib/wflib/writer.py` | 删状态机；保留 receipt/load/save/owner_ref |
| `lib/wflib/cli.py` | 删 `_writer_release`/`cmd_writer`/`COMMAND_HELP["writer"]`/`COMMAND_SUBS["writer"]`/`ACTIVATION_EXEMPT` 相关；`bind` 不再 acquire；`run create` 侧车；`WF_WRITER_BUSY` 只剩锁忙 |
| `lib/wflib/tasks.py` | `write_scope` 补六项门禁；删 `require_held_for`（或转发）；`task-new` 去 `_skip_writer_write`；开工验证 manual 项不参与 digest 比对；归档日志文案同源 |
| `lib/wflib/runs.py` | `definition prepare`/`run create` 去 acquire；`run create` 侧车 + 收尾守卫 |
| `lib/wflib/review.py` | 四入口接 `write_scope`；`--form-tolerant` 默认；`attempts` 降为投影 |
| `lib/wflib/gates.py` | 删 `writer.release` 条目；`retrospective_triggers` 改读 `rounds[]` |
| `lib/wflib/config.py` | 删 `load_confirmations`/`adopt_project_confirmations`/`CONFIRMATIONS_REL` |
| `lib/wflib/paths.py` | 隔离态不改（`framework_asset_touch_errors` 保留） |
| `bin/wf.py` | 删 `CONFIRM_REL` |
| `bin/repair.py` | 删 confirmations 预览段 |
| `protocol/codes.json` | 删 `WF_PREVIEW_STALE`/`WF_RELEASE_CONFLICT`；`WF_WRITER_BUSY` 改义为锁忙（或删） |
| `protocol/states.json` | 登记隔离态迁移（若该文件承载迁移表） |

### 4.2 规范与文档

| 文件 | 改动 |
|---|---|
| `docs/workflows/wf-framework-design.md` | §1.1（清单指针化、固定清单措辞、删六元组段与抽样例外）、§4.3（form-tolerant 默认）、§4.4（写权叙述收口）、§5.5（删确认记录失效）、§6.5（K6 为唯一定义位）、§8.2（删两行验收、加隔离态正反例） |
| `docs/workflows/wf-framework-mechanism.md` | 消费位点同批回扫 |
| `docs/workflows/wf-framework-design.index.md` | 定义/消费两列回扫 |
| `payload/workflows/session-flow.md` | 删 `control.writer.release` 步骤 |
| `payload/workflows/instance-flow.md` | 删"判死复位"段；隔离态出口 |
| `payload/workflows/task-flow.md` | 隔离态步骤、开工验证口径 |
| `payload/workflows/quick-reference.md` | 删死码引用；直收工日志口径 |
| `skills/wf-start/SKILL.md` | 第 2 步补"已终态" |
| `skills/wf-continue/SKILL.md` | 隔离态路由 |
| `skills/wf-finish/SKILL.md` | 隔离态与日志口径 |
| `skills/wf-code-review/SKILL.md` | 删仪式化措辞 |
| `docs/workflows/wf/README.md` | 版本事实（由人推进，本任务不动） |

### 4.3 测试

`scripts/tests/` 下新增/修改断言，覆盖 A1–A6、B1–B5、C1–C3、D1–D4、E1–E4、F1–F5。
每条新断言须做**回退注入**（把实现改回旧行为 → 断言必须变红）。

## 5. 交付与回滚形态

- 分批提交，每批可独立回滚：批 1（R1+R2）→ 批 2（R3）→ 批 3（R4）→ 批 4（R5）→ 批 5（R6）。
- 批间不共享未完成状态：每批结束时 `validate-wf-design.py` 与相关测试必须绿。
- 回滚点：每批一个提交；批 1 的回滚需同时恢复 `writer.py` 与 `write_scope` 的门禁断言。
- **不在本任务推进 `wf` 版本号**（AGENTS.md：版本只由人推进）。

## 3.3 C2 语义裁决：人裁 2026-12-04 vs `19f58101` 的可选反转

### 事实

| # | 事实 | 证据 |
|---|---|---|
| 1 | 2026-12-04 人裁：最后一轮 Check 日志**强制入库**（`git add -f`），越过用户 ignore，不改 `.gitignore`、不触发 K6⑤ | `tasks.py:7088` docstring 原文 |
| 2 | `19f58101`（2026-12-05）把两处调用点改为 `if args.flag("--include-check-logs") else None`，即降为**可选** | `git show 19f58101 -- docs/workflows/wf/payload/lib/wflib/tasks.py`：810-812、820-822 |
| 3 | 该反转未写进 commit message 的"归档与开工"段 | `git show 19f58101` 正文无 check-log 相关句 |
| 4 | 设计稿/机制稿**完全没有** `--include-check-logs` 或强制入库的条文 | `grep -rn "include-check-logs\|强制入库" docs/workflows/wf-framework-*.md` = 0 |
| 5 | 该路径**零测试** | `grep -rln 'include.check.logs' scripts/tests/` = 0 文件 |
| 6 | docstring 未随反转更新，仍声明人裁 | `tasks.py:7088` |
| 7 | 预览与成功回显仍无条件宣称"已强制入库" | `tasks.py:7744`、`8018` |

### 判定

- 按 charter T1「设计文档与本文件冲突时以本文件为准…执行者发现冲突，按设计稿 §1.5 输出阻断三要素并交人裁决，
  不按本文件自行删改设计文档条款」：**agent 提交不能静默反转人裁**。事实 2 是一次未登记的反转。
- 但"是否覆盖用户 `.gitignore`"属**承诺级**决定（它越过用户显式声明的忽略规则），
  所以不能由我按"人裁优先"直接复原——须人明确裁定哪一侧生效。

### 两个候选出口

| 出口 | 动作 | 代价 |
|---|---|---|
| **E-1 复原强制**（我推荐） | 两处调用点恢复无条件 `_last_check_log_paths(...)`；删除 `--include-check-logs`（无余义，charter T6.2 不留墓碑）；help 与回显改为"已强制入库" | 越过用户 `.gitignore`（仅一个目录，不改 `.gitignore`、不触发 K6⑤）。换来 `evidence_ref` 归档后不悬空 |
| **E-2 认可可选** | 保留 flag；docstring 改写为"可选，尊重 .gitignore"；设计稿/机制稿补登记该旗标与语义；预览/回显改为"未强制入库（加 flag 或取消忽略）" | 默认路径产生悬空 `evidence_ref`（正是 2026-12-04 人裁要解决的问题）；需补一条规范条文 |

**推荐 E-1 的理由**：人裁的动机（`evidence_ref` 归档后悬空）仍成立且未被人撤回；
强制范围窄（只最后一轮、单目录）；`19f58101` 的反转无登记、无测试、无规范条文，
不具备替代人裁的证据强度。

### 3.3.1 人裁结果：E-2（认可可选）

人于 2026-12-05 裁定 **E-2**：保留 `--include-check-logs`，默认尊重用户 `.gitignore`。
因此本任务对 C2 的处置是"把既成事实补成合法契约"，而不是复原强制：

| 动作 | 落点 |
|---|---|
| 改 docstring：从"人裁 2026-12-04 强制入库"改为"可选；默认尊重 `.gitignore`，`--include-check-logs` 才 `git add -f`" | `tasks.py:7088` |
| 预览与成功回显改为按实际结果报告 | `tasks.py:7744`、`8018` |
| 设计稿登记该旗标的语义与失败出口（当前两稿 0 命中） | `wf-framework-design.md` §4.2「提交顺序」或 §6.5 最终门禁段 |
| 机制稿登记消费位点 | `wf-framework-mechanism.md` |
| 索引回扫 | `wf-framework-design.index.md` |
| 补测试（当前零覆盖） | `scripts/tests/`：给 flag → `git add -f` 被调用；未给 → 不被调用 |

**已知残余风险（如实登记，不掩盖）**：默认路径下 `evidence_ref` 指向的 Check 日志可能不入库，
归档后该引用悬空。这是 2026-12-04 人裁当初要解决的问题，人已知情选择可选语义。
缓解：`log_digest` 仍可核（摘要入库），原文由人按需取消忽略或加 flag。
本任务**不**为此新增机制（不自动 stash、不改 `.gitignore`），只在 status/回显如实报。
