# 机制稿逐轮修订叙事（§0.1 迁出件）

> 本文件从 `wf-framework-mechanism.md` §0.1 迁出（2026-11-29 人裁授权：设计稿 §0 维护协议
> 「历史修订理由写任务记录与 Git，不堆入产品规则」）。内容为原始叙事逐字保留，仅作历史记录；
> 修订效力由机制稿 §0.1 摘要表与正文现行文本承载，本文件不构成规则来源，不进入发行清单。
> 本轮同批的其余修订（Q3 张力声明句、charter/index 摘要更新）见文末附注。

---

输入为 2026-11-01 的工作树定稿版本及 2026-11-02 用户明确批准的首次基线语义修订；2026-11-05 人裁把 skill 投放根收窄为「目标项目内」，同批改设计稿 §1.2、设计稿 §8.2 的资产落点行与本文 §10.1 并更新本摘要；同日另由人裁新增设计稿 §8.2 的「轮次串行门禁」（第一轮未完成、含 dogfood 未完成时不得开始第二轮实现），本摘要随同批更新；本日同批人裁“必要验证由各任务步骤 verifications 承载”并同步设计稿 §5.7 措辞；2026-11-06 人裁把轮次串行门禁③的 dogfood 开跑时点改为「门禁①成立后即可开跑，不必等待收口全绿」（只改该句，义务子句不变），本摘要随同批更新。2026-11-08 身份粒度人裁（C1=①执行边界）与自动身份模式交付，同批改设计稿 §1.3 会话身份定义句、frontmatter environment 与设计稿 §3「使用环境」句，本摘要随之更新；2026-11-08 另把入口命令形态改为以 `<解释器>` 指代（缺省系统 `python3`，可为已确认执行器或人给的绝对路径），同批更新本摘要。2026-11-09 人裁把身份取用次序改为「宿主会话标识优先、执行边界派生回落与冲突判据」（全部宿主，不只 dsh），同批改设计稿 §1.3 会话身份定义句、设计稿 §8.2「无稳定会话身份」行、本文 §1.4 映射段、本文 §12 的 D14 行与索引第 112 行，本摘要随同批更新。同日另由人裁 P2 的三处字段与一处删除：① 本文 §8.3 增 spec 规则的 `check` 与 `clauses`（只增不改、deprecated_summary ≤80）；② 本文 §3.5 的 check 记录增 `anchor.parts`（失配列差异的第二端，旧记录 null 时标 diff_unavailable）；③ 本文 §9.2 的 dispositions 定字段并要求`recheck_by` 非提出者；④ 删除两轮额度（本文 §9.1、本文 §9.2 与设计稿 §4.3、设计稿 §6.5 同批改），本摘要随同批更新；⑤ 本文 §9.2 增「规则不得自证」与 `broken-reference` 豁免的**声明 + 人复核**口径（2026-11-09 人裁 B），2026-11-09 另采纳四项 v42 独有概念的机械口径（新增本文 §9.4：漂移位置引用、`standard_drift` 阻断、判断偏好、空展开确认不可用），同批在设计稿 §6.5 前加一句指针，本摘要随同批更新。2026-11-12 订正本文 §1.4 两处失实表述：正文原写「`provider=wf` 的签发路径在第二轮交付」与「人显式选择并可可靠携带的 wf 签发路径」，与 2026-11-08 已交付的**自动身份模式**（执行边界派生 + 自动签发 `issued_id`，显式信封按设计拒绝）及本文 §12 的 D14 行「已提前到第一轮」矛盾；本次只订正这两句的事实表述，不改判定、字段与门禁。同日人裁「指引就地、不成层」：设计稿 §1.1 新增该句（判断类指引写在用得上它的判据位点上，不为指引另设独立 skill 或独立层；完整论述只写一处，论述不跨文件复制），同批删除曾单独承载十条判断指引的 `wf-judging` skill、把十条搬到对应流程 skill 的判据位点，并改写本文 §9.4 的载体段与实现稿「已知边界与实现说明」节的登记条；本次只改**指引载体形态**，不改任何判定、字段、门禁与原因码。同日两处口径统一（人裁甲）：① 本文 §5.1 与 本文 §11.3 的 `persist_pending` 适用范围加入 `run.finish`（与本文 §7.4 原本的写法对齐，只统一终态语义、不改判定）；② 本文 §3.5 的 d 档语义按实际接入改写为「命中批准触碰面却被另一活动任务显式登记为未处置 WIP」，并写明「已提交但归属不可解析」不在其范围（那需先改候选集定义，属另一变更）。同日人裁丙：把实现已在用、但条款漏写的三处**收紧到机制稿**——① 本文 §7.1 的局部 id 字符集纳入 `human_points` 与 `verifications` 的 id；② 本文 §7.2 的创建输入要求**逐步骤声明**步骤适用性；③ 本文 §1.5 登记 `paused_reason`/`resumed`/`closing.at`/`closing.pending` 为只读信息字段（判定只读 `paused` 与 `closing.mode`）。这三处只把既有实现的意图写清，不改判定与门禁。2026-11-12 另按两份 dogfood 分析报告的核验结果做三处语义修订并同批更新本摘要：① 设计稿 §4.2 增「外来未提交改动的摘要绑定排除」（只解除开工/Check 阻断，不进交付/指纹/材料、不构成提交授权），设计稿 §8.2 增二值场景「外来未提交改动排除」与本文 §3.5 的 x 档/失效规则；② 设计稿 §6.5 明确「未覆盖的轴不构成本次审查通过」，设计稿 §8.2 增三档场景「审查覆盖缺口」与本文 §9.2 的接受文件口径；③ 设计稿 §4.2、设计稿 §5.7、设计稿 §6.5 的既有义务在实现侧的落点收紧到本文 §3.2（实例定义快照入锚点）、本文 §3.5（验证日志完整落盘与截断可见）、本文 §9.1（材料差异源为任务基线、发起请求机械化、外发确认按 scope_digest 绑定）与本文 §9.2（报告输入面单一实现）。本次不改 charter、不新增定义条目、不放宽任何既有拒绝。2026-11-13 同批复审补齐六处接口一致性：帮助文本与入口一致（`review-launch` 请求可选、`review-decide --gap-acceptance`）、`review-status` 增覆盖状态投影、任务记录模板声明 `execution.workspace_exclusions`、排除声明的 quote 只存遮罩摘要与 `attestation_digest`、中文凭据词（口令/密码/密钥/令牌/私钥）纳入遮罩、缺口接受与登记/不可用互斥；基础提交为 `15318f56a9e1a2eba9772b887755449aeb7abb88`，其后存在人工确认状态与上述获批规则的未提交更新，故以文件内容摘要固定本稿输入。2026-11-13 同日审查判定修正（基线 `5a55c398`，输入为两份 dogfood 分析报告、四份会话日志与源码核对）：① reviewer 报告明确为辅助证据，`review-decide` 产生 verdict 前必须有主会话五轴复核（`reviews.main_reviews[]`、`--main-review`/`--main-review-draft`），覆盖按主会话复核与报告两源合并、两者都未覆盖才是缺口（2026-11-20 改为按主会话采信合并）；② `report_input_problems` 增 `read-scope`/`excluded-scope` 矛盾检查，删除 `scope-exceptions` 与 `material-gaps` 的缺口/失败消费，全轴 uncovered 的报告自身结论改为 `unavailable`；③ `review-context` 输出 `submitted_scope`/`readable_scope`/`exclusions`，`readable_scope` 改项目内业务代码、`focus_paths` 标触碰面；④ 外发范围明确为「任务 + 材料类集合」，不宣称绑定具体路径；⑤ 归档正常持久化成功后自动释放写权，释放失败只报告事实；⑥ 清除 `bind --run`/`run *` 未交付、自动模式 `generation` 必填、`diff.patch` 相对 HEAD、`report.md` 等旧口径；执行器纪律收敛为 `workflows/session-flow.md` 一处；⑦ 设计稿 §1.1 的机制/AI/人分工改按「能否由明确输入稳定计算」划分，语义分叉收窄到改变目标/承诺/授权或无法消解的冲突。本次不改 charter、不放宽两位异种 reviewer 的承诺，不新增 skill 或层级。 2026-11-20 审查链路与版本身份修正（输入为两份首轮分析报告与当前 HEAD 源码复核）：① 发起/取材料复用 `check_validity`，旧 Check 不再能发起新轮；② 覆盖合并消费主会话 `reliance`/`sources`（none 不贡献、partial 仅采信轴、primary 全贡献）；③ 本轮 verdict 改由未关闭 blocking 触发，误报关闭后可同轮重判；④ 缺主会话复核/主会话 fail 无 finding 改按输入错误（`WF_REVIEW_INVALID`）；⑤ `submitted_scope` 成为物化输入，报告读声明与 launch exclusions 做机械矛盾检查；⑥ 版本身份升 0.1.3，打包拒绝复用已 tag 的版本；⑦ 设计稿 §1.1 补「可计算≠硬门禁」与「残余风险交人」两句。本次不改 charter、不新增 skill 或层级、不实现 `upgrade --apply`。2026-11-23 dogfood 四轮修正：把 `--export-deviations` 登记为升级入口的只读子操作（不取写权、不暂停任务、不改安装记录；导出全部本地偏离并标 pending/accepted，补丁基线为 N）；升级同批补发行清单副本同步、已接受偏离自检、本地缺失人裁、缺 writer 阻断、维护账本与 gitignore/落点边界核对。2026-11-23 人裁「安装不再区分平台」：`--platform` 从安装/开发态部署/升级三处移除，`PLATFORMS` 成为唯一来源、一次装齐全部平台根与全部 hook 资产；重复执行同一条安装命令的意义由「追加平台」改为「补齐缺失落点 / 内容差异转升级」（`verify_installed`，`add_platforms` 删除）；设计稿 §3 skill 投放段与本文清单 schema 的 platform 键语义同步改写。同日十六轮复审后的修正：① 材料 diff 的路径解析支持 Git 引号/八进制转义形态，解析不出时fail-closed 按配置类全量遮；② redact_commands 恢复按字段名遮罩（argv 语义与字段语义并存）；③ check_next_hint 识别「未判定且锚点未变」的进行中轮次，提示继续该轮而非重新发起；④ 开工验证命令移到门禁/工作区/唯一性/PRD 核对之后执行。同日十五轮复审后的修正：① 材料 `tests.json` 的 commands 改走 `redact_commands`（argv 用位置语义、其余字段全量），修掉「材料比入库记录暴露更宽」的档位错配；② 开工验证不再吞掉超时配置错误（非法值按 `WF_RECORD_INVALID` 抛出且不执行命令）；③ 材料日志副本每次生成前无条件清空；④ `redaction.json` 的 `material-literal-heuristic` 增 `surfaces` 表（三个外发面的档位与理由），并按十四轮后的真实残余面改写 `residual_risk`。同日十四轮复审后的修正：① 审查材料 diff 改为**按文件分片选档**（配置类走全量规则、代码类只遮字面量，`is_config_path`/`redact_for_path`），PRD 走全量，`status.json.redaction` 说明策略；② 默认发起请求补 `check_anchor`（同锚点复用在真实路径闭环）；③ 抽出 `verification_timeout` 供 Check 与开工验证共用，开工验证受 `verification_timeout_seconds` 约束、超时归 `WF_CHECK_FAILED`；④ 恒真断言扫描扩到整个 `scripts/tests/`。同日十三轮复审后的修正：① 材料 `tests.json` 只写一次（删掉原文首写），结构化脱敏按**字段名**判凭据（`redact_object` + `_structured_secret_key`）；② 材料档残余风险（纯字母无数字裸值不遮）登记进 `protocol/redaction.json` 的 `material-literal-heuristic` 并加边界测试；③ 材料范围校验与Check 下一跳都改为锚点/门禁感知（同锚点重验不再要求重开一轮；报告摘要失配时不再提示直接收工）；④ 新增断言卫生扫描（AST 层查恒真断言），修掉上一轮派生矩阵里的空转断言。同日十二轮复审后的修正（判据重定 + 指引跟上门禁）：① 材料级遮罩的判据由“有没有引号”改为“像不像字面凭据”（含数字、无调用/下标语法、长度 ≥4），中文键与 `Bearer =` 赋值形态同口径（此前同语义类内不一致、材料明文外发）；② 材料改为**一次性写脱敏结果**（新增 `redact_object`），取消“先写原文后覆写”；③ 轮次身份与 Check 下一跳改为锚点感知：同锚点重跑不再要求重开一轮；④ 空命令的判据按“必须执行的验证项”（required 或被引用）计算。同日十轮复审后的一组修正（脱敏与绑定面，不改判定语义）：① `redact_text` 的裸前缀规则原排在键值/flag 规则之前且值类可吃 `=`/`:`，`token = value` 只掩掉分隔符、真值明文——按“具体形态先、裸前缀后”重排、值不得以分隔符起始、关键词预筛不再掺空白形态，并按协议承诺的形态做**性质矩阵**测试（形态×分隔符×长度×引号），不再手挑样例；② 遮罩分两级：日志/回显用全量规则，审查材料（`diff.patch`/`prd.md`）用 `redact_material`——只遮字面凭据（引号值、Bearer/Authorization、厂商令牌、PEM、URL userinfo），`password = read_from_store()` 这类调用保持可审；③ 材料里的Check 日志改为**先核身份再物化**：未引用或摘要不符的日志不进材料包（此前先复制、事后标注）；④ 手工验证决定新增 `content_digest` 绑定（`status` 暴露 `delivery.content_digest`），机械修订入口核对决定里的 `object_digest` 与当前 PRD 摘要；⑤ 审查绑定在“重跑 Check 但锚点相同”时继续有效（`check_id` 变化本身不再判 `WF_REVIEW_INVALID`）。同日九轮复审后的三处修正（不改任何判定/门禁）：① `redact_text` 按协议 `secret-mask` 的承诺形态**一次性规格化**（Authorization/Bearer 含引号值、flag 与键值含引号多词值、厂商令牌、PEM 私钥块、URL userinfo、中文键名），并**删除窗口机制**——窗口曾兼作“值的可见范围”，是连续四轮漏遮的来源；改为全文逐条应用 + 字面预筛，256KB 最坏 <40ms；② 审查材料（diff.patch/prd.md）生成时同批脱敏（材料是外发物），status.json 标 `redacted: true`；③ 卸载只摘掉 entry 内的**本脚本成员**（保留同组用户命令），hook 判定把 `matcher` 纳入触发条件（带 matcher 即 `conflict` 交人）。同日六轮复审后的一处**口径对齐**（不改判定）：设计稿 §1.1「固定流转程序化」清单里「三方升级匹配…随 0.1.5/0.1.6 发行」改为「随 0.1.5/0.1.6 的源码树交付」，并点明0.1.1–0.1.6 未打 tag、不是升级来源/目标（与 wf README 设计稿 §3 的 tag 事实一致）；另登记同轮两处机制修正：首装重入只接管「无持有者」或「安装维护检查点」的写权（会话持有禁止接管，设计稿 §4.4 持有边界），以及开工验证失败输出复用 `check.redact_text` 同一遮罩。同日三轮审查后的两处**指引结构**调整（不改任何判定/门禁/字段）：① 设计稿 §1.1 前置一句「默认规则（先读这一句，其余为细则）」——在已批准目标与范围内 AI 自主诊断/择优/实现/补测/收敛，仅人签封闭清单与无法消解的冲突才交人；它是对既有判据句、正面授权与负向禁令的**摘要与阅读顺序**，不新增规则、不复述清单；② 设计稿 §1.2 补「作决定 vs 转录」边界：决定内容必须由人明确给出，模型可按该选择填写决定文件（`--draft` 骨架即为此用），不得推测/补造/替人选择；同批把 `task-approve/replan/rework/stop --draft` 的 next_ 文案改为「按人的明确答复填写」。2026-11-23 dogfood 五轮修正（输入为 a/b 两份首轮分析报告、四份实测会话与当前源码核验）：① 设计稿 §1.1「固定流转程序化」清单把「三方升级匹配」的交付状态改成已交付（原文仍写「本轮随设计稿 §7.2 upgrade 交付；未交付期间该条为登记缺口」，与 0.1.5/0.1.6 实况不符）；② 设计稿 §1.1 人签封闭清单补「机械修订的等价性签认」（`task-approve` 的 `choice=机械修订` 一直要求人签，清单此前漏列）；③ 设计稿 §1.1「机制侧只提供它需要的事实」补 `exits` 令牌表与 `--draft` 只读骨架，并写明两者不构成新层级；④ 部署表 `session_identity` 的 `env:` 前缀补口径（只表示该值在适配层/显式信封可见，未交付适配层的宿主运行期等同 `unknown`）；⑤ 同批登记两项机制字段变更：升级的 `--keep/--restore`、预览 `selected_paths`/`before_states`、`--export-deviations` 清单与安装记录处置留痕统一用**项目相对路径** token（内部身份仍是 `(root_ref, target)`），以及安装记录新增 `host_hook_entries`（宿主 hooks.json 条目的当前与上一版命令串），升级应用段据此维护条目、`self_check` 核条目存在与命令串。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。 2026-11-24 dogfood 六轮修正（输入为对最新 0.1.7 源树的两份外部分析、四份 traffic_monitor 实测会话与当前源码/合成输入核验）：① Check 下一跳按「在途轮＋锚点」判定（旧 verdict 留作历史，不再把在途未判定轮挤成重新发起——取代十六轮③的旧条件）；② 材料 status.json 汇总后一次写出（日志问题并入后不再丢 `redacted`/`redaction`）；③ 验证日志物化口径统一为「先核身份、不进包、problems 列因」（本文 §9.1 同步，删除 `verified=false` 旧表述）；④ debug-ruling 裁定归还主会话授权内（本文 §1.3、本文 §8.1、本文 §11.2 同步；机制保留计数、证据、留痕与归档门禁，只改裁定者；写者收窄为 task-check `--decision`；WF_SEMANTIC_DECISION 码表通用文案与本用法解析者的差异已注记；「不同问题」裁定的 finish 投影由 `archive --draft` 的 `facts.debug_ruled_different` 补齐复核面）；⑤ 会话轮换出口统一为「完成/放弃」（暂停不解除在途绑定；本文 §3.4 四态②与 `enable --new-session` 门禁同口径）；⑥ 升级帮助示例只引用已打 tag 的发行版本并加机械护栏测试；⑦ wf-review 材料指引、wf-review-action 外发确认口径与实现对齐。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。 2026-11-24 dogfood 七轮修正（输入为两轮独立审查报告与当前源码核验；本文 §9.1 行、本文 §9.2 两段与实现同批）：① 轮次材料固定——`review-context` 首次物化后在 `materials/materials-manifest.json`（`wf-materials-v1`：check_id、check_anchor、逐文件摘要、材料 facts）落盘固定，同轮重入校验复用不重写，同锚点换 check_id 仍读首轮材料并由 facts.materials_check 标注，判定 `result.materials` 记 `{check_id, manifest_digest}` 可还原 reviewer 读到的材料版本（取代本文 §9.1 表内与设计稿 §6.5 中「重跑 Check 换 id 即旧报告失效」的同源旧句，两处同批订正）；② pass 判定新增任务级校验——全部轮次的已知 blocking 必须已关闭（本次 `--plan` 处置计入），与归档门禁 C2 同源，unavailable 不受限；③ `check_next_hint` 已判定判据统一走 `latest_decision`（存量 rounds[] 为空从 result 回退），有未关闭 blocking 时不再提示「可请人直接 finish」；④ `task-approve --draft` 按正式入口同判据预检 PRD（模板/plan 块/占位/touch_paths 前移；依赖决定文件的校验不前移、正式入口保留全套重核），facts 附 pending_plan_questions，帮助 object_digest 口径改准（键必填、值推荐填、留空=最低绑定兼容）；⑤ `review-context` 续写分支补齐 submitted_scope/readable_scope/exclusions/anchor 与真实槽位 request.json 路径（首次与续写共用 launch_facts）；⑥ 设计稿 §1.1 判据句补「机制合法输入两类」（客观事实 + 已由人/AI 给出的语义结论），人签封闭清单补性质说明（清单列语义签认类决定、人工入口动作不进清单、AI 可按明确回答转录），索引「调用权分层」消费列补设计稿 §1.1。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。 2026-11-24 dogfood 八轮修正（输入为两份独立审查报告与当前源码核验）：① 判定侧消费材料身份——`review-decide` 与 `review-context` 共用 `materials_identity_state`：drift 阻断、legacy 按现场字节采纳并标弱身份、unmaterialized 如实标注，`result.materials` 与 `facts.materials_state` 记身份状态，判定不重写 manifest（本文 §9.2 同步）；② Check 下一跳不再把 AI 送进必被拦的 finish——有未关闭 blocking 时轻量任务改按「先关闭→重查→收工」，在途轮带旧 pass 绑定也须先关 blocking 才能 finish，收敛动作只在 `check_next_hint` 一处出现；③ PRD 摘要口径唯一（0.1.7 上手写或照旧报错抄的 LF 口径 `object_digest` 需按新草稿重出）——`read_prd_bytes` 单次读取同时给解析文本与原始字节摘要，草稿预填、正式批准、机械修订、replan 与开工快照共用，CRLF 不再产生两个摘要（本文 §3.5）；④ 会话轮换与普通 enable 共用 `session.object_terminal_state`：绑定对象记录缺失按 unknown 拒绝并给 `status`/`repair` 出口；⑤ 设计稿 §1.1 判据句改为两问（资格 → 后置条件，后置条件正文随句、不留位置式指针）并补「后置条件先于门禁」，固定流转清单加和解句（清单＝已承诺面，新增项仍过后置条件）；人签清单把「外来改动去向」并入「偏离裁决」、取值域与 `kind=框架改动` 三值一致，并说明可先继续未受影响的活；设计稿 §8.2 增「框架自有改动归属」二值行（记录不阻断）、「WIP 去向」三档行注明不套本行，机制稿 G08 场景组与三档映射同批登记；judgment 的 `kind` 域补第 9 值 `框架改动`（含写者、`by=human`、消费点、失败出口），help 的 `框架改动` 指针改指 `wf-continue`「vendor_dirty」段，`wf-review` 增材料只读条并重排步骤号；设计稿 §1.1 四段机制契约移到本节末（同节内重排，不改 § 号与索引定位），`wf-variant` 标题与落点标注历史化，发行树随该版重建。 2026-11-24 复核修正（输入为两份外部报告、四份会话与当前源码核验；本轮同步设计稿 §1.1、设计稿 §6.5）：① 设计稿 §1.1 判据句的后置条件由「消费点（含 `next`）」改准为「改变哪个实际动作、保护哪项已承诺的结果」，并写明只被打印不算消费点——`facts`/`next` 本身也是程序输出，旧表述近乎自证；② 同节「交人」补触发点：归属/来源先核快照、提交与 WIP 证据，只有证据冲突或要决定接管/排除/提交时才问人（`wf-continue` 的 `preexisting_in_scope` 行随之从「先向人确认」改成先核后问）；③ 轮次材料发布改为 staging 写全后原子发布，中断不再留半包；④ 报告绑定材料身份（`materials` 字段：骨架预填、导入登记 `reviews.imported[].materials`、判定比对，身份取被审 check_id + 逐文件摘要、不含时间戳），设计稿 §6.5 的锚点段同批补一句；`materials_check` 的 `fixed` 改取真实 state；⑤ 两处 drift 出口改成可执行的三条（放回原字节 / 只删 manifest 采纳 / 连内容与 manifest 一起删），修掉「只删内容」被 drift 挡住；⑥ 启用前置（Trellis 互斥 + 平台）抽成唯一实现、两个启用入口共用且在写盘前跑（此前 `--new-session` 整段不跑、普通启用先写附件后查冲突）；⑦ 正式批准 `object_digest` 由「有才比」改必填精确匹配；⑧ `wf-bootstrap` 的五类证据清单删成指针，`wf-review-action` 导入示例与导入 `next_` 带轮次、导入报错列出待处理轮次。影响核对：①③④⑤⑥⑦ 改变判定/写入时点，逐条核了消费者与失败出口（前三处见本文 §9.2，后四处见本文 §2.1 与本文 §9.1）；②⑧ 只改判据位措辞与示例，无新增判定字段。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。2026-11-25 系统级 wf 命令分发修正（输入为用户明确要求：wf 像 trellis 一样从登记 Forgejo 源安装为系统命令，再由它安装/升级/卸载；安装不传发行引用，升级取最新发行，修正后为新版本并重建发行树）：① 设计稿 §1.1 命令启动改为系统级 `wf` 入口（维护面 + 运行期转交），设计稿 §1.3、设计稿 §3、设计稿 §7.1、设计稿 §7.2、设计稿 §7.3、设计稿 §8.2 与索引同步；② 本文 §10.1 增系统命令落点、本文 §10.2 增登记源缓存与 tag 解析、本文 §10.4、本文 §10.5 命令入口改线；③ 实现方案第 1.5、2.1、3.1、3.3、4.1.1、6.4、7.2、8.4 节同步，新增 `docs/workflows/wf-cli/` 发行包；④ 版本升 0.0.8 并重建发行树。本次不放宽任何既有拒绝，不新增 skill 或层级；用户面移除发行引用/本地检出根参数。**追加（同日，系统命令安装/自升级）**：系统命令安装改为无版本 bootstrap，取 Forgejo 最新正式 release 的 `wf_cli-<version>-py3-none-any.whl` 附件；release 必须保存该附件；新增 `wf self-upgrade` 升级系统命令本身，与项目内 `wf upgrade` 分离；设计稿 §1.1、设计稿 §7.2、设计稿 §7.5、实现方案第 1.5/2.1/4.1.1 节与索引同步。2026-11-26 `--project` 可选与发布收口（输入为用户明确要求：`--project` 变为可选、缺省用当前目录；Forgejo 只保留最新 3 个 release 及其 tag；首次安装入口改本地 Python 脚本）：① 设计稿 §1.1 命令启动的入口契约改写为「`--project` 对所有入口可选且缺省用当前目录，脚本位置优先、两种缺省都过同一 `.wf/` 布局核对，不跨父目录搜索」，设计稿 §8.2「本地命令引导」行同步；② 本文 §10.5 的 installed/重取入口定位句与恢复入口归属句同步；③ 实现方案第 3.1 节目标定位表与第 3.3 节独立恢复入口启动例外同步；④ 发布侧把 tag 与 release 作为同级保留对象（先删历史 release 再删旧 tag），首次安装提示改为 `python3 scripts/install-wf.py`，并移除本实例不可用的 Forgejo Actions 发布路径。本次不改判定、字段、原因码与任何既有拒绝，不新增 skill 或层级。2026-11-26 系统命令资产基址修正（输入为用户实测报告：`wf self-upgrade` 用`https://forgejo.xzc.com/...`（缺 Web 端口）下载 wheel 失败后静默降级为 git 安装，只打印 OK）：① 本文 §10.2 明确资产基址的唯一事实链（环境值 → 本机安装记录 → 登记实例缺省含端口），并禁止从 git 源地址推 HTTP 基址；② 附件未取用（404 缺失 / 连接失败）一律按降级报告，写明按 tag 从 git 构建、被拒绝地址与原因；③ 安装记录 `~/.wf/system-command.json` 由安装入口写、自升级只读，成功取到 wheel 时补写；④ 实现方案第 4.1.1 节第 5 条与 wf-cli 发行包同批同步。本次不改判定、字段、原因码与任何既有拒绝，不新增 skill 或层级。2026-11-26 系统命令与项目运行期解耦（输入为用户明确要求：全局 `wf` 卸载后目标项目的 wf 控制流必须照常可用）：① 设计稿 §1.1 命令启动改为「系统命令是维护面唯一入口、运行期以项目脚本为准，卸载系统命令不得使控制流不可用」，设计稿 §8.2「本地命令引导」行同步；② 本文 §10.2 登记系统命令与项目资产互不隶属、`wf self-uninstall` 不读写项目 `.wf/`；③ 实现方案第 3.1 节增「已卸载系统命令」定位行；④ 下发流程文档同步（`session-flow` 以项目脚本为权威入口、`maintenance-flow` 给出 repair/uninstall 的项目内单文件入口、`instance-flow` 说明推进不依赖系统命令）。本次不改判定、字段、原因码与任何既有拒绝，不新增 skill 或层级。2026-11-26 六轮 dogfood 复核修正（输入为两份外部报告、六份实测会话与当前源码核验）：① 设计稿 §1.1「默认规则」补「批准前的调查与可逆准备属自决面」，边界改为「动作是否越出本步授权或留下不可逆后果」；② 同节人签封闭清单补四类（基线/项目配置提案、`task-replan` 的实质规划变化、工作流定义准备范围授权、实例创建的确切版本/输入/适用性确认）；③ 同节「指令分工」补「入口用法只有一个描述面」纪律（帮助 + 取值域登记表），并把「两个描述面各自演化」的实证漂移写进理由；④ 本文 §9.2 的复核保留规则收敛为一处实现（register-only 与正式判定共用），本文 §9.1 的材料发布改为按身份幂等归并；⑤ 本文 §3.5 的 tdd 证据要求同 `verification_id` 红绿，并接上「文档/调查类按已批准 `tdd_applicability` 免红绿」的适用性分支；⑥ 本文 §7.2 与本文 §7.3 的准备授权与实例推进按「先取范围授权、再起草；人判/略过按已落盘结果结案」落实。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。2026-11-26 同日二轮外部审查后的修正（同一批的加签，输入为外部审查报告与当前源码核验）：① Check 定稿段重放本次登记的排除声明（修复「以盘上记录为准」时漏掉的人输入重放，否则带 `--workspace-exclusion` 的 Check 恒报 `WF_CHECK_STALE` 且声明不落盘）；② 机械修订的等价域扩到 plan 版本绑定的全部语义面（验证声明摘要、`tdd_applicability`），堵住用排版签承载语义变更的通道；③ 实例创建消费人的创建授权并记 `creation_decision.source=decision`，不再自报 `source=human`；④ 准备通道限未绑定会话，创建时重算准备范围摘要；⑤ TDD 红绿须同验证定义（新增 `verification_digest`）；⑥ 报告的到齐判定先于人数判定；⑦ 码表增 `WF_REVIEW_FAILED`（正当不通过与输入不成立分码）；⑧ 草稿旗标与真实输入同给即拒。设计稿 §1.1 的入口用法条同批改准（旗标/字段形状/示例只在帮助）。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。2026-11-26 六轮外部审查后的修正：① `run advance` 的末步结案与「创建下一步任务」两处都写回 `step_results`（此前只回显 facts / 只写 cursor，`run finish` 重读磁盘仍判未完）；② `run finish`/`run terminate` 在 `persist_pending` 时可按补交的 commit 授权**重入续做**（只重做固定提交步骤），真正结束才报已结束；③ 准备通道：写权处于 `recovering` 等非空闲态时一律不写准备记录；`retained_wip` 成为**可消费事实**——重新准备关闭保留并记进入时的摘要差异，其他对象取写权时按摘要核并把该路径指名归属到准备记录（摘要失配即 stale，需重新出处置）；④ 复杂度条件② 的 `AGENTS.md` 判定移到其他契约路径之后，并给 `basis=managed-block-unchanged-at-approval` 事实与 `contract_changes` 声明入口。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。2026-11-27 十一轮收敛项（步骤契约与单次验证运行）：① 实例为步骤建任务时把定义声明写进任务记录 `execution`（`step`/`actions` 初始 `pending`/`human_points`/`verifications`），Check 准备段兑现三类事实（必做动作须有 `action_result` 决定、步骤内人判点须有决定、声明验证 id 须在已批准 plan），动作结果由决定在**门禁求值前**派生（单一应用点）；② 新增 `task-check --run-verification <id>`：只跑一条已批准验证并记 `execution.verification_runs`（身份+退出+日志），不产 Check 结论、不动锚点，并与 `--decision/--review-notes` 互斥；TDD 红证据因此可来自单次运行；③ 修正 `decisions.canonical` 的语义：只归一**同义写法**，取值语义不同的域返回取值本身（此前 `failed→passed`、`keep→commit`，会把人工验收的失败结论当通过）。本次不改 charter、不放宽任何既有拒绝、不新增 skill 或层级。2026-11-27 控制流修复批：`WF_SCOPE_UNRESOLVED` 的 d 档在运行期给出可执行 `facts.exits`（报告方 pause→release；持有方按 `stop` 的 commit/transfer/reverse 处置；人裁决只决定由谁处置；`wf repair` 兜底写权记录残留）；`review-decide` 的收敛出口按 `anchor_stale` token 分档；写权 WIP 排除面按绑定对象收窄（实例口径＝当前任务＋返工谱系；返工来源 T 由 R 承接）、已处置登记按内容摘要豁免且不掩盖第三方改动；码表与 `protocol/codes.json` 同批对齐。不增删原因码与门禁步骤，但**收窄了一条门禁的触发面**（写权前置的 WIP 排除按绑定对象收窄、已处置登记只豁免本任务），收窄方向已按 2026-11-27 人裁落地：返工谱系豁免（本文 §6.2 承接方＋核销点）、聚焦＋谱系口径（本文 §4.3/本文 §4.4）、keep 归属收紧（本文 §4.3）、d 档出口按对象形态条件化（本文 §11.1）；『实例写权作用域是否等同同对象』（本文 §4.3/本文 §4.4）（`stop --keep` 的 e 桶禁令已落地，本文 §4.3），登记于 `wf/analysis/backlog-controlflow-round1.md`。

