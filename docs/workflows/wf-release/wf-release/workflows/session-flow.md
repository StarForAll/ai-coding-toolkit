# 会话流程（session-flow）

> 会话身份、持久绑定与交接留痕。身份只经请求信封传递；同一会话有一个默认绑定对象（指针，不是写权限）；任何时候都可直接 `bind`/`task-new` 换对象，旧绑定留档；
> 多会话可并行写同一项目（各做各的对象）；`.wf-lock` 保护**记录文件**的原子写；`.wf/writer.json` 只承载维护互斥与回执，不是任何会话写入的前置；交接留痕只是任务记录里的进度说明。

## 一、控制步骤（scope=control；这些步骤**不进 gate**，`gate --due` 只接受 before_execute|before_check|before_archive|after_archive）

> 本节的 bind 等控制步骤只作事实留痕，`gate` 不核它们，**不做也能继续写**。
> 会话写权已退役（2026-12-05）：没有 `writer release` 可做，`.wf/writer.json` 只承载
> 维护互斥与回执；会话本地意图在会话侧车（`.wf/.runtime/sessions/<key>.json`）。

## 二、控制步骤清单（`record` 指“该留痕时建议记录”，**不是门禁**：缺了不阻断任何写入）

### control.session.bind [record · repeatable]

- 时点：首次绑定动作结束
- enforcement: `wflib/cli.py::cmd_bind`（绑定写入成组完成）
- 动作：空闲态下新会话对既有就绪对象的首次绑定；建立会话实例标识。
- 出口：绑定只是指针；同一对象可被多个会话绑定，记录写由 `.wf-lock` 串行化。

### control.task.reassess [record · repeatable]

- 时点：归档持久化核实后与启动校验通过后
- enforcement: `wflib/tasks.py::cmd_task_reassess`（单任务；未挂起时幂等返回）
- 动作：复评指定任务的挂起条件（`--task` 必填）；未挂起时幂等返回、不写记录。返工由 `task-rework` 承载（建 R、挂起 T、继承前置，已交付）。
- 出口：复评不再要求写权（写权只作诊断）；完整复评路径已交付（`task-reassess`）。

## 三、运行约定（会话纪律与执行器）

本节是运行约定的定义位；并行/绑定细则的**完整定义位**是 `wf-continue`「工作习惯」，本节第 6 条是同步摘要——改任一处必须同批对齐另一处，避免副本漂移。

0. **附件与锚点文件是运行态**（`.wf/.runtime/attachments/`、`anchors.json`；gitignore、可丢弃）：
   一次性/短命进程跑过 `enable` 会留下孤儿附件——只增不影响判定（新会话 key 不受干扰；
   `bind` 对已有绑定的 key 会给提示（终态 stale / 在途或原会话 bound）而非 typo 拒绝）。要清理时由人删除对应
   孤儿附件文件即可，删除不影响任何门禁事实（绑定以记录内容为准，附件只是身份缓存；写权已退役）。

1. **身份只经请求信封或宿主映射通道传递**：入口不读宿主环境变量、不从命令行猜身份；自动模式下身份由入口按执行边界派生（`issued_id`，`source=auto`），宿主会话标识经适配层映射文件（`.wf/.runtime/host-session-map/`）或适配层映射的请求信封（`WF_HOST_ENVELOPE`，bootstrap 对安装记录 `session_identity` 的 `env:` 声明通用实现）承载；显式信封优先；取用次序＝边界在途会话续用 → 宿主标识 → 进程锚派生（在途续用仅在存在未终态在途对象时生效）。宿主标识缺失时按执行边界派生（不猜）；派生也失败才报 `WF_IDENTITY_UNRESOLVED`。**锚点派生要求 `enable` 与后续命令处于同一 OS 会话**：若宿主每条命令新建 OS 会话且不提供会话标识，自动模式无法跨命令续用（下一条命令 `WF_NOT_ENABLED`），必须由宿主适配层提供显式信封（`--envelope`/stdin/`WF_HOST_ENVELOPE`）或改用持久终端；`wf` 不按 cwd 或全局指针猜身份。
2. **不代人作答、不代跑终端确认与令牌**；人的决定只经命令契约声明的人类输入通道承载
   （`--decision`/`--plan`/`--disposition` 与 judgments、authorize、accept-unknown 等 `--file` 类输入；
   形状以 `wf help <命令>` 的 `inputs` 为准）。
