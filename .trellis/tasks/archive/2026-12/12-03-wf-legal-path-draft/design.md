# 设计：合法路径分叉修复与 computed 字段回落

## 1. 变更边界

最小行为差：

- 三个入口对同一个合法事实给出不同结论（archive 草稿 vs 预览；advance vs finish；advance vs check）；
- 两个入口把机制已经能算出的绑定值当成人的输入，导致“算对了还要抄，抄错整轮重来”。

实际落点：

| 行为 | 文件 | 为什么必须改这里 |
|---|---|---|
| 默认提交集合 | `payload/lib/wflib/tasks.py::_archive_draft` / `cmd_archive` | 草稿生成与 `--from-draft` 转录都在这里；预览文案也在 `cmd_archive` |
| 收尾适用性 | `payload/lib/wflib/runs.py::finish` 的 `allowed_kinds` | finish 是唯一在收尾重算适用性的入口；advance 的判点逻辑不动 |
| 替代消费 | `payload/lib/wflib/check.py::check_step_contract` 的 `from: step` 分支 | Check 是唯一拒绝替代的入口；推进侧 `_require_upstream_outputs` 已正确 |
| 批准摘要 | `payload/lib/wflib/tasks.py::cmd_task_approve` | 批准入口是摘要/产物校验的唯一位置 |
| 归档决定字段 | `payload/lib/wflib/tasks.py::cmd_archive` | 决定文件加载与 finish/commit 分流在这里 |
| §1.1 | `wf-framework-design.md` §1.1 / §4.2；`wf-framework-mechanism.md` §9.4 | 定义位与消费位必须同批改 |
| 指引 | `payload/workflows/quick-reference.md`、`skills/wf-continue/SKILL.md`、`skills/wf-review/SKILL.md` | 只改指引，不改门禁 |

明确不做：见 PRD Non-Goals。特别是**不**把 `preexisting_in_scope` 从交付集合移除——它仍可被接手、仍进 Check/审查；只把它从“默认提交授权”里拿出来，避免“确认草稿即带走”。

## 2. P1-1：archive 草稿的默认提交面

现状：

```python
pending = delivery ∩ uncommitted
preexisting_in_scope = classified.preexisting_in_scope ∩ pending
_commit_paths = sorted(set(pending))      # 包含 preexisting
entries.append(_entry("commit", _commit_paths))
```

目标：

```python
preexisting = set(preexisting_in_scope)
include_preexisting = bool(args.flag("--include-preexisting"))
_commit_paths = sorted(set(pending) - (set() if include_preexisting else preexisting))
if _commit_paths:
    entries.append(_entry("commit", _commit_paths))
```

- `preexisting_in_scope` 继续出现在 `facts` 里，人能看到来源；
- `--include-preexisting` 是显式的范围选择，不是新的人签类；提交授权仍由 `choice=commit` 的 `subject` 承载；
- 预览文案从“不随提交授权默认带走”改为“默认不带走；要纳入用 `--include-preexisting` 重新出草稿，或手写一条 commit 条目”；
- 机制稿 §9.4 改为“不进入**默认**提交授权；交付集合中的归属由人确认”，与设计稿 §4.2 的“单列来源”一致。

三态：

| 场景 | 结果 |
|---|---|
| 只有本次交付 | commit 条目只列本次交付 |
| 有 preexisting、未加开关 | commit 条目不含 preexisting；facts 可见 |
| 有 preexisting、加开关 | commit 条目含 preexisting；人签覆盖全部列出路径 |

## 3. P1-2：finish 的 skipped 判定

新增一个纯函数（唯一判定）：

```python
def _skipped_result_allowed(step, result):
    if not step_skippable(step) or result.get("kind") != "skipped":
        return False
    source = result.get("decision_source")
    if source == "creation":
        return True
    if source != "decision":
        return False
    point = _step_skip_point(step)          # 复用 advance 的同一取值
    choices = (point or {}).get("choices") or []
    decision = result.get("decision") or {}
    return bool(choices) and decision.get("choice") == choices[0]
```

`finish` 的 `declared_skipped` 改为：

```python
declared_skipped = (applicability.get(step_id) == "skipped"
                    or _skipped_result_allowed(step, result))
```

- `advance` 不调用这个函数；它仍按创建输入/判点推进，避免改变判点时机；
- 无 `decision_source` 的 legacy skipped 不接受（当前写入侧两条路径都写该字段；旧记录缺失应走 repair/重下决定，而不是静默放行）；
- `decision_source=decision` 但没有有效 choice/判点的不接受。

## 4. P1-3：Check 的 `from: step` 替代

现状：`check_step_contract` 的 `from: step` 分支只认 `upstream.kind == "satisfied"` + 原产物存在；`from: action` 已有 `_waived_source_allows`。推进侧 `_require_upstream_outputs` 已对 `skipped` 使用 `_declared_alternative`/`_replacement_ready`。