2026-11-28 契约一致性补正（人签清单与单 reviewer）：设计稿 §6.5 原同时写「单 reviewer 不产生判定」与设计稿 §1.1/最终门禁的「单 reviewer + 人签残余风险接受」，现统一为：无接受时人数不足不产生判定；有接受时按最终门禁第 3 条留痕降级（不默认），设计稿 §8.2 反例改为「只有单 reviewer 且无人签接受仍按复杂归档」。同批把 `task-rework`/`task-replace`/`task-abandon` 的人签决定补入设计稿 §1.1 封闭清单（实现与设计稿 §5.6 早已要求人确认）。只改契约文本与清单，不放宽门禁。同批更新设计稿输入摘要。

2026-11-28 文档一致性修正（不改承诺）：设计稿 §8.1 速查原写「复杂任务至少三个异种 CLI，不足只能暂停/异常归档」，与设计稿 §1.1/设计稿 §6.5 已允许的「单 reviewer + 人签残余风险接受」相反；改为默认三 CLI、不足按设计稿 §6.5 降级或暂停/异常归档。设计稿 §1.1 判据句补「试点期测量例外」：设计稿 §6.5 登记的抽样只产提示、不阻断，不按消费点要求；试点结束由人裁。同批更新设计稿输入摘要；不新增/放宽任何门禁。

