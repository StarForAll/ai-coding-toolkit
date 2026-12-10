# wf 控制流真相对齐与退役清退 — 执行计划

> 执行模式：inline（主会话直接实现与检查；不派发 trellis-agent-implement / trellis-agent-check）。
> 版本：不改 wf 版本号；不重建发行树；提交/推送/归档只在用户明确同意后执行。

## 0. 执行前基线

- [ ] 确认工作区干净；记录 `git rev-parse HEAD`。
- [ ] 记录基线测试：
  - `PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`
  - `python3 scripts/validate-wf-design.py`
  - `python3 scripts/check-doc-refs.py`
  - `./scripts/validate-skills.sh`
- [ ] 全局 grep 复核“死代码”清单（必须含 `scripts/` 与 `docs/workflows/wf/payload/`）：
  - `writer.save`、`writer.maintenance_acquire`、`writer.release`、`writer.holder_ref`
  - `gates.support_report`、`gates.required_step_specs`
  - `paths.safe_write_target`、`lock.holder_mark`
  - `session.save_binding`、`session.update_runtime_if_owned`
  - `tasks.archive_unpersisted`、`tasks.ensure_releasable`
  - `lock.verify_holder`
  - 记录每个符号的消费者；**只有零消费者才删**。
- [ ] 记录 `bind` 的全部测试/repro 调用点（r67/r74/r75/r84/r90/p5_v1/r40r42/r43r45/repro bind-run 等）。

## 1. 文档真相对齐（先做，不动行为）

- [ ] `control-flow.md`：删除 `task-abandon` “锁内例外”；统一为“业务/记录提交在锁外，Git 自己排队；`index.lock` 冲突按 `WF_PERSISTENCE_FAILED` 幂等重入”。
- [ ] 设计稿 §1.3：删除 `task-abandon` 锁内例外；与 §4.4/§1.1 对齐。
- [ ] `cli.py::COMMAND_HELP["review-launch"]`、`review-flow.md`、`control-flow.md`、`quick-reference.md`：默认 1 份；要两份写 `reviewers=2`。
- [ ] `review-flow.md`、设计稿 §6.5、`wf-review-action/SKILL.md`：统一“已导入报告即可判定；未到槽位只作 advisory；fail 由未关闭 blocking 推导”。
- [ ] `knowledge-flow.md`、`task-flow.md`、`wf-continue/SKILL.md`：把“命中规则必须先读全”改为“命中必须策展；读取是指引；`unread` 是事实；只有截断/版本不符/已策展元数据不可解析阻断”。
- [ ] 设计稿 §6.5：最小报告协议改为 `wf-review-min-v1` 当前形态；机制稿对应段落同步。
- [ ] `states.json`：删除 `pause`/`resume` 的 `WF_IDENTITY_UNRESOLVED` 引用；`codes.json` 保持码值，补退役说明（若格式允许）。
- [ ] `wf-framework-implementation.md`：把 `writer`/`writer-handover` 表行改为 legacy 说明或移除“当前可用”语气；保留历史记录但不误导。
- [ ] 设计稿 §5.7/§8.3、`session-flow.md`/`wf-start/SKILL.md`：登记“实例子系统实际需要，不是删除候选”。
- [ ] 设计稿 §3、`session-flow.md`/`wf-start/SKILL.md`：登记“Trellis 硬门禁是有意强阻断；迁移前不得做其他业务”。

**验证**：`python3 scripts/validate-wf-design.py`、`python3 scripts/check-doc-refs.py`；新增文档校验脚本后跑一次。

## 2. 删除 `bind` 与 activation 残留

### 2.1 `bind`

