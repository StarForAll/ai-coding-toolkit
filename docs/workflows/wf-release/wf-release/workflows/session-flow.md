# 会话流程（session-flow）

> 会话身份、持久绑定、写权与两段交接。身份只经请求信封传递；同一会话当前绑定一个对象；旧对象暂停/未开工时可直接选新对象（旧绑定留档），在途对象不允许会话内改绑；
> 多会话可并行写同一项目（各做各的对象）；`.wf-lock` 只保护**记录文件**的原子写，`.wf/writer.json` 是诊断事实，不是写入前置；`writer-handover` 为可选留痕。

## 一、控制步骤（scope=control；这些步骤**不进 gate**，`gate --due` 只接受 before_execute|before_check|before_archive|after_archive）

> 本节的写权五步（acquire/release/handover.*）与 bind 属控制面：这些控制步骤只作事实留痕，`gate` 不核它们，写权是诊断事实，**不做也能继续写**。

## 二、控制步骤清单（`required` 指“该留痕时按序记录”，**不是门禁**：缺了不阻断任何写入）

### control.session.bind [required · repeatable]

- 时点：首次绑定动作结束
- enforcement: `wflib/cli.py::cmd_bind`（写权获取动作内成组写入）
- 动作：空闲态下新会话对既有就绪对象的首次绑定；建立会话实例标识。
- 出口：已绑定**在途**的其他对象 → `WF_BINDING_MISMATCH`（暂停/未开工可直接改选）；写者被占不再阻断（写权只作诊断）。

### control.writer.acquire [required · repeatable]

- 时点：写权获取动作结束
- enforcement: `wflib/cli.py::_writer_acquire`
- 动作：核身份、绑定与工作区后授予新代次；旧代次立即失效。持有者仍是会话且锁内存活探测判死（进程不在/PID 复用）时，先作废旧代次并机械复位（`dead_holder_reset`，`origin=auto-probe`）再授予。
- 出口：身份不可核 → `WF_IDENTITY_UNRESOLVED`；持有者判活或无法判定（含维护/交接残留）→ `WF_WRITER_BUSY`。

### control.writer.release [required · repeatable]

- 时点：写权释放动作结束
- enforcement: `wflib/cli.py::_writer_release`
- 动作：对象已暂停/未开工/终态且工作区满足边界后释放为空闲；绑定保留。
- 出口：工作区未处置 → `WF_WORKSPACE_UNRESOLVED`。

### control.writer.handover.begin [required · repeatable]

- 时点：交接第一段结束
- enforcement: `wflib/cli.py::_handover_begin`
- 动作：旧写者保存进度与 WIP 处置，使旧代次失效并写接收者与待恢复范围。`begin` 核接收者 key
  形态、不得等于发起方 key；接收方必须在本项目 `enable` 过（附件是本地运行态，跨机不可核），
  普通 auto 模式先让接收方 `enable --json` 回显 key。
- 出口：写权不是业务写入的前置，中间态双方仍可写（交接只是留痕）；发起 `begin` 的必须是**当前持有者**；**接收前**发起方可用正确 key
  重发 begin 更正接收者（只改 handover 的接收 key/决定，不授写权、不动代次），或用 `cancel`
  取消交接（清 recovering、写权回空闲，接收方不再能 accept）；接收后只能 `wf repair`。

### control.writer.handover.accept [required · repeatable]

- 时点：交接第二段结束
- enforcement: `wflib/cli.py::_handover_accept`
- 动作：接收方核自身绑定、对象与真实工作区后授予新代次、补检查点（`step=handover-accepted`），
  并按首次绑定同形建立接收方绑定与身份载体（附件 `instance_id`、运行态 `binding_digest`/`instance_id`/`current_task`）——
  只写绑定文件会让自动身份模式的接收方下一条写命令被 `WF_IDENTITY_UNRESOLVED` 拒。
- 出口：非声明接收者 → `WF_BINDING_MISMATCH`；状态不符 → `WF_WRITER_BUSY`。
- **接手后第一步是恢复，不是直接推进**：发起方按交接前置先 `task-pause`，所以对象仍是暂停态；
  接收方 accept 之后先 `task-resume`（清除暂停、保留绑定与写权），再跑 Check/推进——
  直接 `task-check` 会被 `WF_SEMANTIC_DECISION`（task is paused）挡回。

### control.writer.handover.cancel [required · repeatable]

- 时点：交接取消动作结束
- enforcement: `wflib/cli.py::_handover_cancel`
- 动作：发起方在接收方 accept 之前取消交接：清 recovering、写权回空闲（代次递增）、
  取消回执留痕（checkpoint step=handover-cancelled）。接收方此后不能再 accept。
- 出口：非发起方调用 → `WF_WRITER_BUSY`；已接收（handover 已消费）→ 只能 `wf repair`；
  未处于 recovering → 按当前写权状态报错，不重复取消。

### control.task.reassess [required · repeatable]

- 时点：归档持久化核实后与启动校验通过后
- enforcement: `wflib/tasks.py::cmd_task_reassess`（单任务；未挂起时幂等返回）
- 动作：复评指定任务的挂起条件（`--task` 必填）；未挂起时幂等返回、不写记录。返工由 `task-rework` 承载（建 R、挂起 T、继承前置，已交付）。
- 出口：复评不再要求写权（写权只作诊断）；完整复评路径已交付（`task-reassess`）。

## 三、运行约定（会话纪律与执行器）

以下纪律是**唯一完整论述位**：各 skill 只保留一句判断 + 指针指向本节，不在别处复制论述。