目标：在 `from: step` 分支加同形判断：

```python
if upstream.get("kind") == "skipped":
    alternative = runs_mod._declared_alternative(
        _doc_for_deps, runs_mod._step_by_id(_doc_for_deps, source_id),
        [entry["id"]], declared_input.get("output"))
    if alternative:
        if alternative.get("mode") == "unused":
            continue
        path, _detail = runs_mod._replacement_path(
            ctx, _doc_for_deps, alternative.get("replacement"),
            (_run_for_deps or {}).get("step_results") or {},
            (_run_for_deps or {}).get("inputs") or {},
            step_id=step.get("step_id"))
        if path:
            continue
```

失败出口保持现有 `action_dependencies`，facts 里带 `replacement`/`detail`，便于人判。替代解析只复用 `runs` 的唯一实现，不在 Check 另写一套。

## 5. computed 字段回落

### 5.1 task-approve

- `--draft --out <文件>` 在草稿里固定 `object_digest`/`artifacts`；正式入口只消费/核对，不在批准时刻现算。
- 手写决定缺 `object_digest` 或 `artifacts` 仍 `WF_APPROVAL_MISSING`，出口指向 `--draft --out`。
- 显式摘要/产物与当前对象不等仍拒绝；`subject` 含任务 id 的次级绑定保留。
- 这样“人看 A、批准 B”仍被拦住：草稿固定 A，正式入口核对当前 B 不等即拒。

### 5.2 task-check notes 骨架

- `--review-notes-draft --out <path>`：相对路径按任务目录解析，必须在项目内；入口把含 `check_anchor`/`content_digest` 的骨架直接写入该路径。
- 默认不带 `--out` 仍只打印，保持既有只读语义；写文件只是输入骨架，不产生判定字段。
- 这样锚点由入口写入，AI 只改双轴结论；同时消除“notes 放错目录”的路径错误。

### 5.3 archive

- `archive` 的决定加载改为 `cli._load_decision(path, fields=("source","at","subject","choice","reason"))`；`object_digest` 不再要求存在。
- `finish_decision` 的 `object_digest` 当前不被消费（只存记录），所以省略不损失绑定；`commit` 条目按 `subject` 路径授权，也不消费 `object_digest`。
- `--from-draft` 路径仍用草稿里的 `object_digest`（空值可），不受影响。
- 帮助 `field_notes` 把“archive/stop 仅要求字段存在”改为“archive/stop 可省略”。

## 6. §1.1 与机制稿

只改定义位，不新增章节：

1. 判据句末尾补一句：“两问缺一**不得进机制**；是否保留为指引另按‘删掉后行为是否改变’判断，无消费者的条款应删除。”
2. 默认规则里的“写权、身份、范围越界等全局前提不在此列”改为“全局前提阻断依赖它的受控写入/迁移；独立的只读调查、授权内修复与取证仍可继续；单条路径越界只阻断该路径及依赖它的 Check/提交。”
3. 什么交人段补一句：“清单只列语义决定；人的操作动作（打开 reviewer、确认安装、进入只有人能进的环境）与 AI 可观察证据是另外两类，不混入清单，也不因此获得机制授权。”
4. 判据句后补一条新原则：“机制能稳定计算的绑定字段（摘要、锚点、版本、路径集合）由入口在生成骨架或消费时写入，不要求人/AI 转录；语义结论仍由人/AI 给，且结论必须绑定其观察时的内容。”
5. “可计算 ≠ 同一结论”后补：“可证明的规范化等价（JSON 空白/键序、行尾、进度勾选）是可计算类，可按入口判等；自然语言改写、取舍与验收措辞仍属语义判断。”
6. 机制稿 §9.4 的 `preexisting_in_scope` 句改为“不进入默认提交授权；交付集合中的归属由人确认”，与设计稿 §4.2 和实现一致。

## 7. 风险与回滚

| 风险 | 缓解 |
|---|---|
| `--include-preexisting` 成为新的隐性默认 | 默认关闭；草稿 facts 与 next_ 明确写；测试覆盖默认/显式两态 |
| finish 放行伪造的 skipped | 只接受 `decision_source=creation` 或 `decision` + 判点首项；legacy 缺失拒绝 |
| Check 替代分支放宽越界 | 只复用 `_declared_alternative`；替代路径必须真实存在；缺失/错配仍报 |
| approve 自动摘要让“人没看过”的内容通过 | 只填摘要，不填 `subject`/`choice`/`reason`；显式错值仍拒；draft 预检保留 |
| archive 省略 `object_digest` 削弱绑定 | 该字段当前无消费者；commit 授权仍按 `subject` 路径；finish 决定仍要求 `source/at/subject/choice/reason` |
| §1.1 改动触发索引/覆盖率 | 同批跑 `validate-wf-design.py`，按报告补索引行；不改定义标签 |

回滚：每个代码改动独立可回退；测试先加后改，回退注入时断言应变红。
