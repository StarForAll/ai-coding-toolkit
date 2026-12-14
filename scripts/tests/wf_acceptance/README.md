# 公开入口验收（wf_acceptance）

这一层回答的是唯一一个产品问题：**一个普通 agent 在真实项目里，只靠部署后的公开命令、
Skills 与工作流文档，能不能把活干完。**

它不是机制回归，也不是端到端单测。与 `scripts/tests/wf_runtime/full/` 的分工：

| | `wf_runtime/full/`（机制回归） | 本目录（可用性验收） |
|---|---|---|
| 目的 | 机制行为不退化 | 公开操作路径真的可达、下一步真的能执行 |
| 允许知道内部形状 | 是（构造记录、导入 wflib、补齐步骤） | **否** |
| 起点 | 可由套件准备到任意阶段 | 只能从真实入口（`task-new`/`run create`）开始 |
| 人的输入 | 由夹具直接合成摘要 | 由 CLI `--draft` 生成，测试只填语义字段 |

## 硬规则（验收脚本自己违反即为验收缺陷）

1. 不 `import wflib`：业务判定只从公开 CLI 的 JSON 输出取。
2. 不直接读写 `.wf/tasks/**` 等内部记录推进状态（排障时只读诊断可以）。
3. 不预先计算批准/归档摘要：摘要一律取 `--draft` 回显的文件字段。
4. 不用 `wfdrive` 的自动补步骤；本层不提供"跳到某阶段"。
5. 场景之间不共享项目：每个场景从新建业务项目开始。

允许准备的内容（等价于现实中的人与宿主）：业务代码与 Git 提交、部署后的运行时、
明确的模拟人判输入（`quote`/`source`/`reason`、plan-q 答案、外发确认）。

## 用法

```bash
python3 scripts/tests/wf_acceptance/run.py --list          # 已实现场景
python3 scripts/tests/wf_acceptance/run.py                 # 全部
python3 scripts/tests/wf_acceptance/run.py --only C01      # 单个场景
python3 scripts/tests/wf_acceptance/run.py --keep          # 保留临时项目根（排障）
python3 scripts/tests/wf_acceptance/run.py --deploy release
```

- `--deploy dev`（默认）：`scripts/wf-dev-deploy.py` 把**当前源码树**部署到临时项目。
- `--deploy release`：用 `docs/workflows/wf-release/install.py` 安装**发行根**；
  发行根落后于源码时必须先由人发起版本 bump 并重建，否则测的是旧运行时。

退出码：`0` 全绿 / `1` 有失败 / `2` 驱动或环境错误。**本套件不进入
`unittest discover` 默认范围**——它跑得慢且依赖部署，属于人工/候选冻结点验收。

## 场景写法

一个场景就是一条完整操作链，且**每一步的下一个入口必须是上一步 `next` 指向的入口**：

```python
def s03_light_bugfix(env):
    project = _bootstrap_ready_project(env, "p3")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    approved = H.approve(project, task_id)
    _assert_next_mentions(approved, "task-start", "task-approve")
    project.wf("task-start", "--task", task_id)
    ...
```

`H` 里可用的唯一基础设施：`create_project`、`Project.wf`（公开 CLI + JSON）、
`fill_draft`（把 CLI 生成的 TODO 换成人的明确答复）、`review_notes`、
`authorize_export`、`review_round`（launch → reviewer 报告 → import → 主会话复核 → decide）、
`archive` / `baseline_apply`。

断言要能**区分**：写完之后回退产品修复，场景必须变红（本轮四个案例都做过这一步）。

## 当前覆盖

见 `docs/workflows/wf/analysis/controlflow-convergence-round1.md` §4–§5：
objective §四 的 16 个场景全部实现（S01–S16 中除 S08 由 `A01` 承担），另加四案例
`A01/B01/C01/D01`、S17（`stop` 处置 + 保留 WIP 恢复）、S18（规则文件与提交授权）、
S19（两段式 Check 与复用）、S20（实例暂停/恢复/终止）、S21（直接验收项与 AI 观察证据），
共 **24 个场景**，约 100s 跑完。`--list` 只列已实现的，不用近似步骤冒充。

2026-12-13 追加 **9 个组合场景**（M 系列，跨阶段/跨视图）：

