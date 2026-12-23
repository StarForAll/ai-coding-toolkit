# 会话流程（session-flow）

> 对象键与交接留痕。对象只由**显式 `--task`/`--run`** 给出（对象键为 `task:<id>`/`run:<id>`/`project`，不读宿主映射/OS 锚点；`--envelope`/stdin 只承载 inputs）；没有 `bind` 命令，不设持久绑定或会话身份。
> 多会话可并行写同一项目（各做各的对象）；同一对象记录写由对象级锁串行化，不同对象并行，项目级 `.wf-lock` 负责维护/跨对象排他；`.wf/.runtime/maintenance.json` 是维护标记、`.wf/install/maintenance.jsonl` 是维护回执；交接留痕只是任务记录里的进度说明。

## 一、控制步骤（scope=control；这些步骤**不进 gate**，`gate --due` 接受 before_execute|before_check|before_archive|after_archive（缺省 before_archive））

> 本节的 `control.*` 步骤只作事实留痕，`gate` 不核它们，**不做也能继续写**。
> 不设会话写权（2026-12-12）：没有 acquire/release，也没有 `writer.json`；会话本地意图在对象侧车
> （`.wf/.runtime/objects/<object-key>.json`）。

## 二、控制步骤清单（`record` 指“该留痕时建议记录”，**不是门禁**：缺了不阻断任何写入）

### control.task.reassess [record · repeatable]

- 时点：归档持久化核实后与启动校验通过后
- enforcement: `wflib/tasks.py::cmd_task_reassess`（单任务；未挂起时幂等返回）
- 动作：复评指定任务的挂起条件（`--task` 必填）；未挂起时幂等返回、不写记录。返工由 `task-rework` 承载（建 R、挂起 T、继承前置，已交付）。
- 出口：带显式任务 id 运行 `task-reassess --task <id>`。

## 三、运行约定（会话纪律与执行器）

本节是运行约定的定义位；并行/绑定细则的**完整定义位**是 `wf-continue`「工作习惯」，本节第 6 条是同步摘要——改任一处必须同批对齐另一处，避免副本漂移。

1. **对象由命令行给出**：写命令必须带显式 `--task <id>`（实例用 `--run <id>`）；`task-new` 返回新 id。
   只读面同一口径：`status --task <id>` 看任务，`status --run <id>` 看实例（游标、当前任务事实与下一步）——
   绑定退役后没有"默认实例"，不传就看不到实例。
   不设默认对象。
   **不需要先启用**：`status` 给平台/安装/Git 等只读事实，不是任何写命令的前置。Trellis 迁移只在 `initialize`/`bootstrap` 首次接入任务完成一次：首次接入任务的 Check/归档要求 `.trellis/` 与仍在加载 Trellis 的集成已清理并吸收有效 spec/研究记录/经验；完成后普通任务、日常写入、`status`/`ready`/`gate` 不再检测 Trellis，也不因残留目录、历史提及或平台残留阻断业务。迁移记录只在 `.trellis/spec` 仍在时校验覆盖与去向，源资料删除后只留历史。
   `--envelope <file>` 与 stdin 用于传入 `inputs`。
2. **不代人作答、不代跑终端确认与维护预览指纹**；人的决定只经命令契约声明的人类输入通道承载
   （`--decision`/`--plan`/`--disposition` 与 judgments、authorize、accept-unknown 等 `--file` 类输入；
   形状以 `wf help <命令>` 的 `inputs` 为准）。
3. **入口输出的 `tier` / `code` / `facts` / `next` 是工作流状态与门禁判定的唯一来源**；不自行改写状态或补写门禁结论。技术方案选择、失败诊断与工具使用策略由 AI 在授权内自主判断，不由入口输出替代。
4. **每次普通入口调用重新解析并探测执行器**；失效时按本节恢复。宿主审批拒绝时停下报告。
5. **锁忙（`WF_WRITER_BUSY`）**：来自记录读写窗口（短；归档的 git 提交在锁外）；收到该码时等窗口结束后重试同一命令，不删锁、不抢占。归档提交冲突是 `WF_PERSISTENCE_FAILED`，按幂等重入归档，不要等锁。
6. **并行写同一项目**：每个会话各自带显式 `--task <id>`，不共享默认指针；不同对象各带各的 id，**同一对象也可由多个会话接续处理**（各自带同一个 `--task`，不要求另建对象或拆分工作），同一对象记录写由对象级锁串行化、不同对象可并行，维护/跨对象操作用项目级 `.wf-lock` 排他。写命令不再自动补 `--task`；缺了就是用法错误，用 `status` 列活动任务取 id。同一文件相交不阻断：只作 `touch_overlap`/`other_task_commits` 事实（后归档方以 `committed_by_other_task` 过 `task.work-satisfied`）；对方显式 `stop --keep` 的未处置 WIP 才要求先表态（d 档）。Trellis 删除前按 `cleanup` 分类：共享文件只剥内容，归属不明先 review，Trellis 专属文件才 delete；不加载的残留只作一次性盘点线索。完整规则见 `wf-continue` 的「工作习惯」段。
   验证范围先取受影响面；需要全量回归时先确认对方改动状态，并把会导入的共享源码声明为验证输入（完整口径见 `wf-continue`「工作习惯」，此处不复述）。