2026-11-28 另一项契约同步（人裁：Check 失败阶段）：原文写「检查 fail 留 check、修复回 execute」，实现为失败不迁移阶段且全库没有 check→execute 的入口；按人裁「改契约文本为实际模型」同步本文 §2.2 与 `protocol/states.json` 的 `phase_model`/`next_by_position`/`transitions.check`——常规 Check 在 execute 中执行、失败留在当前阶段修复后重跑；`phase=check` 只表示 Finish 中变更使旧检查失效、等待受控重检，不设 check→execute 的独立迁移。不新增入口或字段，不放宽任何拒绝。

2026-11-28 契约同步（人裁：设计稿轮换登记 + 设计稿 §1.1 三处澄清 + 启动①代次方向）：设计稿 §1.1 主动触发补「机制只核 activation、不核调用者」、本地完整路径把审查环境前提写为不可削减（不足只能暂停/异常归档）、强度如实声明补 review-decide 的声明来源边界；设计稿 §1.3 与设计稿 §3 登记同边界 `wf enable --new-session` 轮换（旧附件/绑定保留、在途拒绝）；设计稿 §5.4 与本文 §5.2 ① 把代次改为写入口 `require_held` 自查、启动报告只回显事实。同批更新设计稿与索引的输入摘要；**本段只改契约文本**，同批代码侧变更（用法校验、facts 键、错误顺序等）见实现稿与各入口，不能按纯文案同步审阅。
---

## 附注（2026-11-29 迁出批次）

- 同批：charter T4 新增「张力管理」声明句（体量偏离按 T6 观察重议，不改不可削减项）；
  索引 C4 行同步登记该句；机制稿 §0.1 摘要表三哈希随 charter/index 字节变化同批更新。
- 本批不改任何判定、字段、门禁与原因码。

## 2026-12-01 人裁批（#26 落点 id、#24 返工谱系交付）

- #26：定义验证声明 id 与落点 id 不同时，**以落点 id（`stored_in.verification_id`，缺省为声明 id 自身）为唯一 plan 侧引用**；声明 id 是定义侧身份，不要求在 plan 中重现。同批改机制稿 §7.2 的镜像句与 `tasks.step_verification_problems`（按落点解析）；冲突识别、Check 消费、批准镜像三处同规则。
- #24：返工来源 T 的终态——R 全部归档、交付路径覆盖 T 的批准触碰面（可证包含）且 T 无自身交付时，`task.work-satisfied` 按谱系交付放行（`mode: rework-lineage`），T 正常归档；部分覆盖按剩余工作恢复续做。同批改设计稿 §5.6、机制稿 §6.2，并同步 §0.1 的设计稿摘要。
- 本批不改其他判定、字段、门禁与原因码；版本不 bump。

## 2026-12-08 人裁批（审查独立性交人，机制只核报告有效性）

- **人裁**：人数、是否真的换了另一个 agent/CLI、审查署名是否与实施 CLI 相同，全部由使用人把握；
  机制只核报告有效性（结构/锚点/摘要、finding 关闭证据、主会话复核、规划与 Check 仍有效）。
  理由：报告身份是自报文件名、实施 CLI 是自报声明，机制无法区分「同一份工作的自审」与「同一 CLI 的
  独立会话」；把自报值当判决会挡住合法场景（同一 CLI 的独立审查会话被拒）。
- **同批改动的句子**：设计稿 §1.1 环境边界行与残余风险接受行、设计稿 §1.1 泄压③、设计稿 §6.3 路由
  输出句与人工介入句、设计稿 §6.5「辅助审查」首句/「审查人数与轮次」段/「审查判定」段/「不可用处置」
  段、设计稿 §6.5 最终门禁第 3 条、设计稿 §8.1 速查环境前提、设计稿 §8.2 两行（审查与正常完成、
  审查 CLI 身份确认）；机制稿 §9.1「审查身份与人数」段、机制稿 §9.2 身份段与「输入不成立」句、
  机制稿 §11 码表 `WF_REVIEW_INVALID` 行、机制稿 §12 的 `task.review-passed` 行与端到端行。
- **机制侧落点**：`review_independence_advisory`（唯一实现）产出 `single_reviewer` /
  `implementer_overlap` / `duplicate_reporter`；`decide`、`launch_facts`、`status_of_round` 同源消费，
  只进 `facts.advisory`。跨轮复用机制（`reusable_single_acceptance` / `reuse_single_acceptance` /
  `launch_scope_paths`、`reused_in_round`）随之删除——判定不再消费接受记录。人签接受退为纯留痕：
  撤回按签名标记、同一签名重交不复活、判定后同签名重入不重复落盘。
- **影响核对**：报告有效性相关的拒绝面（报告缺失/结构/锚点/摘要/主会话复核/自证关闭）不变；
  变化只在「人数/署名」这一类自报事实：由拒绝改为提示。归档门禁第 3 条相应改写，其余六条不变。
- 本批不放宽任何报告有效性或证据面拒绝，不新增 skill 或层级。

### 2026-12-08 追加（审查证据集合与留痕回显，评审点 1–3）

- **判定即固定本轮证据集合**：`result.imported` 只含判定当时已导入的报告；之后导入的报告不并入该轮
  （`launch_facts[].evidence_drift` 列出差集，同轮重判被 `WF_REVIEW_INVALID` 拒绝并指向新一轮）。
  这是"复核只对当时已报告成立"的机械化，不是新的人签点。
- **留痕回显读记录**：`acceptance_projection(task, round)` 成为唯一实现，`review-decide` facts、
  `review-status`、`archive --draft` 的 `review_advisory` 同源消费；调用参数只决定要不要新增记录，
  不决定回显什么（重试省略 `--single-reviewer-acceptance` 不再让有效记录消失）。
- **未到槽位差集同源**：`missing_declared_slots` / `slot_shortfall` 供 `decide`、`launch_facts`、
  `status_of_round` 共用；槽位身份不可核对（旧记录/夹具以 reviewer 名当槽位）时只报 `missing_count`。
- **同批改动的句子**：机制稿 §9.2「审查判定」段补上述两条；`review-flow.md`「适用范围」、
  `wf-repair-loop` 的 `stale_extra` 条与 `launches[]` 条同步；实现稿与设计稿未新增条款（本轮不新增门禁）。

### 2026-12-08 追加二（逐轮证据集合随判定落盘，评审点 1–3）

- **证据集合按轮记录**：`rounds[]` 每条判定记 `slots` 与逐槽位报告摘要 `image`；已判轮重入时按
  **该轮**记录核对（新增槽位或该槽位摘要被换即拒绝），不再读只存最近一次判定的 `reviews.result`
  ——否则第 2 轮判定后重试第 1 轮会重新吸收迟到报告并覆盖当前结论。旧记录无该字段时退回
  `result.imported` 只按槽位名核对（已知边界：发现不了"同槽位换报告"）。
- **同轮重判语义**：同一轮在未定稿时（如 fail 轮）重判仍成立，重判会把该轮记录更新为最新证据；
  判定记录不追加重复条目。
- **提示面**：已判轮的迟到导入在 `review-import` 直接说明"已留档、不并入该轮结论、要纳入请开新一轮"；
  `review-status` 补 `facts.launches`（逐轮事实）并按 `evidence_drift` / `evidence_replaced` 说明。
  只读投影失败时留空，不把状态查询变成报错。
- 同批改 `review-flow.md`「适用范围」、`wf-repair-loop` 的 `stale_extra` 条、机制稿 §9.2；
  不新增门禁或人签点。

### 2026-12-08 追加三（结论只属于最新一轮，评审点 1–2）

- **结论唯一归属最新轮**：`review-decide` 只在"所判轮次 == 最新 `review-launch` 轮"时写
  `reviews.result`；旧轮重判一律 `WF_REVIEW_INVALID`（附 `latest_round` / 该轮已记录 verdict 与出口），
  `--register-only` 不产结论不受限。理由：`result` 是当前结论，旧轮重写会在实施 CLI 变更后被
  `gates.review_binding` 以"结论产生于另一个实施 CLI"拒绝——把结论改回旧轮只会让归档莫名被拦。
- **状态提示按所查轮次生成**：`review-status --round <n>` 用该轮自己的判定记录给 next（旧轮→
  结论只读/指向最新轮；未判定的旧轮→指向最新轮），不再读 `reviews.result` 的轮次。
  `launch_facts` 只读投影失败时留空。
- **exports**：`exits_for` 的 `redecide_round` 只给**最新轮**（旧轮重判必被拒，不再产出做不到的出口）。
- 同批改 `review-flow`「control.review.decide」与「适用范围」、`wf-repair-loop` 的 `redecide_round`
  与 `inferred` 段、机制稿 §9.2；repro `review-rounds-unbounded` 追加"旧轮重试不改写当前结论"断言。
  不新增门禁点，只把"当前结论归属于谁"机械化。

### 2026-12-08 追加四（缺省只选最新轮、fail 轮迟到报告指向新轮，评审点 1–2）

- **缺省轮次 = 最新轮（必须未判定）**：`default_review_round` 不再取"唯一未决的旧轮"——
  结论只属于最新轮，旧轮报告判不了，缺省把它交给 reviewer 只会白做草稿。被新轮取代的未决轮
  只可显式 `--round` 查看/导入留档；`exits_for` 的 `resume_inflight` 同步只给最新轮。
- **fail 轮 + 迟到报告**：`review-status` 在已判轮（尤其 fail）发现 `evidence_drift`/`evidence_replaced`
  时不再劝"同轮重判"，直接指向 `review-launch` 新轮，并说明只关闭/重分类 finding 可用
  `--register-only`（不产结论）。
- 同批改 `review-flow`「control.review.decide」、`wf-review-action` 与 `wf-repair-loop` 的轮次提示、
  `wf help review-import` / `review-decide` 的 `--round` 说明；测试 `test_review_round_default.py`
  按新契约重写（原"唯一未决轮"口径退役）。不新增门禁点。

### 2026-12-08 追加五（task-check / review-import 的下一步也认最新轮，评审点）

- **task-check 的下一步**：`check_next_hint` 的"在途轮"只认**最新轮**——被新轮取代的旧未决轮
  不再被当作"继续这一轮"；结论已绑定时提示可直接收工，并如实注明旧轮只可显式留档。
- **导入的下一步**：文案收口到 `import_next_text`（唯一实现）；旧轮（无论是否已判定）导入只
  **留档、不参与判定**；最新轮已判定后又导入的仍走"证据集合固定、要纳入开新一轮"。
- 同批改 `review-flow`「适用范围」与机制稿 §9.2；测试：`test_check_next_route` 增"旧轮不被当在途"、
  `test_review_round_default` 增 `import_next_text` 三分支、`test_dogfood_round3` 的引线断言随唯一实现走。
  不新增门禁点。

### 2026-12-08 追加六（旧轮不能再取材料/建报告骨架）

- **reviewer 侧入口同规则**：`review-context` 在"轮次确定后、物化材料/建占位前"拒绝非最新轮
  （`WF_USAGE_INVALID`，facts 带 `round` / `latest_round`，出口是"用最新轮重跑"与
  "已完成报告仍可 `review-import --round <n>` 留档"）。此前只拦判定与缺省选轮，人手上一份旧轮
  调用文本照做会让 reviewer 白写一份永远判不了的报告。
- 同批改 `wf-review`「只用最新轮」、`review-flow`「适用范围」、机制稿 §9.2 与 `wf help review-context`
  的 `--round` 说明；测试 `test_review_material_fixed.test_superseded_round_cannot_take_materials`
  （断言未物化材料、未建目录）。不新增门禁点。

### 2026-12-08 追加七（退役面孔与「下一步」收敛；不改任何判定/门禁）

- **设计稿两处旧口径订正**（只改文本为当前实现，等同上位文档同步，不改判定）：
  §1.1「读法标注」原写 AI 侧收敛规则含「身份只经信封/宿主映射」，而机制稿 §1.4 已定
  「入口由显式对象键派生（`task:<id>`/`run:<id>`/`project`），不读宿主映射/OS 锚点」——
  照旧句去 `session-flow` 会找一条不存在的规则；§1.2「会话启用」原写「写权按 §4.4 核验」，
  与 §5.3「写权已退役，不再有写入权门禁」直接冲突，且 §4.4 是工作区分类、不是写权定义位。
  同批改 `session-flow` 首段摘要与本机 help 的全局旗标句（信封旗标只被旧协议命令
  `review-context` 消费）。**不改字段、门禁与原因码**；设计输入摘要随之更新（4/4）。
- **审查独立性裁决的使用面补齐**（2026-12-08 人裁批的落点）：`review-flow` 出口、
  `wf-finish` 出口、`wf-review-action` 最近反例、`acceptance-fixtures` 的「审查不可用」行
  仍按旧门禁写（「署名与实施 CLI 重叠 → 拒绝输入」「只有一个 reviewer CLI → 复杂任务被拒」），
  会让 AI 为一个只进 `advisory` 的事实再拉一轮 reviewer 或自伤到异常归档。四处改为：
  人数/署名/同 CLI 双槽位只进 `facts.advisory`、照常判定；`--unavailable` 只对
  「一个 reviewer 都起不来」成立。
- **知识处置归属订正**：`quick-reference` 原写「知识处置由人判」，与 `gates.py`
  「知识处置是 AI 在授权内的判断（可合法 `no-update`）」及两份 flow 的出口相反，
  改为「由 AI 在授权内判，不是人裁判点」。
- **并行可见性订正**：`wf-continue` 原写「`status --short` 只看本会话绑定对象，看不到对方」，
  与实现相反（`facts.active_tasks` 不按绑定过滤）；改为直接列全部活动对象。
- **自举前置订正**：`wf-start` 原写「第一个 initialize/bootstrap 任务是串行前置，完成并归档前
  普通任务创建会被拒」，实现只核 `.wf/project-config.json` 可解析 + 活基线存在
  （`tasks.py::bootstrap_prerequisite`）；改为按这两条事实陈述，并写明多会话下另一个会话
  可先建自己的对象、不必等自举闭环。
- **退役旗标清理**：`enable --new-session` 已无任何效果（只回一句 retired），却仍登记在
  help 的 args/example 与四个终态 `next_` 里，成为「照它做也不产生推进」的死入口。
  本批删除该旗标（help/参数面/布尔表/分支同步清理）、把四处终态 `next_` 与
  `states.json` 的 `session`/`archived` 两条改为可执行的下一步（`task-new`/`bind`/`ready`），
  并同步 `wf-start` 的兼容段与两条断言（`test_terminal_release`、`test_dogfood_round3`）。
- **启动面事实语义**：`startup_check` 在没有任何显式对象时（`wf status`/`wf ready`）原报
  `binding/graph/workspace = unknown "no session envelope" / "no bound object"`，把「本视图不需要身份」
  说成缺项；改为 `skipped` 并写明原因，`wf status` 的 `next` 也随之指向真实下一步。
- **repro 红面重锚（双模两面恢复）**：`stop-under-lock`（stop 取锁行已改写）、
  `uninstall-records-maintenance`（`disposition.kind` 缩进变化）、`bind-run`（侧车 `current_task`
  已是 `run.advance` 写）、`instance-task-phases`（`write_scope` 实例分支）、
  `bind-instance-mismatch`（实例标识已无通道，注入改为同一缺陷族的可复现形态「写入要求持久绑定」）。
  义务不变，只把注入点对到现行实现；逐例 both 面跑通。
- **崩溃修复**：`archive --draft --from-draft` 的 `tasks._archive_with_shown_draft` 缺 `import tempfile`，
  人收工时直接拿 `internal error: name 'tempfile' is not defined`；补导入并加定向回归
  （`test_archive_from_draft::ArchiveShownDraftTest`，含缺导入时必红的形态）。

### 2026-12-08 追加八（第三轮盲审 7 项；只改"下一步"与归属，不改判定/门禁）

- **P1 设计稿 §1.1 自相矛盾**：「强度如实声明」原把「人数、异名」列为 `review-decide` 的**判定形制**，
  与同节人签清单、§6.5（2026-12-08 人裁：独立性交人，只进 `facts.advisory`）及投放面冲突。
  改为「锚点、未关闭 blocking、主会话复核、覆盖缺口接受；人数与异名只作 `facts.advisory`」。
