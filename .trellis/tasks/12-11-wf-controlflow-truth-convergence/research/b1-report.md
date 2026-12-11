# B1 报告：机制低风险批（R2 / R11）

## 改了什么

| 步骤 | 文件 | 改动 |
|---|---|---|
| B1.1 | `payload/lib/wflib/check.py` | 新增 `VERIFICATION_INJECTED_ENV（原 `WF_INJECTED_ENV`，改名避免被协议不变量当成原因码） = (WF_PROJECT_ROOT, WF_BOOTSTRAP, WF_PROJECT)` 与 `clean_verification_env()`；`_run_argv` 改用它（唯一实现） |
| B1.2 | `payload/lib/wflib/tasks.py` | 开工验证改调 `check_mod.clean_verification_env()`，删除本地前缀清空副本 |
| B1.3 | `check.py`、`tasks.py` | 新增 `verification_unready_facts()`（三条并列出口）；Check 就绪拒绝、开工就绪拒绝、归档就绪拒绝三处改用它 |
| B1.4 | `scripts/tests/wf_runtime/` | 新增 `test_verification_env.py`（4 例）；`test_optional_verification_readiness.py` 扩 3 例（共用出口、开工产生点三条出口、三处产生点共用助手的源码契约） |

`git diff --stat`（本次批）：

```
docs/workflows/wf/payload/lib/wflib/check.py       | 39 ++++++++++++++++++--
docs/workflows/wf/payload/lib/wflib/tasks.py       | 13 ++++---
.../test_optional_verification_readiness.py        | 42 +++++++++++++++++++++-
scripts/tests/wf_runtime/test_verification_env.py  |   新增
```

## 验证

| 命令 | 结果 |
|---|---|
| `python3 -m unittest scripts.tests.wf_runtime.test_verification_env` | 4 tests OK |
| `python3 -m unittest scripts.tests.wf_runtime.test_optional_verification_readiness` | 7 tests OK |
| `python3 -m unittest scripts.tests.wf_runtime.test_check_prepare_next` | 8 tests OK |
| `test_start_verification_manual_digest` / `test_start_verification_action` / `test_review5_mechanisms` | OK |

行为断言方式：新用例真的把子进程拉起来（`python -c` 自检），断言 `WF_TEST_MODE` 在、三个注入名不在；开工与 Check 两条执行路径各一例。

## 发现与待办（后续批次）

- 机制稿 `wf-framework-mechanism.md:1012` 的错误码表仍写单条出口（"补真实来源/设施后重新解析"）。R11 的实现已给三条，B3 文档批同批对齐该行。
- design D10 与 `wf-delivery-discipline.md` §25/§27 冲突（`lock.stat_*`、`writer.save/maintenance_acquire/release/holder_ref` 的真实消费者）。B4.2 按逐符号 grep 结果处置，已记入 `b0-baseline.md`。

## 回滚点

`git diff > /tmp/b1.patch`（未生成快照时可用 `git checkout -- <上述三个文件>` + 删除新测试文件回退；本任务不提交）。
