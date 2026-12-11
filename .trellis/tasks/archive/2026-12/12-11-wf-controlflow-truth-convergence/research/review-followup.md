# 外部审查意见的核实与处置（2026-12-11 第二轮）

外部审查提出 4 组问题。逐条核实与处置如下（全部以代码/文档实测为准，不以意见为准）。

| # | 意见 | 核实 | 处置 |
|---|---|---|---|
| a1 | 设计稿「准备通道退役」只改半批，§5.7 同节自相矛盾 | **成立**。设计稿 10+ 处仍把准备记录写成现存机制：§1.3（调用权表/显式对象/机制入口清单）、§3 路线、§4.1 路由表、§4.4、§5.3（写者/记录分类）、§5.7（唯一定义段）、§8.1、§8.2 场景行与夹具说明 | 统一改为「定义校验通道」语义：删除准备记录/准备授权/准备进度的当前态表述，保留 legacy 只读说明；§5.7 两段合并去重；§8.2 场景行改名「定义校验与自举」并同步机制稿 §12.2/§12.3 映射；索引 10 行词面/语义列回写 |
| a2 | `states.json` 的 next 仍建议 `definition prepare` | **成立**。`next_by_position.session` 是空会话第一条可见指引，照做会 `WF_USAGE_INVALID` | 改为「先起草定义并用 `definition validate` 校验，再 `run create`」；并在 `validate-wf-docs.py` 增加机检：states 文本里 `` `definition <子命令>` `` 必须存在于 `cli.SUBACTIONS["definition"]` |
| a3 | 设计稿「预览令牌」未随机制稿改为「预览指纹」 | **成立**。§1.3 仍写“须交互终端确认并输入预览令牌”，与实现的 `--preview-digest` 非交互路径相反；§8.1 交付清单仍列“预览令牌的签发与校验” | §1.3/§8.1 改为预览指纹（`--preview-digest` 或终端输入二选一）；design/mechanism 全文 `预览令牌` 清零；`validate-wf-design.py` 增加退役词机检（`definition prepare`、`预览令牌`，机制稿 §13 历史附录豁免） |
| a4 | `writer.*` 零运行时调用且四份副本是漂移源 | **部分不成立**。`writer.initial_record/maintenance_acquire/bump/save/release` 有真实消费者 `scripts/wf-dev-deploy.py`（开发工具面）；install/repair/uninstall 的副本是**发行约束**（单文件自含、不导入 wflib），按 design §1.3/§17.5 不合并 | 不做删除/合并；把“副本漂移”转成机械检查：`build-wf-release.py --verify-token-parity` 现在额外逐字比对 `preview_confirmation`/`maintenance_acquire`/`maintenance_release`/`_proc_start` 的跨脚本源文本（今日 3/3/3/2 份一致），并自报结果 |
| b | 与 a1/a2 重复（空会话提示 + 设计稿矛盾） | 与 a1/a2 相同 | 同上 |

## 修正过程中新发现并同批修掉的问题（避免“遗留”）

1. 设计稿 §5.7 两段重复 legacy 说明、尾句仍写“准备中断…不将准备记录当作执行授权” → 去重并改成只读校验语义。
2. 机制稿 §1.2 `ObjectRef.kind` 仍把 `preparation` 当普通 kind → 标注 legacy 只读。
3. 机制稿 §2.2（L576）仍写“未绑定 start 取得 preparation scope、保存校验结果、准备 WIP 释放” → 改为只读校验语义。
4. 机制稿 §7.2 标题与正文仍是准备流程 → 改为「定义校验与创建」，校验只读、无记录、不处置工作区。
5. 机制稿 §9.1 仍要求 `excluded-scope` 必填且覆盖四类敏感面 → 改为 `read-scope` 必填、`excluded-scope` 旧字段忽略；设计稿 §6.5 的报告字段清单同改。
6. 机制稿 §1.4 准备记录表行、§4.3 WIP 段、§12.1 D03/D11、§12.3 差异行、§12.2 G05/F0 场景名 → 全部改到定义校验/legacy 口径。
7. `instance-flow` 把 `definition validate` 写成 `control.definition.validate` 控制步骤 → 校验只读、不写 action，不是控制步骤；折回「定义文件（入口）」小节。
8. `repair.py` 恢复路径的确认改走 `preview_confirmation` 后，非 TTY 管道 stdin 不再是确认通道 → 测试改用 `--preview-digest`；这使三脚本的确认通道统一为“指纹旗标或 TTY”（与 design D11 一致），不是新增限制。