7. **证据文件纪律**：验证结果、门禁预览、提交清单与摘要等入口自产的结构不落自述性文件（"不要自建"与输入形状的判断见 `wf-continue`「证据文件纪律」）。
8. **命令取值一律加引号**：路径、标题、ID、决定文件名都可能含空格或 shell 元字符，调用时用单/双引号包住取值
   （引号由 shell 去掉，入口看到的是同一个值）；`wf help <命令>` 的示例已按此写法给出，直接照抄即可。
   多值旗标的切分与清单文件写法以 `wf help <命令>` 为准（入口用法只由 help 承载）；本步只提醒：
   路径含分隔符时先看该命令是否提供清单文件入口。

### 执行器

- 运行期命令的**权威入口是项目脚本**：`<解释器> <项目根>/.wf/bin/wf.py <子命令>`（在项目根可写作 `.wf/bin/wf.py <子命令>`）。系统级 `wf <子命令>` 只是**存在时的便捷转发**——它自动定位 `.wf/` 并转交同一个 `.wf/bin/wf.py`（不在项目根时用 `wf --project <绝对路径> <子命令>`），卸载系统命令只是失去这层便利，**项目控制流照常可用**。本节与各 skill 里写作 `wf <子命令>` / `wf help` 的地方都指这个运行期入口：有系统命令时可直接写 `wf`，没有时改用项目脚本，命令与输出一致。写作 `wf.py <子命令>` 的地方（各 skill、`wf help` 示例与 `next` 文案）都指本脚本：`<解释器> .wf/bin/wf.py <子命令>`；在项目根也可直接写 `.wf/bin/wf.py <子命令>`（该文件可执行）。解释器按下述唯一定义取，每次调用都重新解析并探测版本：
  ① 仅当项目 `python_executable` 建议与用户配置 `project_executors` 中该项目真实根对应的绝对启动路径匹配时，选用项目建议；
  ② 用户 `~/.wf/config.json` 的全局 `python_executable`；
  ③ 系统 `python3`。

  用户例如在仓库外的 `~/.wf/config.json` 登记
  `{"schema_version":1,"project_executors":{"/home/user/project":"/home/user/project/.venv/bin/python"}}`。
  值是用户已核实的启动路径，包含 venv 链接的语义。未获本机信任的项目建议只提示实际选择。
  建议可解析时，提示提供可供用户核对并合并到 `project_executors` 的 `project_executors_entry`。
  只有选定候选会执行版本探测。项目工具自己的测试和构建命令按其既有运行方式选择。
- 已选解释器失效时，用户可修本机配置。移除项目建议时，用已核实的 Python >= 3.11
  启动 `.wf/bin/repair.py --unset-python-executable`，核对预览后加
  `--apply --preview-digest <指纹>`。有对应系统命令时也可用 `wf repair --unset-python-executable`。
  应用备份原配置。普通命令重新解析本机配置，已选路径失效时不静默回退。
- 项目配置结构损坏时，以本机配置解析执行器。`status` 和 `inspect` 在
  `facts.project_config` 中显示问题，依赖配置的创建、开工和 Check 按缺口阻断。
  可用 `git show HEAD:.wf/project-config.json` 检查最后提交的配置，确认适用后另存为来源文件。
  如需重建配置，可用 `.wf/templates/project-config.skeleton.json` 作起点并核对项目取值。
  在项目根用已核实的 Python 启动
  `.wf/bin/repair.py --restore .wf/project-config.json --from <来源文件>`。
  核对预览后带 `--apply --preview-digest <指纹>` 重跑，修复会保留目标原文及预览回执。

### 草稿/输入的路径解析（唯一定义）

- **写**（`--out` 等）：以 `.wf/` 开头的相对路径按**项目根**解析；**裸文件名**统一落到 `.wf/.runtime/drafts/<task-id>/`；带目录的相对路径按 **cwd**；绝对路径原样。
- **读**（走同一口径：`--from-draft`/`--decision`/`--changes`/`--reuse`/`--plan-answers`/`--workspace-exclusion`/`--authorization`/`--creation`/`--attestation`/`review-decide` 的 `--plan`/`--gap-acceptance`/`--main-review`）；**其余读入旗标按 cwd**（`spec --file`、`authorize --file`、`judgments --file`、`review-launch --launch-request`、`task-abandon` 的 `--disposition`（`stop` 没有这个旗标，它的去向写在决定文件里）、`run terminate --plan`）：以 `.wf/` 开头的相对路径按项目根解析；**任务上下文的裸文件名**（如 `notes.json`）先按草稿区、再按任务目录、再按 cwd；带目录的相对路径按 **cwd**。实例/定义命令没有任务目录，裸文件名按 cwd。`--review-notes` 与任务上下文读入同规则。
- 因此「框架自产草稿」用同一个裸文件名读回即可；跨目录时以 `--out` 回显的 `facts.path` 为准，不再强制两端都写绝对路径。
- **同路径二次落草稿默认拒绝**：`--draft --out`/`--review-notes-draft --out`/`--changes-draft --out` 的目标已存在时返回
  `WF_USAGE_INVALID`（"draft target exists"），出口是加 `--force`（会丢掉已填结论）或换一个文件——重检/重批时
  重新生成骨架属常态，`next`/`exit` 会点名该旗标。
- **错目录直接拒绝**：读入或写出目标落在 `.wf/tasks/` 下、却不是当前 `--task` 的任务目录时，入口给 `WF_PATH_INVALID`（facts 带 `current_task_dir` 与出口），不再把它当成"其他任务的路径"。拿不准就用 `--out` 回显的 `facts.path`，不要自己拼任务目录名（目录带 slug 后缀）。
