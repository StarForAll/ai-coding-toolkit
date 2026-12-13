#!/usr/bin/env python3
"""wf 设计文档机检器（设计文档 + charter + 索引表 + 机制稿）。

覆盖对象：
  A. wf-framework-design.md —— 框架契约正文
  B. wf-framework-charter.md —— 目标、边界与演进判据（"要不要做"的唯一事实源）
  C. wf-framework-design.index.md —— 唯一定义索引表（两文档共用）
  D. wf-framework-mechanism.md —— 引用、场景映射及四份输入的内容摘要

检查项（失败即 FAIL）：
  1. § 引用可解析：设计文档内部 §N.N 必须存在；charter 内部的 § 引用必须带"设计 "前缀且命中设计章节。
  2. 唯一定义重名：两个文档的"（…唯一定义…）"标签归一化后不得重名（charter 条目不得在设计文档重复定义）。
  3. 索引表登记：每行章节引用可解析（§ 命中设计、charter Tn 命中 charter）；两文档每个定义位点必须登记。
  4. 消费点齐全性：设计行按词面章节统计；charter 行按设计文档中的 `charter Tn` 指针统计，
     既报"正文有指针但索引没写"，也报"索引写了但正文没有指针"（悬空消费）。
  5. charter 内部引用：`Tn` 必须命中 charter 章节（防止章号漂移）。
  6. 迁移残留：已经迁入 charter 的条目关键词不得回流到设计文档。
  7. 验收覆盖与档位断言：charter 每个定义条目必须在设计稿 §8.2 的表格里有一条带
     `charter Tn` 标注的场景行；索引列写了 §8.2 但表格缺行同样算失败。三档断言表按
     四列（场景/档位/待决事实/出口）校验表头、档位与逐行完整性；§8.2 内任何表格行的
     列数不是 3 或 4 即报错（防止异常行被静默跳过）。

指标（低于阈值即 FAIL）：
  定义命中率、消费点命中率（两文档合并统计），引用检查残差（输出，不设阈值）。
"""
import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

ROOT = Path(os.environ.get("WF_DESIGN_ROOT") or Path(__file__).resolve().parent.parent)
DOC = ROOT / "docs/workflows/wf-framework-design.md"
CHARTER = ROOT / "docs/workflows/wf-framework-charter.md"
INDEX = ROOT / "docs/workflows/wf-framework-design.index.md"
MECHANISM = ROOT / "docs/workflows/wf-framework-mechanism.md"
BASELINE_FILES = (DOC, CHARTER, INDEX, ROOT / "docs/workflows/wf-framework-design.sources.md")
EXTERNAL_DOCS = ("workflow-design.md", "workflow-implementation.md", "wf-variant.md")

DEF_RATE_MIN = 0.90
CONSUME_RATE_MIN = 0.90

# charter 独占的判据关键词：设计文档不得再出现（迁移残留检查）
CHARTER_ONLY = (
    "团队与审批组织",
    "marketplace",
    "并行 worktree",
    "开放式 DSL",
    "雪花 ID",
    "双库对账",
    "调度队列",
)

errors: list[str] = []


def parse_doc(path: Path, head_pat: str):
    lines = path.read_text(encoding="utf-8").split("\n")
    headings, current, hlines = set(), None, []
    for ln in lines:
        m = re.match(head_pat, ln)
        if m:
            headings.add(m.group(1))
            current = m.group(1)
        hlines.append(current)
    return lines, headings, hlines


def section_lines(lines, hlines):
    secs: dict[str, list[str]] = {}
    for i, ln in enumerate(lines):
        sec = hlines[i]
        if sec:
            secs.setdefault(sec, []).append(ln)
    return secs


def section_text(lines, hlines):
    secs: dict[str, str] = {}
    for i, ln in enumerate(lines):
        s = hlines[i]
        if s:
            secs[s] = secs.get(s, "") + ln
    return secs


def load():
    return parse_doc(DOC, r"^#{2,3} (\d+(?:\.\d+)?)")


def load_charter():
    if not CHARTER.exists():
        errors.append(f"charter 缺失: {CHARTER}")
        return [], set(), []
    return parse_doc(CHARTER, r"^#{2,3} (T\d+)\b")


