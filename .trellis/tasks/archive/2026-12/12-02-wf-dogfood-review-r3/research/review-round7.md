# 第七轮外部审查（a/b 两组）的复核与修正

基线：r3 前六轮修正之后的工作树（未提交）。

## 1. 逐条判定

| 条目 | 判断 | 依据 / 处理 |
|---|---|---|
| a.1 “通配段中的具体路径”措辞矛盾 | **成立** | 代码只对“不含通配段的条目”判定命中。设计稿 §4.3 与机制稿 §129 已改成“触碰面列表中的具体路径（不含通配段的条目）已命中规则”，与 `task-flow` 对齐 |
| b.1 异常终止已生效仍可 advance | **成立（P1）** | 结案意图写入后 `run advance` 未拦。已修：`closing.mode` 一旦存在即按 `WF_SEMANTIC_DECISION` 拒绝推进；status 按 mode 指向 `run finish`/`run terminate`（不再对异常终止提示 finish） |
| b.2 共享 delivery 路径被逐步骤比摘要 | **成立（P1）** | 两个步骤合法先后改同一 `app.py`，第一步摘要失配导致收尾阻断。已修：摘要保持只约束实例专属 `step_artifact`；`delivery` 共享路径允许后续步骤改写 |
| b.3 产物摘要未绑定 Check、续做不比对 | **成立（P1）** | 推进时从工作树现取摘要，归档后替换会成为新基准；`persist_pending` 续做只核存在。已修：Check 写入 `step_artifact_digests`，推进按它核字节并记录；`persist_pending` 续做比对同一摘要，被替换的产物不进提交组 |
| b.4 替代映射不看 output、两侧候选 id 不一致 | **成立（P1）** | 已修：`_declared_alternative` 同时匹配 `consumer` 与 `output`；`step_output_source_path` 接受声明 id 与落点 id 作为消费方候选，批准与 Check 都传入 |
| b.5 动作略过吞掉人的拒绝 / 拒绝已批准替代 | **成立（P1）** | `human_point` 闭集不允许 `choices`，Check 无从判断“是否允许略过”；waived 源动作也不读替代声明。已修：`choices` 进入闭集并校验（≥2 项）；skip 判点无选项时 Check 阻断；waived 源动作声明 `unused` 或可解析 `replacement` 时放行下游 |
| b.6 策展一条就放过其他具体命中 | **成立（P2）** | 已修：具体路径命中的所有规则进入开工必读集，不只已策展条目；缺失时给出 `task-curate`/改触碰面的出口 |
| b.7 进度勾选触发人签 | **成立（P2，连续两轮）** | 已修：`implement.md` 的行首 `[ ]/[x]` 归一化后再参与批准摘要；正文文字仍全部参与。`design`/`prd` 保持原始字节 |

## 2. 本轮改动面

- `runs.py`：closing 阻断 advance；`step_artifact_digests` 基准；`_artifact_digest_changes`；替代按 output 匹配；
  `step_output_source_path` 消费方候选；human_point `choices` 校验。
- `check.py`：skip 判点无选项阻断；waived 源动作的替代放行；Check 记录产物摘要。
- `tasks.py`：全部具体命中进必读集；`implement.md` 进度归一化；`_prior_step_artifact_path` 传声明 id。
- `cli.py`：status 的 closing 路由与 `closing_mode` 投影。
- 文档：设计稿 §4.3/§4.2、机制稿（结案/摘要/替代/略过/预检），`task-flow`/`wf-continue` 前一轮已同步。

## 3. 行为变化

- `--none` 与具体路径命中并存时，开工不再放行（原测试期望已更新）——`--none` 不能覆盖机制已算出的具体命中。
- `plan_version` 对 `implement.md` 进度勾选不再敏感，已有批准会一次性按新算法重算。

## 4. 残余

- 动作级产物本身的存在/字节仍未记录（第五、六轮已登记）；本轮只核动作完成状态与声明的替代。
