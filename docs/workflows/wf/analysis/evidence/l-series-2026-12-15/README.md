# L01–L03 定向修复证据（2026-12-15，作者侧）

本目录固化本轮**终局候选**（HEAD `4a17ebd5` / 产品提交 `0857cdee` / 基线版本 0.0.81）
在 L01–L03 上的失败复现、修复后验收与回归证据。它属于 **authoring 侧**材料：不进入
`dev-manifest.json`、不进 `wf install` 投放的 payload/skills，也不是发行资产。

> 结论只对本目录记录的候选与运行环境成立。复验方仍应在能执行进程的环境里按
> `docs/workflows/wf/analysis/acceptance-matrix.md` §26.6 自己复跑后定档；本目录是
> **可复核的原始输出**，不是替代复验的结论。

## 1. 候选身份

| 项 | 值 |
|---|---|
| 基线 | Git HEAD `4a17ebd5`（`chore(wf): release 0.0.81`）；产品提交 `0857cdee` |
| 任务开始时工作区 | 无未提交改动（`git status --porcelain` 为空） |
| 候选形态 | 源码树 dev 部署（`docs/workflows/wf/payload`），未提交、未升版本 |
| 发行树 | `docs/workflows/wf-release/` 仍是 0.0.81，**本轮未改写**；`build-wf-release.py --verify` 按预期红 |
| 版本号 | `docs/workflows/wf/README.md` 仍声明 0.0.81（人未要求改） |

## 2. 失败复现（修复前，基线 `4a17ebd5`）

三条复现脚本在 `repro/`；它们直接在**基线 worktree**（`git worktree add /tmp/wf-baseline 4a17ebd5`）
上运行会失败，在当前候选上通过。基线运行的本轮新增单测原始日志见 `before/`。

### 2.1 L01：记录组提交不固定文件清单/内容身份

基线手工复现（临时项目 + pre-commit hook，hook 只在暂存路径以 `.wf/tasks/archive/` 开头时动作）：

| hook 行为 | 基线实测（0.0.81） |
|---|---|
| 改写归档 `prd.md` 并重新暂存 | `archive` 返回 `WF_OK`；HEAD 出现 `wf: archive <task>`，其中 `prd.md` 是 hook 改写后的字节；工作树 `MM .../prd.md`；回执 `archive_persisted.persisted=false`（reason=`record has uncommitted changes`）。干净克隆只看已提交的 `task.json`，`complete=true` |
| 在归档目录新增文件并暂存 | `archive` 返回 `WF_OK`；HEAD 的归档提交包含 `extra.md`；工作树 `D extra.md` + 未跟踪同名文件；回执 `persisted=false`；克隆宣称完成 |
| 删除归档 `prd.md` 并暂存 | `archive` 返回 `WF_OK`；HEAD 的归档提交缺少 `prd.md`；工作树 `AD prd.md`；回执 `persisted=false`；克隆宣称完成 |

阻断复现复核（2026-12-16）：

- **L01 真实 0.0.81 `--include-check-logs` 升级**：旧摘要排除强制日志，候选按任务记录 `evidence_ref`+`log_digest` 自证合法日志，原目录与干净克隆均保持 `persisted=true`、重入不新增提交（`after/legacy-forced-upgrade.log`）。
- **L01 拒绝回退 + `check-logs/` 注入**：分支保留含 `check-logs/manual/injected.log` 的归档提交时，候选按 `archive_record_files` 逐文件精确比对 HEAD，原目录与干净克隆均为 `unverifiable`，重入 `archive` 为 `WF_HISTORY_UNRESOLVED`（公开场景 `L01` 的第四段，日志 `after/l01-l02-acceptance.log`）；基线同场景由 `before/l01-l02-public-0.0.81.log` 记录为误报完成。
- **L02 真实 0.0.81 默认 autosquash**：`git commit --fixup` + `rebase -i --autosquash` 保留原消息但改写 committer；旧记录无令牌、额外路径判 `insufficient`，`complete=true`，重入不产生仅加 token 的提交（`after/legacy-autosquash.log`）。
- **L02 合法 squash**：squash 提交保留同一父提交并混入后续业务提交时，新记录要求 `wf-close-token` trailer 与 committer 名字同时匹配，候选返回 `insufficient` 且 `complete=true`，重入无写入（`after/l01-l02-acceptance.log`）；基线同场景见 `before/l01-l02-public-0.0.81.log`。

