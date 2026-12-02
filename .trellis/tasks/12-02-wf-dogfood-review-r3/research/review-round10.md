# 第十轮外部审查（a 组）的复核与修正

基线：r3 前九轮修正之后的工作树（未提交）。

## 1. 逐条判定

| 条目 | 判断 | 处理 |
|---|---|---|
| a.1 提交失败回滚丢掉记录组 | **成立（P1）** | 异常回滚写回的是原始 `pending_run`，没有 `closing.record_group`。已修：回滚同样保留首次固定的记录组；测试覆盖“提交失败 → 产物丢失 → 重试”不会写 done |
| a.2 定义摘要当作实例绑定 | **成立（P1）** | 同一份定义可跑多个实例，摘要相同不等于同一实例。已修：只接受 subject 含本实例 id、或 `object_digest=run:<id>`；定义摘要不再单独构成绑定 |
| a.3 动作产物跨步骤误取 / `from: step` 未核 | **成立（P1）** | `_action_output_path` 遍历整份定义取第一个匹配；可略动作的 `from: step` 输入又不再作为建任务前置。已修：产物定位按当前步骤限定；动作标 done 时同时核 `from: step` 的上游产物存在 |
| a.4 开工核验 probe 形状不对 | **成立（P2）** | `check_step_contract` 读 `execution.verifications`，probe 却放在 `step.verifications`。已修：probe 与契约同形，核验真正读到声明 |
| a.5 双轴顺序强制重复取证 | **不采纳（有意成本）** | `wf-code-review` 已写明“结论先固定防止事后合理化；正式 Check 重跑全部仍会发生”，并给出预算口径；改为“先跑后写”会削弱结论独立性 |

## 2. 本轮改动面

- `runs.py`：提交失败回滚保留 `closing.record_group`；实例绑定只认 run id/`run:<id>`；`_action_output_path` 按步骤限定；
  `_replacement_path`/`_replacement_ready` 透传 `step_id`。
- `check.py`：`from: step` 输入在动作 done 时核上游产物；动作产物定位按步骤限定。
- `tasks.py`：开工核验 probe 的 `execution.verifications` 形状。
- 文档：机制稿（记录组/人判绑定/动作产物/开工来源）。

## 3. 行为变化

- `run advance --decision` 仅以定义摘要绑定的旧答复不再被接受：必须 subject 含实例 id 或 `object_digest=run:<id>`。
- 动作依赖核对新增 `from: step` 输入的上游产物存在性。

## 4. 残余

- 动作产物仍没有独立字节记录；本轮只核声明路径存在（前几轮已登记）。
- 双轴顺序的重复执行是已文档化的有意成本。