- [ ] 删除 `cli.py::cmd_bind`。
- [ ] 删除 `COMMAND_HELP["bind"]`、`COMMAND_FLAGS["bind"]`、`COMMANDS["bind"]`、`dispatch` 分支、read-only 旗标表项。
- [ ] 删除 `status`/`ready` 的 `last_object` 事实与 `last_object_hint()` 读取；保留旧文件只读忽略。
- [ ] 更新所有文档/skill/quick-reference 的 bind 指引。
- [ ] 改写测试：
  - `test_binding_pointer.py`：删除 bind 旗标断言；改为“CLI 无 bind”。
  - `r75_tests.py`/`r67_tests.py`/`r90_tests.py`/`p5_v1.py`/`r40r42_tests.py`/`r43r45_tests.py`/`r74_tests.py`/`r68_tests.py`：去掉 bind setup；需要 hint 的直接写 `.wf/.runtime/last-object.json`，或改为显式 `--task`。
  - `repro/bind-run.py`：删除；从 `units.json` 移除登记；若还有 `run` 显式对象覆盖，迁到现有 run repro。
  - `r84_tests.py`：把“bind 不再写 session-bindings”改为“CLI 无 bind 命令”。
- [ ] `repro/rework-interrupt-resume.py`：去掉 bind，改为显式 `--task`。
- [ ] 搜索 `bind` 残留：`rg -n '\bbind\b' docs/workflows/wf/payload scripts/tests/wf_runtime`；只允许 legacy 说明。

### 2.2 activation / 死代码

- [ ] 删除 `cli.py::_needs_activation`、`ACTIVATION_EXEMPT` 与 `dispatch` 调用。
- [ ] `cmd_enable` 删除 `activation` 构造/`enabled`；只保留 doctor/trellis/platforms/next。
- [ ] 删除 `session.update_runtime_if_owned`。
- [ ] 删除 `tasks.archive_unpersisted`。
- [ ] 删除 `lock.verify_holder`。
- [ ] 对 `session.save_binding`、`tasks.ensure_releasable`：检查测试是否仍描述现行语义；是则保留为测试辅助，否则删除并改写测试。
- [ ] **不要删除**：`writer.save/maintenance_acquire/release/holder_ref`、`gates.support_report`、`gates.required_step_specs`、`paths.safe_write_target`、`lock.holder_mark`。
- [ ] `writer.py` 注释改为“维护面回执/维护互斥辅助”；文档删除重复“写权已退役”墓碑，只留一处 legacy 说明。

**验证**：T0；`rg -n '_needs_activation|ACTIVATION_EXEMPT|cmd_bind|last_object'` 只允许 legacy 说明/测试断言。

## 3. 移除 spec 读取侧车

- [ ] `spec.py`：删除 `record_read` 写入与对象键侧车；保留 `read_text`/路径边界/`--matched`。
- [ ] `cli.py::cmd_spec`：不写回执；`facts.receipt` 删除；`--files` 截断时给 `truncated` + next。
- [ ] `tasks.py::spec_loaded_fact`：删除“读取记录/complete=false/版本不符”证明；保留策展命中、已策展元数据可解析、spec 哈希/版本核对。
- [ ] `check.py` 的 spec 消费：只核策展与元数据；不再读 `.wf/.runtime/spec-reads/`。
- [ ] 删除 `unread` 事实（推荐）或改为从策展清单派生的只读提示；不得声称“已读证明”。
- [ ] 更新 `task-flow.md`/`knowledge-flow.md`/`wf-continue`/`design §6.2`。
- [ ] 更新测试：`test_spec_reads.py`、`test_wf_spec*.py`、`test_check*.py` 中读取回执断言；新增“无侧车仍可读正文”“已策展元数据不可解析仍阻断”。

**验证**：`WF_SUITES="r68_tests r70_tests"` 或 `WF_TAGS=spec` 定向；`python3 -m unittest scripts.tests.wf_runtime.test_spec_reads`（若存在）。

## 4. 删除 debug 倍数/裁定

- [ ] `gates.py`：删除 `merged_failures`、`debug_pending` 的倍数/ruling、`parse_debug_ruling`、`debug_repeat_triggers`、`debug_pending_tolerant`。
- [ ] 保留简单事实（二选一，优先简单事实）：`check_history` 中同一 `verification_id` 失败次数 >= `debug_repeat_threshold` 时回显 `{verification_id, failures}`；不阻断、不裁定。
- [ ] `tasks.py::cmd_task_retrospect`：触发集合只保留 `review_fail`/`rework`；删除 `debug-ruling-` 消费。
- [ ] `thresholds.json`：删除只服务倍数/裁定的键；保留简单阈值（若保留事实）。
- [ ] `task-flow.md`/设计稿 §4.4/`wf-diagnosing-bugs`：删除 `debug-ruling`/倍数说明，保留调试指引。
- [ ] 更新测试：`test_debug_*`、`r35r37`、`r72` 等对倍数/ruling 的断言。

