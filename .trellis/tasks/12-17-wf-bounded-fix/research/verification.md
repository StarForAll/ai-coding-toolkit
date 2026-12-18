# 实际验证记录

基线：`HEAD e4d014eb` / `wf-v0.0.85`。以下均为本次工作树上的实际命令输出摘要。

| 检查 | 结果 |
|---|---|
| `python3 -m unittest discover -s scripts/tests -t .` | 退出 0；**3107** 个测试，45 skipped（第七轮审查修正后最终一次） |
| `python3 scripts/tests/wf_acceptance/run.py` | **100 个场景全部通过**（100 PASS / 0 FAIL；第六轮修正后完整复跑；第七轮仅改发行元数据，不改运行路径） |
| `WF_SUITES="cp2_tests r82_tests cp3_tests r35_tests cp4_a8 r76_tests r77_tests r86_tests r17r24_tests" bash scripts/tests/wf_runtime/full/run_all.sh` | **9 个执行单元全过**；`ASSESS_FAIL=0`、`GATE-OK`（第六轮修正后） |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --only run-create-once --mode green` | 上一轮已 **1/1 通过**；本轮未改 `run create` |
| `python3 scripts/validate-wf-docs.py` | OK |
| `./scripts/validate-skills.sh` | OK（25 skills + spec cross-check） |
| `python3 scripts/validate-wf-design.py` | OK；定义/消费命中 100%，输入摘要 4/4，引用残差 2 行（无阈值） |
| `python3 scripts/build-wf-release.py --verify-token-parity` | OK；三份确认助手/行为一致，共享块一致 |
| `python3 scripts/build-wf-release.py --verify` | **FAIL（预期）**：源树已改动，而 `docs/workflows/wf-release/` 冻结在 0.0.85；差异为源树领先的资产。未改发行树、未改版本、未移动 tag。 |

## 已落地的审查修正

- **D1**：当前任务/实例 schema 为 `schema_version=2`；旧记录只读标 legacy，写/审查/实例推进拒绝，不迁移。P2 `substantive_digest` 缺失回退已删除；旧记录组身份/强制日志、0.0.84 `action.commit_plan`、0.0.82 committer 令牌兼容已删除。
- **D4 B**：运行期只判断 `.trellis/` 是否存在并返回短 `WF_FLOW_CONFLICT`；完整检测/迁移记录/吸收范围只在安装、升级与 `status --deep`。
- **第三轮**：纯文档规则 `None` 摘要不再误判；D1 写入口闭合；Check 短锁读/锁外算/短锁写；`run create --request-id` 幂等与裸创建独立；退出文案与验证输入指引。
- **第四轮**：归档/终态任务写入口统一冻结（verify/authorize/judgments 不再追加）；异常归档不参与 spec 删除依赖；§1.1 改为多会话/非必须先 `wf-start`；删除 `run create` 合成 `binding` 输出；`closing.objects` 空列表视为合法无对象快照、终态缺字段不判完整。
- **第五轮**：触碰面字面路径免全仓扫描、旁系损坏记录只列 unreadable；实例写当前任务前校验 schema；Git 历史读取失败不再伪装空历史；纯文档 spec Check 锚点统一使用 `rule_digest=None`；session-flow/task-flow 澄清入口输出与 AI 指引边界。
- **第六轮**：通配展开失败对称处理——任一侧展开失败都保留字面相交并把无法展开的旁系任务列入 `unexpanded`，不再以空相交伪装“无相交”。
- **第七轮**：发行清单 `compatibility.record_versions` 与实际 schema 对齐：task/run 为 2，installation/config/spec 为 1；删除已退役 binding/preparation/writer；机制稿、实现稿与发行构建测试同步。
- **第八轮**：明确 `record_versions.read` 只声明正常读写/审查/推进版本，legacy 只读诊断不计入；审计旧 review 字段回退，未发现新的旧 task/run schema 回退；旧 schema 只读展示仍按 D1 保留。
- **未采纳为产品默认**：`stop --keep` 冲突判据收窄、普通任务 `task.work-satisfied` 门禁删除、观察证据默认分流、归档授权字段去重/跨次复用、临时探索与交付越界拆分、复杂审查双轴/五轴合并及最低成本合并、`spec-loaded`/`no-update` 自动推导、Trellis 目录判定重裁、AI 自动把未预见配套文件纳入交付（保留 `touch_paths`/`expand` 授权边界）、彻底删除旧 schema 识别/只读展示（与 D1 人裁冲突）。

## 需要人决定的事项

- 若要让 `--verify` 转绿：由人决定升版并重建发行树；本轮按「不升版本、不手改发行树」保持源树领先。
- 若取消 D1 的 legacy 只读展示：由人明确裁决后，另批移除相关展示/测试与说明。
- 未提交、未推送（按用户要求）。
