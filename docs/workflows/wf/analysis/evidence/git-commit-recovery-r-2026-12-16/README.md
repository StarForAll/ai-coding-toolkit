# 跨阶段提交恢复修复证据（R01–R04，2026-12-16，作者侧）

本目录固化 wf 0.0.83 基线（HEAD `b8892fd3` / 产品提交 `48bf4439`）上 R01–R04 的修复前失败
复现、修复后候选验证、候选身份与独立 Git 核对材料。全部为 authoring 侧材料，不进入
`dev-manifest.json`、`payload/`、`skills/` 或任何发行资产。

> 候选形态：基于 `b8892fd3` 的未提交工作区改动；未提交、未升版本、未构建/发布发行树、
> 未推送。作者仓库实际 tag（含 `wf-v0.0.83`）与历史未修改。

## 1. 设计摘要

1. **按一次业务操作固定事实**：在首次不可逆副作用前，把授权/操作身份/文件集合/预期内容
   （git `mode:blob`）/日志证据/允许删除项/剩余步骤写进现有 action 的 `commit_plan`；
   首次调用和恢复消费同一份事实，不按当前工作树重算。`stop`、`task-abandon`、`task-replace`
   复用的放弃路径、`archive` 业务/记录段与 `run terminate` 内部放弃均遵守。
2. **区分重试与新操作**：同一决定/草稿身份重放是同一操作；显式不同的新决定只有在首个不可逆
   副作用尚未发生时可重新固定计划；已落地后不得用新决定改写历史。`--from-draft` 的生成时间戳
   不构成新操作，草稿文件身份参与操作身份。
3. **固定日志与记录组**：`--include-check-logs` 的日志证据在业务提交前按最后有效 Check 的
   `evidence_ref`+`log_digest` 自证并固定；记录组非 task 文件身份在移动前按固定集合绑定，
   恢复不重扫目录、不重新绑定当前字节；冲突/连续记录失败/仅凭任务 ID 重入不遗漏原日志、
   不自动纳入额外文件；业务 hook 改写日志不能用新摘要重新绑定。
4. **已证明违规持久化**：分支策略拒绝回退时，首次直接证明的违规写入任务/实例记录；保存失败
   事实的提交同样走固定内容保护，第二笔也失败时如实报告两笔提交、全部偏离路径、实际 HEAD
   与 Index，不递归制造第三笔补偿提交。重入、干净克隆、实例 `advance`/`finish`/`terminate`
   与状态投影保持 `violation`/未完成，不自动消除；活动任务/结案时保留任务的已证明违规也进入
   任务/实例 settlement，不被 `in_flight`/`left_open` 隐藏；合法历史整合只标 `insufficient`，不误判。
5. **统一出口**：任务/实例投影区分已完成、可安全续做、已证明违规与来源不足；违规只给
   `inspect`/人合法处置后重新核实的出口，不推荐重复命令或伪造完成。

## 2. 修复前复现（不可变 0.0.83 基线，`before/`）

- `before/r-baseline-0.0.83.log`：用不可变历史来源 `wf-v0.0.83`（登记提交 `b8892fd3`）部署，
  执行新增 R01–R04 公开场景，**0/4 通过**：
  - R01：stop 重放原决定直接提交 `return 999`（`WF_OK`）；
  - R02：记录段违规后原目录重入返回 `WF_OK`、`archive_persisted.persisted=true`；
  - R03：只报告第一笔失败，第二笔失败事实提交的越权未结构化报告；
  - R04：冲突/记录失败后仅凭任务 ID 重入遗漏原授权日志。

## 3. 修复后验证（同一候选，`after/`）

| 命令 | 结果 | 日志 |
|---|---|---|
| `python3 scripts/tests/wf_acceptance/run.py` | 合计 **91** 个场景：**91 通过 / 0 未通过** | `acceptance-full.log` |
| `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` | `Ran 3069 tests … OK (skipped=43)` | `unittest-all.log` |
| `WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial` | r31r34 10/10、r35r37 9/9、`ASSESS_FAIL=0`、`GATE-OK` | `r31-r37.log` |
| `bash scripts/tests/wf_runtime/full/run_all.sh --representative` | 52 单元（6 套件 + 2 流程 + 44 repro）`fail=0`、`GATE-OK` | `representative.log` |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green` | 12/12、`GATE-OK` | `repro-instance-task.log` |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both` | 1/1、`REPRO_ELIGIBLE=instance-task-phases`、`GATE-OK` | `repro-instance-task-phases-both.log` |
| 六项一致性校验 | 全绿（43 码 / 14 配置键 / 11 条转移） | `six-checks.log` |
| N05 外部 Git 身份环境隔离 | `N05` 通过 | `n05-external-env.log` |
| T02/T03 + 新增 R 单测 | 全部通过（R 单测 9 例） | `t02-t03-r-unit.log` |
| 独立 Git 核对脚本 | 完整提交区间/每笔 tree/Index/工作树/干净克隆全部通过 | `independent-git-check.log` |
| `build-wf-release.py --verify` | 按预期红（源码领先未升版本，发行树仍 0.0.83） | `release-verify.log` |
| `git diff --check` | exit 0 | `candidate-identity.txt` |

R01–R04 在 dev 候选上 4/4 通过；在不可变 `wf-v0.0.83` 上 0/4（修复前复现）。

## 4. 候选身份与独立复验

`after/candidate-identity.txt` 记录基线/产品提交、tag、发行树对象与摘要、工作区状态、
`git diff --check` 与关键文件 sha256。独立复验命令：

```bash
# 候选同一性
cat docs/workflows/wf/analysis/evidence/git-commit-recovery-r-2026-12-16/after/candidate-identity.txt

# 修复前/后对照（不可变历史来源 vs dev 候选）
python3 scripts/tests/wf_acceptance/run.py --only R01,R02,R03,R04 --deploy wf-v0.0.83   # 预期 0/4
python3 scripts/tests/wf_acceptance/run.py --only R01,R02,R03,R04                       # 预期 4/4

# 全量公开场景、全量单测、代表集、repro 与六项一致性校验
python3 scripts/tests/wf_acceptance/run.py
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
bash scripts/tests/wf_runtime/full/run_all.sh --representative
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
python3 scripts/validate-wf-docs.py
python3 scripts/wf-protocol-docs.py --check
python3 scripts/validate-wf-design.py
python3 scripts/check-wf-analysis.py
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py

# 独立原始 Git 核对（完整区间/每笔 tree/Index/工作树/干净克隆）
python3 docs/workflows/wf/analysis/evidence/git-commit-recovery-r-2026-12-16/after/independent_git_check.py
```

## 5. 未验证边界

- 已证明违规不在工具内自动改写历史；需要人合法处置（`git revert`/重置或恢复原字节）后重新
  核实，工具只给出口与事实，不自动生成补偿提交或伪造完成。
- 任务记录段失败后保存失败事实的提交本身若再次被分支策略/项目 hook 拒绝，会按同一规则如实
  报告两笔失败、不递归；本目录验证了实例侧第二笔失败，任务侧第一笔失败事实提交成功。
- 合法历史整合（squash/autosquash 保留消息令牌）无法与原始越权在无直接失败事实时区分：按
  `insufficient` 表达证据边界，不误判越权；直接证明的违规由持久化失败事实保持。
- 未运行独立复验会话；本目录为实施者原始输出，最终可用性由独立会话复跑后定档。