## 新增加的机械守卫（把该机械化的转成机制）

- `validate-wf-design.py`：退役词（`definition prepare`、`预览令牌`；机制稿 §13 豁免）。
- `validate-wf-docs.py`：states 的 `definition <子命令>` 必须存在。
- `build-wf-release.py --verify-token-parity`：共享维护块源文本逐字一致（附自报行）。

## 第三轮外部审查处置（2026-12-11）

| # | 意见 | 核实 | 处置 |
|---|---|---|---|
| a | 实现方案 §8 的“单页使用速查”过时（实例优先/换会话需新开/`definition prepare`/终端令牌），仍以操作指引形式出现 | **成立**。§8 是 2026-11 轮次快照，且设计稿 §8.1 的速查要求已由发行资产 `payload/workflows/quick-reference.md` 承载 | §8 整章改为“由发行资产承载”：只留当前落点指针 + 2026-11 快照与当前口径的差异表；§2.3.5/§9 里指向 §8.5/§8.2 的旧引用同批改为设计稿 §4.3 或发行速查；§2 命令表、布局表、定义章节与退役提示同批收敛到 `definition validate`（无准备记录） |
| b | 退役词“令牌”回流到运行时 exits 与 `codes.json` | **成立**（`tasks.py` 的 `WF_WIP_UNRESOLVED` exits、`codes.json` 的 `WF_PREVIEW_STALE`） | 两处改为“预览指纹（`--preview-digest` 或终端输入）”；`validate-wf-docs.py` 新增 `_check_retired_release_terms`，覆盖 protocol/workflows/skills/wflib/安装维护脚本（历史注释按“退役/legacy/历史”豁免），并加注入用例 |
| c | `writer.maintenance_acquire` 零调用、不在 parity 网内 | **不成立**：`scripts/wf-dev-deploy.py:396` 等 6 处调用 | 不删除；新增 `test_maintenance_surface_consumers` 钉住“开发工具消费者 + 三份自含副本共享块”，避免同一误判复发 |

## 第四轮外部审查处置（2026-12-11）

| # | 意见 | 核实 | 处置 |
|---|---|---|---|
| a | 系统级 `wf upgrade/repair/uninstall` 不接受/不转发 `--preview-digest`，非交互确认经主入口不可用 | **成立**：`wf_cli.main._parse_flags` 未登记该旗标，`commands.installer_command`/`independent_command` 不转发 | 系统命令同批接通：解析（upgrade/uninstall/repair）、转发、help/描述、README；并加机械约束“`--preview-digest` 必须与 `--apply` 同用、`--export-deviations` 不适用”；`wf_cli_tests` 增 4 例（转发/拒绝/help）。底层三脚本不变，行为仍是“指纹旗标或 TTY”。 |

## 第五轮外部审查处置（2026-12-11）

| # | 意见 | 核实 | 处置 |
|---|---|---|---|
| a | `test_w4_upgrade.py:776` 仍要求预览提示含“重跑并输入预览指纹”，与当前提示不符 | **成立**：该文件 52 项中 1 项失败；提示已改为“加 `--apply` 重跑并带上 `--preview-digest <预览指纹>`（人用终端也可交互输入）” | 断言改为“同时提到 `--preview-digest` 与终端输入”，保留“预览指纹”断言；测试文档同步当前通道 |

**同一轮发现的验证方法缺陷（重要）**：此前“全量 wf_runtime 全绿”的结论来自 `unittest ... | tail` 的退出码——管道返回的是 `tail` 的状态，失败被吞。改用“日志 + `$?`”重跑后真实结果是 `FAILED (failures=1)`，除本条外还发现 `test_cli_exit_accuracy` 仍断言 `definition prepare` 是合法子动作（R14 后只剩 `validate`），一并修正。现全量真实结果：`OK (skipped=43)`，`EXIT=0`。spec §29 已把“全量 unittest 必须用真实退出码”写成纪律。