- **P2 `bind` 的消费点为零**：`cmd_bind` 只写 `.wf/.runtime/last-object.json`（全树无读者），
  `binding_owners` 扫的 `.wf/session-bindings/` 也没有写者（`archive_binding` 无调用者），
  于是 `touch_overlap.tasks[].owners` 恒空，而 `quick-reference`/`wf-start`/`wf-continue`/`check.py` 的
  接续出口都让人先 `bind`——"接管/接续"是错觉。按设计稿 §1.1 判据（只被打印不算消费点）
  **降级为一句 AI 指引**：既有对象直接带 `--task <id>` 继续；`bind` 保留为显式留痕提示（命令面
  与"同一对象可被多会话看"的事实仍可见），但不再出现在任何"下一步"里；`inspect` 的
  `bindings` 计数改为 `bindings_present`（那个数字没有任何下游动作）。
- **P3 `wf ready` 的 next 不可执行**：无 ready 候选时一律回「用 task-new 建新对象」，在"对象都在等批准/
  等自己推进"的项目里会把 AI 送去建重复对象。改为按**实际存在**分档：可接续对象 → 带 `--task` 继续；
  有在途对象 → 指向它的 `status --task`；只有待批准规划 → `task-approve --task <id>`；
  真的空 → `task-new`（新项目提示 `--kind initialize`）。
- **P4 主会话复核骨架只给全量形态**：设计稿声明"只需一段简短复核"（`wf-main-min-v1`），机制也接受，
  但 `--main-review-draft` 只生成五轴 + 逐报告 reliance 骨架、help 也未登记最小形态字段。
  改为默认生成**最小复核**骨架（protocol/task/round/verdict/findings[blocking] + `report_axes` 事实），
  全量形态走新旗标 `--main-review-draft-full`；help 的 `inputs.--main-review` 补 `protocol`。
- **P5 覆盖缺口的接受载体**：设计稿写"写进 finish 决定的残余风险接受"，实现只认
  `--gap-acceptance` 文件。按实现改文档（接受文件 `{by,at,quote,source,round,axes}`，同一条记录既是
  判定输入也是收工留痕），并在 `WF_SEMANTIC_DECISION` 的出口里写清。
- **P6 机制稿/实现稿/索引未同批回扫**：清掉"人数不合格 → `WF_REVIEW_INVALID`"、"持写权会话"、
  "准备不例外于写权"等残留（写权 2026-12-05 已退役）；索引 114 行的两处消费点措辞同步。
- **P7 提交授权出口不分路径来源**：`WF_COMMIT_NOT_AUTHORIZED` 的 exits 把"例外路径处置"排第一，
  本任务新交付的路径根本用不上。改为先给"人授权本次提交"（`--commit-delivery --seen-paths` /
  `choice=commit`），只在确有 `preexisting` 路径时追加例外处置。
- **盲走摩擦**：PRD 模板补"JSON 里拼 Markdown 围栏用 `chr(96)*3`"的可复制示例（此前只有一句警告，
  两轮盲走都在这条上卡住过一次）；`quick-reference` 顶部补"新项目第一次"一条判据。
- 同批：`main_review_draft` 测试拆成最小/全量两档；`review_coverage` 与 `draft_axes` 断言同步。
  不新增 skill、不新增层级、不放宽任何拒绝（唯一"收窄"是把人数的 advisory 语义在文档里写准）。

### 2026-12-08 追加九（第四轮盲审 8 项：退役死门、修正码值/档位、对齐"事实 vs 阻断"）

- **P2 激活门是一道永远打不开的门**：`auto_session()` 早在 S1b 就恒返回 None，所以
  `require_activation` 对任何"非 stateless"命令都只能产出 `WF_NOT_ENABLED`；同时"显式对象"
  被拆成 `EXPLICIT_TASK_COMMANDS` 与 `ACTIVATION_EXEMPT` 两张枚举。按设计稿 §1.3「无宿主拦截时
  启用仍属纪律约定，不建常驻检测」删除该门：`require_activation` 只返回事实，
  `_needs_activation` 恒 False（名字保留给旧调用点/测试引用），命令前置只剩"需要对象就给 `--task/--run`"。
- **P3 `review-context` 被旧身份通道拦住**：命令名在 `EXPLICIT_CONTEXT_COMMANDS` 里，
  `session()` 因此跳过 stateless 派生 → 带 `--task` 也报"没有执行边界"，而出口还写着"带 `--task` 重跑"。
  改为**显式对象优先**（能派生对象就不走信封），并把该错误的 `next/exits` 改成
  "带显式对象重跑 / 审查侧用 `--as <cli>` 自报署名"。
- **P4 同一事实两个码**：`_load_or_fail` 与归档移动路径把"任务不存在"报成 `WF_TARGET_COLLISION`
  （"已占用"），与 `cli.py` 的 `WF_TARGET_MISSING` 相反。统一为 `WF_TARGET_MISSING` 并给核对 id 的出口；
  机制稿 §11.2 的码数从"34+7=41"改为实际值（43）。
- **P5 未登记 choice 被静默丢弃**：`debug_ruling` 域外的 choice 原先 `continue` 掉，等于"人写了决定、
  机制当没看见"。改为登记进同一份 `malformed_rulings` 事实（带 reason），仍不参与判定。
- **P6 `verify resolve` 把输入错误报成人裁**：验收项 id 不在 plan/Check 时报 `WF_SEMANTIC_DECISION`，
  人签也补不出记录。改为 `WF_RECORD_INVALID` 并列出已知验收项 id；设计稿 §8.2 三档表头写明
  "本表只承载需人裁决档，确定性阻断属二值面、出口由 `exits` 给"。
- **P1/P7/P8 文档对齐**：机制稿 §2.1 的"绑定正确/持写权核"与"start 先读绑定"改为
  "显式对象定对象、绑定只作提示、写权只作诊断"；设计稿 §1.3 start 路由同批改；
  复杂度提示句补"要不要真的降级仍走人签（两者不是同一件事）"；"开工后新路径只作事实"补
  "归属本任务的越界不在此列"；机制稿 §11.2 补 "`scope=control` 的 `required_steps` 只用于具名操作回执，
  `gate --due` 不核"。
- **盲走摩擦（第 4 轮）**：`task-approve` help 的 `--from-draft` 说明原写"有 plan-q 时仍需 `--decision`"，
  与实际（`--from-draft` + `--plan-answers` 即可）不符，按实现改准；`archive --draft` 落点统一到
  `.wf/.runtime/drafts/<task-id>/`（与 `wf-continue` 唯一论述一致）；`baseline.md` 模板补治理面块可抄示例；
  `quick-reference` 的"首个 HEAD"行写明"HEAD 存在即可推进，骨架提交是人事项、不是门禁"，
  初始化行写明 `baseline-apply` 读工作树生成提案、`project_id` 由入口补。

### 2026-12-08 追加十（第五轮盲审 8 项：关闭自证、外发口径、bind 消费点、spec 口径）

- **P1 主会话无法关闭自己提的 blocking**：`dispositions_problems` 对 `recheck_by == proposer` 一律硬拒，
  而 `main_findings` 的 proposer 恒为 `main`——单个 AI 会话要关闭它就只能换名（`wf-review` 又明令禁止），
  或永远过不了 C4。改为：**reviewer 报告提的 finding 仍须他人复核**（报告是数据、关闭是判断），
  **`main_findings` 允许主会话自己复核关闭**；设计稿 §6.5 同批补一句。署名是自报字段，
  逼它换名只是制造一次不可核实的剧场（与 2026-12-08 人裁同口径）。
- **P2 同机材料被当成"外发"且替代出口不可执行**：`review-launch` 的 `WF_EXPORT_NOT_AUTHORIZED`
  理由写"材料离开本机"，实际是写到 `<tmp>/wf-review/` 的暂存目录；出口里的"同机只读审阅"
  没有任何可实现路径。**门禁保留**（K6③ 是不可逆动作面，放宽需人裁），只把理由与出口改准：
  材料“离开项目树、本机任何进程可见”，放行通道只有 `authorize record choice=export` 一条。
- **P3 `bind` 零消费点**：按设计稿 §1.1 判据二选一——**让读命令真的消费它**：新增
  `last_object_hint()`，`status`/`ready` 回显 `facts.last_object`（唯一消费点），
  `bind` 的 next 与 §1.3 的承诺同步改准；同时把仍推荐 `bind` 的 `next_`（task-pause、归档、
  task-reassess 的绑定前置）全部改成"直接带 `--task`"，并删掉 `cmd_task_reassess` 里
  对（合成的）绑定的硬校验。
- **P4 轻量→复杂被自己删掉的文件卡住**：`WF_TEMPLATE_INCOMPLETE` 的出口补 `restore_from`
  （`.wf/templates/task/`）与"补完重新出草稿"（产物摘要变、旧草稿必失配）。
- **P5 退役角色仍在用户可见文案里**：`status` 的"由持写权会话清挂起"、`task-attribute` 的
  "持写权会话记录"、`WF_STOP_REQUESTED` 的"由绑定该实例的会话执行"、`control-flow` 的
  "自己绑定的对象"、`runs.py` 的"持写权重入"全部改为"任何会话带 `--task/--run` 即可"。
- **P6 `spec --matched` 两处口径冲突**：缺 `--task` 时改报 `WF_USAGE_INVALID`（原来报
  "requires a bound task" 且无出口）；**只有通配段且无命中**时返回 `deferred=wildcard` 不阻断
  （与 `task-flow` 一致），不再要求 `task-curate --none`。
- **P7 裸调用覆盖他人未结案创建意图**：创建意图键按请求身份分（`task-create` / `task-create:<digest>`），
  两个会话的未结案意图互不覆盖。
- **P8 help 的 `--decision` 形状**：`baseline-apply` 的 inputs 补"数组"这一层（骨架就是数组）。
- 同批：设计稿 §1.1 的"已登记例外"清单补 `quick-reference` 与 `states.json`（否则并行口径
  的副本超出登记面，属同一口径多处漂移）；测试：`test_bootstrap_gate_and_status_next` 的交接文案断言。

### 2026-12-08 追加十一（第六轮盲走：验证环境不被自己污染、spec 口径三处对齐）

- **验证命令的环境**：wf 入口为转交会写 `WF_PROJECT_ROOT`/`WF_BOOTSTRAP`/`WF_HOST_ENVELOPE`，
  Check 与开工验证的 `subprocess.run` 原样继承——一个按 `WF_` 前缀列举环境变量的被验证程序
  会被 wf 自己的实现变量污染（2026-12-08 盲走连错两轮才定位）。两处执行改为**清理 `WF_*` 前缀**
  后再跑（用户要断言的变量由它自己 set，或走声明的 `input_refs`）。
- **`spec --matched` 的"无命中"分支**：与 `task-flow`/开工口径对齐——**无通配段且无命中**时
  返回 `deferred=no-match`（开工/Check 会按同一判据自动登记 `none`），不再要求先跑
  `task-curate --none`；只有通配段才有 `deferred=wildcard`。
- **机读块解析错误**补一条成因提示：JSON 字符串里出现三反引号会把块提前截断
  （三轮盲走都撞过），错误里直接给 `chr(96)*3` 的写法。

### 2026-12-08 追加十二（第六轮盲审 6 项：读规则可见、人签清单写准、幂等与归属措辞）

- **P1 「规则读全」是空的机制**：契约写「具体路径命中未读全 → 开工阻断」，实现里 `not read in this session`
  被 `continue` 掉（注释自称"是指引不是闸门"），且开工的自动策展让 Check 直接跳过这些路径的读回执核对，
  于是"命中了但从未读"在任何出口都不可见，`spec_review.evidence` 恒为 `[]`。按设计稿 §1.1 判据统一为
  **事实 + 指引**：开工 `facts.spec.unread`、Check `spec.review.unread` 列出"命中但本会话未读全"的规则
  （不阻断），门禁只保留可稳定核实的三类——正文被预算截断、元数据不可解析、留痕版本与当前文件不符；
  同时删掉 `_not_read` 的不可达出口分支。同步改设计稿 §6.2 的"读取留痕"作用面、`:304`、task-flow、quick-reference。
- **P2 §1.1 人签清单与实现不一致**：「规划批准（含复杂度与 TDD 取值）」被读成"每个任务都要人签复杂度/TDD"。
  按实现写准：复杂分级要人确认或显式改判（含降级），轻量按机器提议随批准一并确认（`confirmed_source=proposed`+提示），
  TDD 未写按项目缺省（`tdd_source=project-default`）不单独要签。
- **P3 `task-new` 幂等承诺过度**：设计稿写"以 kind+title+template(+--request-id) 幂等"，实现只有显式
  `--request-id` 才幂等。改文档为实际条件（裸调用每次新建，同名只在途时回显 `same_title_in_flight`）。
- **P4 重叠路径的归属措辞**：归档草稿在 `shared_paths` 非空时仍写"人的原改动会一并提交"——实际可能是
  另一个会话未完成的 WIP。改为按来源分档：有共享路径时说"可能含另一个会话尚未完成的工作，逐条确认归属"。
- **P5 `status` 缺 `last_object` 键**：只在有提示时才写该键，读 §1.3 的人会以为漏字段。改为**总是投影**
  （无提示时 `null`）。
- **P6 §1.1 读法标注残留**：仍把"确认记录"当现行禁令，而本机确认记录 2026-12-05 已移除。改为只约束
  `~/.wf/config.json` 的值。
- **附带（盲审登记项）**：`stop --preview` 的 `uncommitted` 原是全工作区清单（6 个在途任务时列出 20+ 条
  别人的记录），改为只列本任务处置面（e/a/c/d 桶），其余给 `uncommitted_other.count` 与一句"不要替它们处置"。

### 2026-12-08 追加十三（第七轮盲审 9 项：策展门禁降为事实、直批分级来源、文档回扫）

- **F1/F2 策展门禁的消费点不成立**：`missing_curation` 原会阻断 Check，但机制核不了"读没读"——
  一条不读正文的 `task-curate` 就能解除它；并行时别的会话写进本任务 glob 面内的文件也会替它触发阻断
  （`object_paths` = 面内全部未提交路径，不区分写者）。按 §1.1 判据改为**事实 + 提示**
  （`facts.spec.missing_curation` + 一条 warning），阻断只留**元数据不可解析**（可稳定核实的坏事实）。
  读取与"规则适不适用"仍是 AI 的判断，机制只把清单摆出来。
- **F3 直批把机器提议记成人的决定**：`task-approve --approve` 会把草稿骨架里预填的
  `plan.complexity` 一起转录成 `source=human:*` 的决定，于是"人只说了批准"被记成"人选了 light"。
  改为：直批时（且未给 `--complexity`）剥掉该字段 → 记录 `confirmed_source=proposed` 并回提示；
  人真要定分级就显式给值或走草稿路径。
- **F4 §1.1「主动触发」措辞**：原句「机制不核调用者是不是人」与宿主 skill 的
  `disable-model-invocation` 并存易被读成矛盾。写清分层：**调用权由宿主 skill 声明约束**，
  **CLI 机制只核记录形制**，两者不互相替代。
- **F5 退役批次未同批回扫**：10 个 skill 的"纪律"行仍写"身份只经信封或宿主映射通道"（现行是
  "对象由显式 `--task`/`--run` 给出，旧信封只被 `review-context` 消费"）；`wf-repair-loop` 仍把
  `implementer_overlap` 列进 `blocked`（实际只进 advisory）；`wf-review-action` 的"复核人不得等于
  提出者"缺主会话例外。三处同批改。
- **F6 坏 frontmatter 静默**：元数据不可解析且规则不在交付路径时，Check 原样 pass 且只在
  `facts.spec.unparsed` 深处。保持"不阻断"（无法判断它是否适用），但把 unparsed 提升为 Check 的
  warning 事实，避免"写错 frontmatter 即免检"变成静默。
- **F7 收工两次人签**：`/wf-finish` 的人工调用与 `archive --quote` 是同一次确认的两种载体，
  不是两次独立签署——`wf-finish` 正文写清"这次调用给的原话就是 archive 的 --quote"。
- **F8/F9**：多值旗标逗号分隔写进 `quick-reference` 的规则加载行；开工行"人调用（或授权内）"
  改为"AI 在授权内推进（规划已批准）"，不再制造"开工要人敲"的错觉。
- 另：本批曾试把目标项目的 `__pycache__` 纳入托管忽略段，但 2026-12-05 已裁定托管段**只覆盖
  `.wf/` 内**派生文件——按既有契约回退，改在盲走记录里登记为环境级边界（本机靠全局 gitignore 干净）。

### 2026-12-08 追加十四（第七轮批的验证面收口）

- 两条套件原先锁的是"命中未策展 → `WF_SPEC_INCOMPLETE`"（R46 对照、R7/R15 的 R13），
  与追加十三的"改为事实"冲突。按新契约改断言：**仍要核事实**——`facts.spec.missing_curation`
  含该规则（R13）、`matched` 含规则且 `path_problems` 非空（R46 单条非法），不再核错误码。
  这不是放松验证：被核的事实恰好是设计稿承诺的"让遗漏可见"。

### 2026-12-08 追加十五（第八轮盲审 10 项：最小报告、覆盖合成、规则静默、占用出口）

- **P1 最小报告格式三处不一致**：skill/help 教的是"一行 `<!-- wf-review:v1 ... -->` 头"，而机制真正接受的是
  `review-context --minimal` 生成的骨架（`wf-review-agent:v1` + `wf-review-report:v1` + JSON 块）。
  按实际骨架改写 `wf-review`、`wf-review-action`、`help review-context` 三处，并写明"写完把
  `status=in-progress` 改成 `status=done`"。
