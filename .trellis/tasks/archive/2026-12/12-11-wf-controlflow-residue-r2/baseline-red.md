# 基线红与最终验证记录

## 基线红（不属于本任务）
在基线提交 `1c918163` 的临时 worktree 中逐套件复跑，以下 3 个套件在**未做本任务改动**时即失败；
本任务不修它们，也不把它们计为回归：

- `r38r39_tests`：R39 第二次 `stop --choice commit` 撞“上一次 keep WIP 未处置”守卫（`WF_SEMANTIC_DECISION`）。
- `r62_tests`：套件结果行与冻结计划不匹配（基线同形）。
- `r65_tests`：套件结果行与冻结计划不匹配（基线同形）。

## 最终验证
- T0：`python3 -m unittest discover -s scripts/tests -t .` → 2881 tests, OK (skipped=43)。
- 文档闸门：`validate-wf-docs.py`、`validate-wf-design.py`、`validate-skills.sh`、`check-doc-refs.py` 全绿。
- runner 全量：57 套件 + 5 流程 + 84 repro；repro 84/84 通过（green），除上述 3 个基线红外套件全绿。
- 定向 repro 子集（instance/writer/archive/review 39 例）全绿；第二轮复核后又跑一次 writer/instance/archive/review 39 例，全绿；第三轮全量 repro 84/84 绿、red 注入面 84/84 绿。
- `build-wf-release.py --verify --verify-token-parity` 如预期报告源树与发行树差异（发行树未重建，版本由人发起）。

## 第二轮审查处理
- `stop` 分组能力同步到 `wf help stop`、quick-reference、control-flow、wf-continue；`stop --draft` 同时预填 commit 授权与空 keep 骨架。
- 清除设计稿/实现稿/流程文档中“准备范围授权/准备权释放/人批准准备范围”的当前表述；准备记录语义明确为“每个定义的最新快照”，同一定义可建独立实例，不要求复制 definition id。
- `run create` 重复实例与归档收尾出口不再指向 `bind`。

## 第三轮审查处理
- `stop` transfer 保留移交路径与承接方；真实动态路由文件名按字面接受。
- 最小报告与完整报告共用 `readable_scope`/launch exclusion 核对。
- Check 按实际交付路径复核治理面（新增 `governance-actual-check` repro）。
- 外部提交改为 facts（commit/paths/subject/diff_digest）+ AI 判断，不再逐提交要求人签/证据文件。
- 文档明确 `observation_allowed: true` 的 AI 观察路径。
- 同步修正四个失效的 red 注入用例（prepare 授权退役、审查暂存路径、排除面覆盖），red 面全绿。

## 第四轮审查处理
- 未归属外部提交到达批准触碰面的路径并入 Check 内容域：同路径再被外部提交修改时旧 `check_anchor` 失配；`content_paths` 不再只纳受控任务提交。
- `status.delivery.path_list`/`paths` 回到实际交付集合（供 `--seen-paths`），`content_digest` 继续取内容域，避免外部路径被误当成本任务交付。
- `external-change-boundary` 增加“第二次外部提交后旧锚点必须失配”的断言；全量 repro green/red 各 84/84。