**验证**：定向 debug/retrospect 测试；`rg -n 'debug-ruling|merged_failures|multiple|covers'` 只允许 legacy/历史说明。

## 5. 机械化可用性

### 5.1 路径解析

- [ ] 统一 helper：`.wf/` 前缀 → 项目根；其他相对 → cwd。
- [ ] `--out` 缺省 `.wf/.runtime/drafts/<task-id>/<name>.json`；回显绝对路径。
- [ ] `--review-notes` 缺省任务目录并回显绝对路径；删除“先任务目录再 cwd”例外。
- [ ] 更新 `session-flow`「草稿/输入的路径解析」、`wf-continue`「证据文件纪律」、`quick-reference`、各 help。
- [ ] 更新测试：跨目录 `--out`/`--from-draft`/`--review-notes`。

### 5.2 状态行窗口

- [ ] `review.py::STATUS_HEAD_CHARS = 4096`（或前 20 行）。
- [ ] 新增测试：前置标题 >400 字符的报告可导入；`status=in-progress` 仍按草稿。

### 5.3 PRD 围栏

- [ ] `tasks.py::parse_plan_block` 支持 3+ 反引号并匹配同长度闭合。
- [ ] `templates/task/prd.md` 改四反引号；删除 `chr(96)*3` 说明。
- [ ] 新增/更新测试：4 反引号内含三反引号可解析；旧 3 反引号仍解析。

### 5.4 task id 别名

- [ ] `load_task`/`load_run`：id 失败后精确目录 basename 查找；回显“目录名→id”。
- [ ] 新增测试：目录名可解析；模糊/前缀/路径穿越仍拒绝。

### 5.5 `gate` 缺省

- [ ] `cmd_gate` 的 `--due` 缺省 `before_archive`。
- [ ] 更新 help/quick-reference；新增测试：不带 `--due` 等价 `before_archive`；显式值不变。

### 5.6 review-action 收敛句

- [ ] `wf-review-action/SKILL.md` 顶部/末尾加“fail 后同回合修复，不得在登记处置处结束”；步骤 7 写清 fix→rerun check→relaunch。
- [ ] `review-flow.md` 同步一句。

## 6. `out-of-scope` / `reliance` / `scale`

- [ ] `spec.py` out-of-scope add：只强制 `concept`/`reason`；`## 既往请求` 可省略；update 仍要求追加行与只增不改。
- [ ] `wf-spec-update/SKILL.md` 更新。
- [ ] `wf-review-action/SKILL.md`：最小复核优先；五轴/reliance 标为可选严格形态。
- [ ] `scale.py`/finish 文案：只保留按需累计量；删除历史最大值/首次确认残留（若有）。
- [ ] 更新对应测试。

## 7. 构建期文档一致性校验

- [ ] 新增 `scripts/validate-wf-docs.py`（Python 标准库；`--json`；退出码 0/1）。
- [ ] 校验项：
  - `review-launch` 默认 1；
  - `task-abandon` 锁外；
  - spec 读取语义；
  - 报告到齐口径；
  - `states.json` fail_codes 不引用退役身份码（或标 legacy）；
  - 每个 `[required]` 步骤有 enforcement 行且路径存在。
- [ ] 新增 `scripts/tests/test_wf_docs_consistency.py`：注入一个漂移即红。
- [ ] 更新 T0/T2 验证清单（README/AGENTS/`wf-delivery-discipline` 如有必要）。
- [ ] 运行脚本：`python3 scripts/validate-wf-docs.py`。

## 8. 并行进程 fixture

- [ ] 新增 `scripts/tests/wf_runtime/test_parallel_processes.py` 或 full repro：
  - 两个独立进程同时归档两个不同任务；
  - 验证 `.wf-lock` 只保护记录、不阻断业务提交；
  - 验证 Git `index.lock` 冲突路径；
  - 不使用单进程交替冒充并发。
