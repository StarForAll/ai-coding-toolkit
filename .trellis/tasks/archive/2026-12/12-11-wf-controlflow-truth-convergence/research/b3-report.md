# B3 报告：文档真值与 §1.1（R1 / R4 / R5 / R12 / R13 / R15 前半）

## R1 机制稿 §11.2
- `task.spec-loaded` 证据列改为"策展条目（path/digest）可解析且与锚点一致；机制不证明模型读过正文"。
- P 表行改为 `{session_key, specs:[{path,digest}]}`，写明 `session_key` 只是显式对象派生键。
- 后续段落与 §0.1 相关退役句重写：无读取侧车、无"换会话"机器事件；上下文压缩后重读是使用纪律。
- 顺带对齐 §4.3 只读查询、§6.3 策展段、§7.1 运行态表里的"读取侧车"残句。
- R11 错误码表：`WF_VERIFICATION_UNREADY` 出口改为三条并列。

## R12 §1.1 重构
- 新增 §0.1「修订判据（唯一定义）」：判据句、两条护栏、指令分工/指引就地、不成层反例。
- 新增 §4.6「人签与交人判据（唯一定义）」：交人判据、人签封闭清单、清单可移出判据、清单性质、已登记例外表。
- §1.1 只保留运行时指引 + 指针句；`默认规则` 指向 §4.6。
- 指针迁移：design 内 11 处 `§1.1` 旧指引改为 §0.1/§4.6/§1.6；代码注释 11 处、机制稿 2 处同步。
- 索引：`指令分工` 定义行迁到 §0.1；4 行的词面列补 §4.6/§0.1；9 处语义列改到新落点。

## R4 / R5
- design §4.2 补"执行期进展写 judgments/progress 或只勾选；改正文按规划变化"。
- `wf-continue` 实施期加「进展写哪里」；`quick-reference` 规划行改为"规划期核 argv/cwd 与依赖归属，就绪在消费时点核"，实施行补同一句指针。

## R13
- `review-flow` / `instance-flow` 的 `## required 步骤` 改为 `## 控制步骤（scope=control，不进 gate）`。
- 去重：`review-flow` 的完整"报告是辅助证据"压成指针（唯一完整论述在 `wf-repair-loop` 0 节）；`task-flow` 同句压成指针；`wf-review-action` 的独立性重复段压成一句 + §6.5 指针；`fail 后重跑 Check 再开新轮` 由 review-flow 指向 `wf-review-action`「fail 之后」。
- 保留五处同批对齐的"写命令带 --task"摘要（design §1.1 已登记例外）。

## R15 前半
- 索引退役短语 5 处改成当前语义（换会话重读/当前会话重读/（侧车）/（bind）/槽位声明）。
- `validate-wf-design.py` 新增三项检查并在 OK 输出自报：`§11.2 退役句`、`§1.1 所有权`、`索引退役短语`；新增 4 个注入用例 + 1 个自报用例（24 tests OK）。
- 机制稿 §0.1 的 design/index 摘要同批刷新（4/4）。

## 第二轮审查追加（2026-12-11）

设计稿准备/令牌语义与 states next 的半批遗漏已按 `review-followup.md` 全面修正；新增三项机检（退役词/子命令存在性/共享块同源）。

## 验证
`validate-wf-design.py`（含新增检查）退出 0；`validate-wf-docs.py` OK；`validate-skills.sh` 25 skills OK；`test_validate_wf_design` 24 tests OK；`test_wf_docs_consistency` OK。