- **P2 规则静默失效**：`spec --matched` 的"相关性"过滤拿**规则文件路径**去比触碰面（方向反了——规则与任务
  通过规则声明的 `paths` 关联），于是元数据坏掉的规则被丢掉、报"本任务无相关规则"。改为：不可解析条目
  **一律回显并拒绝**（列出文件 + 常见成因 `author` 只接受 `human|ai`），已匹配规则的正文输出不受影响。
- **P3 轻量任务的双轴没有执行面**：`task.check-passed` 文档写"固定五步（含双轴内部审查）"，实现里轻量可省略
  且记 `not_required`。按实现登记进 §1.1 的**已登记例外**（与"无知识提议自动 no-update"同性质），
  不再留两套口径。
- **P4 最小报告的五轴覆盖由机制合成 pass**：`normalize_minimal_report` 与 `wf-main-min-v1` 的
  `setdefault(axes=pass)` 把"审查覆盖了哪些轴"变成机制常量——`uncovered` 永远为空、覆盖缺口的人签
  `--gap-acceptance` 不可达。改为**未声明即 `uncovered`**（不贡献覆盖），由主会话补证或人签接受缺口。
- **P5 交付为空时出口全指错方向**：另一任务保留的 WIP 会把路径分到 d 档，本任务 `work_satisfied_fact`
  报"没有交付物"，出口却是"实施/复用/归属/收窄"。改为先点名 `blocked_by_retained_wip`，第一条出口是
  "由该任务处置或人裁归属"。
- **P6 `review-import` 两条显式导入的报错都在劝错动作**：缺 `--slot` 时 `prohibited_repairs` 写"重新发起"、
  `--report` 指向槽位外时不给可行路径。两处改为"省掉 `--report` 走发现模式（推荐）"。
- **P7 help 里 12 处"写文件核会话绑定"**：绑定早已不是写权限，落草稿只核路径边界与 `--force`。同批改写。
- **P8 reviewer 入口没写 `--as` 必填**：`wf-review` 的步骤 1 补可执行命令形态。
- **P9/P10 口径残留**：`task-flow` 的"元数据不可解析 → WF_SPEC_INCOMPLETE"在 Check 侧不成立（改为事实 +
  说明 `spec --matched` 才拒）；`states.json` 的 `archived` next 仍提 `bind`（改为"只是提示"）。
- 同批（盲走摩擦）：`task-start` 的 facts 增 `repo_rules_hits`（K6⑤ 提前可见，别到 archive 才发现）；
  `quick-reference` 的实施行与检查行补"机读加 `--json`"。

### 2026-12-08 追加十六（第九轮盲审 7 项：覆盖交回语义判断、开工事实、status/ready 不替调用者判断）

- **P1 推荐的最小审查路径必然被拒**：上一批把"未声明轴"改成 `uncovered` 后，最小报告（没有 axes）会命中
  `no_coverage` / `all_uncovered` 两条硬拒——复杂任务反而走不通。按判据把**覆盖交回语义判断**：
  两条硬拒删除，未声明轴一律走覆盖缺口通道（主会话补证，或人签 `--gap-acceptance`）；两份最小骨架
  （`wf-review --minimal` 与 `wf-main-min-v1`）增加 `axes` 占位（空 = 未覆盖），让"要主张覆盖"可发现、可填；
  设计稿 §6.5 的两句自相矛盾（"不再要求覆盖并集" vs "缺口要人接受"）同批收口。
- **P2 直收工路径的 `touch_overlap` 在提交后才出现**：`--commit-delivery` 先提交再回显相交事实，
  与"提交前确认"的承诺相反。该路径不阻断（设计稿如此），但把出口文案改成事实描述，并在
  `control-flow` 写明"要看提交前的相交事实用 `--draft`"。
- **P3 开工看不到 `spec.unread`**：`spec_loaded_fact` 在 complete 分支丢了 `unread`。
  补上（开工 facts 带 `spec.unread`，不阻断），与 task-flow/quick-reference 的承诺一致。
- **P4 `status` 把同伴的正常在途交付报成 workspace blocked**：只有 `registered=true`（对方 `stop --keep`
  留下的保留 WIP）才配 `blocked`；其他在途交付降为 `peer_wip` 事实 + 一句"不是本任务的阻断"。
- **P5 `ready` 在多候选中替调用者挑一个**：改为"唯一在途任务才点名"，多候选只列清单；有 `last_object`
  提示时优先提它（与 §1.3"读命令不替调用者选择"一致）。
- **P6 设计稿仍留"固定绑定/默认指针"旧模型**：environment frontmatter、§2.1、开工门禁、§5.4 四处改准。
- **P7 索引表登记了已退役契约**：`主会话复核` 一行仍写"五轴/依据/来源/逐报告"，`项目标识` 行仍写
  "确认记录按标识匹配"，`试点期抽样` 行仍写 sampling 写者——按现行契约改准并刷新索引摘要。
- **次要**：`review-launch` 的 `paste_text` 补"用 `--as` 且两槽位不同署名"（否则第二个会话撞占位）；
  `WF_RECORD_INVALID` 的 `prohibited_repairs` 去掉只适用于建对象的"不覆盖同名任务"。

### 2026-12-08 追加十七（第十轮盲审 10 项：骨架与校验器对齐、出口只给存在的路、preview 不灌全文）

- **P1-1 主会话复核骨架被自己的校验器拒**：`--main-review-draft` 给 `axes` 占位（空结论），
  校验器却把空串当"非法结论"报 5 条 blocking。改为**空结论 = 该轴未声明**（跳过校验，按未覆盖处理），
  骨架与校验器同一口径。
- **P1-2 覆盖缺口接受文件缺 `task` 必被拒**：文档/help/出口三处都没写该字段，校验器却要求匹配。
  改为**可省略**（命令已用 `--task` 指定对象，机制按绑定字段填），help 同步注明。
- **P1-3 `review-import --report` 的显式路径在标准流程下不存在**：reviewer 写的是
  `round-<n>/review-<agent>.md`，而校验只认槽位子目录。改为**文件名与该槽位 agent 对应即接受**，
  出口保留"省掉 `--report` 走发现模式"这条推荐。
- **P1-4 外发阻断的出口自相矛盾**：同一条 exits 里既写"改用不外发的审阅方式"，又写"没有免确认路径"。
  删掉不存在的那条，改为"审查环境确实不可用 → `review-decide --unavailable` 留痕 + 暂停/异常归档"。
- **P2-1 `baseline-apply --preview` 灌整份正文**（实测 112KB → 322KB，中文转义再翻倍）：
  `files[]` 改为 `digest` + `content_preview`（前 400 字）+ `content_bytes`；正文仍在工作树，apply 按工作树重算。
- **P2-2 `paste_text` 里漏出 Python dict repr**（`槽位 {'slot': 's1'}`）：取 `slot` 字段。
- **P2-3/P2-4/P2-5/P2-6 文案**：`spec --files` 的分隔符口径统一为"逗号/分号/换行，不接受空格分词"；
  `--finalize` 补轻量豁免；`wf-review` 的 `agent` 改"就是 `--as` 传的名字"；
  `wf-review-action` 的主会话复核改为"主张覆盖的轴才填"，与最小形态一致。
- 同批（盲走摩擦）：`task-approve --approve --complexity <light|complex>` 直接记成人选定的分级
  （不必为定分级再走一趟草稿）；`quick-reference` 补"验证命令先手动跑一遍再写进 PRD"
  （`discover -s tests` 需要 `tests/__init__.py` 这类前提最容易漏）、`--seen-digest` 带 `sha256:` 前缀、
  并行时只跑自己的测试文件。

### 2026-12-08 追加十八（第十一轮盲审 11 项：人签面要含相交路径、出口给最轻一条、码义对齐）

- **P1 人签摘要不含"与另一在途任务相交的路径"**：`shared_paths` 只在 facts 与提交后的结果里，
  人在签收工摘要时看不到"这次提交会把另一个会话未完成的工作一起提交"。`archive_draft_summary()`
  增加一行 `⚠ 与另一在途任务相交的路径`（逐条列出 + 一句"确认这些改动确属本任务再签"）。
- **P2 通配面撞上别人保留 WIP 时缺最轻出口**：`WF_SCOPE_UNRESOLVED` 的 exits 全是"让对方处置/人裁/暂停"，
  实测可用的 `--workspace-exclusion`（带 `owner_task`）不在其中。补上，并写明"这是最轻的出口"。
- **P3 `blocked_by_retained_wip` 不看本任务触碰面**：会把全项目别人的保留 WIP 都列出来，AI 会去动无关对象。
  改为只保留与本任务批准触碰面相交的占用。
- **P4 交付集合为空时的出口不可执行**：`--commit-delivery` 报"把当前交付路径交人确认"，而当前交付是空集。
  改为在 `facts.exits` 给出 `--include-preexisting` 与 `--draft`（草稿有 `preexisting_suggested_entry`）。
- **P5/P6 设计稿两处口径残留**：最终门禁仍写"命中 spec 已读当前内容"（现行是事实）；
  §4.3 的"双轴不减少"未指向 §1.1 已登记例外。同批改准；索引「读取留痕」补 §6.5 消费点。
- **P7 README 资产数**：写"7 份流程文档"，实际 8 份（多 `control-flow.md`）；只有 `task-flow.md` 带 `[required]`。
- **P8 `spec_uncurated` 只算不用**：按 §1.1 判据句它本不该留在机制里；改为给它真消费点——
  `status` 在有规则而本任务零策展时回一条 `spec_uncurated_hint`（判适不适用、相关的读全、不相关的 `--curate --none`）。
- **P10 `review-import` 未定稿报告用错码**：`WF_PATH_INVALID/staging_evicted` → `WF_ACTION_INCOMPLETE/report not finalized`。
- **P11 主会话复核 `sources` 缺取值域提示**：报错补"填 `main` 或本轮槽位名；不想主张就留空"。

### 2026-12-08 追加十九（第十二轮盲审 9 项：自审不是不可用、互斥上写入路径、快通道可独立用）

- **P1 自审被写成"审查不可用"**：`review-flow`/`wf-review`/`quick-reference` 三处仍写"只能自审 →
  `--unavailable` → 暂停/异常归档"，与 2026-12-08 人裁（独立性只作 advisory）冲突。改为"照常审"，
  `--unavailable` 只用于"一个 reviewer CLI 都起不来"。
- **P2 Trellis 互斥只在 `enable` 里**：设计稿要求阻断，但 `enable` 不是写命令前置，于是 Trellis 项目里
  能直接跑 wf。改为在 `task-start` 的 facts 里给 `trellis_conflict`（目录 + `AGENTS.md`/`CLAUDE.md` 托管块）
  + 一句"不要两套流程并用"；设计稿同步登记为"事实 + 提示"的例外（硬阻断会误伤已接入项目）。
- **P3 自举固定产物到 Check 才暴露**：`task-new` 的 next 直接点名 `initialize/bootstrap` 必须写进
  `touch_paths` 的五个路径，不必等到 Check 才被打回重批。
- **P4 knowledge/maintenance 两份文档把 control 记录标成 "required 步骤"**：改成"门禁（required）"列出
  `task.spec-loaded` / `task.knowledge-disposed`，并把原有的 control 条目归到"控制记录"下。
- **P5 直批/直收工的"快通道"永远要多跑一次 draft**：`status` 的 task facts 增加 `prd_digest`
  （= `--draft` 的 `object_digest`）与 `delivery.path_list`（不只是计数），两条快通道可独立使用。
- **P6 PRD 机读块的 `contract_changes` 被静默忽略**（fail-open，契约变更漏审）：`_complexity_proposal`
  也读块内声明，按复杂处理。
- **P7 收工摘要把 `tdd=false` 渲染成"未记录"**：改为"关（来源 project-default）"这类明确取值。
- **P8 外发拦截文案称"唯一放行通道"**：与 `--export-ok` 一次性确认并存，改为"二选一"。
- **P9 §1.1 的"六处同批对齐"含 `states.json` 一项不实**：改为五处，并写明 `states.json` 只写下一步。

### 2026-12-08 追加二十（第十三轮盲审 7 项：骨架补 sources、准备记录归属写准、码表文案收敛）

- **P1 主会话复核骨架缺 `sources`**：校验器要求 pass/fail 轴至少一个来源，骨架只给 `conclusion`/`basis`，
  照骨架填必被 5 条 blocking 拒。两份最小骨架（`review-context --minimal` 与 `wf-main-min-v1`）的轴占位补 `sources: []`。
- **P2 `task-abandon` 在项目锁内提交**：实测 8s pre-commit hook 下 abandon 期间并发写命令 5s 后
  `WF_WRITER_BUSY`（archive 同场景不受影响）。它与 `run terminate` 共用 `_apply_abandon`，拆锁要同批改实例路径 →
  **登记为已知例外**（设计稿 §1.1 与 control-flow 各写一处 + 代价），列入待办；不在本轮擅自重构。
  **2026-12-09 处置（已知例外取消）**：`lock.outside()` 接进 `_apply_abandon`/`_abandon_resume`
  （两处提交锁外、回锁后重读任务记录并按 revision 判定未被改写），`task-abandon`/`task-replace`/
  `run terminate` 共用同一实现；行为由 `test_abandon_lock_window.py` 钉住（提交期间另一执行单元
  能取到项目锁）。同日复核补上实例层的并发面：`run terminate` 只接受同一份在途结案计划，
  并在每次回锁后核 `(closing.at, action.id)`（`_closing_conflict`/`_reload_terminate_run`，
  `test_terminate_closing_guard.py`），避免两份终止计划写出矛盾终态。
- **P3 准备记录"按会话隔离"不成立**：落点是 `.wf/preparations/<定义 id>.json` 单槽，后一次 prepare 覆盖前一次的人签授权。
  文档改准（`wf-start`、`instance-flow`）：按定义 id 归属，并行实例各用不同定义 id。
- **P4 `review-launch` 的粘贴文本教"两个槽位用不同署名"**，与 `wf-review`"不要用 `--as` 换名冒充"矛盾。
  改为"用你真实的 CLI 名，不要换名冒充"。（2026-12-11 修订：同轮同名只能一份报告；同一 CLI 的
  第二个独立会话用区分标识如 `codex-b` 是合法身份、不算冒充另一个 CLI，以 `wf-review` 与
  `wf help review-context` 为准。）
- **P5 码表固定文案不收敛**：`WF_REVIEW_INVALID` 的 exit 与 `WF_CAPABILITY_UNAVAILABLE` 的 `prohibited_repairs`
  改成按 facts 走（形状错误改字段 / 缺基线补自举）。
- **P6 实现稿仍把写权/代次写成门禁**：`require_held` 只返回诊断视图，改准；`help definition` 的"准备代次"改为"准备范围"。
- **P7 `definition prepare`/`run create` 的位置报 `scope=maintenance`**：改为 `project`（维护面另有定义）。

### 2026-12-08 追加二十一（同一文件、双方活跃不阻断；work-satisfied 认受控提交）

- **输入**：人裁两条——① 任务只关注自己关联的文件，和别的在途任务文件相交不阻断，只让相关任务知道改了哪些文件；
  ② 对方 `stop --keep` 之后，本任务不能不经表态就把这些路径提交走。① 的“同一文件、双方都在途”此前只剩一个
  真实拦截点：A 先归档提交整文件后，B 的交付集里不再有这条未提交路径，`task.work-satisfied` 报“没有交付物”
  （`WF_CHECK_FAILED`），B 被迫走 `--reuse` 或改 Plan——这不是机制该管的语义判断，属于并行推进被误当缺失。
- **机制改动**：`tasks.work_satisfied_fact` 增加 `_controlled_commit_artifacts`：其他受控 wf 任务带
  `wf-task: <其他任务>` trailer、且触及本任务批准触碰面的提交，作为可观察成果放行
  （`mode=committed_by_other_task`，facts 带 `paths` 与逐条 `{commit, paths, task}`）。事实源与 Check 的
  `other_task_commits` 同一处（`scope.external_changes`），不新增判据；无 trailer 的外部提交、面外路径的提交
  仍按原判据拒绝（外部变更核对不被这条放宽）。
- **边界（未改）**：d 档（对方 `stop --keep` 写入未处置 `handoff.wip`）仍是“先表态”的门——排除/对方处置/人裁；
  它按声明而不是按文件相交触发，与本次放宽不冲突。归档的 `touch_overlap`/`shared_paths` 仍只作事实。
- **文档同批**：`task-flow` 的 `task.work-satisfied`、`control-flow` 的归档段、`wf-continue` 的并行写冲突、
  `wf-start` 的精确路径指引、`quick-reference` 的并行行；设计稿 §4.2 工作区边界与 §5.7 Check 段、
  机制稿 §3.5 的 Check 范围核对与 §11.2 的 `task.work-satisfied` 行。均按“AI 指引 + 事实”写，不新增层级/skill。
- **验证**：新增 `scripts/tests/wf_runtime/test_work_satisfied_controlled.py`（受控提交放行、无 trailer 拒绝、
  面外受控提交拒绝 3 例）。发行树不手改、版本不随本轮 bump（README 目标版本仍由人发起）。