| 场景 | 组合 | 锁住的业务承诺 |
|---|---|---|
| `M01` | 普通任务 × 非空验证输入（相对路径）× Check 后输入变化 | 声明的本地输入进入检查身份：变了旧 Check 失效、归档被拒；恢复原字节后重新成立 |
| `M02` | 非空验证输入 × prepare/finalize × 准备后输入变化 | 定稿按**当前**输入重算锚点，不沿用准备段的证据 |
| `M03` | 非法/不适用引用 × 批准 × 消费 | 绝对路径、普通任务的 `from=input/step/action` 在批准前被拒，并给正确写法（正对照：相对路径可出草稿） |
| `M04` | 复杂任务 × 审查 pass × 采纳 × 两段式 Check | `--prepare` 不消费采纳（明确拒绝并指到定稿）；定稿一批生效、C4 成立、可归档 |
| `M07` | 实例刚创建 × 无子任务 × 状态查询与接续 | 完整/短视图的 `next` 都是 `run advance`，不因"没有任务事实"退回"选择对象" |
| `M09` | 实例子任务 × 正常终态 × 记录组连续两次提交失败 × 恢复 | `status`/`gate`/`ready`/`run advance` 同一结论（续做归档），恢复后推进并结案 |
| `M08` | 实例子任务 × Check 失效 × 状态查询 | 任务视图与实例（含 `--short`）视图的 `next` **同文**指向重跑 `task-check`，不把人送去试归档；重检后回到收工文案 |
| `M11` | 普通任务 × 业务段失败 × 记录段失败 × 分阶段恢复 | 每段的 `stage` 与重入出口可执行；恢复后恰好两次提交（业务 + 记录），业务提交不重复 |
| `M03B` | 实例任务 × `from: input`（定义声明 path）× 批准 × 输入身份 | 实例输入被解析成项目相对路径并进入 Check 身份（改它旧 Check 失效、恢复后成立）；创建输入写成数组时给 `WF_RECORD_INVALID` + 出口，不是内部错误 |

2026-12-13（F01–F05 轮）追加 **10 个场景**（共 43 个），并扩展 5 个既有场景覆盖组合缺口：

| 场景 | 组合 | 锁住的业务承诺 |
|---|---|---|
| `F01` | 两步实例 × 前序步骤产物作为验证输入（`from: step` → delivery） | 前序产物进入检查身份：改它旧 Check 失效、归档被拒、恢复原字节后成立；与 `from=project` 指向同一文件时**失效结果一致** |
| `F02` | 单步实例 × 不存在的步骤/动作、自引用、未声明产物 × 批准 | 四种不可解析的 `input_refs` 在**批准草稿**即被拒并给正确写法；正对照：合法 `from: action` 产物可消费且内容变化让旧 Check 失效 |
| `F02B` | 可略步骤（判点答复）× `from: step` × 替代/不使用；动作级 `waived` × `from: action` × 替代；前序 `step_artifact` × `from: step` | `replacement` 来源进入输入身份（改它旧 Check 失效、归档被拒、恢复后归档）；`unused` 不要求替代文件、不阻断 Check；动作级 `waived` 的替代与前序 `step_artifact` 同样进入输入身份 |
| `F03` | 实例 × `artifact_ref` 输入（→ project） | 合法 `artifact_ref` 按其引用对象解析、进入输入身份；字符串值在创建入口被拒；与 `input → path` 等效 |
| `F03B` | 实例 × `artifact_ref → step` | 嵌套引用解析到前序步骤产物并进入输入身份 |
| `F04` | 实例子任务 × 放弃 × 记录段提交失败 × 恢复 | 两轴四视图同指 `task-abandon`（不是 `archive`）、`archive` 明确拒绝、只带任务 id 续做、实例按终止处置（已归档对象不接受替换） |
| `F05` | 普通任务 × 记录段提交失败 × 丢弃旧上下文 | `status`/`--short`/`--deep`/`ready` 都发现 `pending_records` 并给可执行续做；只带任务 id 即可补齐记录组 |
| `M13` | `task-replan` × 改 PRD × 重新批准 × 重新开工 × 归档 | 真跑 replan 回到 Plan、重新批准后新触碰路径进交付并提交 |
| `M18` | 审查在途 × 同内容复检 × 换操作上下文继续原轮 × 归档 | 同内容复检不产生新轮、不报审查失效；原轮判定后归档 |
| `M19` | §七.6 完整多步骤业务工作流 | 同一实例两步：非空验证输入 → 上游产物（`from: step`）→ 复杂审查 → 首次实施让上游用例失败后修正 → 采纳建议重检 → 两次安全归档 → `run finish` 结案 |