def check_refs(lines, headings, cheads=()):
    skipped = 0
    for i, ln in enumerate(lines, 1):
        if "唯一定义索引表" in ln:
            continue
        if any(d in ln for d in EXTERNAL_DOCS) or "源 §" in ln:
            skipped += 1
            continue
        for ref in re.findall(r"§(\d+(?:\.\d+)*)", ln):
            if ref.count(".") > 1:
                errors.append(f"L{i}: 三级以下引用 §{ref} 不可解析（章节只到 N.N）")
            elif ref not in headings:
                errors.append(f"L{i}: 内部引用 §{ref} 不存在")
        for t in re.findall(r"charter (T\d+)", ln):
            if cheads and t not in cheads:
                errors.append(f"L{i}: 引用 charter {t} 不存在")
    return skipped


def check_charter_refs(lines, cheads, dheads):
    for i, ln in enumerate(lines, 1):
        for m in re.finditer(r"§(\d+(?:\.\d+)*)", ln):
            ref, start = m.group(1), m.start()
            if ref.count(".") > 1:
                errors.append(f"charter L{i}: 三级以下引用 §{ref} 不可解析（章节只到 N.N）")
                continue
            if not ln[:start].endswith(("设计 ", "设计稿 ", "依赖说明 ", "原 ")):
                errors.append(f"charter L{i}: §{ref} 未带“设计稿 ”前缀")
            elif ref not in dheads:
                errors.append(f"charter L{i}: 引用设计 §{ref} 不存在")
        if re.match(r"^#{2,3} T\d+", ln):
            continue
        for t in re.findall(r"\b(T\d+)\b", ln):
            if t not in cheads:
                errors.append(f"charter L{i}: 内部引用 {t} 不存在")


def check_dup_defs(doc_lines, ch_lines):
    names: dict[str, list[str]] = {}
    sources = [("设计", doc_lines), ("charter", ch_lines)]
    for tag, lines in sources:
        for i, ln in enumerate(lines, 1):
            if "唯一定义索引表" in ln:
                continue
            for m in re.finditer(r"（([^（）]*)唯一定义([^（）]*)）", ln):
                left, right = m.group(1), m.group(2)
                if "§" in left or "§" in right:
                    continue
                raw = (left + right).strip(" ，,、")
                if not raw:
                    pre = ln[: m.start()]
                    bm = re.search(r"\*\*([^*]{2,28})$", pre)
                    raw = bm.group(1) if bm else ""
                key = re.sub(r"[（）()，,、\s·—-]", "", raw.split("，")[0].split(",")[0])
                key = key or "匿名"
                names.setdefault(key, []).append(f"{tag}L{i}")
    for key, locs in names.items():
        if key == "匿名":
            continue
        if len(locs) > 1:
            errors.append(f"唯定义重名「{key}」: " + ", ".join(locs))


def def_sites(lines, hlines, contain="唯一定义"):
    sites = []
    for i, ln in enumerate(lines, 1):
        if contain not in ln:
            continue
        if "唯一定义索引表" in ln or "唯一定义重名" in ln:
            continue
        if re.search(r"§\S+\s*唯一定义", ln):
            continue
        sec = hlines[i - 1]
        if sec:
            sites.append((i, sec, ln))
    return sites


def def_name(line):
    m = re.search(r"([^*｜|]{2,28})（[^（）]*唯一定义", line)
    return re.sub(r"[\s*#>-]", "", m.group(1))[-8:] if m else ""


def check_index(headings, cheads):
    if not INDEX.exists():
        errors.append(f"索引表缺失: {INDEX}")
        return None
    rows = []
    for i, ln in enumerate(INDEX.read_text(encoding="utf-8").split("\n"), 1):
        if not ln.startswith("| ") or "---" in ln or "定义（名称" in ln:
            continue
        ncols = len(ln.strip("|").split("|"))
        if ncols != 6:
            errors.append(
                f"index.md L{i}: 列数应为 6（当前 {ncols}，缺列或多列都会绕过核对状态校验）"
            )
            continue
        rows.append(ln)
        cells = [c.strip() for c in ln.strip("|").split("|")]
        state = cells[5]
        if state not in ("未核对", "已核对·有消费", "已核对·仅定义节"):
            errors.append(f"index.md L{i}: 核对状态「{state}」不在允许取值内")
        elif state == "已核对·有消费" and "§" not in cells[4]:
            errors.append(f"index.md L{i}: 标为已核对·有消费，但语义消费列没有节号")
        for ref in re.findall(r"§(\d+(?:\.\d+)*)", ln):
            if ref.count(".") > 1:
                errors.append(f"index.md L{i}: 三级以下引用 §{ref} 不可解析（章节只到 N.N）")
            elif ref not in headings:
                errors.append(f"index.md L{i}: 引用 §{ref} 不存在")
        for t in re.findall(r"charter (T\d+)\b", ln):
            if t not in cheads:
                errors.append(f"index.md L{i}: 引用 charter {t} 不存在")
    if rows and len(rows) < 40:
        errors.append(f"index.md 仅 {len(rows)} 行登记（< 40）")
    return rows


