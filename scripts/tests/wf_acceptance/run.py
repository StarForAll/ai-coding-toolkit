#!/usr/bin/env python3
"""run.py — 公开入口验收运行器。

用法：

    python3 scripts/tests/wf_acceptance/run.py --list
    python3 scripts/tests/wf_acceptance/run.py                 # 跑全部已实现场景
    python3 scripts/tests/wf_acceptance/run.py --only S01,C01
    python3 scripts/tests/wf_acceptance/run.py --deploy release --keep --json

退出码：0 = 全部通过；1 = 有失败；2 = 驱动/环境错误。

本运行器**不进入** `unittest discover` 默认范围：它是独立验收，不是机制单测。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from wf_acceptance import harness, scenarios  # noqa: E402


def select(names):
    if not names:
        return list(scenarios.REGISTRY)
    wanted = [item.strip().upper() for item in names.split(",") if item.strip()]
    known = {scenario.name: scenario for scenario in scenarios.REGISTRY}
    missing = [name for name in wanted if name not in known]
    if missing:
        raise SystemExit(f"未知场景：{', '.join(missing)}（用 --list 查看已实现场景）")
    return [known[name] for name in wanted]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="列出已实现的验收场景")
    parser.add_argument("--only", default=None, help="逗号分隔的场景名（S01,C01）")
    parser.add_argument("--deploy", default="dev",
                        help="运行时来源：dev=当前源码候选；release=当前发行树；"
                             "wf-vX.Y.Z=本地 tag 指定的历史基线")
    parser.add_argument("--keep", action="store_true", help="保留临时项目根（排障用）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON 报告")
    args = parser.parse_args(argv)

    if args.deploy not in ("dev", "release") and not harness.is_historical_tag(args.deploy):
        parser.error(f"--deploy 只接受 dev、release 或 wf-vX.Y.Z，收到 {args.deploy!r}")

    if args.list:
        for scenario in scenarios.REGISTRY:
            print(f"{scenario.name}\t{scenario.title}")
        return 0

    chosen = select(args.only)
    env = harness.Environment(deploy=args.deploy, keep=args.keep)
    report = {"root": env.root, "deploy": args.deploy, "results": []}
    try:
        for scenario in chosen:
            result = harness.run_scenario(scenario, env)
            report["results"].append(result)
            if not args.json:
                mark = {"pass": "PASS", "fail": "FAIL", "error": "ERROR"}[result["status"]]
                print(f"[{mark}] {result['name']} {result['title']}")
                if result["status"] != "pass":
                    print(result["detail"])
    finally:
        env.cleanup()

    failed = [item for item in report["results"] if item["status"] != "pass"]
    report["summary"] = {
        "total": len(report["results"]),
        "pass": len(report["results"]) - len(failed),
        "fail": len(failed),
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"\n合计 {report['summary']['total']} 个场景："
              f"{report['summary']['pass']} 通过 / {report['summary']['fail']} 未通过")
    if failed:
        return 1 if any(item["status"] == "fail" for item in failed) else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