### 2026-12-08 追加二十二（Trellis 改为存在性硬门 + spec 迁移记录）

- **输入**：人裁——目标项目不再考虑与 Trellis 共存；只要存在 Trellis 工件/残留就阻断业务写命令；先吸收 `.trellis/spec/**` 并卸载 Trellis，之后每次仍按同一清单阻断，直到无残留且迁移记录通过。`install` 允许投放 `.wf/` 资产（否则没有模板与 `spec` 校验可用），`upgrade` 阻断，`repair`/`uninstall` 放行，`enable`/`status` 只读报告；不开放 initialize 任务/`spec-update` 例外。
- **探针**：`/tmp` 空项目 + `trellis init` 全 22 平台安装，`trellis uninstall --dry-run` 删除 992 项、修改 3–7 个宿主文件；`.trellis/` 整目录删除（含 spec/tasks/workspace，无备份警告），平台 `trellis-*`/hook 文件按文件删；`AGENTS.md`/`.codex/config.toml`/`.github/copilot-instructions.md`/host settings 内容感知保留用户字段；`.dsh/DSH.md` 整文件删除；`.gitattributes` 的 `.trellis/` 规则 uninstall 不处理。
- **机制**：新增 `wflib/trellis.py`：`detect` 扫 `.trellis/`、指令文件 `TRELLIS:` 块、copilot 块、平台 `trellis-*`/已知 hook 文件、hook 配置条目、`.codex/config.toml`、`.dsh/DSH.md`、`.snow/SNOW.md`、`.gitattributes`/`.gitignore` 残留；`migration_state` 校验 `.wf/install/trellis-migration.json`：`sources` 覆盖全部 `.trellis/spec/**/*.md`，`migrated` 目标须 frontmatter 合法、paths 非空、active、verified_at、counterexample、无占位符、无 Trellis 过时标记，并带 `reviewed_at`/`by`/`stale_removed`/`evidence`；`dropped` 带 `reason`/`reviewed_at`/`by`。`gate` 在 `cli.main` 前置：只读/诊断/`repair`/`uninstall` 放行，其余业务写 `WF_FLOW_CONFLICT`；`status`/`enable` 只读投影。`task-start` 的旧 `trellis_conflict` 事实删除。工件事实带 `cleanup=strip|review|delete`：共享文件只剥 Trellis 内容，归属不明先 review，Trellis 专属文件才 delete，且确认无其他 agent 使用。
- **文档**：设计稿 §3、§4.1、§7.1、§8.2/§8.3；机制稿 §2.1、§11.1、§12.2/§12.3；实现稿 §2.3、§6.4、§7.2；`quick-reference`/`session-flow`/`wf-start`/`wf-bootstrap`；索引第 110 行。旧「线索 ≠ 激活/纯残留可继续/人确认可混跑」全部作废。
- **验证**：`/tmp/wf-spec-absorb-probe` 手工转换 2 个 spec（`code-reuse`、`python-scripts`）经 `spec.load_spec`/`spec.match` 校验可路由；2 个 Trellis 专属 spec drop；157 个源 spec 中 153 个尚无 disposition，迁移门禁正确阻断。全量 `scripts/tests/wf_runtime` 与 `validate-wf-design`/`check-doc-refs`/`validate-skills` 见实现提交记录。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加二十三（Trellis 迁移改为一次性验收 + 活跃集成硬门）

- **输入**：外部审查报告（Trellis 迁移的 5 条问题）与用户明确要求——迁移是项目切换到 wf 时的一次性操作；在旧资料仍在时盘点规则、完成迁入与清理，验收后即结束；后续 status/enable/开工/Check/归档/升级不再扫描残留、重验记录或要求补做迁移；只把明显需要机械判断的部分做成机制，其余保持 AI 指引。本轮按证据逐条复核，确认 5 条均成立（另有 2 处误报可复现：普通 `.codex/config.toml` 的 `project_doc_fallback_filenames` 与平台目录下顶层 `null` 的 JSON）。
- **判定**：① 迁移记录是**证据窗口内**的验收，不是每次写入的前置；`.trellis/spec` 删除后无法重建完整性证据，继续重验只会把迁入规则的正常维护（改名/合并/停用）变成无关业务的阻断；② `.trellis/` 存在即迁移未完成，已足以机械阻断业务写，记录只负责逐条报告缺项；③ 只有会实际加载/执行 Trellis 的结构才构成阻断面，不加载的残留与扫描异常属一次性盘点线索；④ 升级有自己的资产/路径冲突检查，Trellis 迁移不属于升级动作，移除其专用前置。
- **机制改动**：`wflib/trellis.py` 的 `detect` 拆成 `artifacts`（阻断面：`.trellis/`、托管块、平台集成目录 `trellis-*`/内容引用 Trellis 的已知 hook（通用 `session-start.*` 仅内容命中才算）、host hook 配置条目、DSH/SNOW 指令文档）与 `clues`（`.gitattributes`/`.gitignore` 行、`.codex/config.toml` 注释/键、`trellis.json`/`.trellisrc`、解析失败/扫描异常）；`present` 只由 `artifacts` 决定。移除 `project_doc_fallback_filenames` 触发；`.github` 只扫 `.github/copilot`；JSON 顶层非对象或解析失败不再产生仓库级 `detect-error`；单个平台根扫描异常只记该根的 `clues`，不拖垮其余根。`migration_state` 增 `phase=open|closed`：只在 `.trellis/spec` 仍有源文件时校验 `sources`/`entries`/目标可读性，源删除后 `ok=true` 且不读记录；已处置的源文件先行删除只记 `obsolete_sources`，不阻断；`migrated` 目标不再要求 `status=active`/`verified_at`/`counterexample`（disabled 规则仍算可读，便于正常维护）。`gate(ctx, command, read_only)`：只读/诊断/`repair`/`uninstall` 放行；`read_only` 由 `cli` 按命令布尔旗标注册表判定（`--draft`/`--preview`/`--*-draft` 只在布尔位置算数，被取值旗标吃掉时不算），本层不复制第二份旗标清单；只由 `artifacts` 阻断。`status`/`enable` 只在 `present` 时给 checklist/warning。`install.py` 删除 `run_upgrade` 的 Trellis 阻断，`trellis_clues` 与运行期判据对齐（`.github/copilot`、去掉 fallback 键）；安装预览按“线索”措辞。
- **文档同批**：设计稿 §3、§4.1、§7.1、§8.2/§8.3；机制稿 §2.1、§11.1、§12.2/§12.3；实现稿 §2.2/§2.3/§2.3.6；索引第 110 行；`protocol/codes.json` 的 `WF_FLOW_CONFLICT`；`quick-reference`/`session-flow`/`wf-start`/`wf-bootstrap`/`acceptance-fixtures`。旧「每次命中都阻断、迁移记录长期校验、upgrade 因 Trellis 阻断」口径作废；`cleanup=strip|review|delete` 分类与“不自动删除/改写 Trellis、不自动转换 spec”不变。
- **未改**：不新增 skill/层级；不新增迁移命令；不改迁移记录 schema 与 `cleanup` 分类；不自动补写迁移记录；发行树不手改、版本不随本轮 bump。
- **验证**：`scripts/tests/wf_runtime/test_trellis_gate.py` 扩到 28 例（阻断/线索分层、Codex fallback 与 JSON null 误报、`.github/workflows` 同名文件、`--draft`/`--preview`、源删除后不重验、disabled 目标、installer 线索对齐）；`cp2_tests.py` A14 与 `cp5_b12.py` B1 的既有命令矩阵仍成立。全量 `scripts/tests/wf_runtime`、`validate-wf-design`/`check-doc-refs`/`validate-skills` 见本轮验证记录（未提交）。

### 2026-12-09 追加二十四（Trellis 门禁收口：窗口外零扫描、只读分支与正式动作分离）

- **输入**：第二轮外部审查 4 条（验收后日常仍扫描且历史提及误触发；`archive --draft --from-draft` 被误放为只读；`definition validate` 与 `review-decide --*-draft` 等明确只读入口被拦；`phase=closed, ok=true` 不是验收证据）与用户“避免补丁式修正、不要引入新问题”的要求。逐条复核成立；其中第一条的根因是上一轮把“活跃集成面”仍放在每次命令的深度扫描里，而不是只把验收记录退出日常。
- **机制改动**：① `trellis.detect` 拆成轻量层与深度层——轻量层只查 `.trellis/`、HTML 注释形式的精确托管块、DSH/SNOW 的 Trellis 指令；`deep=None` 时仅在 `.trellis/` 或轻量阻断面存在（迁移窗口仍开）时遍历平台目录，窗口关闭后的日常命令不再扫描平台残留，需要完整盘点时显式 `deep=True`（`install` 预览仍用自含深度检测）。② 托管块改为 `<!-- TRELLIS:START/END -->`、`<!-- TRELLIS:COPILOT-GUIDANCE:START/END -->` 精确行匹配；AGENTS.md 里“我们删掉了 TRELLIS:START”之类历史提及不再阻断，安装器同批对齐。③ `cli._declared_read_only` 改为“只读子命令 + 草稿/预览分支旗标 + 正式输入否决”三张表：补 `definition validate`、`run locate`、`judgments show`、`authorize show` 与 `review-decide` 的取值型草稿旗标；`archive --draft --from-draft`/`--commit-delivery`、`task-approve --draft --approve`、`run finish --draft --decision` 等正式分支不再被草稿旗标放行；`run terminate --preview`、`stop --preview --decision` 仍按只读处理（预览先于计划/决定返回）。④ `migration_state` 增 `acceptance_evidence`：只有 `.trellis/spec` 仍在且记录通过时为 true；窗口关闭后的 `phase=closed, ok=true` 只表示不再校验，不能当验收通过。清单改为核 `acceptance_evidence=true`。
- **边界（有意保留）**：窗口关闭后不再遍历平台目录，因此 `.trellis/` 已删除、却遗留平台 `trellis-*` 的情况不会被日常门禁发现；它属于迁移期深度盘点/清理项（`install` 预览、`detect(deep=True)` 可见）。这是“迁移完成后退出日常流程”的直接代价；没有引入“已验收”缓存，避免 Trellis 重新引入时被缓存静默放行。
- **文档同批**：设计稿 §3/§8.2/§8.3、机制稿 §2.1/§12.2/§12.3、实现稿 §2.3.6、索引第 110 行、`quick-reference`/`session-flow`/`wf-start`/`acceptance-fixtures`；`protocol/codes.json` 的 `WF_FLOW_CONFLICT` 文案保持兼容。旧“每次业务命令扫描 23 个平台根、任意 `TRELLIS:` 字样阻断、草稿旗标一律只读”口径作废。
- **验证**：`test_trellis_gate.py` 扩到 38 例（历史提及/精确块、fast/deep 分层、窗口关闭后零平台扫描、`archive --draft --from-draft` 与 `--commit-delivery` 正式分支、`task-approve --draft --approve`、`definition validate`/`run locate`/`judgments show`/`authorize show`、`review-decide --main-review-draft`、`stop --preview --decision`、`acceptance_evidence` 开/关窗）；全量 `scripts/tests/wf_runtime`、`validate-wf-design`/`check-doc-refs`/`validate-skills` 见本轮验证记录（未提交）。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加二十五（迁移终验用深度确认；共享宿主文档历史说明退出日常阻断）

- **输入**：第三轮外部审查 2 条（收尾清单用日常 `status` 的 `trellis.present=false` 会漏掉仍存在的宿主 hook；`.dsh/DSH.md` 里“以前用 trellis init --dsh，现已移除”这类历史说明仍会被轻量检查当阻断面）。逐条复核成立：日常轻量检测按设计不遍历平台/宿主配置，但“迁移当次最后确认”不能拿日常轻量结果代替；共享宿主文档里的命令字样也无法机械区分历史叙述与仍在生效的指令。
- **机制改动**：① `status` 新增 `--deep`（布尔只读旗标，已登记 `COMMAND_FLAGS`/`COMMAND_BOOL_FLAGS`/help）：`status_facts(root, deep=None)` 把 `deep` 透传给 `detect`，迁移收尾用 `status --deep` 遍历平台目录与宿主配置；日常 `status`/`enable` 仍走轻量层。② 安装预览的 `TRELLIS_HOST_FILES` 补 `.claude/settings.local.json`，与运行期深扫的 host 配置面一致。③ 共享宿主文档（`.dsh/DSH.md`/`.snow/SNOW.md`）不再按 `_stale_hits` 的命令字样阻断：只有精确托管块进 `artifacts`，其余 Trellis 内容（含旧命令示例）进 `clues`，由迁移当次的 AI/人判断是历史还是仍需清理；删除 `_functional_trellis_refs` 这一层猜测。④ 两处 checklist 的验收步骤改为“源资料仍在时核 `acceptance_evidence=true`；清理后用 `status --deep` 核 `present=false` 并逐项核对 `clues`”。
- **边界（有意保留）**：`status --deep` 只提供事实（artifacts/clues），不替 AI 判断一句 DSH/SNOW 文本是不是历史；这是“指导 AI 运行”而非“用字符串规则限定 AI”的分界。日常不再深扫，平台残留仍只在迁移期 `install` 预览/`status --deep` 中暴露。
- **文档同批**：设计稿 §3/§8.2/§8.3、机制稿 §2.1/§12.2、实现稿 §2.3/§2.3.6、索引第 110 行、`quick-reference`/`session-flow`/`wf-start`/`acceptance-fixtures`；`status` help 增 `--deep`。旧“日常 `status` 的 present=false 可作迁移终验、DSH/SNOW 出现旧命令即阻断”口径作废。
- **验证**：`test_trellis_gate.py` 扩到 43 例（`status --deep` 旗标与宿主配置发现、DSH/SNOW 历史命令示例只作线索、精确托管块仍阻断、`.claude/settings.local.json` 深扫与安装预览）；受影响回归批 228 例 OK；全量 `scripts/tests/wf_runtime` **2058 例 OK（skipped 43）**；`validate-wf-design`/`check-wf-analysis`/`check-doc-refs`/`validate-skills` 通过。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加二十六（读取留痕收口：诚实回执、截断入册、损坏自愈、作用域口径统一）

- **输入**：外部审查 6 条（批量读取假报"已记录"；回执损坏卡死读取/开工/Check；门禁核什么说法不一；作用域说法不一；"完整"≠"还记得"；回执积压/重复开销）。逐条质疑复核：前两条成立；第三条比审查更严重——审查称"真正拦截的是正文被截断"不成立，截断条目此前根本不写回执，`spec_receipt_problem` 的 `incomplete read` 分支是死分支，机制稿 §8.3"不把提醒/摘要标为 complete"未兑现；第四条成立，侧车键实为 `task:<id>`/`run:<id>`（2026-12-07 第六轮③），"按会话隔离/不跨会话"各处措辞与实现相悖，但审查建议"旧会话回执不构成新会话已读"不成立（机制上就是构成，属已声明边界，只能靠纪律）；第五条 task-flow 已有正确纪律，欠的只是措辞；第六条为卫生级，只做低成本部分。
- **机制改动**：① `spec.record_reads`（批量唯一写入口，`record_read` 为其单条形态）：一次读改写落盘整批回执，带 `schema_version`；**截断条目也入册**（`complete=false`、codepoints 记实际交付的提醒长度），激活设计稿 §6.2 三种门禁事实中"正文被预算截断"的可核性。② `spec.load_sidecar`（唯一读入口）：侧车损坏按"没有回执"处理（`RecordInvalid` → 丢失），`tasks.spec_read_receipts` 与写入共用；重读整份覆盖重建即自愈，不再让可丢弃运行态卡死读取/开工/Check（设计稿 §6.2"丢失则重读…不放大为任务阻断"）。③ `_cmd_spec_batch`/`cmd_spec` 回执诚实化：`receipt` 按实际写入结果（不再"带 key 即 written"），写失败进 warnings 并在 `next` 给"重跑一次即恢复"出口；`next` 组装覆盖截断/写失败/无 key 的全部组合。④ `spec_receipt_problem` 的"没读"原因改为 `not read under this object key`（开工/Check 两处比较同步）；Check 的"curated spec not fully read"出口第三条改为作用域如实表述。⑤ 删除 `cmd_spec --matched` 里 `unrelated_unparsed` 死分支（unparsed 非空已在上面对所有条目直接拒绝）。
- **边界（有意保留）**：回执按对象键跨宿主会话共用、机制分不清宿主会话——压缩/换会话后的重读是使用纪律（task-flow 判定表与机制稿 §8.3 同口径），不加"我重读过了"的自报门禁；`spec-reads` 侧车不进 `repair` 清单（可丢弃运行态，损坏自愈已覆盖，清理属 uninstall/人工）；单次 Check 内两遍 `spec.match` 的重复开销不改（8k 行 check 函数内做缓存重构风险大于收益，不影响正确性）。
- **文档同批**：设计稿 §4.4 写权段/§6.2 读取留痕段（作用域改对象键、元数据不可解析补"命中实际路径或已策展"分档、损坏按丢失处理）/最终门禁第 4 条；机制稿 §1.3 只读查询行、§8.3 侧车段、§10.1 落点表、§12 `task.spec-loaded` 行、输入摘要表（设计稿新摘要同批更新）；实现稿读取留痕侧车行；`task-flow`（判定表 + 作用域唯一口径）、`quick-reference`（开工/规则加载两行）、`knowledge-flow`（spec-loaded 门禁行）。旧"按会话隔离/读取留痕不跨会话/元数据不可解析在 Check 只作事实"口径作废。
- **验证**：新增 `test_spec_read_receipts.py` 9 例（截断入册 complete=false、写失败诚实回执与恢复出口、批量保留他路径条目、无 key 不落盘、损坏侧车按缺失处理且重读自愈、损坏不阻断开工（unread 事实）、截断回执保持开工门禁未满足）；全量 `scripts/tests/wf_runtime` **2067 例 OK（skipped 43）**；`validate-wf-design`/`check-doc-refs` 通过。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加二十七（读取留痕二轮收口：回执合并、坏形状自愈、curated 坏规则执法收敛）

