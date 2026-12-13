# 会话流程（session-flow）

> 对象键与交接留痕。对象只由**显式 `--task`/`--run`** 给出（对象键为 `task:<id>`/`run:<id>`/`project`，不读宿主映射/OS 锚点；`--envelope`/stdin 只承载 inputs）；没有 `bind` 命令，不设持久绑定或会话身份。
> 多会话可并行写同一项目（各做各的对象）；`.wf-lock` 保护**记录文件**的原子写；`.wf/.runtime/maintenance.json` 是维护标记、`.wf/install/maintenance.jsonl` 是维护回执；交接留痕只是任务记录里的进度说明。

## 一、控制步骤（scope=control；这些步骤**不进 gate**，`gate --due` 接受 before_execute|before_check|before_archive|after_archive（缺省 before_archive））

> 本节的 `control.*` 步骤只作事实留痕，`gate` 不核它们，**不做也能继续写**。
> 不设会话写权（2026-12-12）：没有 acquire/release，也没有 `writer.json`；会话本地意图在对象侧车
> （`.wf/.runtime/objects/<object-key>.json`）。

## 二、控制步骤清单（`record` 指“该留痕时建议记录”，**不是门禁**：缺了不阻断任何写入）

### control.task.reassess [record · repeatable]

- 时点：归档持久化核实后与启动校验通过后
- enforcement: `wflib/tasks.py::cmd_task_reassess`（单任务；未挂起时幂等返回）
- 动作：复评指定任务的挂起条件（`--task` 必填）；未挂起时幂等返回、不写记录。返工由 `task-rework` 承载（建 R、挂起 T、继承前置，已交付）。
- 出口：复评不再要求写权（写权已退役）；完整复评路径已交付（`task-reassess`）。

## 三、运行约定（会话纪律与执行器）

本节是运行约定的定义位；并行/绑定细则的**完整定义位**是 `wf-continue`「工作习惯」，本节第 6 条是同步摘要——改任一处必须同批对齐另一处，避免副本漂移。

0. **旧身份文件是运行态/历史**（`.wf/.runtime/attachments/`、`anchors.json`、`.wf/session-bindings/`）：
   写命令以显式 `--task` 选择对象；这些文件不读、不巡检、不修复，也不影响判定。

1. **对象由命令行给出**：写命令必须带显式 `--task <id>`（实例用 `--run <id>`）；`task-new` 返回新 id。
   只读面同一口径：`status --task <id>` 看任务，`status --run <id>` 看实例（游标、当前任务事实与下一步）——
   绑定退役后没有"默认实例"，不传就看不到实例。
   不设默认对象；旧 `.wf/session-bindings/` 只是运行态残留，不读、不巡检、不修复。
   **不需要先启用**：`status` 已给 Trellis 迁移/集成状态与平台事实，不是任何写命令的前置。`.trellis/` 或仍在加载 Trellis 的集成存在时，带显式 `--task` 的业务写命令同样会被 `WF_FLOW_CONFLICT` 阻断；只读/诊断、只读子命令（`definition validate`/`run locate`/`judgments show`/`authorize show`）与入口声明的草稿/预览分支放行；`archive --draft --from-draft` 等正式分支仍阻断。迁移吸收范围含 spec/已完成或共享 research/workspace journal（jsonl 不吸收，journal 不整册搬运），未做完的 Trellis 任务直接忽略，不新建 Trellis 任务；迁移记录只在 `.trellis/spec` 仍在时校验，`acceptance_evidence=true` 才是验收证据；源资料删除后不再重验，窗口关闭后日常不再遍历平台目录，收尾用 `status --deep` 覆盖平台/宿主配置并核对 `clues`。**请求信封的身份语义已退役**：
   `--envelope <file>` 与 stdin 只承载 `inputs`（决定内联等），不携带 provider/identity；
   `WF_IDENTITY_UNRESOLVED` 已不再产生（码表保留 retired 说明）；`WF_NOT_ENABLED` 同样退役。