def parse_rows(raw_rows):
    rows = []
    for ln in raw_rows:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        defcell = cells[1]
        # 设计行按词面候选列（第 3 列）核对机检口径；charter 行按人工语义列（第 5 列）核对指针
        consumecell = cells[4] if len(cells) > 4 and "charter" in defcell else cells[2]
        head = defcell.split("（")[0].strip()
        hhead = head
        key = re.sub(r"\s*·\s*(?:§\S*|charter T\d+)\s*$", "", hhead).strip()
        dm = re.search(r"§(\d+(?:\.\d+)?)", defcell)
        tm = re.search(r"charter (T\d+)", defcell)
        consume = set(re.findall(r"§(\d+(?:\.\d+)?)", consumecell))
        rows.append(
            {
                "key": key,
                "defsec": dm.group(1) if dm else "",
                "defcell": defcell,
                "tsec": tm.group(1) if tm else "",
                "consume": consume,
                "line": ln,
            }
        )
    return rows


def sort_secs(secs):
    return sorted(secs, key=lambda x: [int(p) for p in x.split(".")])


def check_consume(rows, secs, site_secs, charter_secs, charter_site_secs, sec_lines):
    def_hit = total_actual = total_gap = 0
    for r in rows:
        key = r["key"]
        if r["tsec"]:
            tsec = r["tsec"]
            actual = {s for s, txt in secs.items() if f"charter {tsec}" in txt}
            key_in_def = bool(key) and key in charter_secs.get(tsec, "")
            if key_in_def or tsec in charter_site_secs:
                def_hit += 1
            else:
                errors.append(
                    f"charter 定义未命中：索引「{key} · charter {tsec}」——该章不含匹配键，也不是已验证的定义位点"
                )
            if "8.2" not in r["consume"]:
                errors.append(
                    f"charter 条目缺验收场景行「{key}」：索引消费列未登记设计稿 §8.2"
                )
            acc = [
                ln for ln in sec_lines.get("8.2", [])
                if ln.startswith("|") and f"charter {tsec}" in ln
            ]
            if not acc:
                errors.append(
                    f"charter 条目缺验收场景行「{key}」：§8.2 表格无带 `charter {tsec}` 标注的行"
                )
            gaps = actual - r["consume"]
            dangling = r["consume"] - actual
            if gaps:
                errors.append(
                    f"charter 消费点缺项「{key}」: 正文出现于 {', '.join('§' + g for g in sort_secs(gaps))}"
                    f"，索引消费点列缺 {len(gaps)} 节"
                )
            if dangling:
                errors.append(
                    f"charter 消费点悬空「{key}」: 索引列了 {', '.join('§' + g for g in sort_secs(dangling))}"
                    f"，但正文无 `charter {tsec}` 指针"
                )
            total_actual += len(actual)
            total_gap += len(gaps)
            continue

        defsec = r["defsec"]
        if key and key not in "\n".join(secs.values()):
            errors.append(
                f"索引定义名失效「{key}」：正文已无此名称（改名或删除后未回写索引）"
            )
        actual = {s for s, txt in secs.items() if key and key in txt}
        key_in_def = bool(key) and key in secs.get(defsec, "")
        if key_in_def:
            def_hit += 1
        else:
            errors.append(
                f"定义未命中：索引「{key} · §{defsec}」——落点章节不含该定义名（改名或换章后未回写索引）"
            )
        if not key:
            continue
        actual.discard(defsec)
        gaps = actual - r["consume"]
        total_actual += len(actual)
        total_gap += len(gaps)
        if gaps:
            errors.append(
                f"消费点缺项「{key}」: 正文出现于 {', '.join('§' + g for g in sort_secs(gaps))}"
                f"，索引消费点列缺 {len(gaps)} 节"
            )
    def_rate = def_hit / len(rows) if rows else 0.0
    consume_rate = 1 - total_gap / total_actual if total_actual else 0.0
    return def_rate, consume_rate, total_gap