3. **入口输出的 `tier` / `code` / `facts` / `next` 是唯一判定源**；不自行改写状态或补写门禁结论。
4. **解释器按本节「执行器」选择并整会话固定**；`WF_EXECUTOR_UNCONFIRMED` 或审批拒绝时停下报告，不换解释器重试。
5. **锁忙（`WF_WRITER_BUSY`）**：来自记录读写窗口（短；归档的 git 提交在锁外）；收到该码时等窗口结束后重试同一命令，不删锁、不抢占。归档提交冲突是 `WF_PERSISTENCE_FAILED`，按幂等重入归档，不要等锁。
6. **宿主未提供会话标识时，同一执行边界同时只推进一个任务**；逐聊天可区分的通道（如 dsh `env:`）可并行不同对象；hook 映射出现 `inflight_reuse` 时按单槽复用处理：**这一态写命令不自动补默认 `--task`**（可能作用到另一聊天的对象），要求显式指定；`run` 写命令要显式 `--run`、`stop` 用 `--task <id>` 显式指定（未给才要求换会话）；只读命令仍按默认指针解析。同一对象可被多个会话绑定；绑定只是默认指针，记录写由 `.wf-lock` 串行化。**同一聊天内要并行多个 agent/命令流**：由主进程给每个流不同的显式信封身份（`session.identity.session_id` 不同），各自 enable 后为独立会话（受支持的隔离通道）；没有独立信封时不要并行多个 agent/命令流，它们共享 session key 与绑定，默认 `--task` 会指向最后一个对象；并行请用不同聊天/终端（显式 `--task` 可用于同一对象；`task-new` 的 `rebound_from` 报出被换走的旧对象）。完整规则见 `wf-continue` 的「工作习惯」段与本节绑定约束。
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
- `WF_EXECUTOR_UNCONFIRMED`（配置的执行器不可用/版本不足）或宿主审批拒绝：停下并报告事实，由人修正 `python_executable` 键或安装 Python>=3.11 后重跑。
  **不要换另一个解释器重试同一条命令**，不要改写信封/路径绕过，也不要另做本地包装或 shell shim 来绕开执行器；系统 `wf` 只是转发便利，既不是执行器解析的替代，也不是运行期必需。
- 卸载/repair 的独立入口例外：它们不导入运行时，可用系统或人显式选择的已核实 Python 直接运行自身。

### 草稿/输入的路径解析（唯一定义）

- **写**（`--out` 等）：以 `.wf/` 开头的相对路径按**项目根**解析；其余相对路径按**任务目录**；绝对路径原样。
- **读**（走同一口径：`--from-draft`/`--decision`/`--changes`/`--reuse`/`--plan-answers`/`--workspace-exclusion`/`--authorization`/`--creation`/`--attestation`/`review-decide` 的 `--plan`/`--gap-acceptance`/`--main-review`/`--single-reviewer-acceptance[-revoke]`）；**其余读入旗标按 cwd**（`spec --file`、`authorize --file`、`judgments --file`、`review-launch --launch-request`、`stop`/`task-abandon`/`definition prepare --end` 的 `--disposition`、`run terminate --plan`），跨目录时给绝对路径：以 `.wf/` 开头的相对路径按项目根解析；其余按**当前 cwd**。`--review-notes` 例外：先按任务目录、再按 cwd。
- 因此「写进任务目录的草稿」要用任务目录内的相对名或绝对路径读回；跨目录操作时把同一个**绝对路径**交给写和读两端。快速核对：`--out` 的回显 `facts.path` 就是权威落点。