0. **附件与锚点文件是运行态**（`.wf/.runtime/attachments/`、`anchors.json`；gitignore、可丢弃）：
   一次性/短命进程跑过 `enable` 会留下孤儿附件——只增不影响判定（新会话 key 不受干扰；
   `begin` 对已有绑定的 key 会给提示（终态 stale / 在途或原会话 bound）而非 typo 拒绝）。要清理时由人删除对应
   孤儿附件文件即可，删除不影响任何门禁事实（写入权/绑定以记录内容为准，附件只是身份缓存）。

1. **身份只经请求信封或宿主映射通道传递**：不读环境变量、不从命令行猜身份；自动模式下身份由入口按执行边界派生（`issued_id`，`source=auto`），宿主会话标识经适配层映射文件（`.wf/.runtime/host-session-map/`，等价于信封的宿主身份）或显式信封承载；取用次序＝边界在途会话续用 → 宿主标识 → 进程锚派生（在途续用仅在存在未终态在途对象时生效）。任何来源缺失或不可核时报 `WF_IDENTITY_UNRESOLVED`，不猜。
2. **不代人作答、不代跑终端确认与令牌**；人的决定只经命令契约声明的人类输入通道承载
   （`--decision`/`--plan`/`--disposition` 与 judgments、authorize、accept-unknown 等 `--file` 类输入；
   形状以 `wf help <命令>` 的 `inputs` 为准）。
3. **入口输出的 `tier` / `code` / `facts` / `next` 是唯一判定源**；不自行改写状态或补写门禁结论。
4. **解释器按本节「执行器」选择并整会话固定**；`WF_EXECUTOR_UNCONFIRMED` 或审批拒绝时停下报告，不换解释器重试。
5. **同一终端同时只推进一个任务**（完整规则见 `wf-continue` 的「工作习惯」段与本节绑定约束）。
6. **证据文件纪律**：验证结果、门禁预览、提交清单与摘要等入口自产的结构不落自述性文件（"不要自建"与输入形状的判断见 `wf-continue`「证据文件纪律」）。
7. **命令取值一律加引号**：路径、标题、ID、决定文件名都可能含空格或 shell 元字符，调用时用单/双引号包住取值
   （引号由 shell 去掉，入口看到的是同一个值）；`wf help <命令>` 的示例已按此写法给出，直接照抄即可。
   多值旗标的切分与清单文件写法以 `wf help <命令>` 为准（入口用法只由 help 承载）；本步只提醒：
   路径含分隔符时先看该命令是否提供清单文件入口。

### 执行器

- 运行期命令的**权威入口是项目脚本**：`<解释器> <项目根>/.wf/bin/wf.py <子命令>`（在项目根可写作 `.wf/bin/wf.py <子命令>`）。系统级 `wf <子命令>` 只是**存在时的便捷转发**——它自动定位 `.wf/` 并转交同一个 `.wf/bin/wf.py`（不在项目根时用 `wf --project <绝对路径> <子命令>`），卸载系统命令只是失去这层便利，**项目控制流照常可用**。本节与各 skill 里写作 `wf <子命令>` / `wf help` 的地方都指这个运行期入口：有系统命令时可直接写 `wf`，没有时改用项目脚本，命令与输出一致。写作 `wf.py <子命令>` 的地方（各 skill、`wf help` 示例与 `next` 文案）都指本脚本：`<解释器> .wf/bin/wf.py <子命令>`；在项目根也可直接写 `.wf/bin/wf.py <子命令>`（该文件可执行）。解释器按下述唯一定义取，**取到即整会话固定复用**：
  ① `.wf/project-config.json` 的 `python_executable` 键（未设置再读 `~/.wf/config.json` 同名键，可直接读文件取值，不必先执行）；
  ② 系统 `python3`。
  不新增第三档回退（含"你自身运行时的 Python"——它不是登记的解析档位）；已设置项失效时**停下人确认，不降级续试**。
- `WF_EXECUTOR_UNCONFIRMED`（配置的执行器未确认/失效）或宿主审批拒绝：停下并报告事实，由人确认执行器或调整执行策略后重跑。
  **不要换另一个解释器重试同一条命令**，不要改写信封/路径绕过，也不要另做本地包装或 shell shim 来绕开执行器；系统 `wf` 只是转发便利，既不是执行器解析的替代，也不是运行期必需。
- 卸载/repair 的独立入口例外：它们不导入运行时，可用系统或人显式选择的已核实 Python 直接运行自身。

### 草稿/输入的路径解析（唯一定义）

- **写**（`--out` 等）：以 `.wf/` 开头的相对路径按**项目根**解析；其余相对路径按**任务目录**；绝对路径原样。
- **读**（走同一口径：`--from-draft`/`--decision`/`--changes`/`--reuse`/`--plan-answers`/`--workspace-exclusion`/`--authorization`/`--creation`/`--attestation`/`review-decide` 的 `--plan`/`--gap-acceptance`/`--main-review`/`--single-reviewer-acceptance[-revoke]`）；**其余读入旗标按 cwd**（`spec --file`、`authorize --file`、`judgments --file`、`review-launch --launch-request`、`stop`/`task-abandon`/`definition prepare --end` 的 `--disposition`、`run terminate --plan`），跨目录时给绝对路径：以 `.wf/` 开头的相对路径按项目根解析；其余按**当前 cwd**。`--review-notes` 例外：先按任务目录、再按 cwd。
- 因此「写进任务目录的草稿」要用任务目录内的相对名或绝对路径读回；跨目录操作时把同一个**绝对路径**交给写和读两端。快速核对：`--out` 的回显 `facts.path` 就是权威落点。