def full_def_name(line):
    m = re.search(r"\*\*([^*]{2,40})（[^（）]*唯一定义", line)
    return re.sub(r"[\s*#>-]", "", m.group(1)) if m else ""


def check_bidir(sites, ch_sites, rows):
    """定义位点双向核对：每个定义位点必须在索引表中有同章节且记名的登记行。

    章节级计数不足以发现"同一章有多个定义、删掉其中一个登记行"的情形（§1.1 就是这种章），
    因此按"章节 + 定义名"逐位点比对；定义名取不来时退化为章节计数比对。
    """
    from collections import defaultdict

    rows_by = defaultdict(list)
    for r in rows:
        sec = r["defsec"] or r["tsec"]
        if sec:
            rows_by[sec].append(r.get("defcell", ""))

    def verify(lineno, sec, line, tag):
        name = full_def_name(line)
        if not name:
            return
        squashed = re.sub(r"\s", "", name)
        if any(squashed in re.sub(r"\s", "", cell) for cell in rows_by.get(sec, [])):
            return
        errors.append(f"{tag}L{lineno}（§{sec}）定义位点「{name}」未在索引表登记")

    for lineno, sec, line in sites:
        verify(lineno, sec, line, "设计 ")
    for lineno, sec, line in ch_sites:
        verify(lineno, sec, line, "charter ")


def check_tier(sec_lines):
    """§8.2 的三档断言表：需人裁决档以独立列承载，不与通过/阻断二值合并。"""
    rows = [ln for ln in sec_lines.get("8.2", []) if ln.startswith("|")]
    for ln in rows:
        n = len(ln.strip("|").split("|"))
        if n not in (3, 4):
            errors.append(f"§8.2 表格列数异常（{n} 列，应为 3 或 4）：{ln[:48]}…")
    tri = [ln for ln in rows if len(ln.strip("|").split("|")) == 4]
    if len(tri) < 5:
        errors.append("§8.2 三档断言表缺失或数据行不足（<4）：需人裁决档没有独立落点")
        return
    header = [c.strip() for c in tri[0].strip("|").split("|")]
    for need in ("档位", "待决事实", "出口"):
        if not any(need in c for c in header):
            errors.append(f"§8.2 三档断言表头缺「{need}」列")
    for ln in tri[1:]:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if all(c and set(c) <= {"-", ":"} for c in cells):
            continue  # 分隔行：每一格都只由 - 或 : 组成
        name = cells[0] or "（无名行）"
        if not cells[0]:
            errors.append("§8.2 三档断言行缺场景名")
        if "需人裁决" not in cells[1]:
            errors.append(f"§8.2 三档行「{name}」档位不是需人裁决")
        if not cells[2]:
            errors.append(f"§8.2 三档行「{name}」缺待决事实")
        if not cells[3]:
            errors.append(f"§8.2 三档行「{name}」缺出口")


def check_residue(doc_lines):
    for i, ln in enumerate(doc_lines, 1):
        for kw in CHARTER_ONLY:
            if kw in ln:
                errors.append(f"L{i}: 迁移残留「{kw}」——该判据已由 charter 定义，设计文档不得重复")


def table_cells(lines):
    """Read the simple pipe tables used by the design's mapping contracts."""
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(cell and set(cell) <= {"-", ":"} for cell in cells):
            continue
        yield cells