- [ ] 若 full runner 注册成本高，先做 unittest 级双进程 fixture，并在任务记录登记 full 层待补。

## 9. 验证顺序

1. **T0**（每次编辑后）：
   ```bash
   PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
   ```
2. **T1 定向**：
   ```bash
   WF_TAGS=review bash scripts/tests/wf_runtime/full/run_all.sh
   WF_SUITES="r68_tests r70_tests" bash scripts/tests/wf_runtime/full/run_all.sh
   bash scripts/tests/wf_runtime/full/repro/run.sh --group review --mode green --no-build
   ```
3. **文档/设计**：
   ```bash
   python3 scripts/validate-wf-docs.py
   python3 scripts/validate-wf-design.py
   python3 scripts/check-doc-refs.py
   ./scripts/validate-skills.sh
   ```
4. **T2 收口**：
   ```bash
   bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green
   python3 scripts/build-wf-release.py --verify --verify-token-parity
   ```
5. 记录未运行/失败项与原因；不得用“基本通过”替代。

## 10. 风险文件与回滚点

- `cli.py`：命令注册/help/flags；删除 bind 后大量测试依赖。回滚点：恢复 `cmd_bind` 与注册即可。
- `tasks.py::parse_plan_block`：PRD 解析；保留 3 反引号兼容测试。
- `spec.py`/`check.py`：读取侧车移除；保留策展/哈希/元数据检查。
- `gates.py`：debug 删除；保留 `required_step_specs`/`support_report`。
- `review.py`：默认份数/状态窗口；不影响 `decide` 判定形制。
- `scripts/tests/wf_runtime/full/units.json`：删除 bind-run 登记；确保 `--full` 计划完整。

## 11. 收口

- [ ] `trellis-check` 全范围检查。
- [ ] `trellis-update-spec` 把本轮契约写进 `.trellis/spec/docs`（若需要）。
- [ ] 更新任务记录/设计稿的“实例子系统保留”“Trellis 强阻断”登记。
- [ ] 等用户明确同意后再 `git add` 精确路径、提交、归档；不推送，除非用户明确要求。

## 12. 执行结果与偏差（2026-12-10）

**已通过**

- T0：`python3 -m unittest discover -s scripts/tests -t .` → 2806 tests, OK（skipped=43）。
- T2：`bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green` → 146 units, fail=0/bad=0, repro 84/84, GATE-OK。
- `scripts/validate-wf-docs.py`、`scripts/validate-wf-design.py`、`scripts/check-doc-refs.py`、`scripts/validate-skills.sh` 全绿。

**执行偏差**

- `--out` 仍按任务目录解析（保留任务内草稿便利）；本轮只删除了 `--review-notes` 的“先任务目录再 cwd”例外，读端统一为 `.wf/` 前缀按项目根、其余按 cwd。设计/技能文档已按此口径更新。
- `gate` 缺省 `before_archive` 已实现；`review-launch` 默认 1 已对齐。
- `scale` 仅收敛文档为“自基线累计量”，未删除模块；人的挑战句保留。
- `out-of-scope` 首次登记只强制 `concept`/`reason`，`既往请求` 段在 update 时仍要求。
- `reliance` 文档改为最小复核优先，代码未改（已支持 minimal）。

**未做/待发行批次**

- `scripts/build-wf-release.py --verify --verify-token-parity` 未绿：源码已变而 `docs/workflows/wf-release/` 未重建。重建发行树与版本推进属人驱动的发版步骤，本任务不代做。
- 候选审计冻结在 0.0.7；本轮改写的候选合格单元已登记 `DECLARED_UNVERIFIED`，待发行批次重跑审计。
- 未提交、未推送、未归档；等待用户明确同意。

## 13. 外部审查后的补正（2026-12-10 第二轮）

