# B0 基线（只读）

采集时间：2026-12-11（任务启动时）。目的：出现回归时区分"本来就有"与"本次引入"。

| 命令 | 结果 |
|---|---|
| `git status --short` | 仅 `?? .trellis/tasks/12-11-wf-controlflow-truth-convergence/`（规划产物） |
| `git log -1 --oneline` | `f8a18af0 chore(wf): release 0.0.63` |
| `python3 scripts/validate-wf-design.py` | 退出 0；引用 601；二值 93/93；三档 13/13；输入摘要 4/4；定义 866 行 / charter 131 行；定义位点 53+7；索引 147 行；消费点缺项 0；定义命中 100% / 消费点命中 100%；引用检查残差 2 行 |
| `python3 scripts/validate-wf-docs.py` | `OK: wf docs consistent with CLI/help surface`，退出 0 |
| `./scripts/validate-skills.sh` | `OK: validated 25 skill(s) + spec cross-check passed`，退出 0 |
| `python3 -m unittest scripts.tests.test_validate_wf_design` | 19 tests OK |

## 变更边界（执行前写明）

- **最小行为缺口**：验证子进程的环境删除面（按 `WF_` 前缀整族）大于注入面（`bin/wf.py` 只注入 2 个名字、清掉 1 个旧键）；`WF_VERIFICATION_UNREADY` 三个产生点各给一份出口，其中开工点没有出口、归档点只有一条。
- **行为所在位置**：`payload/lib/wflib/check.py`（`_run_argv` 的环境、Check 的就绪拒绝）、`payload/lib/wflib/tasks.py`（开工验证的环境与就绪拒绝、归档前就绪拒绝）。
- **预计改动文件**：上述两个模块 + `scripts/tests/wf_runtime/` 两个用例文件。
- **明确不做**：不改判定阈值、不改出错码、不改 `verification_timeout_seconds` 语义；不重构无关代码。

## 执行中发现的设计偏差（登记，不改设计稿正文）

`design.md` D10 把 `lock.stat_fields/stat_record/proc_state/proc_start` 列为"零消费者"并计划删除，
但 `.trellis/spec/docs/wf-delivery-discipline.md` §27（2026-12-10 第二批）明确写着它们服务
`_holder_line()`（`WF_WRITER_BUSY` 诊断），"不要按测试专用删除"；§25 的保留项清单同样列出
`writer.save/maintenance_acquire/release/holder_ref`。

按 PRD AC13 的验收口径（被删符号必须在 `docs/workflows/wf/payload scripts` 中零命中，排除 tests），
这些符号**不满足删除条件**：`scripts/wf-dev-deploy.py` 是 `writer.*` 的真实消费者，而该脚本不在
design §1 不变量 7 的交付路径内。B4.2 时按"逐符号 grep 结果"决定：产品路径有命中即保留并改注为
维护面辅助，只有真正零命中的符号才删。