- **输入**：第二轮外部审查 3 条。逐条质疑复核：①"已策展坏规则静默退出 Check 执法"**不成立**——`run_check_scope` 开头本有 curated frontmatter 预检循环（parse_frontmatter，坏即 `WF_SPEC_INCOMPLETE`），审查只看 `_spec_coverage` 漏了它；但"`path_problems` 拿规则文件路径比交付源码路径（方向反了）、正常任务恒空命中"属实（实测复现），且上一轮文档"开工与 Check 同判据"对元数据行不实（开工只提示）——判据同源、执法面不同，措辞需收准。②先读全的规则被后续批量截断覆盖属实（`record_reads` 同路径无条件替换，同 digest 的 complete=true 会被截断读降级成 incomplete → 假阻断 + 多余重读）。③合法 JSON 坏形状（顶层 list、`specs=5`、条目非对象、未知 schema_version）仍会炸穿读取/开工/Check 属实（`load_sidecar` 只捕获 `RecordInvalid`；实测 `AttributeError`/`TypeError` 复现），且 `schema_version` 只写不校验。
- **机制改动**：① `spec._merge_read`（同路径回执合并，唯一判据）：同 digest 且已有 complete=true 时，后来的截断读取不降级门禁凭据（门禁问"该版本完整读过没有"，不问"最近一次读全没有"）；digest 变了才由新条目接管；`record_reads` 以 by_path 归一重建整份（保留他路径条目、合并条目沿用原 read_at）。② `spec._sidecar_wellformed` + `load_sidecar`：顶层对象、specs 数组、条目为对象、`schema_version=1`（唯一常量 `SIDEKAR_SCHEMA_VERSION`），不合法与非法 JSON 同等按丢失处理；读写两侧共用该入口，坏形状不再炸穿任何面，写入即自愈。③ `check._spec_coverage` 的 `path_problems`：删除"规则路径 ∈ 交付路径"的死比对，改为 **curated ∩ unparsed** 求交——与 `run_check_scope` 的 curated 预检循环同判据（该循环为预检、覆盖核对为兜底），已策展坏规则不再依赖方向错误的比对；未策展且未命中交付路径的坏条目维持只提示。
- **边界（有意保留）**：开工对元数据不可解析仍只提示（开工提示面、Check 执法面的既有分工，`facts.spec_unparsed` + warning 可见）；`spec --matched` 对任何不可解析条目直接拒绝（既有行为）；kind=path（规则内单条非法路径）仍全量进阻断面（既有更严面，本轮不动）。
- **文档同批**：设计稿 §6.2 读取留痕段（同版本不降级/版本变化接管、坏形状按丢失、元数据门禁收口为"已策展条目；执法面在 Check，开工只提示"）与最终门禁第 4 条；机制稿 §8.3 侧车段；实现稿读取留痕侧车行；`task-flow` 判定表（元数据行按开工/Check 分工收准、截断行补合并语义、损坏行补坏形状）与出口行；`knowledge-flow` 门禁行；`quick-reference` 开工/规则加载两行；输入摘要表同批更新。旧"命中本次实际路径即阻断元数据门禁""开工与 Check 同判据"口径作废。
- **验证**：`test_spec_read_receipts.py` 扩到 16 例（同 digest 截断不降级、新 digest 截断降级、降级后完整读恢复、六种坏形状读取/写入两侧不崩且自愈、curated 坏规则进 `path_problems`、未策展坏规则只提示）；`test_spec_matched_curation.py` 手写侧车夹具补 `schema_version: 1`（无版本=旧格式按丢失，与新契约一致）；全量 `scripts/tests/wf_runtime` 与 `validate-wf-design`/`check-doc-refs`/`check-wf-analysis` 见本轮验证记录。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加二十八（修复侧自主性：报告是假设，关闭要有自己的证据）

- **输入**：用户要求——多 agent/CLI 审查里辅助结论只能作辅助，执行实际修复的 agent 必须自己判断、掌握主动性，不能被报告牵着走，否则会退化成"辅助方发现问题、修复方照单执行"的回路；同时要求分清哪些必须由机制实现、哪些保持 AI 指引，不新增层级或 skill。核对现状：设计稿 §1.1 已把"缺陷的修法 / 是否采纳一条建议 / 诊断路径"列为 AI 自决面，但 `wf-repair-loop` 0 节只有"关闭证据指回问题"一句，机制又允许 `a:`（验收项存在）、`j:`（判断记录）、`f:`（finding 存在）单独成立 verified 关闭——报告陈述与计划形制都能当修复证据，这正是一条可稳定判定的回路入口。
- **判定**：① 报告结论是**待核对的假设**，修复侧先自己复现/定位、自己定修复面（可宽可窄于报告）；这属语义判断，落在 skill 判据位（`wf-repair-loop` 0 节为首要位置），不新增 skill、层级或状态。② "报告/计划形制不是修复证据"可由明确输入稳定判定，收紧既有证据类别即可：verified 关闭至少一条 `v:`/`p:`/`d:`；`a:/j:/f:` 只能随附；`f:` 指向被关闭 finding 自己按自证拒绝。不新增字段与原因码。③ 误报/重分类仍走 `disputed`（无需改代码即成立），不把否定也逼成"先有修复证据"，否则会削掉修复方的否定权。④ 不放宽任何既有拒绝，不新增"按报告逐条执行"的义务；`p:`/`a:` 仍只核引用存在，"是否真修好"始终是 AI 判断。
- **机制改动**：`review.OWN_EVIDENCE_PREFIXES`（`v:`/`d:`/`p:`）；`evidence_ref_problems(..., finding_key=None)` 拒绝 `f:<被关闭的 finding 自己>`；`verified_closure_problems` 对 verified 的 accepted 关闭要求至少一条 own evidence，并沿用原可解析性、`v:` passed 与绑定 `check_id` 的核对；register-only 与正式判定两处调用同源传入 `finding_key`。已落盘的最新处置同样按新类别复核：旧 `a:/j:` 关闭会在下一次判定时要求补一条带 `v:/p:` 的 accepted（append-only 覆盖；旧记录不重写、不加墓碑）。
- **文档同批**：设计稿 §6.5「主会话复核」与 §8.2「审查与正常完成（charter T4）」行；机制稿 §9.2 的 unable/verified 关闭句与 dispositions 段、§0.1 输入摘要（设计稿字节变化）；实现稿 review 判否段；`review-flow` 的 decide 动作/出口、`task-flow` 的 `task.review-passed` 动作、`quick-reference` 审查段；`wf-repair-loop` 0 节重写（报告是假设 + 五步动作链）、`wf-review-action` 与 `wf-review`、`wf-diagnosing-bugs` 的指针；`acceptance-fixtures` 的审查行；`.trellis/spec/docs/wf-delivery-discipline.md` §11 的关闭证据行与断言清单；`wf help review-decide` 的 `--plan` 校验与 `judgments` 的指引指针。
- **未改**：不新增 skill/层级/状态/记录字段/原因码；不改审查独立性口径（2026-12-08 人裁：人数与署名只作 advisory）；不要求 `disputed` 附修复证据；不改轮次、覆盖缺口、材料、外发、主会话复核结构；发行树不手改、版本不随本轮 bump。
- **验证**：`test_review_coverage.py` 新增 `RepairSideEvidenceTest` 5 例（`f:` 自证拒绝、`a:`/`j:` 单独关闭拒绝、`p:` 与 `v:` 可关闭）；全量 `python3 -m unittest discover -s scripts/tests` **2740 例 OK（skipped 43）**；文案变更后 `scripts/tests/wf_review` 491 例 OK；`WF_SUITES="r68_tests r69_tests r70_tests r71_tests r75_tests"` 全流程 5 套件 GATE-OK（审查判定链）；`validate-wf-design` 100%/100%、输入摘要 4/4；`check-doc-refs` 0；`check-wf-analysis` 0；`validate-skills` 25 OK。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加二十九（外部审查意见处置：只收口两条，其余留档）

- **输入**：外部 agent 对追加二十八的 10 条优化建议（去残留/简化/降级/收敛/补强），逐条要求删除单 reviewer 接受、unverifiable 三态机与 `wf-review-accept-unknown`、锁存活探测、`implementation_cli` 校验、旧轮留档导入等。
- **判定**：逐条对照源码、设计稿/机制稿与 2026-12-08 人裁核验，**只收口两条**：① `await_material` 已不产出（`exits_for` 的 C4 只给 resume/redecide/relaunch，`material_missing` 注释明写不再产出），从 `wf-repair-loop` 动作表删除；② `wf-review-action` 仍复述 help/机制稿的覆盖贡献与形制细节，压缩为判断 + 指针，并修正 `finding_review.check` 的中文值误写（改为英文枚举 + 中文含义）。其余 8 条处置：单 reviewer 接受、unverifiable 三态机/放行 skill、`implementation_cli` 校验、旧轮留档导入属**维持既有裁决/设计稿口径**（重开需人）；旧协议删除时点、五轴观察项、minimal 默认路径属**无证据**（charter T5.3/T6.4）；锁存活探测属**超范围且与设计稿 §8.2 冲突**。逐条证据见 [repair-autonomy-review-dispositions](repair-autonomy-review-dispositions.md)。
- **未改**：判定、字段、原因码、版本与发行树；不新增 skill/层级；保留审查"不要动"清单（锚点/指纹/Check 有效性、关闭证据 `v:/p:/d:`、K4b 与 `f:` 自指拒绝、主会话复核前置、blocking 未关闭不得 pass、flock 互斥）。
- **验证**：`test_repair_scope`/`test_dogfood_round3` 定向通过；全量 `scripts/tests` 2740 例 OK（skipped 43）；`check-wf-analysis`/`check-doc-refs` 0。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加三十（Trellis 迁移吸收范围：研究记录/经验 + 未完成任务忽略）

- **输入**：用户要求——目标项目存在 Trellis 时，卸载前除 `.trellis/spec` 外还要承接 `tasks/research/` 的调查结论（仍有效的蒸馏进 `.wf/spec/` 或新任务 Plan 期调查；jsonl 上下文清单不吸收）与 `workspace/` 开发者 journal 中的项目约定/踩坑教训（写成 spec 规则或并入基线，不整册搬运）；未做完的 Trellis 任务直接忽略，写入文档并去掉相关逻辑；迁移过程不新建 Trellis 任务；只把明显可机械判断的部分做成机制，其余保持 AI 指引，不新增层级/skill。
- **现状核对**：`wflib/trellis.py` 的 `migration_state` 只盘点 `.trellis/spec/**/*.md`，`detect` 只把整个 `.trellis/` 作为阻断面；runtime/install 两处 `checklist` 只写 spec 吸收；代码没有读取 `.trellis/tasks`/`workspace`，也没有把未完成任务当阻断/缺项的逻辑（无逻辑可删）；`status --short` 需保持轻量。
- **判定**：① 机械面只增加“来源盘点”事实：共享 `tasks/research`/`_research`、`tasks/archive/**/research` 与 `task.json status=completed` 的未归档任务 `research` 的 `.md`；`workspace/**` 的 `.md` 文件与行数（journal 为主）；`tasks/**` 下 `.jsonl` 数量；`tasks/` 下 `status != completed`（含缺失/不可解析）的任务目录及其研究记录数。`absorption` facts 只报位置/数量/忽略标记，样本默认 12/20 条、超出 `truncated=true`，不判断有效性、不要求逐文件登记、不新增记录字段或门禁。② AI 指引面：哪些研究结论仍有效、哪些 journal 约定/教训值得沉淀、写进 `.wf/spec/` 还是留给新任务 Plan 期调查，全部由 AI/人判断；journal 是线索，先对照当前代码/基线，不整册搬运。③ 已完成按 `tasks/archive/**` 或 `task.json status=completed` 判定；未做完（含 status 缺失/不可解析）的 Trellis 任务 `ignored=true`：不补做、不迁移、不重建、不新建 Trellis 任务，也不写成迁移缺项；其 research 不计入可吸收来源。④ `status --short` 省略 `absorption`（轻量契约）；`status`（非 `--short`）与 `enable` 给事实（无窗口时不投影该键）。
- **机制改动**：`trellis.absorption_facts(root)`（共享/归档/status=completed 未归档/未完成任务分类、`_task_status` 只读 `task.json`、workspace `.md` 与行数、`tasks/**` jsonl 计数、样本上限、扫描异常进 `problems`）；`status_facts(root, deep=None, absorption=None)` 在迁移窗口内挂 `absorption`，`absorption=False` 时省略；`cli.cmd_status` 非 `--short` 才计算并投影 `facts.absorption`（无值时省略键），`cmd_enable` 同源投影；`gate` 的 next_ 与 `WF_FLOW_CONFLICT` 文案加入吸收范围/未完成任务忽略/不新建 Trellis 任务；runtime `checklist()` 与 `install.trellis_checklist()` 同批改为 7 步（盘点、spec、经验、记录、cleanup、卸载、验收），明确 task 目录 jsonl 不吸收、journal 不整册搬运、未完成任务忽略、不新建 Trellis 任务、研究记录/journal 不要求逐文件登记。
- **文档同批**：设计稿 §3 吸收范围段、§7.1 install 线索句、§8.2 Trellis 行；机制稿 §2.1、§11.1 `WF_FLOW_CONFLICT`、§12.2/§12.3 F2 行、§0.1 输入摘要（设计稿/索引字节变化）；实现稿 §2.3.6 新条目、§4.6 安装预览条；索引第 110 行消费格；`acceptance-fixtures` Trellis 行与独立夹具行；`quick-reference`/`session-flow`/`wf-start`/`wf-bootstrap`。
- **未改**：不新增 skill/层级/命令/记录字段/原因码；不改迁移记录 schema 与 `acceptance_evidence` 证据窗口；不自动删除/改写 Trellis、不自动转换 spec、不新建 Trellis 任务；未完成任务不进入缺项/阻断判定；发行树不手改、版本不随本轮 bump。
- **验证**：`test_trellis_gate.py` 49 例 OK（新增 `AbsorptionFactsTest` 5 例、未完成任务 research 不进迁移来源 1 例、两处 checklist 新 token）；`test_bootstrap_gate_and_status_next.py` 新增 2 例锁 `status --short` 省略/完整 `status` 投影；全量 `scripts/tests` **2749 例 OK（skipped 43）**；`validate-wf-design` 100%/100%、输入摘要 4/4；`check-doc-refs` 0；`check-wf-analysis` 0；`validate-skills` 25 OK。发行树不手改、版本不随本轮 bump。

### 2026-12-09 追加三十一（修正侧质疑与收敛：质疑报告、按根因修、不打补丁、不留尾巴）

- **输入**：用户要求——多 agent/CLI 审查里，执行修正的 agent 已具备主动性（追加二十八），但还需明确：
  其他 agent 的分析输出可以作参考，但必须以质疑的角度分析、判断、审查，再对相关联内容做完善修正；
  修正过程避免打补丁式修正，不引入新问题，不遗留问题；同时分清机制与 AI 指引，不新增层级或 skill。
- **判定**：① 这是**判断质量**要求，不是新的可稳定判定事实：机制已要求 `report_review.reliance`、
  `finding_review.check` 与关闭证据类别，能核的是“有没有声明/证据”，核不了“质疑得对不对、是否根因修复、
  关联面是否完整”。因此落在 `wf-repair-loop` 0 节（完整论述）与 `wf-review-action`/`review-flow`/
  `task-flow`/`quick-reference`/`wf-continue` 的判断位（一句判断 + 指针），不新增 skill、层级、字段或门禁。
  ② 不把“质疑”写成“逐条反驳”：核实成立的照收，不成立的写 `disputed`，判不了的保持 open/交人；
  否定权与采纳权都在修复侧。③ 不新增“必须修关联面”的机械义务：关联面由 AI 按根因与影响面判断，
  机制只在关闭证据与 Check 结果上核事实。
- **文档同批**：`wf-repair-loop` 0 节新增“质疑/收敛到关联面/不打补丁/不引入新问题/不遗留”判断段，
  并把“是否真修好”扩为“是否只是打补丁、关联面是否完整、是否引入回归”；`wf-review-action` 顶部判断与
  fail 后修复段、`review-flow` 头部与 decide 动作、`task-flow` 的 `task.review-passed` 动作、
  `quick-reference` 审查段、`wf-continue`「复杂任务审查」各留一句同口径判断 + 指针；`README` §6
  的审查口径段补一句同口径登记与指针；`wf-finish` 的收工摘要把 `deferred_suggestions` 从“逐条
  接受/拒绝建议”改为整体取舍建议（不必逐条写理由）。指针里的关闭证据限定为 `verified`，并注明
  误报/重分类走 `disputed`，避免把“自有证据”误读成所有关闭的前置。
