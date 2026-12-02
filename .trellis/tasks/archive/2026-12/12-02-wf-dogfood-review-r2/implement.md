# 执行计划

## 顺序

1. **机制：judgments 取值域派生**（本轮唯一代码改动）
   - `payload/lib/wflib/cli.py`：`wf help judgments` 的 `kind` 取值域由 `judgments.KINDS` 生成。
   - 测试：`scripts/tests/wf_runtime/test_help_domains.py` 新增派生关系与去重断言。
   - ~~资产不可交付的机制判定~~：试做后回退（`r54` 夹具 + 候选审计同批约束），改为 `wf-continue` 指引；见 `design.md` §4 N1。

2. **机制稿登记**：§11.1 码表加一行；§2.3 开工/批准顺序加一句（touch_paths 安全与语义未决处）；
   §11.2 的 required 步骤描述不需要改（guard 属批准/开工门禁的一部分）。

3. **设计稿**
   - §1.1 行 46 结构拆分；行 50 加封闭句。
   - §4.2 机读触碰面：补一句「不含框架自有资产（K5）」。
   - §8.2 验收矩阵：新增一行二值场景（放行项目数据 / 拒绝框架资产与 `**` 覆盖）。

4. **流程与 skill 文本**
   - `payload/workflows/task-flow.md`：试点抽样移出 required 章节。
   - `skills/wf-start/SKILL.md`：删重复执行器顺序，留判断 + 指针。
   - `skills/wf-continue/SKILL.md`：拆 `WF_WORKSPACE_UNRESOLVED` 单元格；批准行补 `--draft` 先行。

5. **索引回扫**：设计稿改动涉及的定义位（机读触碰面、原因码、AI 指导判据）逐条核对
   `wf-framework-design.index.md` 的语义消费列，必要时回写。

## 验证命令

```bash
python3 scripts/validate-wf-design.py
./scripts/validate-skills.sh
python3 -m unittest scripts.tests.wf_runtime.test_asset_delivery_guard -v
python3 -m unittest scripts.tests.wf_runtime.test_help_domains -v
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache python3 -m unittest discover -s scripts/tests -t .
```

- 只看改动相关的最小面先跑，全量单元层在提交前一次。
- ~~不跑 `run_all.sh --full`~~（第二轮判断；后续轮次已实际运行，见文末「最终验证」）。

## 回退点

- 机制改动单独成组（codes.json + paths + tasks + 测试）：若断言失败可整体回退，不影响文本改动。
- 文本改动若机检失败，先回写索引而不是放宽 checker。

## 收口

- 交付前 `git diff` 逐文件复核；不提交、不归档，等用户同意。

## 第三轮（用户裁定后）

1. **F1 草稿修复清单**（`tasks.py`）：`--draft` 失败带 `facts.repairs`（where/got/expect/fix），`next` 点名第一项；
   顺带修正 `facts["next_"]` 误置（改为构造参数）。测试：`test_approve_draft_facts::test_draft_repairs_are_per_field`。
2. **F2 无关外来路径默认忽略**（`check.py` / `tasks.py`）：c 档不再阻断，只报 `ignored_foreign`；
   执行期间新出现的路径仍由前后分桶差异判 `WF_CHECK_STALE`；排除声明保留为"人明确要求处置"的通道。
   文档：设计稿 §4.2/§3/§8.2、机制稿 §3.5/§1.3/§11.1、`wf-continue`、`wf-start`、`maintenance-flow`。
   夹具：`test_workspace_exclusion`（分类/交付面）、`repro/task-start-surface.py`、`repro/check-exclusion-persists.py`。
3. **F3**：不改。

验证：T0 全量（仅 4 条环境失败，同前）；设计机检/技能校验/doc-refs 通过；`--full` 跑不了（沙箱拒绝仓库内结果路径、`~/.cache` 只读），两条 repro 改由 host 的下一次 full runner 执行，本轮如实标"未运行"。

## 最终验证（2026-12-02 收口）

- `run_all.sh --full --repro green`：163 单元全过（59 套件 + 5 流程/extra + 99 repro），
  `fail=0 bad=0`、`GATE-OK`（run_id 1796194927020-3220505-f72ca02e0e51）。
- 全量单元层：仅 `test_python_runtime_identity` 存量失败（环境相关，与本任务改动无关）。
- `validate-wf-design.py`、`validate-skills.sh`、`check-doc-refs.py` 全绿。
- 任务为 dogfood 复核/修正批（六至九轮审查收敛）；详细逐项判定见 `design.md` §10–§26。
