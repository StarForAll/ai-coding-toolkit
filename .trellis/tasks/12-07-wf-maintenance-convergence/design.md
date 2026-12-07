# 技术设计：wf 维护面与锁收敛（S5）

## 1. 目标架构

### 1.1 维护标记

`.wf/.runtime/maintenance.json`（运行态，gitignore）：

```json
{
  "schema_version": 1,
  "operation": "install-<uuid> | upgrade-<uuid> | repair-<uuid> | uninstall",
  "kind": "install | upgrade | repair | uninstall",
  "preview_digest": "sha256:...",
  "head_before": "<HEAD 或 null>",
  "scope": {"maintenance": "<kind>", "paths": ["..."]},
  "started_at": "...",
  "pid": 12345,
  "boot_id": "...",
  "status": "running | aborting"
}
```

- **唯一来源**：维护持有只由该标记表达；`writer.json` 不再写 `holder/generation/checkpoint`。
- **原子写**：`records.atomic_write` 同型（临时文件 + rename）；install 自包含一份。
- **可丢弃**：标记丢失不阻断业务；存在且活动才阻断第二个维护入口。

### 1.2 获取与释放

```
acquire(root, kind, preview_digest, head_before, scope):
  lock.acquire(root)                      # .wf-lock 只保护标记/回执的原子写
  marker = read(.wf/.runtime/maintenance.json)
  if marker and alive(marker): busy(holder=marker)
  if marker and not alive(marker): pending(marker)   # 不自动清
  write(marker)
  release lock
```

- `alive(marker)`：同机同 boot_id 且 PID 存在 ⇒ 活动；否则视为中断。
- 中断的处置只有两个出口：`--resume`（沿用 operation/preview，只补未完成步骤）或 `--abort`（写 `status=aborting`，保留现场，交人核对）。两者都要人确认。
- 释放：回执先追加 journal，再删除标记；删除失败保留 `status=aborting` 事实，不假装成功。

### 1.3 回执

`.wf/install/maintenance.jsonl` 保持不变（提交层、append-only）。新回执字段：

```json
{"operation": "...", "kind": "install", "preview_digest": "sha256:...",
 "head_before": "...", "changes": [{"path": "...", "before": "...", "after": "..."}],
 "result": "applied_pending_commit | persisted | disposed", "at": "..."}
```

- 读端合并 `journal` 与旧 `writer.json.maintenance_results`，按 `operation` 去重，journal 优先。
- `maintenance.json` 不承载持久证据；删掉它不影响“是否已提交”的判断。

### 1.4 三入口共用

三个入口都是“单文件、仅标准库、不 import wflib”：

- `install.py`：发行根入口，安装前目标项目没有 `.wf/bin/`。
- `repair.py` / `uninstall.py`：`.wf/bin/` 下的独立入口，坏运行时仍可达。

因此**不新增跨文件 import**；把 acquire/release/中断判定写成一段固定源块，三处复制，并新增 `--verify-maintenance-parity`（或测试内 source-block 比对）保证算法一致。与现有 `--verify-token-parity` 同型。

### 1.5 锁生命周期

- 路径不变：`<项目根>/.wf-lock`（设计稿 §4.4 固定保留路径）。
- 正常维护不删除锁；uninstall 在以下条件同时成立时删除：
  1. 无活动 `.wf/.runtime/maintenance.json`；
  2. 当前进程持有锁（说明没有其他持锁者）；
  3. 人确认卸载范围。
- 删除后写 journal 事实 `lock_removed=true`；不删除 `.wf/` 数据。
- 锁缺失按缺锁处理（不阻断）；损坏（内容不是 `wf-lock-v1\n`）给“人工核对后移走”出口，不自动覆盖；被占用按现有等待/超时事实。
- 文档去掉“卸载后需人工清理锁”的常驻步骤；保留“锁异常时人工核对”的异常出口。

### 1.6 旧 writer.json 兼容

- 读：`state/generation/holder/checkpoint/maintenance_results` 只作历史事实。
- 未结维护组：`repair --dispose` 仍可读旧 `maintenance_results` 并写回处置；写回只改该数组，不复活 `generation`。
- 新维护不写 `writer.json`；若旧记录 `state=recovering`，新入口把它投影为 `legacy_maintenance` 事实，不自动复位。

## 2. 数据流

```
install/upgrade/repair/uninstall
  -> acquire(marker)            # 锁内
  -> 预览/确认（人签/令牌）
  -> 应用变更（锁外长操作）
  -> 追加 journal 回执
  -> release(marker)            # 锁内删除
  -> 失败：marker 保留 + status=aborting；重入给 resume/abort
```

## 3. 兼容与迁移

- 旧 `writer.json` 只读；不批量改写。
- 旧 `maintenance_results` 与新 journal 合并读取，按 operation 去重。
- 旧锁文件内容匹配 `wf-lock-v1\n` 时复用；不匹配按损坏处理。
- 不迁移历史回执；新回执只写 journal。

## 4. 取舍与风险

- **PID 存活判定**：跨容器/重启不可靠，故加 `boot_id`；无法判定时按“中断”处理，交人选择，不自动清理。
- **锁删除**：删除锁文件会让旧持有者与新进程锁不同对象；只在 uninstall 且确认无活动标记/无其他持锁者时执行，失败则保留并报告。
- **复制源块**：三入口复制同一算法，靠 parity 测试防漂移；不引入运行时共享模块。
- **测试面**：先加新契约的正反例（中断/并发/锁三态），再改旧 `writer.json` 断言，避免“删了旧断言但没有新契约”。

## 5. 回滚

- 按子阶段独立提交候选；回滚以 `git diff` 为空为判据。
- 旧 `writer.json` 读取路径保留，回滚不需要数据迁移。
- 若锁删除无法安全判定，退化为“只报告并给出口”，在文档登记为显式边界，不阻塞其余收敛。