- **复核处置（2026-12-10）**：外部审查 4 条中 3 条成立并收口——① 新文案把关闭出口写成“每条 blocking
  都要自有证据”，与 `disputed` 误报/重分类关闭冲突；改为按 `verified`（要 `v:/p:/d:`）/`disputed`
  （依据即可）/`unable`（open/交人）分档，并在步骤 3 补同一例外。② 非阻塞建议“逐条决定”过强；
  改为按价值取舍，未处理进 `deferred_suggestions`；`wf-finish` 的收工摘要同步改为整体取舍建议，
  不再要求逐条写接受/拒绝理由。③ 关联面核对缺停止条件；补“按影响面与风险判断，
  不要求穷举所有同类模式，超出本轮价值登记去向”。第 4 条为阶段口径提示：本轮是用户直接要求的实施
  改动（2026-12-09 首轮“需要补充该要求”“对相关联内容进行完善修正”；2026-12-10 复核轮
  “对相关联内容进行完善修正”），不是只读分析，也不是方案审查阶段的提案评审；`test_repair_scope.py`
  的文档断言属实施期回归护栏（若按方案审查阶段口径，则只保留 `docs/**`、移除该断言）。
- **复核处置（2026-12-10 第二轮）**：① 审查称“上一条用户指令只要求只读分析”不成立——首轮明确
  “需要补充该要求”、复核轮明确“对相关联内容进行完善修正”，且“先深度读取”是前置不是只读约束；
  阶段来源已在前一条复核处置里按原话与日期登记。② `wf-review-action` pass 段的“逐条判断/不采纳
  留档理由”与“未处理进 `deferred_suggestions`”有张力：改为“按价值判断（不必为每条都写处置）”；
  明确不采纳的留档写理由，未处理的记进 `deferred_suggestions`、不必逐条补理由；`wf-finish` 的收工
  摘要同步改为整体取舍建议。
- **未改**：判定、字段、原因码、轮次、覆盖缺口、材料、外发、主会话复核结构、审查独立性口径；
  不新增 skill/层级/状态/记录字段/门禁；发行树不手改、版本不随本轮 bump。
- **验证**：`test_repair_scope.py` 的 `SkillDocTest` 新增 1 例锁住判断段、指针与建议取舍口径（`test_repair_scope` 56 例 OK）；
  全量 `python3 -m unittest discover -s scripts/tests` **2825 例 OK（skipped 43）**；`test_dogfood_round3` 43 例 OK；
  `check-doc-refs` 0；`check-wf-analysis` 0；`validate-skills` 25 OK；`validate-wf-design` 100%/100%、输入摘要 4/4。
  发行树不手改、版本不随本轮 bump。

2026-12-17 D1/D4 人裁（同批更新机制稿 §5.3/§5.4/§7.2/§7.4、设计稿 §3/§5.3/§7.2、索引与实现稿）：① D1 旧版任务/实例兼容退役——任务与实例记录以 `schema_version=2` 为唯一可读写版本；旧记录保持原样、不迁移，`status`/`inspect` 只读标 legacy，写/审查/实例推进显式拒绝并给导出/人工归档出口；删除 0.0.84 `action.commit_plan` 回退、旧记录组身份/强制日志兼容、0.0.82 committer 令牌兼容与 P2 `substantive_digest` 缺失回退。② D4 B Trellis 迁移退出日常运行时——日常运行期只判断 `.trellis/` 是否存在并返回短 `WF_FLOW_CONFLICT`；完整集成面/迁移记录/吸收范围只在安装、升级与 `status --deep` 核对。D2/D3、D5–D8 按同次人裁保持不变。不改 charter、不升版本、不重建发行树。

2026-12-17 第三轮审查修正（同批更新机制稿 §1.5/§2.1/§5.3/§7.2/§7.4、设计稿 §1.3/§5.3/§7.2、索引与实现稿）：① 纯文档规则无 check/active clauses 时 `substantive_digest=None` 是当前 schema 合法值，`None==None` 判未变化；只有缺键旧记录拒绝；审查侧比较当前 `rule_digest`。② D1 闭合：verify resolve/authorize record/judgments add 接入统一对象写入条件；write_scope 核关联 run schema；旧前置/旧归档身份/旧步骤结果/旧 TDD 字符串/短号归属/旧结案边界退出当前判定；旧记录组身份函数移出投放资产。③ Check 改为短锁读记录、锁外范围/历史/指纹/定稿计算、短锁核对身份并写回。④ `run create` 增加显式 `--request-id`；同一请求幂等，裸创建同内容新建独立实例，删除按创建输入判重的 `WF_TARGET_COLLISION`。⑤ 退出文案改为具体复制/移走动作；补纯规则、缺失验证输入、测试/fixture 路径授权指引。未采纳的产品提议（stop --keep 收窄、普通任务 work-satisfied 门禁删除、观察证据默认分流、复杂审查双轴/五轴合并、spec-loaded/no-update 自动推导、Trellis 判定重裁）留待单独裁决。

2026-12-17 第四轮审查修正（同批更新设计稿 §1.1/§5.3/§6.3、机制稿 §1.5/§8.4、实现稿与运行时指引）：① 归档/终态任务记录冻结：write_scope 拒绝普通追加写；verify resolve/authorize record/judgments add 不再写已结束任务，补记录只走 archive/task-abandon 原操作恢复。② spec._active_dependencies 跳过所有已归档/终态任务（含异常归档）与旧 schema 记录；历史引用仍保留。③ §1.1 移除“必须先 /wf-start”和“单人长期使用”，改为单项目、多会话、任务记录持续化。④ run create 删除合成 binding 输出，帮助改为创建并返回实例 id。⑤ closing.objects 空列表视为合法无对象快照；当前终态缺该字段不判完整。未采纳：AI 自动把未预见配套文件纳入交付、复杂审查双轴/五轴合并（留待产品裁决）。

2026-12-18 第五轮审查修正（同批更新设计稿 §1.1/§4.2/§6.4、机制稿 §1.5/§3.3、session-flow/task-flow）：① 触碰面相交的字面路径直接比较，不再受全仓 8000 扫描上限影响；通配超限保留字面相交并标 unexpanded；旁系任务记录损坏只列 unreadable，不阻断当前任务。② 实例暂停/恢复/保留/终止/推进在写当前任务前校验当前 schema，旧 schema 任务只读拒绝。③ `scope.commits_since` 的 Git 读取失败返回 None，`external_changes` 报 unreachable，不再伪装空历史。④ `check.spec_versions` 与策展/审查共用 `rule_digest`，纯文档规则为 None，不再回退整文件摘要。⑤ 明确入口输出只决定工作流状态/门禁，不替代 AI 技术方案/诊断/工具选择；task.spec-loaded 的正文读取是 AI 指引。未采纳：观察证据默认分流、归档授权字段去重/跨次复用、临时探索与交付越界拆分、复杂审查最低成本合并、.trellis/ 强阻断放宽。

2026-12-18 第六轮审查修正：`_touch_overlap_facts` 对称处理展开失败——任一侧通配展开失败都保留字面相交，并把无法展开的旁系任务列入 `unexpanded`（`note=unexpanded`），不再以空相交伪装“无相交”。旧 schema 只读 legacy 分支仍按 D1 人裁保留，审查提出的“彻底删除旧 schema 识别/只读展示”未自动采纳，需单独产品决定。

2026-12-18 第七轮审查修正：发行清单 `compatibility.record_versions` 与运行时代码对齐——`task`/`run` 为 `{read:[2], write:2}`，`installation`/`config`/`spec` 为 `{read:[1], write:1}`，删除已退役的 `binding`/`preparation`/`writer`；机制稿与实现稿同步。运行时旧 schema 只读 legacy 分支仍按 D1 人裁保留，审查提出的“彻底删除旧 schema 识别/只读展示”未自动采纳。

2026-12-18 第八轮审查修正：明确 `compatibility.record_versions.read` 只声明正常读写/审查/推进支持的版本，`status`/`inspect` 对旧 schema 的只读 legacy 诊断不是兼容支持、不计入 `read`；机制稿与实现稿同步。旧 review 回退审计：`finding_id or id` 为当前最小主会话复核可选键，`not checks` 对应当前无复核记录状态，旧五轴/旧协议兼容已删除。旧 schema 只读展示仍按 D1 人裁保留。

## 退役机制存档（原机制稿 §13）

> 本节只作历史记录；不构成当前实现要求，也不描述读取路径。当前语义以正文与设计稿为准。**2026-12-12 起，`writer.json`、`.wf/session-bindings/`、`activation` 与旧审查协议（`wf-review-v1`）的历史文件不再被任何入口解析**：保留原文件不删，只作运行态/归档残留事实。

### 13.1 旧写权、会话绑定与 writer 状态转换（2026-12-12 前）

> 以下状态转换只描述**历史记录**；写权与绑定状态不参与任何业务写入或对象定位，`held`/`recovering`/`idle` 都不阻断任务或实例的推进。**运行时没有 `writer acquire/release/handover` 调用方，也没有绑定读取；不要按本表实现或要求取得写权**；旧文件不再被解析。

| 操作 | 锁内前置 | 持久结果 | 失败/重入 |
|---|---|---|---|
| acquire | idle、显式对象/创建身份及本文 §6.1 接续资格成立、工作区允许该对象、无未恢复动作 | generation+1，held、holder；首次绑定由 `bind` 可选写入，不参与 acquire | 原范围不一致（WIP 不再阻断） |
| checkpoint | held 且类别/id/generation/范围匹配 | 更新检查点，代次不变，保留维护回执 | 代次只作诊断；旧代次不拒绝业务写 |
| release | 原 holder 匹配、对象暂停/终态或准备结束、交接/WIP 已核 | generation+1，idle，holder=null，保留历史绑定/回执 | 工作区未处置则不称释放 |
| handover.begin | 旧会话持有、人确认接收者与同对象/准备范围、进度/暂停/WIP 处置已保存但尚未普通 release；接收方在项目内无附件时默认拒绝（防 key 转抄错误），只有 `--allow-unverified-receiver` 显式承担不可核风险才继续 | generation+1，recovering；保存 handover，旧代次失效 | 中间态只作诊断，不阻断业务写 |
| handover.cancel | 发起方在 recovering、接手方尚未 accept | generation+1，清空 handover、回 idle；接收者不能再 accept | 非发起方或已接收后拒绝（已接收只能 repair） |
| maintenance.acquire | 人预览确认、旧写者已停止、工作区符合维护前置 | generation+1，held、maintenance holder | 未结维护组同路径冲突先处置 |
| recover | 人确认旧写者停止与可恢复事实，代次/范围可证明；**会话持有者探测判死**（优先 `holder.session_anchor`，无锚回退 `holder.process`）时免人确认 | 在原代次上递增，保持恢复中直到动作补齐/授予；探测判死的会话持有由 acquire 内联复位（回执 origin=auto-probe） | 无法证明则保留诊断和独立卸载出口 |

generation 在每次撤销和授予时变化；handover 保存失效代次供核对，交接中断由 repair 清空交接并恢复空闲（不另设工具内 stale 分支）；正常释放后再 acquire 是新路径，不复用显式接收许可。缓存中的 generation 只能用于比对，不能反写 writer。缺 writer 或缺锁且有既有记录不视为首次安装。

**定义校验（2026-12-11 收敛）**：准备记录已退役——`definition validate` 只读文件做静态校验，不写 `.wf/preparations/`（R12：该目录也不再算项目数据）、不需要 preparation scope、也不是 `run create` 的前置。旧目录与旧记录（含 `authorization`/`scope_paths`/`retained_wip`）只读忽略：不写、不迁移、不参与门禁；`run create` 不要求准备记录，仍由人确认确切版本/输入/步骤适用性（`--creation` 的 `definition_digest` 与当前文件一致），创建不再自动绑定（`bind` 已退役，可选提示也不写）。

### 13.2 debug-ruling 裁定与倍数（2026-12-07 前）

> **当前生效语义（2026-12-12，阶段 B / R3）**：`debug-ruling` 裁定与人工调试声明链（`debug_declarations` 的 counted/dedupe_refs）**整体退役**——重复失败只由两源记录计数（`check_history` + `execution.verification_runs`，见 `gates.merged_failures`），`debug_repeat` 仍是只作诊断提醒的投影，不产生裁定、倍数或复盘 required。本章其余文字只描述旧记录形状与为什么不再读它，不构成当前实现要求；旧记录字段原样保留但不消费。

旧裁定条目位于 `execution.human_decisions`，`subject` 形如 `debug-ruling-<verification_id>-<multiple>`，`choice` 取“同一问题”/“不同问题”，`reason` 记依据与证据引用；`multiple` 为同一 verification_id 的 failed 合并累计跨过的整数倍序号。旧口径按**覆盖**语义：一条裁定覆盖它之前（含自身）的全部倍数，判定取已到场且已裁定的最大倍数；写入口禁止未来倍数；未裁定倍数只作 `debug_repeat` 诊断提醒（`covers` 列出一次性覆盖的区间），不阻断归档；判“同一问题”的倍数转正为复盘触发事实（复盘 required），判“不同问题”只留痕并由 `archive --draft` 的 `facts.debug_ruled_different` 投影。`task-check --decision` 曾按严格阈值校验倍数（阈值非法即拒绝），该严格路径随裁定退役一并移除；`debug_repeat_threshold` 现在只服务诊断提醒，非法值降级为 `unavailable`。

旧记录读取：`gates.debug_repeat_triggers()` 返回空集合；`cli.py` 的帮助明示 `debug-ruling` 已退役、`task-check --decision` 不再接受该用法。2026-12-12（阶段 B，R3）起人工调试声明链整体退役：`tasks._apply_debug_inputs()`、`_structured_debug_declaration()`、`_debug_idempotency_key()`、`_evidence_exists()` 与 `tasks.retrospective_evidence_problems()` 均已删除，旧记录里的 `execution.debug_declarations` 与 `debug-ruling-*` 条目原样保留但不再被读取；复盘门禁 `task.retrospective-done` 不再核旧裁定的 `evidence_refs`。旧定义校验曾把 `debug-ruling-` 列为 human_points 保留前缀，2026-12-10 起只保留 `plan-q-`。

## 已移出运行期的原因码（1B 人裁）

原义、档位和出口来自 `wf-v0.0.90` 所登记的发行码表。以下条目仅供作者查阅，码值留作历史保留，不再分配。

- `WF_ACTION_PENDING`（blocked）。2026-12-11 收敛：未结案动作统一报 WF_ACTION_INCOMPLETE；当前入口不再产生此码，旧输出按原语义读取。原出口：原会话续做未结案动作，或走受控恢复；禁止：不另生成重复对象；不重放业务副作用。
- `WF_DELETE_NOT_AUTHORIZED`（blocked）。2026-12-13 人裁（Q1）：2026-12-07「K6 删除收窄到无历史数据」之后，archive/stop/task-abandon 三个提交入口都先跑『授权必须覆盖每个路径』，本码的判据再过滤已被授权覆盖的路径，交集恒空 → 不可达。码表保留以解释旧记录；`authorize record choice=delete` 仍可留痕，但提交面没有门禁消费它。原出口：已退役：提交面不再要求第二份删除确认——提交授权（finish/stop/task-abandon 的 commit 条目 subject）覆盖每个路径即可；未覆盖路径由 WF_WIP_UNRESOLVED / WF_COMMIT_NOT_AUTHORIZED 拦；禁止：先删后确认不生效；不捎带授权外路径。
- `WF_IDENTITY_UNRESOLVED`（needs_decision）。2026-12-12 入口不再产生该码（R6）；码表保留以解释旧记录。原出口：已退役：带显式 `--task`/`--run` 重跑；不猜对象；禁止：不猜环境变量；不回退默认指针；不伪造对象记录。
- `WF_NOT_ENABLED`（blocked）。2026-12-08 会话启用/自动身份门退役；仅旧协议路径兼容，显式对象不依赖。原出口：已退役：码表保留以解释旧记录；带显式 `--task`/`--run` 重跑；禁止：不伪造启用/绑定记录。
- `WF_REPO_RULES_NOT_AUTHORIZED`（blocked）。2026-12-13 人裁（Q1）先退役提交入口的第二道门禁；同一天由人进一步裁定**彻底退役** `authorize record choice=repo_rules`（不再有该记录类型、草稿条目、范围特例与预览投影）。码表保留以解释旧记录；旧 `authorization-repo_rules.json` 只是历史运行态，不读、不迁移。。原出口：已退役：规则文件随提交授权一并确认——commit 条目 subject 覆盖该路径即足够；未覆盖路径由 WF_WIP_UNRESOLVED / WF_COMMIT_NOT_AUTHORIZED 拦；禁止：已退役：不恢复 repo_rules 记录通道、不据旧记录放行；规则文件随本次提交授权覆盖即可。
