# 实施计划：wf 维护面与锁收敛（S5）

> 执行模式：DSH inline（主会话实现 + 自查，不派发 implement/check 子代理）。
> 阶段纪律：本任务只动维护面（install/repair/uninstall、maintenance、writer 维护字段、锁生命周期）与同批文档；不动业务写入、审查、任务状态、spec 对象选择。
> 提交纪律：每个子阶段完成后只做本地自查与定向验证；最终提交/归档只在用户明确同意后执行。

## 0. 启动前（只读）

- [ ] 读 `.trellis/spec/docs/wf-delivery-discipline.md` §19–§22、设计稿 §4.4/§7.1/§7.2/§7.3、机制稿 §4.5/§10.3/§10.5。
- [ ] 记录基线：`git status`、HEAD、`scripts/tests` 与 `run_all.sh --full` 的当前结果。
- [ ] 全域 `grep` 待收敛符号：`generation`、`checkpoint`、`maintenance_results`、`holder`、`.wf-lock`、`人工清理`。
- [ ] 确认三入口的自包含约束：`install.py` 不 import wflib；repair/uninstall 从 `.wf/bin/` 运行。

## 1. 子阶段 M1：维护标记与单一入口

- [ ] 新增 `.wf/.runtime/maintenance.json` 的读写/存活判定源块（三入口复制，算法一致）。
- [ ] `install.py` 的 acquire/abort/release 改用标记；`writer.json` 只读兼容，不再写 `state/generation/holder/checkpoint`。
- [ ] `repair.py` 的复位/处置：旧 `maintenance_results` 只读；新回执写 journal。
- [ ] `uninstall.py` 的 acquire/release 改用标记；回执写 journal。
- [ ] `wflib/maintenance.py` 增加“合并 journal + 旧 writer 回执、按 operation 去重”的读端。
- [ ] 定向验证：install/repair/uninstall 现有套件；新增“标记唯一/成功后删除/失败保留”断言。

## 2. 子阶段 M2：中断与并发

- [ ] 中断判定：标记存在 + 进程已消失 ⇒ `maintenance_pending`，facts 含 operation/kind/preview_digest/started_at；出口 `--resume` / `--abort`。
- [ ] `--resume`：只补未完成步骤，沿用原 operation/preview；`--abort`：写 `status=aborting`，保留现场，交人核对。
- [ ] 并发：第二个入口看到活动标记 ⇒ `WF_WRITER_BUSY`，facts 给持有 operation；不排队、不接管。
- [ ] 测试：进程消失模拟、并发第二入口、resume 只补未完成、abort 不改已落盘结果。

## 3. 子阶段 M3：锁生命周期

- [ ] 锁三态：缺失（按缺锁处理）、损坏（内容不匹配 ⇒ 明确出口，不自动覆盖）、持有（等待/超时事实）。
- [ ] uninstall：确认无活动标记且当前持锁 ⇒ 删除 `.wf-lock`，journal 记 `lock_removed=true`；否则保留并报告。
- [ ] 文案：去掉“卸载后需人工清理锁”的常驻步骤；保留“锁异常时人工核对”的异常出口。
- [ ] 测试：三态各一对允许/拒绝；卸载后锁删除/保留两分支；锁删除失败不报成功。

## 4. 子阶段 M4：文档与验收

- [ ] 设计稿 §4.4/§7.1/§7.2/§7.3：维护写者改为标记 + 锁 + journal；删除 `generation/preview/checkpoint` 的当前描述；旧 `writer.json` 标只读。
- [ ] 机制稿 §4.5/§10.3/§10.5：同步标记 schema、中断/并发/锁三态、回执合并。
- [ ] 实现稿：install/repair/uninstall 的入口表、状态短视图、D/G 交付表同步。
- [ ] 索引：按 `wf-design-revision-gate` 做词面/语义双列回扫；新增/删除条目同批登记。
- [ ] 验证：`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh`、`scripts/tests`、`run_all.sh --full`、`build-wf-release.py --verify`（发行树按人决定是否同批重建）。

## 5. 全量验证

```bash
/softwares/python/bin/python3 scripts/validate-wf-design.py
/softwares/python/bin/python3 scripts/check-doc-refs.py
./scripts/validate-skills.sh
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
bash scripts/tests/wf_runtime/full/run_all.sh --full
```

- 任一失败先诊断，不盲目重跑；失败命令、关键错误、影响、下一步写入回显。
- 全量 runner 通过后核对 `git status`，确认没有运行态/临时文件混入。

