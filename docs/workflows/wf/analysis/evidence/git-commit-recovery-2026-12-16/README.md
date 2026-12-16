# Git 提交完整性与恢复语义修复证据（2026-12-16，作者侧）

本目录固化 wf 0.0.82 基线（HEAD `cf75eec8` / 产品提交 `6e6cf8d0`，上一版本 0.0.81 HEAD
`4a17ebd5`）上 N01–N05、T02、T03 的**修复前失败复现**与**修复后候选验证**。全部为
authoring 侧材料，不进入 `dev-manifest.json`、`payload/`、`skills/` 或任何发行资产。

> 候选形态：基于 `cf75eec8` 的未提交工作区改动；未提交、未升版本、未构建/发布发行树、
> 未推送。作者仓库的实际 tag（`wf-v0.0.80/81/82`）与历史未被修改。

## 1. 设计决定（摘要）

1. **统一提交执行机制**：`_commit_paths` 不再接受缺失 `expected_ids` 的弱化档——所有真实
   提交入口（archive 业务/记录、record 重入、abandon changes/record、task-replace 复用、
   stop.wip、run finish/terminate）都必须先固定待提交文件的 `mode:blob` 身份。提交前按
   工作树身份核对、提交后按 `--no-renames` 提交树核对授权路径身份与封闭范围；偏离走 CAS
   回退并恢复索引，分支策略拒绝回退时如实报告并持久化失败事实。
2. **Check 日志授权**：`--include-check-logs` 的合法日志只由最后一条有效（通过）Check 的
   `evidence_ref`（按 `moved_from` 映射到记录位置）+ `log_digest` 证明；缺失/无摘要/被改写
   按持久化失败拒绝，且校验发生在终态写入/目录移动/业务提交之前。首次归档把固定文件
   集合写入 `archive_record_files`（含合法日志）；恢复复用该固定映射的强制暂存集合，
   不重新扫描目录、不重新绑定、不要求调用方重复首次参数。
3. **原文保留的提交来源**：移除 0.0.82 把令牌写入 committer 名字的机制，保留用户 Git
   配置的真实作者/提交者身份；提交消息 trailer 仍写 `wf-close-token`，读取侧识别无缩进
   的 token 行（commit-msg 追加合法段落不影响识别；squash 缩进行的 token 不算）。
4. **已证明违规持久化**：首次结案核对发现越权/偏离且回退被分支策略拒绝时，把提交号与
   `changed`/`extra` 写入 `closing.commit_failure`，并尝试一次只改实例记录的快进提交
   （精确路径 + 固定内容身份、正常经过项目 hook）使失败事实进入历史；之后原目录、干净
   克隆、重开会话、消息被追加都继续按 `violation` 报告，不降级成 `insufficient`，不自动
   改写原违规提交。没有保存失败事实时，新格式仅凭消息 token + 父子关系无法区分原始越权
   与合法 squash/autosquash，按 `insufficient` 表达证据边界；旧 0.0.82 记录的 committer
   令牌仅作读取兼容证据。浅克隆边界、合法 squash/普通 rebase/autosquash 均不误判越权。
5. **T02 不可变历史来源**：新增 `scripts/tests/wf_acceptance/historical_sources.json`
   登记各历史发行的明确提交身份、Git 发行树对象与发行树文件内容摘要；harness 在隔离
   Git 副本中检出登记提交、核对提交/树/摘要/版本，并在副本内按登记提交准备发行 tag。
   不读取作者仓库 tag，不把当前 release 顶替旧版本，缺少来源时显式失败。
6. **T03 身份隔离**：`test_l02_shallow_history_provenance.py` 的旧 0.0.82 committer
   令牌夹具改为显式 `GIT_COMMITTER_NAME` 环境覆盖构造；正常新格式提交不再依赖 committer
   名字；断言按 N05 契约更新，真实违规、浅历史、普通历史整合的正反例均保留。

## 2. 修复前复现（基线 0.0.82，`before/`）

- `before/n01-n02-baseline.log`：N01 重入把被拒 `notes.md` 纳入并 `persisted=true`；N02
  无原参数重入报日志与预检身份不同并要求重提参数。
- `before/n03-n04-n05-baseline.log`：N03 stop/task-abandon 错误内容进入 HEAD；N04 首次
  失败后仅凭实例 id 重入 `persisted=true`、干净克隆 `complete=true`（`insufficient`）；
  N05 committer 身份 hook 使 `run finish` 提交失败。
- `before/t02-baseline.log`：J07/J09/K05A/K05B 因 `wf-v0.0.79` tag 不存在全部 error。
- `before/t03-baseline-default.log` 通过；`before/t03-baseline-committer-env.log` 4 项失败。

## 3. 修复后验证（`after/`）

| 命令 | 结果 |
|---|---|
| `python3 scripts/tests/wf_acceptance/run.py` | `合计 87 个场景：87 通过 / 0 未通过`（新增 N01–N05，共 87） |
| `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` | `Ran 3060 tests ... OK (skipped=43)` |
| `WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial` | `r31r34 10/10`、`r35r37 9/9`、`ASSESS_FAIL=0`、`GATE-OK` |
| `bash scripts/tests/wf_runtime/full/run_all.sh --representative` | 52 单元（6 套件 + 2 流程 + 44 repro）`fail=0`、`GATE-OK` |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green` | `12/12`、`GATE-OK` |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both` | `1/1`、`REPRO_ELIGIBLE=instance-task-phases`、`GATE-OK` |
| 六项文档/协议/设计/资产检查 | 全绿（43 码 / 14 配置键 / 11 条转移） |
| `test_l02_shallow_history_provenance` 默认 / `GIT_COMMITTER_NAME=tester` | 15/15、15/15 全通过 |
| `build-wf-release.py --verify` | 按预期红（源码领先未升版本，发行树仍 0.0.82） |
| `git diff --check` | exit 0 |

跨版本对照（`after/cross-version-*.log`）：

- 新 N01–N05 场景在不可变部署 `wf-v0.0.82` 上 0/5 通过（按预期复现旧缺陷）；
- `after/cross-version-probe-0.0.81-0.0.82.log`：0.0.81 的 N05 成功并保留用户自定义
  author/committer 身份，0.0.82 因 committer 令牌失败；0.0.81 的 N04 重入 `persisted=false`，
  0.0.82 重入 `persisted=true` 且干净克隆 `complete=true`（`insufficient`）。

## 4. 未验证边界

- 若分支策略同时阻止首次失败后的快进失败记录提交，失败事实仍保存在原目录工作树记录里，
  但无法自动进入历史供干净克隆读取；此时当下证据只能表达证据边界，不伪造来源证明。
- 新格式没有已保存失败事实且仅含消息 token + 授权外路径的历史提交保持 `insufficient`
  （无法与合法整合区分）；旧 0.0.82 记录靠兼容 committer 令牌识别真实违规。
- 提交后工作树又被改写仍按既有 `post_commit_edits` / `post_archive` 事实面报告，不自动
  恢复工作树（hook 改写留给人工决定保留或撤回）。
- 未运行独立复验会话；本目录与 acceptance-matrix §27 的通过结果为实施者自测原始输出，
  最终可用性仍由独立会话按交接命令复跑后定档。
