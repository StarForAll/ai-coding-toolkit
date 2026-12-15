# 候选验收证据包（2026-12-15，作者侧）

本目录固化**当前候选**（HEAD `c9b0ab74` + 工作区改动）在本环境跑出的原始证据，供**不能创建进程**的
复验会话做只读核对：这里不是结论摘要，而是可以直接读、可以直接 `sha256sum`/`grep` 的文件。

> 证据属 **authoring 侧**材料：不进发行清单、不投放目标项目、不参与运行时逻辑。
> 复验方仍应在**能执行**的环境里按 `docs/workflows/wf/analysis/acceptance-matrix.md` §24.3 自己复跑后定档。

## 内容

| 文件 | 内容 |
|---|---|
| `verification.log` | 一次串行验证的完整原始日志（公开入口验收 79 场景逐条 `[PASS]`/`[FAIL]` + 各段 `EXIT:*` 行；机制单测；`--subset`；`--representative`；两条 repro） |
| `git-identity.txt` | 生成时工作区的 `git rev-parse HEAD`、`git tag --points-at HEAD`、`git status --porcelain`、`git diff --check`（exit 0）、运行时与验收/矩阵文件的 `sha256sum` |
| `sample/installation.json` | 一次真实 dev 部署的目标项目安装清单（`version=0.0.0-dev`；84 个资产条目，其中 30 个 `.wf/lib/wflib/` 模块 = 源码树全部 30 个模块；含摘要与映射） |
| `sample/run-record.json` | 该样例实例**已提交到 HEAD** 的实例记录（`git show HEAD:<record>` 原字节） |
| `sample/git-log.txt`、`sample/git-show-closing.txt`、`sample/head-paths.txt` | 该样例项目的提交序列、结案提交的 `--stat`、结案提交的逐路径改动（`--no-renames`） |
| `sample/run-id.txt` | 样例实例 id（与 `run-record.json` 对应） |
| `MANIFEST.sha256` | 本目录全部文件的摘要 |

## 只读核对（不需要运行 wf）

```bash
cd docs/workflows/wf/analysis/evidence/final-candidate-2026-12-15
sha256sum -c MANIFEST.sha256

# 结论行的原文（不是转述）：
grep -n "合计 79 个场景" verification.log        # 79 通过 / 0 未通过
grep -c "\[PASS\]" verification.log              # 79
grep -c "\[FAIL\]" verification.log              # 0
grep -n "^EXIT:" verification.log                # 六段全 0
grep -n "Ran 3007 tests\|^OK (skipped=43)" verification.log
grep -n "ASSESS_FAIL=0\|REPRO_PASSED=12\|REPRO_PASSED=1$\|REPRO_ELIGIBLE=instance-task-phases" verification.log

# 真实产物（样例项目）：
python3 -c "import json;d=json.load(open('sample/run-record.json'));print(d['terminal'], d['action']['state'], d.get('closing',{}).get('record_group'))"
head -5 sample/git-show-closing.txt; cat sample/head-paths.txt
python3 -c "import json;d=json.load(open('sample/installation.json'));print(d['version'], len(d['assets']), sum(1 for a in d['assets'] if '/lib/wflib/' in a['target']))"   # 0.0.0-dev 84 30
```

## 重新生成（需要能执行进程）

```bash
python3 scripts/tests/wf_acceptance/run.py                                  # 79/79
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
bash scripts/tests/wf_runtime/full/run_all.sh --representative
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
```

`sample/` 里的目标项目来自一次真实临时项目（`wf-dev-deploy.py` 部署候选源码 → 建实例 → Check → 归档 →
`run finish --decision` → `persisted=true`），生成后临时项目已清理；文件里的 `/var/tmp/...` 路径是该次
临时项目的绝对路径，属原始证据，未改写。