## 6. 最终交付检查

- [ ] PRD A1–A7 逐条有证据（命令输出/测试名/文档行号）。
- [ ] 新维护路径不再写 `generation/checkpoint`；旧 `writer.json` 只读兼容。
- [ ] 中断/并发/锁三态都有正反例；没有“删了旧断言但没有新契约”。
- [ ] 文档与代码一致；没有“写着已实现但代码没有”。
- [ ] 用户明确同意后才执行提交与归档；提交只暂存本任务路径。

## 7. 显式边界（先登记，实施时确认）

- 若“删除锁文件”无法安全判定无进程：退化为“只报告锁存在并给出口”，文档登记为显式边界，不阻塞 M1/M2/M4。
- 若三入口源块复制导致漂移：加 `--verify-maintenance-parity` 或测试内 source-block 比对，不引入运行时共享模块。
- 旧 `writer.json` 的 `maintenance_results` 写回处置仍保留；新回执只写 journal，不双写。

## 8. 执行记录（2026-12-07）

### M1 维护标记与单一入口（完成）

- 三入口（`payload/install.py`、`payload/bin/repair.py`、`payload/bin/uninstall.py`）各加一段逐字一致的维护标记源块（`# --- 维护标记` … `# --- 维护标记结束 ---`）：
  `maintenance_read/write/clear/alive/acquire/release/abort_marker`，字段 `{schema_version, operation, kind, preview_digest, head_before, scope, started_at, pid, boot_id, status}`。
- `install.py`：首装/补齐/升级三条维护路径改走标记；`writer.json` 只写兼容字段（缺失时建最小记录），不再写 `state/generation/holder/checkpoint`；成功后 `clear_legacy_writer_state()` 把旧 state 一次性清成 idle（不改 generation），回执只追加 journal。
- `repair.py`：复位先处理标记（活动 ⇒ busy；中断 ⇒ 清理并登记回执）；旧 writer 有 state 时才走旧复位；预览显示标记事实。
- `uninstall.py`：acquire/release 改标记；成功后追加 `kind=uninstall` 回执，并在确认无活动标记/持锁进程后删除 `.wf-lock`（回执记 `lock_removed`）。
- `wflib/writer.load()`：按 `operation` 合并 journal 与旧 `maintenance_results`（journal 优先）；`maintenance.append()` 保留 `result/kind/receipt_git_state/disposition/lock_removed`，不再丢 `result`。

### M2 中断与并发（完成）

- 活动标记 ⇒ `WF_WRITER_BUSY`；中断标记 ⇒ `WF_WRITER_BUSY` + `facts.maintenance_pending=true`，不自动清理。
- install/upgrade/uninstall 以 `allow_interrupted=True` 重入：沿用原 operation、刷新 pid/boot_id/started_at，记 `resumed_from`；repair 走“清理中断标记”出口。
- 测试：`test_maintenance_marker.py`（源块一致、取得/释放、活动忙、中断 pending、显式续做、非法标记）。

### M3 锁生命周期（完成）

- 正常维护只创建不删除；uninstall 确认无活动标记且当前持锁后删除 `.wf-lock`，失败保留并报告。
- 锁错误文案去掉“人工核实后删除该文件”，改为“按 facts 核对；不自动覆盖或删除”。
- 设计稿 §4.4/§7.1、机制稿 §4.1/§10、实现稿布局与运行态表同步。

### M4 文档与验收（进行中）

- 设计稿 §4.4：维护写者改为“维护标记”、维护持久化改 journal、锁生命周期改 uninstall 可删；§8.2 场景行改名“锁生命周期”。
- 机制稿 §1.4 记录表新增维护标记、§4.5 回执改为 journal 为主、§10.2 锁行与 gitignore 裸行同步；索引行 134 改“维护标记”。
- 实现稿：目录总览、运行态表、锁行同步。
- spec 新增 §23（维护标记与锁生命周期契约）。
- 测试更新：`test_w3_hooks_sync`（读 journal）、`test_review5_mechanisms`（旧 state 清 idle、代次不变）、`test_release_maintenance`、`r59/r70/r83`、`repro/repair-controlled-apply`、`repro/uninstall-records-maintenance`、`repro/rework-interrupt-resume`。

### 验证

- `scripts/tests`：`Ran 2640 tests ... OK (skipped=43)`。
- 全量 runner：147 执行单元（57 套件 + 5 流程 + 85 repro），`fail=0`，`GATE-OK`（2026-12-07 最终运行）。
- 文档闸门：`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh` 通过。
