# Implement：wf 控制流框架修正

## 顺序

1. **A3 崩溃点**（最小、独立）：`tasks.py` 局部 `prd_digest` 改名；`_combined_replan_invalidate` 候选加 `normalized_plan_version`。验证：`tmp/repro-a2.py::a3` 不再 rc=70；跟随草稿返回 `WF_OK`；错误摘要返回结构化 `WF_RECORD_INVALID`。
2. **A2 决定对象**：`cmd_task_rework` 加 `decisions.subject_mentions`。验证：`tmp/repro-a2.py::a2` 返回拒绝且 T/writer 不变。
3. **A1 交接续做**：抽 `_pending_rework`；重排交接写入与动作完成顺序；`suspended` 分支只在有同名 R 时续做；重入不重复建 R/追加 sequence。验证：`tmp/repro-a1.py` 中断后重跑完成交接；`repro/task-rework-handover.py` 与 `repro/task-rework.py` green。
4. **A4 manual 草稿**：复用 `_verification_content_digest`。验证：`tmp/repro-a2.py::a4` 两项摘要相等。
5. **A5 notes 预检**：缺失即抛同一 `CheckError`。验证：`tmp/repro-a2.py::a5` 计数为 0，补 notes 后为 1。

## 断言与测试

- 新增/修改 `scripts/tests/wf_runtime/test_rework_resume.py`（或并入既有 `test_rework_reassess.py`）：
  - 中断后续做：单 R、paused、handoff.wip、writer idle、`resumed=true`；
  - 外来 subject 拒绝且状态不变；
  - 已完成交接重入幂等（不新建 R）。
- `scripts/tests/wf_runtime/test_combined_replan_crash.py`：错误摘要返回 `WF_RECORD_INVALID` JSON；跟随草稿成功。
- `test_manual_digest_scope.py` 增断言：draft manual `content_digest == item_content_digests[id]`。
- `test_check_notes_precheck.py`：缺 notes 不执行验证命令。
- 每条断言在回退注入后必须变红。

## 验证命令

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
WF_SUITES="<受影响套件>" bash scripts/tests/wf_runtime/full/run_all.sh --repro green
bash scripts/tests/wf_runtime/full/repro/run.sh --no-build --mode green --group review
```

## 收口

- `git diff` 自查：无版本号、无 `wf-release/`、无 `wf-framework-*.md`、无 `.trellis/` 运行态。
- 提交与归档等人同意。