0.0.81 升级态复核（`after/p001-upgrade.log`）：用基线 `4a17ebd5` 的运行时真实执行同一条 hook 改写归档，得到坏提交；再用当前候选读取同一仓库与干净克隆：原目录 `settled=false state=pending`，干净克隆 `settled=false state=unverifiable reason=committed record group content does not match its recorded identity`。

基线新增单测（`before/test_l01_record_group_integrity.log`）：`Ran 21 tests`，
`FAILED (failures=12, errors=5)`——新格式固定清单、读取侧精确比对、拒绝回退/注入等形态在基线均失败。

### 2.2 L02：浅历史边界被当成原始结案提交

正常单步实例结案后追加 3 个 `post N` 提交，再 `git clone --depth 1/2/3`：

- `status --run`：`complete=false`，`next` 为
  “结案提交里包含授权范围之外的路径（`closing.commit_grants` 之外）… 由人决定
  `git revert`/重置…”；
- `run finish` 重入：`persisted=false`，并把克隆工作树里的
  `.wf/workflow-runs/<id>.json` 从 done 改成 `persist_pending`（`git status` 出现 `M`）。

原因是 `git show <浅边界>` 把边界当成无父根，列出整棵树作为“新增”。
基线新增单测（`before/test_l02_shallow_history_provenance.log`）：
`Ran 10 tests`，`FAILED (failures=1, errors=9)`。

### 2.3 L03：只读查询把用户草稿写进项目对象库

已结案实例上修改**未暂存**定义源，预先算草稿 blob（`git hash-object --path=…`，
不写对象），确认 `git cat-file -e <blob>` 失败；依次执行 `status`、`status --run`、
`gate --run`、`run locate --run`、`run finish --run --draft` 后：

- `git cat-file -e <blob>` 变为**成功**；
- `.git/objects` 松散对象数 `47 → 48`；
- 工作树草稿仍在（`M .wf/user-workflows/demo-flow.md`）。

基线新增单测（`before/test_l03_readonly_no_object_write.log`）：
`Ran 4 tests`，`FAILED (failures=3)`。

### 2.4 T01：夹具不可定位的任务记录

`test_check_own_logs_do_not_enter_candidates` 的旧夹具只建 `check-logs/`，没有
`task.json`，`tasks.task_dir()` 定位失败 → 日志过滤分支不执行。

- 默认环境：**通过**（恰好因为本机全局 gitignore 含 `*.log`，日志没进候选面）；
- `GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1`：**失败**
  （`['.wf/tasks/…/check-logs/t/v1.log'] is not false`）。

原始日志见 `before/t01-default.log`、`before/t01-isolated.log`；修复后的同一夹具在
两种环境都通过（`before/t01-fixed-*.log`、`after/t01-*.log`）。

## 3. 修复后（当前候选）

