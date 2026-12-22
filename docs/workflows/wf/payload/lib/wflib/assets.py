"""assets.py — 清单读取、rules_digest / judgment_digest 与三方比较入口（机制稿 §10.2、§10.4）。"""

from __future__ import annotations

import os

from . import records
from .paths import join

MANIFEST_REL = ".wf/install/release-manifest.json"
INSTALLATION_REL = ".wf/install/installation.json"
RECOVERY_REL = ".wf/install/recovery.md"


class AssetError(Exception):
    def __init__(self, message, code="WF_ASSET_DECISION"):
        super().__init__(message)
        self.code = code


def path_of(root, rel):
    return join(root, rel)


def load_installation(root):
    return records.load_json(path_of(root, INSTALLATION_REL), None)


def load_installed_manifest(root):
    """运行期清单的唯一读取入口；一致性不符按 WF_ASSET_DECISION 上报。"""
    manifest = records.load_json(path_of(root, MANIFEST_REL), None)
    if manifest is None:
        raise AssetError("installed manifest missing: .wf/install/release-manifest.json")
    installation = load_installation(root)
    if not isinstance(installation, dict):
        raise AssetError("installation record missing")
    expected = installation.get("manifest_digest")
    actual = records.file_digest(path_of(root, MANIFEST_REL))
    if expected != actual:
        raise AssetError(
            f"manifest_digest mismatch (recorded {expected}, actual {actual})",
        )
    return manifest


def _compat_without_rule_digests(compatibility: dict) -> dict:
    return {key: value for key, value in (compatibility or {}).items()
            if key not in ("rules_digest", "judgment_digest")}


def _compat_without_rules(compatibility: dict) -> dict:
    """rules_digest 输入排除自身；judgment_digest 是它的组成输入，保留。"""
    return {key: value for key, value in (compatibility or {}).items() if key != "rules_digest"}


def judgment_asset(asset) -> bool:
    """资产是否属于判定面（B-rule-1，2026-12-21 产品裁决）。

    新清单逐资产显式登记 `judgment`；旧清单缺该键时按 kind 保守回退：
    `workflow`/`skill` 是指导性文档，其余非 `release_only` 资产默认进入判定面。
    """
    if not isinstance(asset, dict):
        return False
    if isinstance(asset.get("judgment"), bool):
        return asset["judgment"]
    if asset.get("target_class") == "release_only":
        return False
    return asset.get("kind") not in ("workflow", "skill")


def compute_judgment_digest(manifest: dict) -> str:
    """判定面规则摘要：只覆盖实际影响 Check/门禁判定的机器资产与清单规则数据。

    `rules_digest` 仍是整个发行包的完整性身份（含 workflow/skill 文档字节）；
    本摘要供运行期 effective_rule_version 与规则类回执匹配，避免指导文档错字
    触发旧 Check/回执失效。输入排除两个摘要自身，避免自指。
    """
    raw_assets = manifest.get("assets") or []
    if any(not isinstance(entry, dict) for entry in raw_assets):
        raise ValueError("asset entry is not an object")
    assets = sorted(
        [entry for entry in raw_assets if judgment_asset(entry)],
        key=lambda entry: (
            entry.get("source_path", "").encode("utf-8"),
            entry.get("target_class", "").encode("utf-8"),
            (entry.get("target_relative") or "").encode("utf-8"),
        ),
    )
    steps = sorted(manifest.get("required_steps") or [], key=lambda entry: entry.get("id", "").encode("utf-8"))
    payload = {
        "schema_version": manifest.get("schema_version"),
        "compatibility_without_rule_digests": _compat_without_rule_digests(manifest.get("compatibility")),
        "assets": assets,
        "required_steps": steps,
        "template_markers": manifest.get("template_markers"),
        "gitignore_managed": manifest.get("gitignore_managed"),
    }
    return records.H("wf-judgment-rules-v1", payload)


def compute_rules_digest(manifest: dict) -> str:
    raw_assets = manifest.get("assets") or []
    if any(not isinstance(entry, dict) for entry in raw_assets):
        raise ValueError("asset entry is not an object")
    assets = sorted(
        raw_assets,
        key=lambda entry: (
            entry.get("source_path", "").encode("utf-8"),
            entry.get("target_class", "").encode("utf-8"),
            (entry.get("target_relative") or "").encode("utf-8"),
        ),
    )
    steps = sorted(manifest.get("required_steps") or [], key=lambda entry: entry.get("id", "").encode("utf-8"))
    payload = {
        "schema_version": manifest.get("schema_version"),
        "compatibility_without_rules_digest": _compat_without_rules(manifest.get("compatibility")),
        "assets": assets,
        "required_steps": steps,
        "template_markers": manifest.get("template_markers"),
        "gitignore_managed": manifest.get("gitignore_managed"),
    }
    return records.H("wf-rules-v1", payload)


def installed_asset_entries(manifest: dict, installation: dict, root: str) -> list:
    """按安装登记与清单计算 installed_assets（§1.1 的排序与去重）。"""
    roots = (installation or {}).get("roots") or []
    resolved = [(item, item if os.path.isabs(item) else join(root, item)) for item in roots]
    entries = []
    for asset in manifest.get("assets") or []:
        target_class = asset.get("target_class")
        if target_class == "release_only":
            continue
        relative = asset.get("target_relative")
        if not relative:
            continue
        if target_class == "project_wf" or not resolved:
            # 项目内资产：只有项目根一份
            bases = [("project", root)]
        else:
            # skill 类资产：**每个**已登记根各算一项，任一副本改动都要反映到指纹上
            bases = list(resolved)
        for root_ref, base in bases:
            target = os.path.join(str(base), *relative.split("/"))
            exists = os.path.exists(target)
            entries.append(
                {
                    "root_ref": root_ref,
                    "target_relative": relative,
                    "kind": asset.get("kind"),
                    "executable": bool(asset.get("executable")),
                    "judgment": judgment_asset(asset),
                    "exists": exists,
                    "digest": records.file_digest(target) if exists else None,
                }
            )
    entries.sort(key=lambda entry: (entry["root_ref"].encode("utf-8"), entry["target_relative"].encode("utf-8")))
    deduped = []
    seen = set()
    for entry in entries:
        key = (entry["root_ref"], entry["target_relative"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(entry)
    return deduped


def effective_rule_version(manifest: dict, installed_entries) -> str:
    judgment_digest = ((manifest.get("compatibility") or {}).get("judgment_digest")
                       or compute_judgment_digest(manifest))
    by_target = {}
    for asset in manifest.get("assets") or []:
        if isinstance(asset, dict) and asset.get("target_relative"):
            by_target[(asset.get("target_relative"), asset.get("kind"))] = judgment_asset(asset)
    surface = []
    for entry in installed_entries or []:
        if not isinstance(entry, dict):
            continue
        if "judgment" in entry:
            included = bool(entry.get("judgment"))
        else:
            included = by_target.get((entry.get("target_relative"), entry.get("kind")), True)
        if not included:
            continue
        surface.append({key: value for key, value in entry.items() if key != "judgment"})
    surface.sort(key=lambda entry: (
        str(entry.get("root_ref") or "").encode("utf-8"),
        str(entry.get("target_relative") or "").encode("utf-8")))
    return records.H("wf-effective-rules-v2", {
        "judgment_digest": judgment_digest, "installed_assets": surface})


def required_steps(manifest: dict) -> list:
    return list(manifest.get("required_steps") or [])
