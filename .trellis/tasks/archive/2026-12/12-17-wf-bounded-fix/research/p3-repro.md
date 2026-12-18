# P3 复现与修复证据

## 修复前复现（基线逻辑）

临时项目：`.wf/tasks/t1-task/task.json` 为 `{ broken`，来源文件为合法 JSON。

```bash
python3 docs/workflows/wf/payload/bin/repair.py --project <tmp> \
  --restore .wf/tasks/t1-task/task.json --from <tmp>/src.json --json
```

实际输出：先打印人类可读预览文本，随后 `ok()` 对包含 `__fresh__` lambda 的 `preview` 做 `json.dumps`，抛出：

```text
TypeError: Object of type function is not JSON serializable
```

普通预览 `repair.py --project <tmp> --json` 同样先打印预览文本，再输出 JSON，stdout 不是单一 JSON 对象。

## 修复后验证

- 记录恢复 `--json`：stdout 可被 `json.loads`，顶层键为 `code/facts/message/ok`，`facts.preview` 不含 `__fresh__`。
- 普通预览 `--json`：stdout 可被 `json.loads`，无前置文本。
- 错误指纹/缺失确认仍返回结构化 blocker；应用路径仍在锁内重算预览并比对摘要。

对应测试：`scripts/tests/wf_runtime/test_repair_restore.py` 的 `test_*_preview_json_*`、`test_restore_wrong_fingerprint_is_rejected`。