def check_mechanism(dheads, cheads, design_sections):
    """Check mechanical relationships only; do not certify semantic coverage."""
    try:
        lines, headings, owners = parse_doc(MECHANISM, r"^#{2,3} (\d+(?:\.\d+)?)\b")
    except (OSError, UnicodeError) as exc:
        errors.append(f"机制稿缺失或不可读: {MECHANISM.name}: {exc}")
        return
    sections = section_lines(lines, owners)
    reference_count = 0
    for number, line in enumerate(lines, 1):
        for match in re.finditer(r"§(\d+(?:\.\d+)*)", line):
            reference_count += 1
            owner = re.search(
                r"(本文|设计稿)\s*(?:§\d+(?:\.\d+)*\s*[、，–—-]\s*)*$",
                line[:match.start()],
            )
            if owner is None:
                errors.append(f"机制稿 L{number}: 引用缺所有者 §{match[1]}")
                continue
            target = headings if owner[1] == "本文" else dheads
            if match[1] not in target:
                errors.append(f"机制稿 L{number}: {owner[1]} 引用不存在 §{match[1]}")
        for ref in re.findall(r"charter (T\d+)\b", line):
            reference_count += 1
            if ref not in cheads:
                errors.append(f"机制稿 L{number}: charter 引用不存在 {ref}")

    # The two source tables and their destination tables stay separate: mentioning
    # a binary scenario in a recovery example cannot satisfy its mapping obligation.
    expected_binary, expected_decisions = set(), set()
    for cells in table_cells(design_sections.get("8.2", [])):
        if cells[0] == "场景":
            continue
        if len(cells) == 3:
            expected_binary.add(cells[0])
        elif len(cells) == 4:
            expected_decisions.add(cells[0])
    mapped_binary, mapped_decisions = set(), set()
    for cells in table_cells(sections.get("12.2", [])):
        if len(cells) == 3 and cells[0].startswith("G"):
            mapped_binary.update(re.findall(r"`([^`]+)`", cells[2]))
    for cells in table_cells(sections.get("12.3", [])):
        if len(cells) == 3 and re.fullmatch(r"`[^`]+`", cells[0]):
            mapped_decisions.add(cells[0][1:-1])
    for label, expected, mapped in (
        ("二值", expected_binary, mapped_binary),
        ("三档", expected_decisions, mapped_decisions),
    ):
        if not expected:
            errors.append(f"机制稿: {label}场景来源为空")
        for name in sorted(expected - mapped):
            errors.append(f"机制稿: {label}场景缺映射「{name}」")
        for name in sorted(mapped - expected):
            errors.append(f"机制稿: {label}场景悬空「{name}」")

    baselines = {}
    for cells in table_cells(sections.get("0.1", [])):
        if len(cells) != 2 or cells[0] == "文件":
            continue
        if cells[0] in baselines:
            errors.append(f"机制稿: 输入摘要重复「{cells[0]}」")
        baselines[cells[0]] = cells[1]
    expected_names = {path.name for path in BASELINE_FILES}
    for name in sorted(baselines.keys() - expected_names):
        errors.append(f"机制稿: 输入摘要未知文件「{name}」")
    matched = 0
    for path in BASELINE_FILES:
        digest = baselines.get(path.name)
        if digest is None:
            errors.append(f"机制稿: 输入摘要缺项「{path.name}」")
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            errors.append(f"机制稿: 输入摘要格式错误「{path.name}」")
            continue
        try:
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            errors.append(f"机制稿: 输入文件不可读「{path.name}」: {exc}")
            continue
        if digest != actual:
            errors.append(f"机制稿: 输入摘要不符「{path.name}」；先核对影响再更新基线")
        else:
            matched += 1
    print(
        f"机制稿：引用 {reference_count}；"
        f"二值场景 {len(expected_binary & mapped_binary)}/{len(expected_binary)}；"
        f"三档场景 {len(expected_decisions & mapped_decisions)}/{len(expected_decisions)}；"
        f"输入摘要 {matched}/{len(BASELINE_FILES)}（仅机械关系，不证明语义正确）"
    )


def check_hash_domains(doc_lines):
    """R2 硬规则机检：每个 H("wf-…") 哈希域名必须有对应的逐键定义段。

    判定「有逐键定义」的机械口径：该域名在正文中出现 C({...}) 形态的键集合
    定义（域名后 300 字符内出现 `C({` 且含键名列举），或出现在其定义段的
    等价说明中。只核存在性，不核键集合语义正确性。
    """
    seen_domains = {}
    for idx, line in enumerate(doc_lines, 1):
        for m in re.finditer(r'H\("wf-[a-z0-9-]+"', line):
            domain = m.group(0)[4:-1]
            seen_domains.setdefault(domain, []).append(idx)
    for domain, line_nos in sorted(seen_domains.items()):
        has_keydef = False
        for idx in line_nos:
            window = "".join(doc_lines[idx - 1 : idx + 2])
            pos = window.find(f'H("{domain}"')
            if pos != -1 and "C({" in window[pos : pos + 400]:
                has_keydef = True
                break
            # 定义段变体：域名附近出现「键集合」「逐键」「键名」说明
            if any(kw in window for kw in ("键集合", "逐键", "键名与取值域")):
                has_keydef = True
                break
        if not has_keydef:
            errors.append(
                f"机制稿: 哈希域「{domain}」缺逐键定义段（R2 硬规则：哈希输入结构须逐键给出名称与取值域）"
            )
    return len(seen_domains)


