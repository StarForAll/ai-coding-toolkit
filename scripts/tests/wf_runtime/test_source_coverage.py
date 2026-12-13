"""Coverage accounting (AC17/AC18) and the candidate library resolver.

The table is generated from the *actual* registries (units.json + all_cases()) and each
row carries its kind/group/metadata state and a registered disposition.  The baseline
file pins the ID set: adding/removing/renaming an ID is reported as a difference instead
of being hidden by equal counts.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FULL = HERE / "full"
REPRO = FULL / "repro"
REPO = HERE.parents[2]
sys.path.insert(0, str(FULL))
sys.path.insert(0, str(REPRO))
sys.path.insert(0, str(REPO / "scripts"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


coverage = _load("wf_source_coverage", FULL / "source_coverage.py")
library_source = _load("wf_library_source", FULL / "library_source.py")

UNGROUPED = {
    "definition-static-check", "dep-edges",
    "external-change-boundary", "governance-actual-check", "f7-1-touch-paths",
    "f7-3-scope-single-source", "help-covers-write-commands", "history-anchor-unreachable",
    "record-missing-in-worktree", "run-create-once", "run-finish",
    "run-pause-and-advance", "run-resume", "run-terminate", "skill-frontmatter-selfcheck",
    "snapshot-broken-type", "snapshot-empty-check", "snapshot-empty-stop", "snapshot-empty-write",
    "snapshot-missing-check", "snapshot-missing-stop", "snapshot-missing-write",
    "spec-three-part-index", "startup-checks-anchor-assets", "task-start-surface",
    "wf-repair-handoff",
}
CANDIDATE_CLEAN = {"branch-source-preview", "reinstall-preserves-data", "release-identity-commit"}

# 脚本字节已改、但候选审计无法在本机重跑的单元（显式登记，不伪造审计摘要）。
# 登记条件：① 改动来自本轮框架修正且必须改该脚本；② 本机候选模式证据不成立
# （`candidate_audit.py` 全量运行被 r72/r86/r87 与安装收据拒发）；③ 发行批次必须重跑审计。
DECLARED_UNVERIFIED = {
    "r17r24_tests": "六轮复核 a.5 改 R22 的红绿证据形状（跨验证项拼凑必须被拒）；"
                    "候选审计需在发行批次重跑，本机候选模式证据不成立，按 declared-candidate-unverified 登记",
    "r65_tests": "同上（R6 调查成果口径随 a.6 同批改写）；候选审计待发行批次重跑",
    "r71_tests": "二轮外部审查 B2：审查的正当不通过改用 `WF_REVIEW_FAILED`，该套件的 fail 断言随之改写；"
                 "同上，候选审计待发行批次重跑",
    "r31r34_tests": "终态收口（2026-11-27）：放弃成功后按机制稿 §5.3 释放写权，R31 重入续做按"
                    "『历史授权不能替代当前写权』先重取写权（真实崩溃中断场景写权本就仍持有，不经此步）；"
                    "套件字节变更，候选审计待发行批次重跑",
    "r35r37_tests": "同上（R35 重入先完成移动的 setup 同批补写权重取）；候选审计待发行批次重跑",
    "r55_tests": "本轮 WF_SEMANTIC_DECISION 重分类：reject 决定改为 WF_RECORD_INVALID，"
                 "该套件的断言随错误码同批改写；候选审计待发行批次重跑",
    "r81_tests": "本轮 WF_SEMANTIC_DECISION 重分类：spec release 的空/缺字段决定改为 WF_RECORD_INVALID，"
                 "套件断言同批改写；候选审计待发行批次重跑",
    "r82_tests": "同上（spec release 缺理由/外层 decision 改为 WF_RECORD_INVALID）；候选审计待发行批次重跑",
    "r83_tests": "同上（spec release 无理由/外层 decision 改为 WF_RECORD_INVALID）；候选审计待发行批次重跑",
    "r17r24_tests": "本轮 WF_SEMANTIC_DECISION 重分类：未开工/暂停写 spec 改为 WF_ACTION_INCOMPLETE；候选审计待发行批次重跑",
    "r7r15_tests": "同上（未开工应用改为 WF_ACTION_INCOMPLETE）；候选审计待发行批次重跑",
    "r67_tests": "同上（暂停/挂起基线写入改为 WF_ACTION_INCOMPLETE）；候选审计待发行批次重跑",
    "cp5_b345": "本轮 C 批次4：调试声明缺证据/提案缺批准引用改为 WF_RECORD_INVALID；候选审计待发行批次重跑",
    "r68_tests": "同上（基线提案缺前像指纹改为 WF_RECORD_INVALID）；候选审计待发行批次重跑",
    "cp1_tests": "终审 F1/交接：空交付不再由 baseline/config 冒充交付；A21 交接前置改合法 key 并显式"
                 "允许显式信封接收方，套件字节变更，候选审计待发行批次重跑",
    "r58_tests": "终审 F1/TDD：首次 Check 的交付物改为真实提交（wf-task trailer），避免空交付假通过；"
                 "套件字节变更，候选审计待发行批次重跑",
    "p5_v5": "终审 F1/TDD：首次失败 Check 先落一个真实失败交付物，再修复；套件字节变更，"
             "候选审计待发行批次重跑",
    "r79_tests": "debug 倍数/裁定退役：套件改为简单失败计数；套件字节变更，候选审计待发行批次重跑",
    "f1_candidate_smoke": "debug 倍数/裁定退役与 bind 清理：候选用例字节变更，候选审计待发行批次重跑",
    "r80_tests": "debug 倍数/裁定退役：套件字节变更，候选审计待发行批次重跑",
    "r84_tests": "bind 已移除：套件断言改为“CLI 无 bind”，字节变更，候选审计待发行批次重跑",
    "r90_tests": "bind 已移除：套件改为显式 --task 交替，字节变更，候选审计待发行批次重跑",
    "r40r42_tests": "bind 已移除：套件改为显式 --task，字节变更，候选审计待发行批次重跑",
    "r43r45_tests": "bind 已移除：套件改为显式 --task，字节变更，候选审计待发行批次重跑",
    "r74_tests": "activation 清退：套件字节变更，候选审计待发行批次重跑",
    "r75_tests": "bind 已移除：套件字节变更，候选审计待发行批次重跑",
    "r7r15_tests": "spec 策展语义收敛：套件字节变更，候选审计待发行批次重跑",
    "r1r2_tests": "终审 spec frontmatter：R1 基线提案夹具改用合法规则文档；套件字节变更，"
                  "候选审计待发行批次重跑",
    "r67_tests": "终审 spec frontmatter：R67 规则内容迁移为合法规则文档；套件字节变更，"
                 "候选审计待发行批次重跑",
    "r68_tests": "终审 baseline-apply：R68 规则夹具改用合法 frontmatter；套件字节变更，"
                 "候选审计待发行批次重跑",
    "r69_tests": "终审 baseline-apply：R69 规则夹具改用合法 frontmatter；套件字节变更，"
                 "候选审计待发行批次重跑",
    "r7r15_tests": "终审 spec/读取：R7/R15 规则夹具迁移；套件字节变更，候选审计待发行批次重跑",
    "p5_spec": "终审 spec 生命周期：无活动规则时显式 task-curate --none；套件字节变更，候选审计待发行批次重跑",
    "cp4_a8": "2026-11-30 盲审 r4-7-6：repair/uninstall 确认需真实 TTY，夹具改 PTY；字节变更，候选审计待发行批次重跑",
    "p5_v2v3": "2026-12-02 四轮审查：框架资产不属交付面，维护组重叠夹具改用共享文件 .gitignore；候选审计待发行批次重跑",
    "r35_tests": "同上（uninstall 应用改 PTY）；候选审计待发行批次重跑",
    "r69_tests": "同上（uninstall 应用改 PTY）；候选审计待发行批次重跑",
    "r70_tests": "同上（uninstall 应用改 PTY）；候选审计待发行批次重跑",
    "r88_tests": "终审 D4：旧 task.create 动作按实际 task 目录定位；套件字节变更，候选审计待发行批次重跑",
    "r54_tests": "2026-12-02 四轮审查：框架资产不得进交付面，契约面夹具改用项目提示 api/**；套件字节变更，候选审计待发行批次重跑",
    "r62_tests": "同上（P2-4 降级夹具改决定 plan）；候选审计待发行批次重跑",
    "r7r15_tests": "同上（approve 夹具把降级放决定 plan）；候选审计待发行批次重跑",
    "r81_tests": "2026-11-30 盲审 13-2：release decision 要求 source=human；夹具补 source；候选审计待发行批次重跑",
    "r85_tests": "2026-12-04 人裁：撤“执行候选全项目唯一”门禁，r85 的 P2-3 结构断言改写；"
                 "套件字节变更，候选审计待发行批次重跑",
    "r90_tests": "2026-12-04 人裁撤单写者互斥：R93 的“旧代次写被拒”改为“仍可推进”；"
                 "套件字节变更，候选审计待发行批次重跑",
    "p5_v1": "2026-12-04 人裁：同会话可建第二个对象（绑定转到新对象）——p5_v1 的绑定用例"
              "断言随之改写；套件字节变更，候选审计待发行批次重跑",
    "r38r39_tests": "2026-12-04 盲审 F1：插单窄例外（设计稿 §4.4）恢复后，本套件断言改为"
                     "「建控制记录放行、业务写入按不相交判据拒」；套件字节变更，候选审计待发行批次重跑",
    "r40r42_tests": "同上（task-new 放行改用独立会话，接续用例保持原断言）；候选审计待发行批次重跑",
    "r47r48_tests": "同上（暂停任务的触碰面收窄到具体文件，避免认领后续用例的新脏路径）；候选审计待发行批次重跑",
    "r51r52_tests": "同上（R51 触碰面收窄到具体文件）；候选审计待发行批次重跑",
    "r53_tests": "会话写权退役：删除 release 调用；套件字节变更，候选审计待发行批次重跑",
    "r64_tests": "会话写权退役：删除非法 generation 用例；套件字节变更，候选审计待发行批次重跑",
    "r66_tests": "会话写权退役：删除 writer schema/代次矛盾用例；套件字节变更，候选审计待发行批次重跑",
    "r74_tests": "会话写权退役：activation 用例改测 task-pause；套件字节变更，候选审计待发行批次重跑",
    "r84_tests": "会话写权退役：删除 writer.action 恢复现场用例；套件字节变更，候选审计待发行批次重跑",
    "f1_candidate_smoke": "候选冒烟脚本在 0.0.40 发行后随夹具调整字节变更；候选审计待发行批次重跑",
    "r82_tests": "同上（有效 release decision 补 source）；候选审计待发行批次重跑",
    "r76_tests": "2026-12-01 跨月夹具：归档目录写死 2026-11 改 ARCHIVE_MONTH 动态值；套件字节变更，候选审计待发行批次重跑",
    "r77_tests": "同上（r77 归档夹具同批改月份）；候选审计待发行批次重跑",
    "r25r30_tests": "2026-12-01 盲审 #4：过期/未来日期 spec 从 Check 阻断改为事实面（设计稿 §6.4 交 finish 人判），"
                    "R28 断言随之改写；套件字节变更，候选审计待发行批次重跑",
    "r56_tests": "同上（R56 的 1 天周期断言改为事实面）；套件字节变更，候选审计待发行批次重跑",
    "cp2_tests": "2026-12-02 盲审 #4：双轴 notes 必须绑定本次交付摘要（`content_digest`），"
                 "夹具改为每次 Check 前按当前摘要写盘；套件字节变更，候选审计待发行批次重跑",
    "cp3_tests": "同上（CP3 的三处 Check 各自按当前交付摘要重写 notes）；候选审计待发行批次重跑",
    "cp4_tests": "同上（CP4 的 Check 改用按当前摘要写盘的 notes）；候选审计待发行批次重跑",
    "cp5_b12": "同上（B2 的 notes 与 Check 紧邻写盘）；候选审计待发行批次重跑",
    "cp5_b345": "同上（B3/B4 的多处 Check 各自按当前摘要重写）；候选审计待发行批次重跑",
    "f0": "同上（F0 初始化任务的 notes 按当前摘要写盘）；候选审计待发行批次重跑",
    "f1_ordinary": "同上（f1 试点链的 notes 按当前摘要写盘）；候选审计待发行批次重跑",
    "r43r45_tests": "同上（R43 Check 的 notes 改为按当前摘要写盘）；候选审计待发行批次重跑",
    "r46_tests": "同上（R46 两处 Check 的 notes 改为按当前摘要写盘）；候选审计待发行批次重跑",
    "r63_tests": "同上（R63 日志遮罩用例的 notes 改为按当前摘要写盘）；候选审计待发行批次重跑",
    "r75_tests": "同上（R75 的 notes 改为按当前摘要写盘）；候选审计待发行批次重跑",
    "r87_tests": "同上（R89 受控回 Check 用例的 notes 改为按当前摘要写盘）；候选审计待发行批次重跑",
    "r59_tests": "2026-12-05 收敛轮：删除与产品开工判据重复的 `writer.blocking_receipts` 断言"
                 "（审计 F7：产品判据是 tasks._block_overlapping_maintenance）；套件字节变更，"
                 "候选审计待发行批次重跑",
    "r86_tests": "2026-12-12 阶段 B（R3）：人工调试声明链整体退役，D-11/D-12 的证据核对用例改写为"
                 "退役断言；套件字节变更，候选审计待发行批次重跑",
    "d1_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "d1_wf_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "p5_f0": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "r49_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "r50_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "r57_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "r60_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "r61_tests": "2026-12-12 wf 旧兼容层退役：套件删除 writer/generation/旧命令夹具依赖，断言同批改写；候选审计待发行批次重跑",
    "r89_tests": "2026-12-12 wf 旧兼容层退役：重复安装断言从 writer 记录改为安装记录字节；候选审计待发行批次重跑",
}


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.result = coverage.coverage()

    def test_registry_and_discovery_counts_match_the_baseline(self):
        counts = self.result["counts"]
        self.assertEqual(counts["units_total"], 65)
        self.assertEqual(counts["units_by_kind"],
                         {"candidate": 1, "extra": 1, "flow": 4, "manual": 2, "suite": 57})
        self.assertEqual(counts["repro_discovered"], 82)
        self.assertEqual(counts["repro_grouped"], 56)
        self.assertEqual(counts["repro_ungrouped"], 26)
        self.assertEqual(counts["repro_with_metadata"], 7)
        self.assertEqual(counts["repro_candidate_clean"], 3)
        # 候选实跑通过的单元数（其余合格单元按 DECLARED_UNVERIFIED 登记，待发行批次重跑）
        self.assertEqual(counts["units_candidate_verified"], 1)
        self.assertEqual(counts["units_kept_dev_only"], 1)
        self.assertEqual(counts["units_pending_promotion"], 0)
        self.assertEqual(counts["units_not_tested"], 0)

    def test_every_id_is_accounted_and_ungrouped_ids_are_exact(self):
        rows = self.result["rows"]["repro"]
        self.assertEqual(set(rows), set(self.result["current"]["repro"]))
        self.assertEqual({name for name, row in rows.items() if not row["groups"]}, UNGROUPED)
        self.assertEqual({name for name, row in rows.items()
                          if row["candidate_clean"] == "true"}, CANDIDATE_CLEAN)
        for name, row in self.result["rows"]["units"].items():
            self.assertTrue(row["script_sha256"], f"{name} 缺少脚本摘要")
            self.assertIn(row["source_layer"],
                          ("author-source", "installed-fixture", "mixed", "unknown"))
            self.assertIsInstance(row["author_source_refs"], list)
            self.assertIsInstance(row["installed_refs"], list)
            self.assertIn(row["migration_status"],
                          ("candidate-verified", "kept-dev-only", "not-a-candidate-suite",
                           "manual", "declared-candidate-unverified"))
            if row["migration_status"] == "candidate-verified":
                self.assertEqual(row["can_run_installed"], "verified")
                self.assertIsNone(row["not_migratable_reason"])
            if row["migration_status"] == "kept-dev-only":
                self.assertTrue(row["not_migratable_reason"], f"{name} 缺少不可迁移理由")
                self.assertIn(row["can_run_installed"], ("failed", "not-applicable"))
                if row["can_run_installed"] == "failed":
                    self.assertTrue(row["not_migratable_reason"].startswith("candidate run failed"))
        self.assertEqual(len(self.result["rows"]["units"]), 65)

    def test_set_identity_is_checked_not_only_counts(self):
        differences = self.result["differences"]
        self.assertIsNotNone(differences)
        self.assertFalse(differences["changed"],
                         "当前集合/元数据与 coverage-baseline.json 不一致（新增/删除/改名需逐项登记）："
                         + json.dumps(differences, ensure_ascii=False))

    def test_metadata_declaration_is_preserved_verbatim(self):
        units = {row["kind"]: 0 for row in self.result["rows"]["units"].values()}
        for row in self.result["rows"]["units"].values():
            units[row["kind"]] += 1
        self.assertEqual(units["flow"], 4)
        # 每个 flow 都按候选资格显式声明：代表链保留，未取证的显式 false。
        flows = {name: row for name, row in self.result["rows"]["units"].items()
                 if row["kind"] == "flow"}
        self.assertEqual({name for name, row in flows.items()
                          if row["candidate_clean"] == "true"},
                         {"f0", "p5_spec", "p5_v2v3", "p5_v5"})
        explicit_false = [row for row in self.result["rows"]["units"].values()
                          if row["candidate_clean"] == "false"]
        # r72（dev-only）+ manual 2；r90/p5_v1 已按候选实跑提升（2026-11-23）
        self.assertEqual(len(explicit_false), 3)
        self.assertEqual(self.result["rows"]["units"]["r72_tests"]["migration_status"],
                         "kept-dev-only")
        # r90 的旧代次断言随“撤单写者互斥”改写：候选审计待发行批次重跑
        self.assertEqual(self.result["rows"]["units"]["r90_tests"]["migration_status"],
                         "declared-candidate-unverified")
        # 2026-12-04 多对象改动改了 p5_v1 的绑定用例字节：候选审计待发行批次重跑，
        # 按 declared-candidate-unverified 登记（同 DECLARED_UNVERIFIED 的口径）。
        self.assertEqual(self.result["rows"]["units"]["p5_v1"]["migration_status"],
                         "declared-candidate-unverified")
        r72 = self.result["rows"]["units"]["r72_tests"]
        self.assertIn("candidate audit status=ok", r72["not_migratable_reason"],
                      "dev-only 的实际来源证据必须可追溯")
        self.assertIn("源码安装器", r72["technical_note"] or "")

    def test_candidate_eligible_repro_cases_have_targets_in_the_release_lib(self):
        # 候选合格用例的断言对象必须是安装产物（wf-release/lib），不能是作者 payload。
        release_lib = REPO / "docs" / "workflows" / "wf-release" / "wf-release" / "lib"
        self.assertTrue((release_lib / "wflib").is_dir())
        groups = json.loads((REPRO / "groups.json").read_text())
        for name in CANDIDATE_CLEAN:
            meta = (groups.get("cases") or {}).get(name) or {}
            self.assertEqual(meta.get("assertion_target"), "installed", name)
            self.assertEqual(meta.get("stage_role"), "scaffold", name)


class CandidateAuditTest(unittest.TestCase):
    def setUp(self):
        self.result = coverage.coverage()
        self.audit = json.loads((FULL / "candidate-audit.json").read_text())

    def test_audit_covers_every_plannable_unit_and_matches_script_bytes(self):
        plannable = {name for name, row in self.result["rows"]["units"].items()
                     if row["kind"] in ("suite", "candidate", "flow", "extra")}
        self.assertEqual(set(self.audit["units"]), plannable,
                         "审计必须覆盖全部可计划单元（含 dev-only 的实际来源证据）")
        eligible = {name for name, row in self.result["rows"]["units"].items()
                    if row["candidate_clean"] == "true"}
        identity = self.audit["identity"]
        for name in sorted(eligible):
            if name in DECLARED_UNVERIFIED:
                continue           # 见 DECLARED_UNVERIFIED：待发行批次重跑审计
            record = self.audit["units"][name]
            self.assertEqual(record["script_sha256"],
                             self.result["rows"]["units"][name]["script_sha256"],
                             f"{name}: candidate audit 与当前脚本字节不一致")
            self.assertEqual(record["status"], "ok", f"{name}: 合格单元审计必须为 ok")
            self.assertEqual(record["installation"]["source_commit"],
                             identity["candidate_commit"],
                             f"{name}: 合格单元必须由本候选实际安装")
            self.assertEqual(record["installation"]["version"], identity["version"])

    def test_every_suite_is_verified_or_has_a_concrete_candidate_failure(self):
        for name, row in self.result["rows"]["units"].items():
            if row["kind"] != "suite":
                continue
            if name in DECLARED_UNVERIFIED:
                self.assertEqual(row["migration_status"], "declared-candidate-unverified", name)
                continue
            self.assertIn(row["migration_status"], ("candidate-verified", "kept-dev-only"), name)
            if row["migration_status"] == "kept-dev-only":
                self.assertTrue(row["not_migratable_reason"].startswith("candidate run failed"))
                self.assertTrue(row["installed_assertion"].startswith("none in candidate mode"))

    def test_failed_suites_have_concrete_assertion_evidence(self):
        """审计里状态为 bad 的单元，其失败断言必须被逐条登记且能在覆盖行里追溯。

        r90/p5_v1 曾以具体失败断言留在 dev-only；2026-11-23 修掉来源判定后经候选实跑通过，
        因此本断言改为**按实际状态**过滤（没有 bad 单元时自然成立，不写死名单）。
        """
        bad = {name: record for name, record in (self.audit.get("units") or {}).items()
               if record.get("status") == "bad"}
        for name, record in bad.items():
            self.assertTrue(record["failures"], f"{name} 的 audit 必须有具体失败断言")
            row = self.result["rows"]["units"][name]
            self.assertIn(record["failures"][0], row["not_migratable_reason"])
        # 运行器假树断言迁出后，R67 只剩产品侧断言并已通过候选实跑。
        r67 = self.result["rows"]["units"]["r67_tests"]
        self.assertEqual(r67["migration_status"], "declared-candidate-unverified")

    def test_audit_version_and_tree_match_the_frozen_release(self):
        import wf_release_common as common
        release_root = REPO / "docs" / "workflows" / "wf-release"
        release = json.loads((release_root / "wf-release.json").read_text())
        identity = self.audit["identity"]
        if identity["version"] != release["version"]:
            self.skipTest(f"candidate audit is frozen for {identity['version']}; "
                          f"release is now {release['version']} and needs a new candidate run")
        self.assertEqual(identity["version"], release["version"])
        self.assertEqual(identity["candidate_tree_digest"], common.tree_digest(str(release_root)))
        self.assertEqual(identity["source_tree_digest"], common.tree_digest(str(release_root)))
        self.assertEqual(identity["candidate_commit"], self.audit["units"]["cp1_tests"]
                         ["installation"]["source_commit"])
        self.assertEqual(self.audit["units"]["cp1_tests"]["installation"]["version"],
                         release["version"])


class LibraryResolverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-library-source-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.fixture = self.root / "fixture"
        self.fixture.mkdir()

    def _install_lib(self):
        lib = self.fixture / ".wf" / "lib" / "wflib"
        lib.mkdir(parents=True)
        (lib / "__init__.py").write_text("")
        return lib.parent

    def test_installed_library_wins_in_both_deployments(self):
        lib = self._install_lib()
        for deploy in ("dev", "candidate"):
            with self.subTest(deploy=deploy):
                self.assertEqual(library_source.resolve(str(self.fixture), deploy, {}),
                                 (str(lib), "installed"))

    def test_candidate_never_falls_back_to_the_author_payload(self):
        with self.assertRaises(library_source.SourceError):
            library_source.resolve(str(self.fixture), "candidate", {})
        self.assertFalse(library_source.candidate_available(str(self.fixture), {}))

    def test_declared_input_is_used_and_missing_is_attributed(self):
        declared = self.root / "declared"
        (declared / "wflib").mkdir(parents=True)
        self.assertEqual(library_source.resolve(str(self.fixture), "candidate",
                                                 {"WF_TEST_LIB": str(declared)}),
                         (str(declared), "declared"))
        with self.assertRaises(library_source.SourceError):
            library_source.resolve(None, "candidate", {"WF_TEST_LIB": str(self.root / "nope")})

    def test_dev_falls_back_to_the_payload_with_an_explicit_label(self):
        path, label = library_source.resolve(str(self.fixture), "dev", {})
        self.assertEqual(label, "source")
        self.assertTrue(path.endswith("payload/lib"))


if __name__ == "__main__":
    unittest.main()