- 修复 `wf help task-check --review-notes`、`wf help spec`、`WF_SPEC_INCOMPLETE` 出口、debug 提示、审批错误出口中仍教已退役机制的文字。
- `spec.match` 的路径类不可解析条目新增 `matches`：无关规则的坏 glob 只作 warning，不再进入本任务 `path_problems`；`spec --matched` 只对命中本任务的路径错误阻断。
- 已策展规则新增 `substantive_digest`（`check`/active `clauses`）；仅改正文/标题空格不再阻断，实质变化才阻断。
- 路径规则收敛为“裸文件名先任务目录、带目录按 cwd、`.wf/` 前缀按项目根”，`--out` 与 `--review-notes` 同规则；帮助/速查/会话流同步。
- `validate-wf-docs.py` 增加退役键/机制名负向检查（`facts.spec.unread`、读取回执、`debug-ruling`、`wf bind`、旧 review-notes 路径句式），并扫描 `COMMAND_HELP` 文本，防止帮助面再次教退役机制。
- 机制稿/实现稿补充 2026-12-10 退役横幅，明确相关段落为历史记录。
- 最终验证：T0 2810 tests OK；T2 146 units / 84 repro GATE-OK；文档/设计/skill/引用校验全绿。

## 14. 第三轮外部审查后的补正（2026-12-10 第三轮）

- 修复 `check.run_check_scope` 自动策展分支引用未定义 `tasks_mod` 导致首次命中退出 70；加回归测试。
- `resolve_input_path` 增加任务目录回退：任务上下文的裸文件名先任务目录、再 cwd；`--from-draft`/`--decision`/`--changes`/`--plan-answers`/`--reuse`/`--workspace-exclusion` 等共享此规则；实例/定义命令无任务目录，按 cwd。
- `spec.match` 的元数据不可解析条目也计算 `matches`；`spec --matched` 只拒绝命中本任务或无法判断归属的条目，无关 author 笔误只进 `facts.unparsed`，命中规则正文仍可批量读取。
- `WF_SPEC_INCOMPLETE` 默认出口改为可执行修复（修 frontmatter、`task-curate` 刷新、Finish 人判），删除“分批读取全文后重试”。
- 文档/机制稿同步：`task-flow`/`knowledge-flow`/`session-flow`/`quick-reference`、mechanism 的 spec-loaded 段与码表说明。
- 新增测试：自动策展首次命中、共享读入任务目录回退、无关元数据不阻断批量读取、`--from-draft` 读任务目录。

## 15. 第四轮外部审查后的补正（2026-12-10 第四轮）

- Check 覆盖核对把**命中本任务的坏元数据**并入 `path_problems`：`spec --matched` 已拒绝的坏规则，Check 不再只给 warning 而放过。
- 显式 `--none` 与后来命中冲突重新改为 `WF_SPEC_INCOMPLETE` 阻断（`missing_curation` 不再是 warning），并给 `task-curate` 出口。
- `_quote_from_draft_or_arg` 与决定读取共用 `resolve_input_path`：省略 `--quote` 时从任务目录同一份草稿取原话，不混入 cwd 同名文件。
- 修正 `--from-draft` 找不到的 hint 与 review-notes 找不到的 hint，去掉“按进程 CWD 解析”的旧口径。
- 新增测试：命中坏元数据进入 Check 阻断、显式 none 冲突阻断、原话与决定同源、`spec --matched` 命中规则批量可读。
- `r46_tests` 同步新语义：合法命中核 `auto_curated`；非法条目用例保留已策展规则，避免把“已策展文件被删除”混进本用例。

## 16. 第五轮外部审查后的补正（2026-12-10 第五轮）

- 非法 glob 改为**按条失效**：`spec.match` 的 `kind=path` 只进 `path_warnings`；`spec --matched` 与 Check 都不再把同一条规则里的坏路径项当作门禁，合法路径继续匹配。
- `_spec_coverage` 的 `path_problems` 只保留元数据坏（命中本任务或已策展）；命中本任务的元数据坏仍阻断，无关元数据坏仍只 warning。
- `r46_tests` 同步设计稿 §6.1：合法条目命中自动登记；坏路径条目只进 `path_warnings`，不阻断；元数据整文件不可路由仍作独立事实。
- 新增 `spec --matched` 命令级测试：`src/**` + `../bad/**` 仍返回 `WF_OK` 与合法规则正文，坏条目录入 `facts.unparsed`。
- 文档/机制稿/设计稿/交付 spec 同步“非法 glob 按条失效、元数据坏才阻断”的边界。