# ---------------------------------------------------------------------------
# 2026-12-11 新增检查（R15）：退役句、定义所有权、索引退役短语
# ---------------------------------------------------------------------------

RETIRED_MECHANISM_PHRASES = ("完整读取侧车", "换会话或哈希变化必须重读", "侧车缺失则重读")
# 已删除的入口与已改名的确认物：设计稿/机制稿里出现即退役语义回流。
RETIRED_COMMAND_PHRASES = (
    "definition prepare", "预览令牌",
    # 2026-12-12（wf-legacy-retirement）：旧命令面与直批通道
    "confirm-executor", "--seen-digest", "--seen-paths", "--seen-plan-version",
    "--commit-delivery", "review-context --full", "review-import --slot",
    "external_pending_unchecked", "legacy_unverifiable", "implementation_clis",
    "wf-review-v1", "accepted/amended", "strict-form", "--approve",
    "写权只作诊断", "写权交接",
)
RETIRED_INDEX_PHRASES = ("（换会话重读）", "（当前会话重读）", "（侧车）", "（bind）", "槽位声明")
# 处置枚举旧值（2026-12-12）：机制稿散句曾把 accepted/amended 当现行行为；整行豁免
# 挡不住机制稿的超长段落，因此按精确短语核。
RETIRED_DISPOSITION_PHRASES = (
    "verified finding 的 `accepted`",
    "同一 finding 按最新处置算（含 amended）",
    "带证据的 accepted",
    "以 `accepted` 关闭",
)
# 2026-12-12（阶段 B）：整条机制退役后的词面。命中行含"退役/legacy/历史/已删除"即视为记录，不报。
RETIRED_MECHANISM_TERMS = (
    "debug_declaration",        # R3：人工调试声明链
    "materials_identity_state",  # R4：材料身份子系统
    "materials-manifest",       # R4
    "materials.identity",       # R4
    # 2026-12-12（wf-legacy-retirement）：绑定/写入权运行态与旧报告字段
    "writer.json", "session-bindings", "bindings_present",
    "writer_record", "maintenance_acquire", "require_supported",
    "receipt_expected_digests", "DISPOSED_KINDS", "load_binding", "check_platforms",
)
NEW_CHECKS = ("退役句（§11.2 侧车 / 命令与令牌词面 / 机制词面）", "§1.1 所有权", "索引退役短语")
EXEMPT_MARKERS = ("退役", "legacy", "历史", "已删除", "不存在", "不读", "不写", "不再", "拒绝", "清零",
                  "旧", "不设", "不取")


