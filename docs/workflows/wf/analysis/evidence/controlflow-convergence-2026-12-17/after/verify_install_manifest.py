#!/usr/bin/env python3
"""冻结候选的完整安装目录摘要清单：部署到隔离项目并逐项核对源文件摘要。"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[7]
WF = REPO / "docs" / "workflows" / "wf"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def main():
    with tempfile.TemporaryDirectory(prefix="wf-install-manifest-") as tmp:
        root = Path(tmp) / "project"
        root.mkdir()
        done = subprocess.run(
            [sys.executable, str(REPO / "scripts" / "wf-dev-deploy.py"),
             "--target", str(root), "--confirm"],
            capture_output=True, text=True, cwd=str(REPO))
        if done.returncode != 0:
            raise SystemExit(f"deploy failed: {done.stdout[-1000:]}\n{done.stderr[-1000:]}")
        installation = json.loads((root / ".wf" / "install" / "installation.json").read_text(encoding="utf-8"))
        assets = installation.get("assets") or []
        entries = []
        problems = []
        for asset in assets:
            target = asset.get("target")
            root_ref = asset.get("root_ref") or "project"
            installed = root / target if root_ref == "project" else root / root_ref / target
            source = WF / str(asset.get("source_path") or "")
            actual = sha256(installed) if installed.is_file() else None
            source_digest = sha256(source) if source.is_file() else None
            expected = asset.get("digest")
            ok_installed = actual is not None and actual == expected
            ok_source = source_digest is not None and actual == source_digest
            entry = {
                "target": target,
                "root_ref": root_ref,
                "installed_relative": os.path.relpath(installed, root).replace(os.sep, "/"),
                "installed_digest": actual,
                "expected_digest": expected,
                "source_path": asset.get("source_path"),
                "source_digest": source_digest,
                "matches_manifest": ok_installed,
                "matches_source": ok_source,
            }
            entries.append(entry)
            if not (ok_installed and ok_source):
                problems.append(entry)
        # 完整安装目录清单（排除 .git），并标出是否属于安装资产
        asset_paths = {item["installed_relative"] for item in entries}
        all_files = []
        for base, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d != ".git"]
            for name in sorted(names):
                full = Path(base) / name
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                all_files.append({
                    "path": rel,
                    "digest": sha256(full),
                    "installed_asset": rel in asset_paths,
                })
        all_files.sort(key=lambda item: item["path"])
        report = {
            "candidate": "controlflow-convergence-2026-12-17-v2",
            "deploy": "scripts/wf-dev-deploy.py --target <isolated> --confirm",
            "asset_count": len(entries),
            "all_file_count": len(all_files),
            "assets": entries,
            "all_files": all_files,
            "problems": problems,
            "result": "OK" if not problems else "FAIL",
        }
        out = Path(__file__).with_name("install-manifest.json")
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"INSTALL-MANIFEST: assets={len(entries)} files={len(all_files)} problems={len(problems)} result={report['result']}")
        if problems:
            for item in problems[:10]:
                print("PROBLEM", item)
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
