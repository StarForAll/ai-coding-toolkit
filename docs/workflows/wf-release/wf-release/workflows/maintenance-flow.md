# 维护流程（maintenance-flow）

> 安装、升级、受控修复与退出。维护由人直调、预览 + 预览指纹确认（`--preview-digest`、终端输入 8 位指纹，或交互终端输入 `y` 确认当前预览），不以会话绑定授权；
> 变更持久化按 `.wf/install/maintenance.jsonl` 的 append-only 回执派生；运行态只有 `.wf/.runtime/maintenance.json` 标记。
> 维护面与运行期分开：**安装/升级**需要系统级 `wf`（由它解析发行身份）；**修复/退出**在项目内
> 有自含单文件入口（`.wf/bin/repair.py`、`.wf/bin/uninstall.py`），系统命令卸载后仍可直接运行。
> 这里说的都是维护动作——日常控制流走 `.wf/bin/wf.py`，不依赖系统命令。

## 控制记录（control：维护面的留痕，缺了不阻断写入；本流程没有 required 门禁）

### control.asset.apply [record · repeatable]

- 时点：安装/升级应用结束
- enforcement: 系统级 `wf upgrade` → `<发行根>/install.py::run_upgrade`（首次安装由 `wf install` 调同一 `install.py`；`--export-deviations` 为只读子操作，不取维护标记、不应用升级）
- 动作：按发行清单投放 `.wf/` 资产与 skill 根，逐路径登记 O/L/N 与决定，完成后自检。
- 出口：偏离/未知文件 → `WF_ASSET_DECISION`；同版异内容 → `WF_RELEASE_CONFLICT`。

### control.repair.apply [record · repeatable]

- 时点：受控修复应用结束
- enforcement: 系统级 `wf repair` 或直接运行已安装版本的 `.wf/bin/repair.py`（同一自含单文件，不导入 `wflib`；缺该文件时从对应发行重取）
- 动作：预览 → 预览指纹确认（`--preview-digest`、终端输入 8 位指纹，或交互终端输入 `y` 确认当前预览）→ 同锁重核 → 恢复可证明的记录/锚点事实（锁只串行化记录更新）→ 回执。
- 维护标记存在时只作可见提示并只阻断维护/资产替换写；普通任务写入照常，相关写按入口提示续做或 repair。维护标记存在即表示上一次维护未完成；同一种维护命令重跑即续做，按标记事实判断而不探测 PID/boot_id。决定结束本次维护时运行 repair 预览；确认后在同一个 flock 保护下备份原始字节及预览回执，再隔离标记。预览可见实际锁是否正被占用。
- 普通运行期写入口持 `.wf-lock` 共享锁并按显式对象取对象级锁；发现空锁或固定标记前缀时以排他锁补写标记后再降为共享。未知锁须用 repair 预览与确认，备份原文后在同一 inode 重建。对象级锁文件位于 `.wf/.runtime/locks/`（运行态，随 `.wf/.runtime/` 忽略）；保留 `/.wf-lock` 忽略规则，避免锁进入 Git。
- 项目级执行器键失效时，见 session-flow 的 `repair --unset-python-executable` 恢复路径。
- 系统命令和项目内脚本各自随版本安装。系统层因旗标未知拒绝时，先用已安装版本的独立脚本核对帮助，并在该入口完成预览与确认。

### control.uninstall.apply [record · repeatable]

- 时点：卸载应用结束
- enforcement: 系统级 `wf uninstall` 或直接运行已安装版本的 `.wf/bin/uninstall.py`（同一自含单文件；`--purge` 单独确认；缺该文件时从对应发行重取）
- 动作：移除精确登记的资产与托管段，保留数据、安装记录与 `/.wf-lock` 忽略行。
- 出口：锁或维护标记不可核时只在预览范围内退出，不伪造状态；报告锁的人工清理顺序。
