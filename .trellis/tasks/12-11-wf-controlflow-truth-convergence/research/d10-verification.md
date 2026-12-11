# D10 逐符号复核（2026-12-11）

复核口径：`grep -rn '<symbol>' docs/workflows/wf/payload scripts --include=*.py | grep -v '/tests/'`
（PRD AC13 的产品路径），再读调用点确认是活调用还是同名副本。

| 符号 | grep 结果 | 判定 |
|---|---|---|
| `lock.stat_fields` | `lock.py:222` 定义、`:242` `stat_record` 调用 | 活实现（内部链） |
| `lock.stat_record` | `lock.py:239` 定义、`:252` `proc_state` 调用 | 活实现（内部链） |
| `lock.proc_state` | `lock.py:245` 定义、`:262` `proc_start` 调用 | 活实现（内部链） |
| `lock.proc_start` | `lock.py:260` 定义、`:126` `_holder_line` 调用；repair/uninstall 各有自含 `_proc_start` 副本 | 活实现 |
| `lock._holder_line` | `lock.py:124` 定义、`:101` `_write_mark` 调用；`_holder_detail` 读回 `holder pid=…` 行 | 活路径：**每次取锁写持锁者事实**，`WF_WRITER_BUSY` 诊断依赖它 |
| `writer.initial_record` | `writer.py:28` 定义；`scripts/wf-dev-deploy.py:395` 调用 | 开发工具消费 |
| `writer.maintenance_acquire` | `writer.py:110` 定义；`scripts/wf-dev-deploy.py:396` 调用 | 开发工具消费 |
| `writer.holder_ref` | `writer.py:106` 定义、`:122` writer 内部调用 | 活实现（内部） |
| `writer.bump` | `writer.py:98` 定义；`wf-dev-deploy.py:488` 调用 | 开发工具消费 |
| `writer.save` | `writer.py:135` 定义；`wf-dev-deploy.py:400/483/488/493` 调用 | 开发工具消费 |
| `writer.release` | `writer.py:127` 定义；`wf-dev-deploy.py:492` 调用 | 开发工具消费 |
| `gates.debug_repeat_triggers` | `gates.py:200` 定义（桩，恒返回 `[]`）；产品零调用，只有 `test_debug_threshold_lazy:68` | **死代码**（测试消费者） |
| `fingerprint.touch_paths_digest` | `fingerprint.py:51` 定义；`check.py:393` 产品调用；函数体与 `paths_digest` 逐字节同构（同 `records.H("wf-check-paths-v1", ordered)`） | **重复实现**（唯一产品消费者可换） |
| `decisions.UnknownDomain` | `decisions.py:57` 定义、`:65` `domain()` 抛出；`cli.main` 无专门分支 → 通用 `except Exception` → `internal error` + exit 70 | **可用性缺陷**（结构化错误缺失） |
| `task.write_mark` | 写：`tasks.py:2428/9390`；读：`tasks.py:7632`（action head）、`projection.py:135`（K9 写链核对） | 参与核对 |
| `authorize.original_digest` | 写：`authorize.py:182`；读：`review.py:3071`（`export_decision` 旧标签回退）、`cli.py:3199`（`authorize show` 投影） | 参与外发确认绑定 |
| `waiver.attestation_digest` | 写：`cli.py:3401`；读：`judgments.py:228`（缺它即问题） | 存在性参与判定 |
| 排除声明 `attestation_digest` | 写：`scope.py:854/913`、`review.py:1890`、`attestation.py:69`；无人比对 | 只作审计事实 |

## 结论（对 design D10 的处置）

- **spec 正确、D10 错**：`lock.stat_*`、`writer.*` 两组。删除会破坏 `WF_WRITER_BUSY` 的持锁者诊断与 `scripts/wf-dev-deploy.py`；后者不在 design §1 不变量 7 的交付路径内。
- **D10 正确**：`gates.debug_repeat_triggers`（删）、`fingerprint.touch_paths_digest`（合并到 `paths_digest`）、`decisions.UnknownDomain`（顶层捕获转 `WF_RECORD_INVALID`）。
- **D10 的字段降级错**：`write_mark`、`authorize.original_digest`、`waiver.attestation_digest` 都参与核对/绑定，不能标"不参与判定"；只有排除声明 `attestation_digest` 是纯审计事实。