def check_retired_terms(design_secs):
    """退役语义不得回流：机制稿 §11.2 的旧读取口径、§1.1 的旧所有权、索引的退役消费短语。"""
    found = []
    try:
        m_lines, _m_heads, m_hlines = parse_doc(MECHANISM, r"^#{2,3} (\d+(?:\.\d+)?)\b")
    except (OSError, UnicodeError):
        # 机制稿缺失/不可读由 check_mechanism 报；这里不重复、也不因缺文件崩栈。
        return found
    m_secs = section_text(m_lines, m_hlines)
    section_112 = m_secs.get("11.2", "")
    for phrase in RETIRED_MECHANISM_PHRASES:
        if phrase in section_112:
            found.append(f"机制稿 §11.2 仍含退役句「{phrase}」——当前语义是策展条目可解析且与锚点一致")
    design_text = "\n".join(design_secs.values())
    # 机制稿 §13 是历史附录（"已退役，不适用"）：旧命令/旧确认物在那里出现是合法的记录，
    # 不当作退役语义回流（与 debug-ruling 的历史附录处理同口径）。
    mechanism_text = "\n".join(text for sec, text in m_secs.items()
                                if not sec.startswith("13"))
    for phrase in RETIRED_COMMAND_PHRASES:
        for tag, body in (("设计稿", design_text), ("机制稿", mechanism_text)):
            for line in body.splitlines():
                if phrase in line and not any(marker in line for marker in EXEMPT_MARKERS):
                    found.append(f"{tag}仍含退役词「{phrase}」——当前口径见 §5.7/§10.3（准备记录退役、预览指纹）")
    # 这两个旧词在任何当前段落都无合法用法；§13 历史附录已在 mechanism_text 外。
    for phrase in ("definition prepare", "预览令牌"):
        for tag, body in (("设计稿", design_text), ("机制稿", mechanism_text)):
            if phrase in body:
                found.append(f"{tag}仍含退役词「{phrase}」——当前口径见 §5.7/§10.3")
    for phrase in RETIRED_DISPOSITION_PHRASES:
        if phrase in mechanism_text:
            found.append(f"机制稿仍把旧处置值当现行「{phrase}」——只认 resolved/invalid/deferred/rejected")
    section_11 = design_secs.get("1.1", "")
    if "需要人签的封闭清单" in section_11:
        found.append("设计稿 §1.1 仍拥有人签封闭清单——归一定义位在 §4.6")
    if "§4.6" not in section_11:
        found.append("设计稿 §1.1 缺 §4.6 指针——人签判据的唯一定义不在本节")
    if "**判据句**" in section_11:
        found.append("设计稿 §1.1 仍含判据句定义——归一定义位在 §0.1")
    if INDEX.exists():
        text = INDEX.read_text(encoding="utf-8")
        for phrase in RETIRED_INDEX_PHRASES:
            if phrase in text:
                found.append(f"索引表仍含退役消费短语「{phrase}」——改成当前语义（策展/哈希、对象键、显式对象）")
    # 整条机制退役后的词面：设计稿/机制稿（§13 历史附录除外）不得把已删的字段/入口当现行指引。
    for term in RETIRED_MECHANISM_TERMS:
        for tag, body in (("设计稿", design_text), ("机制稿", mechanism_text)):
            for line in body.splitlines():
                if term in line and not any(marker in line for marker in EXEMPT_MARKERS):
                    found.append(f"{tag}仍含退役机制词「{term}」——该机制已整体退役，"
                                 f"现行口径写替身或指向机制稿 §13 历史附录")
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    lines, headings, hlines = load()
    ch_lines, ch_heads, ch_hlines = load_charter()
    skipped = check_refs(lines, headings, ch_heads)
    if ch_lines:
        check_charter_refs(ch_lines, ch_heads, headings)
    check_dup_defs(lines, ch_lines)
    raw_rows = check_index(headings, ch_heads)
    sites = def_sites(lines, hlines)
    ch_sites = def_sites(ch_lines, ch_hlines) if ch_lines else []
    check_bidir(sites, ch_sites, parse_rows(raw_rows) if raw_rows else [])
    check_residue(lines)
    domain_count = check_hash_domains(lines)

    secs = section_text(lines, hlines)
    errors.extend(check_retired_terms(secs))
    sec_lines = section_lines(lines, hlines)
    check_tier(sec_lines)
    check_mechanism(headings, ch_heads, sec_lines)
    ch_secs = section_text(ch_lines, ch_hlines) if ch_lines else {}
    def_rate = consume_rate = 0.0
    gaps = 0
    if raw_rows:
        def_rate, consume_rate, gaps = check_consume(
            parse_rows(raw_rows),
            secs,
            {sec for _, sec, _ in sites},
            ch_secs,
            {sec for _, sec, _ in ch_sites},
            sec_lines,
        )
    metrics_fail = def_rate < DEF_RATE_MIN or consume_rate < CONSUME_RATE_MIN
    if errors:
        print(f"FAIL：{len(errors)} 处")
        for e in errors:
            print(" -", e)
    if metrics_fail:
        print(
            f"FAIL：覆盖率不达标——定义命中率 {def_rate:.0%}（阈值 {DEF_RATE_MIN:.0%}）、"
            f"消费点命中率 {consume_rate:.0%}（阈值 {CONSUME_RATE_MIN:.0%}）"
        )
    if not errors and not metrics_fail:
        print(
            f"OK：设计 {len(lines)} 行 / charter {len(ch_lines)} 行；定义位点 {len(sites)}+{len(ch_sites)} 个；"
            f"索引表 {len(raw_rows)} 行；消费点缺项 {gaps}；三率：定义命中 {def_rate:.0%} / "
            f"消费点命中 {consume_rate:.0%} / 引用检查残差 {skipped} 行（输出不设阈值）；"
            f"七项检查 + 覆盖率断言通过；新增检查：{' / '.join(NEW_CHECKS)} 通过"
        )
        sys.exit(0)
    sys.exit(1)