2. **不代人作答、不代跑终端确认与维护预览指纹**；人的决定只经命令契约声明的人类输入通道承载
   （`--decision`/`--plan`/`--disposition` 与 judgments、authorize、accept-unknown 等 `--file` 类输入；
   形状以 `wf help <命令>` 的 `inputs` 为准）。
3. **入口输出的 `tier` / `code` / `facts` / `next` 是唯一判定源**；不自行改写状态或补写门禁结论。
4. **解释器按本节「执行器」选择并整会话固定**；`WF_EXECUTOR_UNCONFIRMED` 或审批拒绝时停下报告，不换解释器重试。
5. **锁忙（`WF_WRITER_BUSY`）**：来自记录读写窗口（短；归档的 git 提交在锁外）；收到该码时等窗口结束后重试同一命令，不删锁、不抢占。归档提交冲突是 `WF_PERSISTENCE_FAILED`，按幂等重入归档，不要等锁。
6. **并行写同一项目**：每个会话各自带显式 `--task <id>`，不共享默认指针；同一对象可被多个会话绑定，记录写由 `.wf-lock` 串行化。写命令不再自动补 `--task`；缺了就是用法错误，用 `status` 列活动任务取 id。同一文件相交不阻断：只作 `touch_overlap`/`other_task_commits` 事实（后归档方以 `committed_by_other_task` 过 `task.work-satisfied`）；对方显式 `stop --keep` 的未处置 WIP 才要求先表态（d 档）。Trellis 删除前按 `cleanup` 分类：共享文件只剥内容，归属不明先 review，Trellis 专属文件才 delete；不加载的残留只作一次性盘点线索。旧身份文件（anchors/attachments/host-map）不再参与判定。完整规则见 `wf-continue` 的「工作习惯」段。
   验证范围先取受影响面；需要全量回归时先确认对方改动状态，并把会导入的共享源码声明为验证输入（完整口径见 `wf-continue`「工作习惯」，此处不复述）。
7. **证据文件纪律**：验证结果、门禁预览、提交清单与摘要等入口自产的结构不落自述性文件（"不要自建"与输入形状的判断见 `wf-continue`「证据文件纪律」）。
8. **命令取值一律加引号**：路径、标题、ID、决定文件名都可能含空格或 shell 元字符，调用时用单/双引号包住取值
   （引号由 shell 去掉，入口看到的是同一个值）；`wf help <命令>` 的示例已按此写法给出，直接照抄即可。
   多值旗标的切分与清单文件写法以 `wf help <命令>` 为准（入口用法只由 help 承载）；本步只提醒：
   路径含分隔符时先看该命令是否提供清单文件入口。

### 执行器

- 运行期命令的**权威入口是项目脚本**：`<解释器> <项目根>/.wf/bin/wf.py <子命令>`（在项目根可写作 `.wf/bin/wf.py <子命令>`）。系统级 `wf <子命令>` 只是**存在时的便捷转发**——它自动定位 `.wf/` 并转交同一个 `.wf/bin/wf.py`（不在项目根时用 `wf --project <绝对路径> <子命令>`），卸载系统命令只是失去这层便利，**项目控制流照常可用**。本节与各 skill 里写作 `wf <子命令>` / `wf help` 的地方都指这个运行期入口：有系统命令时可直接写 `wf`，没有时改用项目脚本，命令与输出一致。写作 `wf.py <子命令>` 的地方（各 skill、`wf help` 示例与 `next` 文案）都指本脚本：`<解释器> .wf/bin/wf.py <子命令>`；在项目根也可直接写 `.wf/bin/wf.py <子命令>`（该文件可执行）。解释器按下述唯一定义取，**取到即整会话固定复用**：
  ① `.wf/project-config.json` 的 `python_executable` 键（未设置再读 `~/.wf/config.json` 同名键，可直接读文件取值，不必先执行）；
  ② 系统 `python3`。
  不新增第三档回退（含"你自身运行时的 Python"——它不是登记的解析档位）；已设置项失效时**停下人确认，不降级续试**。
  `project-config.skeleton.json` **没有** `python_executable` 键：接入/初始化任务不写它即按 ② 走系统 `python3`，
  这是合法默认（不是"配置不完整"）；只在人当场要指定解释器时才提案写该键。
  宿主/工具自带的"优先 `.venv`、再解释器链"这类通用规则**不覆盖本节**：项目显式定义（配置键或系统 `python3`）优先，
  取到的解释器整会话复用；如与宿主规则冲突，按本节执行并在报告里写明实际使用的解释器。
  **作用域**：本节只约束项目命令（`wf`/`wf.py` 及其转发的子命令）；AI 自己直接跑的验证/构建命令仍按宿主与
  项目工具自己的规则选解释器。两者的解析结果不一致时如实说明"这条命令按哪一档跑"，不要为对齐而改配置键、
  也不要拿宿主链替换 wf 入口的解释器——冲突只会出现在"同一条命令同时受两套规则约束"，那时以本节为准。
