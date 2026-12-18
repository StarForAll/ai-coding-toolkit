# P4 真实计时对比

基线：`HEAD e4d014eb`，本机 Python 3.13，普通临时文件系统。计时只用于证明本轮两处提前返回/缩小扫描面的收益，不作为性能承诺。

## 1. `scope.cross_task_conflicts` 只扫活动区

方法：临时项目构造 3000 条 `.wf/tasks/archive/2026-12/<task>/task.json`（全部 `status=archived`、`terminal=normal`、带未处置 WIP），另用 mock 固定 `uncommitted_paths=["pkg/a.py"]`，对同一当前任务调用 `cross_task_conflicts` 3 次取均值。旧口径通过临时替换 `_iter_task_records` 为 `tasks.iter_tasks(root)`（含归档）模拟。

| 口径 | 平均耗时 |
|---|---:|
| 旧：读入并解析全部归档后再跳过 | 0.0573 s |
| 新：`include_archived=False` 只扫活动区 | 0.0060 s |

本次实测约 **9.59×** 加速；收益来自不再解析 3000 条归档记录。被引用的归档祖先仍由 `rework_of` 链按需 `load_task` 解析。

## 2. `runs._content_identity_problems` blob 命中后跳过摘要

方法：临时 Git 仓库写入 32 MiB 文件并提交，构造 `step_artifact` 记录（`git_blob` = HEAD 的 `mode:blob`），同一路径调用 5 次取均值。旧顺序在本地复刻：先算 `_head_file_digest`/`_record_file_digest` 再判 blob。

| 口径 | 平均耗时 |
|---|---:|
| 旧：blob 判定前先算两份摘要 | 0.2423 s |
| 新：blob 已匹配即 `continue` | 0.0772 s |

本次实测约 **3.14×** 加速；未匹配的 blob 仍计算摘要并保留原有拒绝 facts。
