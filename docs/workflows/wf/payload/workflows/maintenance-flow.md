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
- 动作：预览 → 预览指纹确认（`--preview-digest`、终端输入 8 位指纹，或交互终端输入 `y` 确认当前预览）→ 同锁重核 → 恢复可证明的记录/锚点事实（不读、不改 writer 或旧会话绑定文件；锁只串行化记录更新）→ 回执。
- 出口：记录不可解析 → `WF_RECORD_INVALID`；历史不明 → `WF_HISTORY_UNRESOLVED`。损坏或状态未知的维护标记只作诊断、**不能自动清理**：保留原文，由人核对后移走，不推荐必然失败的 repair 清理。
- 锁对象不可识别时的处置：`.wf-lock` 不存在时以**排他创建**方式新建并写入标记；已存在时只有「普通文件、真实落点属于项目根、内容完整等于 `wf-lock-v1\n`」三条同时满足才复用；**空文件或部分标记一律交人核实**，普通入口不认领、不覆写，输出 `WF_CAPABILITY_UNAVAILABLE`（facts 记标记不完整与路径）。人工清理顺序为「确认无 wf 进程 → 删除 `.wf-lock` → 重新运行入口」，入口会重新排他创建。**`/.gitignore` 的 `/.wf-lock` 行由安装器维护、继续使用时保留**：继续用 wf 的项目删掉该行会让重建的锁变成未跟踪文件，作为无关外来路径出现在后续开工/Check 的 `ignored_foreign` 报告里（不阻断，但不再被忽略规则挡在提交面外）；只有卸载/清除且不再运行入口时才随锁文件一并移除该行。

### control.uninstall.apply [record · repeatable]

- 时点：卸载应用结束
- enforcement: 系统级 `wf uninstall` 或直接运行已安装版本的 `.wf/bin/uninstall.py`（同一自含单文件；`--purge` 单独确认；缺该文件时从对应发行重取）
- 动作：移除精确登记的资产与托管段，保留数据、安装记录与 `/.wf-lock` 忽略行。
- 出口：锁或维护标记不可核时只在预览范围内退出，不伪造状态；报告锁的人工清理顺序。
