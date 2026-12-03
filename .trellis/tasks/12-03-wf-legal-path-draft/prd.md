# wf 控制流：合法路径分叉修复与 computed 字段回落

## Goal

把阶段 A 已证据化的三类“合法路径被另一个入口拒绝”的 P1 缺陷修掉，并让机制已经能算出的批准摘要/产物摘要不再要求人/AI 转录；同步 §1.1 与机制稿中与实现冲突的措辞。不新增层级、不新增 skill、不改变任何门禁的语义强度。

## Requirements

1. **archive 草稿的提交面与候选面分开**：`preexisting_in_scope` 仍是交付候选（可被接手），但默认 `archive --draft` 的 `commit` 条目不得包含它；人要纳入时显式选择（`--include-preexisting` 或手写 commit 条目）。预览文案、机制稿 §9.4、设计稿 §4.2 三处必须与实现一致。
2. **`run finish` 接受合法 deferred→skipped**：deferred 步骤经 `skip.decision_point` 答复落盘的 `skipped` 不得在收尾时被重算成非法；无有效决定的 skipped 仍拒绝。
3. **`task-check` 接受合法替代产物**：动作的 `from: step` 输入在上游合法略过且定义了 `unused`/`replacement` 时，Check 与 `run advance` 使用同一解析；替代缺失或错配仍失败。
4. **批准/归档/检查的 computed 字段在 draft 时固定**：`task-approve --draft --out <文件>` 在草稿里固定 `object_digest`/`artifacts`；正式入口只消费/核对，不在批准时刻现算；手写决定缺摘要/产物仍拒绝。`archive` 的 finish/commit 决定允许省略 `object_digest`（该字段不被消费）。`task-check --review-notes-draft --out notes.json` / `--decision-draft --out decision.json` 把骨架写到任务目录，锚点由入口预填。`--draft` 仍是预检与预填入口。
5. **§1.1 措辞收紧**：两问缺一不得进机制（无消费者的条款应删除，不是默认保留）；全局前提只阻断依赖它的受控动作，不阻断只读调查；人签清单限定为语义决定；补“机制算出的绑定字段由机制填”与“骨架必须可直接消费”两条；在“可计算 ≠ 同一结论”旁补“可证明的规范化等价”。
6. **指引同步**：quick-reference 补 draft 双跳、archive draft、task-knowledge/retrospect、spec 入口、notes 目录约束；`wf-continue` 的 `status` 改 `status --short`；`wf-review` 补“任务 id ≠ 目录名”“轮次未 launch 就停止回报、不自行组装材料”。
7. **`--task` 缺省**：已绑定会话按绑定对象（任务/实例游标任务）补齐；显式值优先。
8. **plan-q 批量作答**：`task-approve --plan-answers` 接受 map/array，入口展开为决定条目；未知编号拒绝。
9. **可证明规范化等价**：`task-approve --normalize-equivalent` 处理行尾/PRD 机读块 JSON 空白与键序/implement 进度勾选；语义变化仍拒绝。
10. **已有成果复用**：`task-check --reuse` 记录路径/摘要，`work-satisfied` 核；越界/缺失/摘要变化拒绝。
11. **AI 观察证据**：验证/验收项显式声明 `observation_allowed: true` 时，manual/直接验收接受 `source=ai:observation` + `observation.paths/digests`（项目内、存在、摘要匹配）；未声明或主观验收仍只接受人；执行段与发布段同口径。
12. **两段式 Check**：`--prepare` 跑批准验证并保存证据；`--finalize` 同锚点/内容复用，变化即 `WF_CHECK_STALE`。
13. **保留 WIP 窄例外**：`task-new`/`task-approve` 控制记录可先建；`task-start` 以批准触碰面与保留 WIP 可证不相交为业务写入前置；重叠/未知仍 fail-closed。
14. **主会话复核形制容错**：`review-decide --form-tolerant` 只降形制问题；覆盖缺口/未关闭 blocking/结构缺失仍硬拒。
15. **其余决定骨架 `--out`**：`stop`/`authorize`/`judgments`/`task-knowledge`/`spec-update`/`review-decide` 的 draft 统一写文件（写权 + 安全落点 + 默认不覆盖）。

## Non-Goals

- 不提交、不推送、不重建发行树、不改版本号；收尾提交等人工确认。
- 不做 review environment 批准期投影（仍由 `wf-continue` 在批准前确认，机制只给 warning）。
- 不把 `execution.verification_runs` 当作 Check 的正式证据复用；两段式 Check 只复用 `--prepare` 的同一锚点/内容结果。
- 单写者不变量不变：保留 WIP 的窄例外只覆盖控制记录创建与可证不相交的业务写入；重叠/未知仍 fail-closed。

## Acceptance Criteria

- [ ] `archive --draft` 的默认 commit 条目不包含 `preexisting_in_scope`（只作 `preexisting_suggested_entry`）；`--include-preexisting` 时包含；`--from-draft` 不静默并入。
- [ ] AI 观察需 `observation_allowed: true`；执行段与发布段同口径；`observation.digests` 可省略（入口机械补），观察路径进 `verification_inputs_digest`。
- [ ] `task-start` 的 WIP 边界按当前批准 PRD 重提取的触碰面；机械修订且范围未变时保留旧快照/旧 Check，不因格式修订重跑。
- [ ] 草稿 `--out --force` 拒绝 `task.json`/PRD/三件套/`check-logs`/`authorization-*.json`/`review/**`。
- [ ] `run finish` 对 deferred→skip 的实例可正常结束；无有效决定的 skipped 仍报 `WF_ACTION_INCOMPLETE`。
- [ ] `check_step_contract` 对合法替代产物不再报 `action_dependencies`；替代缺失/错配仍报。
- [ ] `task-approve --draft --out` 生成的草稿含摘要/产物，正式入口按草稿值通过；手写缺摘要/产物仍 `WF_APPROVAL_MISSING`。
- [ ] `archive` 的 finish/commit 决定省略 `object_digest` 时通过；其余必填字段不变。
- [ ] `task-check --review-notes-draft --out notes.json` 写出含 `check_anchor` 的骨架；`--decision-draft --out` 写出决定骨架；默认不带 `--out` 时仍只打印。
- [ ] `python3 scripts/validate-wf-design.py` 通过（七项检查 + 覆盖率阈值）。
- [ ] T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` 通过。
- [ ] T1：相关套件与 repro 通过；`git diff` 复核无无关改动。
- [ ] `--task` 缺省、plan-q 批量作答、规范化等价、成果复用、AI 观察、两段式 Check、WIP 窄例外、复核形制容错、其余 draft `--out` 均有定向用例并通过。
- [ ] 未提交；等待人工确认后再执行收尾提交。
- [ ] 既有 `test_acceptance_identity`/`test_review5_mechanisms` 与新增用例全部通过（T0 全绿）。