- `WF_EXECUTOR_UNCONFIRMED`（配置的执行器不可用/版本不足）或宿主审批拒绝：停下并报告事实，由人修正 `python_executable` 键或安装 Python>=3.11 后重跑。
  **`~/.wf/config.json` 由人写，AI 不代填、不改全局键**（项目内的 `.wf/project-config.json` 按正常写入面走）。
  **不要换另一个解释器重试同一条命令**，不要改写入参/路径绕过，也不要另做本地包装或 shell shim 来绕开执行器；系统 `wf` 只是转发便利，既不是执行器解析的替代，也不是运行期必需。
- 卸载/repair 的独立入口例外：它们不导入运行时，可用系统或人显式选择的已核实 Python 直接运行自身。

### 草稿/输入的路径解析（唯一定义）

- **写**（`--out` 等）：以 `.wf/` 开头的相对路径按**项目根**解析；**裸文件名**按**任务目录**；带目录的相对路径按 **cwd**；绝对路径原样。
- **读**（走同一口径：`--from-draft`/`--decision`/`--changes`/`--reuse`/`--plan-answers`/`--workspace-exclusion`/`--authorization`/`--creation`/`--attestation`/`review-decide` 的 `--plan`/`--gap-acceptance`/`--main-review`）；**其余读入旗标按 cwd**（`spec --file`、`authorize --file`、`judgments --file`、`review-launch --launch-request`、`task-abandon` 的 `--disposition`（`stop` 没有这个旗标，它的去向写在决定文件里）、`run terminate --plan`），跨目录时给绝对路径：以 `.wf/` 开头的相对路径按项目根解析；**任务上下文的裸文件名**（如 `notes.json`）先按任务目录、再按 cwd；带目录的相对路径按 **cwd**。实例/定义命令没有任务目录，裸文件名按 cwd。`--review-notes` 与任务上下文读入同规则；`--out` 的裸文件名按任务目录，带目录的相对路径按 cwd。
- 因此「写进任务目录的草稿」用同一个裸文件名或绝对路径读回；跨目录操作时把同一个**绝对路径**交给写和读两端。快速核对：`--out` 的回显 `facts.path` 就是权威落点。
- **同路径二次落草稿默认拒绝**：`--draft --out`/`--review-notes-draft --out`/`--changes-draft --out` 的目标已存在时返回
  `WF_USAGE_INVALID`（"draft target exists"），出口是加 `--force`（会丢掉已填结论）或换一个文件——重检/重批时
  重新生成骨架属常态，`next`/`exit` 会点名该旗标。
- **错目录直接拒绝**：读入或写出目标落在 `.wf/tasks/` 下、却不是当前 `--task` 的任务目录时，入口给 `WF_PATH_INVALID`（facts 带 `current_task_dir` 与出口），不再把它当成"其他任务的路径"。拿不准就用 `--out` 回显的 `facts.path`，不要自己拼任务目录名（目录带 slug 后缀）。
