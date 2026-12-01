# 执行计划

1. R1：`lock.py` 解析单一实现 + `session.Probe.stat_of` 复用；测试：含空格 comm 的合成 stat 行、`proc_state` 与 `Probe.stat_of` 对当前 pid 的 start 一致、活锚 alive。
2. R4：`writer._attach_probe` + `handover_accept(process_fact=)`；`cli._handover_accept` 传 `process_fact()`；测试：接收后 holder 含 session_anchor、探测 alive、接收方消失可复位。
3. R2：`tasks.ambiguous_human_ids` + `validate_plan_block` 判据；`check` 消费前守卫；测试：计划拒绝、遗留计划不消费决定、正常路径不变。
4. R3：`cmd_task_rework` 重试分支识别归档 R；测试：重试无重复记录、T 侧补完、归档 R 不动。
5. R5：机制稿 §4.2 一行同步；跑 `validate-wf-design.py`。
6. 收口：定向测试 + 受影响子集 + `run_all.sh --full`；台账自检；报告。

## 验证命令

- `python3 scripts/tests/wf_runtime/test_writer_dead_reset.py`
- `python3 scripts/tests/wf_runtime/test_rework_retry_archived.py`（新增）
- `python3 scripts/tests/wf_runtime/test_acceptance_identity.py`（新增）
- `python3 scripts/tests/wf_runtime/test_check_publish.py`、`test_rework_cursor.py`、`test_rework_reassess.py`
- `bash scripts/tests/wf_runtime/full/run_all.sh --full`（结果目录放临时存储，见交付说明）
- `python3 scripts/validate-wf-design.py`、`python3 scripts/check-doc-refs.py`、`python3 scripts/wf-protocol-docs.py --check`