既有场景的本轮扩展（覆盖组合缺口，不新增文件）：`A01`（M05：采纳后无绑定重新发现对象再归档）、
`S10`（M14：同工作区的无关未提交改动不被带上）、`S14`（M15：Check 后再改 spec → C1 失效 → 重检）、
`S17`（M16：暂停期间保留 WIP 内容实际变化）、`S19`（M17：复用 + 同工作区无关改动）。

2026-12-13（G01–G06 / T01 轮，基线 0.0.77）追加 **6 个场景**（共 49 个），并按 T01 改写 `S17`：

| 场景 | 组合 | 锁住的业务承诺 |
|---|---|---|
| `G01` | 实例 × 终止 × 内部放弃记录段失败 × 连续失败 × 恢复 | 父实例的完成条件包含子任务记录的真实后置条件：父声称持久化时子记录必须在 HEAD；只带任务 id 续做；重入原计划后父/子记录同时入库且不重复提交；正对照、空实例、多任务实例 |
| `G02` | 实例 × `task-replace` 切换游标 × 旧任务记录段失败 | 游标已指向继任者时旧任务的 `pending_records` 仍可发现并可用 `task-abandon` 续做；继任者只建立一次；旧任务不恢复业务写入 |
| `G03` | manual 验证 × 声明输入 × 旧决定重放 | 输入不变可复用；输入变化/缺失后旧决定不能重新证明通过；无关变化不误伤；新决定可完成 |
| `G04` | 归档 × 提交失败 × 索引恢复 | 以操作前后真实索引条目为准：新增/已跟踪/删除/字面文件名/记录目录都回到操作前，只保留无关已暂存内容 |
| `G05` | 已异常归档任务 × 替换推荐 | next/预览/正式执行同判据：已归档对象不接受替换；`run terminate` 真实执行到完整持久化 |
| `G06` | 浅克隆 × 记录已在 HEAD × 历史下界不可达 | 能证明已持久化时不得报待提交；不可核实与明确未提交分开表达 |

`S17` 现在分别表达两次人工意图：`stop` 时 keep（不提交）、归档草稿时明确接手（提交）；反例把保留路径移出提交面必须被 `WF_WIP_UNRESOLVED` 拒，正例按完整提交区间核对（stop + 业务 + 记录三次提交，保留文件恰被提交一次且 HEAD 内容为暂停期间的真实字节）。

2026-12-14（H01–H06 轮，基线 0.0.78）追加 **6 个场景**（共 **55** 个）：

| 场景 | 组合 | 锁住的业务承诺 |
|---|---|---|
| `H01` | 普通归档 × 业务已提交 × 目录移动前中断（目标冲突）× 续做 | 合法中断点可续做（先移动再提交记录组）、业务提交不重复；真正损坏的记录被 `WF_RECORD_INVALID` 拒且恢复原文后可续做 |
| `H02` | 实例 × 替换 × 旧任务记录段失败 × 继任者完成 × 结案 | 完成条件覆盖被替换旧任务；`persisted=true` 时旧记录必须在 HEAD；两条恢复路径（先恢复 / finish 自愈）；多次替换与无故障对照 |
| `H03` | 实例 × 终止 × 子记录未闭合 × 六个入口 | `status --run`/`gate --run`/`ready`/`run finish`/`run terminate`/`status --task` 同一结论；不改变终止方式；补齐后重入无新提交 |
| `H04` | 终态实例记录未闭合（未授权/提交失败/父记录失败）× 丢弃上下文 | 四个发现入口都列出对象与可执行续做；在途实例与已完整持久化的实例都不被误列 |
| `H05` | 用户定义工作流 × 记录组 × 干净克隆 | 定义源随正常结束的记录组入库、克隆中可校验并开新实例；创建后的独立修改与未授权修改都不被静默提交 |
| `H06` | 替换 × 直接放弃 × 返工 × 实例结束 × 下一步 | 按真实业务关系给下一步：替换指向继任者、直接放弃才指向终止、返工指向 R、已结束指向只读回读 |

组合矩阵、判据单一来源与未覆盖边界见 `docs/workflows/wf/analysis/acceptance-matrix.md`。