| 项 | 结果 | 证据 |
|---|---|---|
| L01 新增单测 | `Ran 21 tests … OK` | `after/test_l01_record_group_integrity.log` |
| L02 新增单测 | `Ran 10 tests … OK` | `after/test_l02_shallow_history_provenance.log` |
| L03 新增单测 | `Ran 4 tests … OK` | `after/test_l03_readonly_no_object_write.log` |
| T01 两种环境 | 都 `OK` | `after/t01-default.log`、`after/t01-isolated.log` |
| 0.0.81 错误提交的读取侧（P0-01 升级态） | 原目录 `pending`、干净克隆 `unverifiable`（不再宣称完成） | `after/p001-upgrade.log` |
| 公开入口验收（含 L01/L02/L03） | `合计 82 个场景：82 通过 / 0 未通过` | `verification.log` |
| 全量 unittest | `Ran 3042 tests … OK (skipped=43)` | `verification.log` |
| R31–R37 子集 | `GATE-OK`（2 套件 fail=0） | `verification.log` |
| representative | 52 单元 fail=0、`GATE-OK` | `verification.log` |
| instance/task repro | `REPRO_PASSED=12`、`GATE-OK` | `verification.log` |
| instance-task-phases `--mode both` | `REPRO_PASSED=1`、`GATE-OK` | `verification.log` |
| 六项一致性校验 | 全绿 | `verification.log` |
| `build-wf-release.py --verify` | 按预期红（发行树未随源码更新） | `verification.log` |

## 4. 复跑命令（需要能创建进程）

```bash
# 新增单测
/softwares/python/bin/python3 -m unittest \
  scripts.tests.wf_runtime.test_l01_record_group_integrity \
  scripts.tests.wf_runtime.test_l02_shallow_history_provenance \
  scripts.tests.wf_runtime.test_l03_readonly_no_object_write

# T01 两种环境
/softwares/python/bin/python3 -m unittest \
  scripts.tests.wf_runtime.test_delivery_set.SpecRuleFrontmatterPreviewTest.test_check_own_logs_do_not_enter_candidates
GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 /softwares/python/bin/python3 -m unittest \
  scripts.tests.wf_runtime.test_delivery_set.SpecRuleFrontmatterPreviewTest.test_check_own_logs_do_not_enter_candidates

# 公开入口 + 全量单测 + 子集/代表集/repro + 六项检查（见 verification.log 的同一命令）
python3 scripts/tests/wf_acceptance/run.py
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
bash scripts/tests/wf_runtime/full/run_all.sh --representative
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
```

## 5. 边界

- 本证据的 L01 覆盖 **pre-commit** hook 在提交内部改写/追加/删除记录的行为，以及 0.0.81 已产生的错误提交在读取侧（原目录与干净克隆）的识别：`archive_persisted` 会按 HEAD 树重算 `task.json` 里登记的记录组身份，内容不符即 `unverifiable`，不再宣称完成。`post-commit`
  之后对工作树的改写不在 L01 范围内：它不进提交树，仍按既有 `post_commit_edits` /
  `archive_persisted` 事实面报告。
- L02 的“证据不足”只否定**提交来源可证明性**，不否定当前内容完整性；需要“原始结案
  提交只含授权路径”的证明时，必须在父提交可达的完整历史上核对。浅克隆/压缩整合下
  产品不会、也不应据此宣称越权。
- 旧记录（缺少 `closing.commit_grants`/`record_group` 或 `action.head_before`）按既有
  兼容规则处理：无授权集合时 `not_applicable`；有集合但无可归因父提交时归为
  `insufficient`。
- 旧任务记录没有 `archive_record_files`（0.0.80/0.0.81）时，只有任务记录 `evidence_ref` + `log_digest` 能自证的 `check-logs/` 成员可被排除；无法自证的额外忽略文件仍判 `unverifiable`。旧记录带授权外路径时无法与 autosquash 区分，按 `insufficient`。
- 新结案令牌是 provenance 标记，不是密码学签名：要求 trailer 与 committer 名字同时匹配，`rebase --autosquash` 会保留消息但改写 committer，因此判 `insufficient`；复制消息并伪造 committer 的提交仍可能被当成原始结案提交，不得把 `violation` 当成对恶意伪造的证明。
- 本目录与新增测试都不是发行资产；`dev-manifest.json`、`payload/`、`skills/` 与
  `docs/workflows/wf-release/` 未被本证据改动。
