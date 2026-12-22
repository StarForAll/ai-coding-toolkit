#!/usr/bin/env python3
"""build-wf-release.py — 确定性打包与发行前自检（实现稿 §1.5、§4.4）。

authoring 工具，不进发行清单。产物：`docs/workflows/wf-release/`（清单 + install.py + wf-release/**）。
打包脚本不提交、不建 tag、不推送。
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import wf_release_common as common  # noqa: E402

DEV_VERSION_PLACEHOLDER = "0.0.0-dev"
from wflib import records as wf_records  # noqa: E402

RELEASE_ROOT = os.path.join(common.REPO_ROOT, "docs", "workflows", "wf-release")
PAYLOAD_TREE = os.path.join(RELEASE_ROOT, "wf-release")
CLI_ROOT = os.path.join(common.REPO_ROOT, "docs", "workflows", "wf-cli")
CLI_PYPROJECT = os.path.join(CLI_ROOT, "pyproject.toml")


class BuildError(Exception):
    pass


def release_source_path(source_path: str) -> str:
    if source_path == "payload/install.py":
        return "install.py"
    if source_path.startswith("payload/"):
        return "wf-release/" + source_path[len("payload/"):]
    if source_path.startswith("skills/"):
        return "wf-release/" + source_path
    raise BuildError(f"unmapped source path for release: {source_path}")


def copy_into(destination_root, release_path, absolute_source):
    destination = os.path.join(destination_root, *release_path.split("/"))
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    shutil.copyfile(absolute_source, destination)
    os.chmod(destination, os.stat(absolute_source).st_mode)
    return destination


README_PATH = os.path.join(common.SOURCE_ROOT, "README.md")
TARGET_VERSION = re.compile(r"\|\s*目标版本\s*\|\s*`([0-9]+\.[0-9]+\.[0-9]+)`")


def readme_target_version():
    """README「目标版本」行的版本号；解析不到即失败，不静默跳过。"""
    try:
        with open(README_PATH, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        raise BuildError(f"cannot read wf README: {exc}")
    match = TARGET_VERSION.search(text)
    if not match:
        raise BuildError("wf README has no machine-readable target version row")
    return match.group(1)


def assert_readme_version(version):
    expected = readme_target_version()
    if expected != version:
        raise BuildError(f"README target version {expected} != requested release version {version}")


def assert_version_not_tagged(version):
    """同一版本号只对应一份发行内容：tag 已存在时拒绝重建。"""
    result = subprocess.run(["git", "tag", "--list", f"wf-v{version}"],
                            cwd=str(common.REPO_ROOT), capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise BuildError(f"cannot query git tags: {(result.stderr or '').strip()}")
    if result.stdout.strip():
        raise BuildError(f"tag wf-v{version} already exists; bump the version instead of reusing it")


def _assert_version_consistency(dev_manifest, version):
    """版本只允许一处定义；dev-manifest 写了就必须与发行版本一致（否则 --verify 掩盖分叉）。"""
    declared = (dev_manifest or {}).get("version")
    if declared and declared == DEV_VERSION_PLACEHOLDER and declared != version:
        return      # dev-manifest 只放占位符：版本源唯一在 --version
    if declared and declared != version:
        raise SystemExit(f"version mismatch: dev-manifest={declared} release={version}")


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def preflight():
    """打包前预检（**必须在删除发行树之前**跑）：源树与 dev-manifest 必须一致。

    2026-11-09 两次实测：新增 lib 文件忘登记时，旧实现先 `shutil.rmtree(RELEASE_ROOT)` 再
    检查，于是"校验失败"顺带把已提交的发行树删了（随后只能重建恢复）。检查与破坏的顺序
    不能反。
    """
    dev_manifest = common.load_dev_manifest()
    declared = {entry["source_path"] for entry in dev_manifest.get("assets") or []}
    actual = set(common.source_tree_files())
    unlisted = sorted(actual - declared)
    missing = sorted(declared - actual)
    if unlisted:
        raise BuildError("source tree has unlisted files:\n- " + "\n- ".join(unlisted))
    if missing:
        raise BuildError("dev manifest declares missing files:\n- " + "\n- ".join(missing))
    return dev_manifest


def assert_cli_packaging(version=None):
    """系统级 wf 命令的版本与入口必须由同一发行清单解析（不维护第二版本源）。"""
    import tomllib

    try:
        with open(CLI_PYPROJECT, "rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise BuildError(f"cannot read wf-cli pyproject: {exc}") from exc
    scripts = (data.get("project") or {}).get("scripts") or {}
    if scripts.get("wf") != "wf_cli.main:entry":
        raise BuildError("wf-cli pyproject must expose `wf = wf_cli.main:entry`")
    tool = (data.get("tool") or {}).get("hatch", {}).get("version") or {}
    rel = tool.get("path")
    pattern = tool.get("pattern")
    if not rel or not pattern:
        raise BuildError("wf-cli version must be dynamic from the release manifest")
    manifest = os.path.realpath(os.path.join(CLI_ROOT, rel))
    expected_manifest = os.path.realpath(os.path.join(RELEASE_ROOT, "wf-release.json"))
    if manifest != expected_manifest:
        raise BuildError("wf-cli version path must point at the release manifest")
    if not os.path.isfile(os.path.join(CLI_ROOT, "wf_cli", "main.py")):
        raise BuildError("wf-cli package is missing wf_cli/main.py")
    if not os.path.isfile(os.path.join(CLI_ROOT, "install.py")):
        raise BuildError("wf-cli package is missing the versionless install.py bootstrap")
    if version is None or not os.path.isfile(manifest):
        # 静态检查可在删除旧发行树之前跑；版本匹配在重新生成清单之后核。
        return
    try:
        with open(manifest, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        raise BuildError(f"cannot read wf-cli version source: {exc}") from exc
    match = re.search(pattern, text)
    try:
        declared = match.group("version") if match else None
    except IndexError:
        declared = None
    if version is not None and declared != version:
        raise BuildError(f"wf-cli version does not resolve to release version {version}")


def build(version, destination_root, dev_manifest=None):
    dev_manifest = dev_manifest or preflight()
    _assert_version_consistency(dev_manifest, version)
    manifest = common.build_manifest(version, dev_manifest)
    # 模板位点先在**源树**上核（清单的 source_path 指向源树）：坏清单在复制任何资产之前失败，
    # 不在发行根留下半套新文件；复制的字节与源字节逐字相同，所以发行侧无需再核一遍。
    verify_template_markers(common.SOURCE_ROOT, manifest)

    os.makedirs(destination_root, exist_ok=True)
    rewritten = []
    for asset in manifest["assets"]:
        release_path = release_source_path(asset["source_path"])
        absolute = os.path.join(common.SOURCE_ROOT, *asset["source_path"].split("/"))
        copied = copy_into(destination_root, release_path, absolute)
        entry = dict(asset)
        entry["source_path"] = release_path
        entry["digest"] = wf_records.file_digest(copied)
        rewritten.append(entry)
    manifest["assets"] = rewritten
    verify_release_asset_contents(destination_root, manifest)
    from wflib import assets as wf_assets

    manifest["compatibility"]["judgment_digest"] = wf_assets.compute_judgment_digest(manifest)
    manifest["compatibility"]["rules_digest"] = wf_assets.compute_rules_digest(manifest)
    verify_rules_digest_parity(manifest)
    manifest_path = os.path.join(destination_root, "wf-release.json")
    wf_records.write_json(manifest_path, manifest)
    return manifest, manifest_path


FORBIDDEN_RELEASE_TOKENS = ("--nonce", "--token-parity-check",
                            "PARITY_PREVIEW", "token_parity_check")


def verify_release_asset_contents(destination_root, manifest):
    """发行资产内部内容检查：不只查路径，还核字节摘要与测试专用符号。"""
    problems = []
    for asset in manifest.get("assets") or []:
        source_path = asset.get("source_path")
        if not isinstance(source_path, str) or not source_path:
            problems.append({"asset": asset, "reason": "missing source_path"})
            continue
        path = os.path.join(destination_root, *source_path.split("/"))
        if not os.path.isfile(path):
            problems.append({"asset": source_path, "reason": "asset file missing"})
            continue
        actual = wf_records.file_digest(path)
        if asset.get("digest") != actual:
            problems.append({"asset": source_path, "reason": "asset digest mismatch",
                             "recorded": asset.get("digest"), "actual": actual})
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        for token in FORBIDDEN_RELEASE_TOKENS:
            if token in text:
                problems.append({"asset": source_path, "reason": "test-only symbol in release asset",
                                 "token": token})
    if problems:
        raise BuildError("release asset content check failed:\n- "
                         + "\n- ".join(json.dumps(item, ensure_ascii=False, sort_keys=True)
                                       for item in problems[:20]))
    return None




def _load_installer():
    """按发行根位置加载独立安装器（单文件、仅标准库；打包期复用它的发行校验）。"""
    import importlib.util

    path = os.path.join(common.PAYLOAD, "install.py")
    spec = importlib.util.spec_from_file_location("wf_install_build", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_rules_digest_parity(manifest):
    """install.py 自含 digest 实现；打包时与运行时实现比对，防止分叉。"""
    from wflib import assets as wf_assets

    installer = _load_installer()
    ours = None
    for name in ("compute_rules_digest", "compute_judgment_digest"):
        theirs = getattr(installer, name)(manifest)
        ours = getattr(wf_assets, name)(manifest)
        if theirs != ours:
            raise BuildError(f"{name} implementations diverge: install={theirs} runtime={ours}")
    return ours


def verify_template_markers(source_root, manifest):
    """打包期复用安装器的模板占位双向核对（机制稿 §10.2）。

    在**源树**上核（清单 `source_path` 指向源树）：坏清单在复制任何资产之前失败，
    不在发行根留下半套文件。复制的字节与源字节逐字相同，发行侧因此不需要第二遍核对；
    与安装/升级入口共用 `install.py::template_marker_problems` 同一实现。
    """
    problems = _load_installer().template_marker_problems(source_root, manifest)
    if problems:
        raise BuildError(f"template markers inconsistent with release bytes: {problems[:8]}")
    return None


def diff_tree(left, right):
    """逐文件 sha256 比对（dircmp 默认按 stat 判同，等长同 mtime 的差异会被漏掉）。"""
    problems = []
    left_files, right_files = {}, {}
    for base, dirs, files in os.walk(left):
        dirs[:] = [name for name in dirs if name != "__pycache__"]
        for name in files:
            path = os.path.join(base, name)
            left_files[os.path.relpath(path, left)] = path
    for base, dirs, files in os.walk(right):
        dirs[:] = [name for name in dirs if name != "__pycache__"]
        for name in files:
            path = os.path.join(base, name)
            right_files[os.path.relpath(path, right)] = path
    for relative, path in sorted(left_files.items()):
        if relative not in right_files:
            problems.append({"only_in_existing": path})
            continue
        try:
            same = file_digest(path) == file_digest(right_files[relative])
        except OSError as exc:
            problems.append({"unreadable": path, "error": str(exc)})
            continue
        if not same:
            problems.append({"differs": path})
    for relative, path in sorted(right_files.items()):
        if relative not in left_files:
            problems.append({"only_in_rebuild": path})
    return problems


def verify_byte_reproduction():
    if not os.path.isdir(RELEASE_ROOT):
        raise BuildError("no existing release tree to verify: docs/workflows/wf-release/")
    with open(os.path.join(RELEASE_ROOT, "wf-release.json"), "r", encoding="utf-8") as handle:
        existing = json.load(handle)
    version = existing.get("version")
    if not version:
        raise BuildError("existing wf-release.json has no version")
    assert_readme_version(version)
    assert_cli_packaging(version)
    temp_root = tempfile.mkdtemp(prefix="wf-release-verify-")
    try:
        rebuild_root = os.path.join(temp_root, "wf-release")
        manifest, _path = build(version, rebuild_root)
        problems = diff_tree(RELEASE_ROOT, rebuild_root)
        return version, problems, manifest
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


# 只比行为上必须同源的函数块；`PreviewToken` 类由上面的行为 parity 覆盖（两份类只差
# 注释里的"与哪份一致"字样，按源文本比会变成噪声）。
SHARED_BLOCKS = ("preview_confirmation", "maintenance_acquire", "maintenance_release",
                 "recognizable_mark")


def _shared_block(text, name):
    match = re.search(rf"^(?:def|class) {re.escape(name)}\b.*?(?=^[^\s]|\Z)",
                      text, re.S | re.M)
    return match.group(0).strip() if match else None


def verify_shared_blocks():
    """三份自含维护脚本的共享实现必须逐字一致（副本是发行约束，不是重复实现）。

    只比双方都有的块：三份自含脚本共有的预览确认、维护标记与锁标记识别。
    `preview_confirmation` 是 2026-12-11 新增的确认助手，同样绑"所批即所应用"；
    漂移会让其中一个入口接受另一个入口的确认口径。返回自报行，供 `--verify-token-parity` 输出。
    """
    files = {"install.py": os.path.join(common.PAYLOAD, "install.py"),
             "repair.py": os.path.join(common.PAYLOAD, "bin", "repair.py"),
             "uninstall.py": os.path.join(common.PAYLOAD, "bin", "uninstall.py")}
    texts = {}
    for name, path in files.items():
        with open(path, "r", encoding="utf-8") as handle:
            texts[name] = handle.read()
    lines, problems = [], []
    for block_name in SHARED_BLOCKS:
        blocks = {name: _shared_block(text, block_name) for name, text in texts.items()}
        present = {name: block for name, block in blocks.items() if block}
        if not present:
            continue
        reference_name = next((name for name in ("repair.py", "uninstall.py", "install.py")
                               if name in present), None)
        reference = present[reference_name]
        for name, block in present.items():
            if block != reference:
                problems.append(f"{block_name}: {name} differs from {reference_name}")
        lines.append(f"shared {block_name}: {len(present)} copies identical")
    if problems:
        raise BuildError("shared maintenance blocks differ:\n" + "\n".join(problems))
    return lines


def _load_payload_module(name, path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_token_parity():
    """作者侧行为 parity：不依赖发行脚本的测试专用旗标。"""
    files = {"repair.py": os.path.join(common.PAYLOAD, "bin", "repair.py"),
             "uninstall.py": os.path.join(common.PAYLOAD, "bin", "uninstall.py"),
             "install.py": os.path.join(common.PAYLOAD, "install.py")}
    preview = {"operation": "author-token-parity", "target_root": "<parity>",
               "selected_paths": ["a", "b"], "intended_after": "unchanged"}
    outputs = {}
    for name, path in files.items():
        module = _load_payload_module(f"wf_parity_{name.replace('.', '_')}", path)
        token = module.PreviewToken()
        issued = token.issue(preview)
        digest = token.digest()
        first = token.confirm(issued)
        wrong = token.confirm("00000000")
        token.invalidate()
        after = token.revalidate(issued)
        outputs[name] = (issued, digest, first, wrong, after)
        if not re.fullmatch(r"[0-9a-f]{8}", issued):
            raise BuildError(f"{name} token fingerprint is not 8 hex: {issued!r}")
        if not first or wrong or after:
            raise BuildError(f"{name} token lifecycle failed: "
                             f"first={first} wrong={wrong} after={after}")
    reference = outputs["repair.py"]
    for other_name in ("uninstall.py", "install.py"):
        if outputs[other_name] != reference:
            raise BuildError(f"token parity mismatch (repair vs {other_name}): "
                             f"{reference} != {outputs[other_name]}")
    lines = [f"fingerprint={reference[0]}", f"digest={reference[1]}",
             "first=ok", "wrong=reject", "after=expired"]
    return lines + verify_shared_blocks()


def print_summary(manifest, manifest_path):
    print(f"version: {manifest['version']}")
    print(f"assets: {len(manifest['assets'])}")
    print(f"required_steps: {len(manifest['required_steps'])}")
    print(f"template uses: {len(manifest['template_markers']['uses'])}")
    print(f"manifest: {os.path.relpath(manifest_path, common.REPO_ROOT)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="wf 发行打包（authoring）")
    parser.add_argument("--version", default=None, help="0.x.y；与 tag wf-vX.Y.Z 一致")
    parser.add_argument("--verify", action="store_true", help="重建并与现有发行树字节比对")
    parser.add_argument("--verify-token-parity", action="store_true",
                        help="作者侧比对 repair/uninstall/install 的预览令牌/确认助手行为与共享维护块")
    args = parser.parse_args(argv)

    try:
        if args.verify_token_parity:
            lines = verify_token_parity()
            print("OK  token parity")
            for line in lines:
                print(f"  {line}")
        if args.verify:
            version, problems, manifest = verify_byte_reproduction()
            if problems:
                print("FAIL  byte reproduction differs:")
                for problem in problems[:40]:
                    print(f"  {problem}")
                return 1
            print(f"OK  byte reproduction ({version}, {len(manifest['assets'])} assets)")
        if args.version:
            if not args.version.count(".") == 2:
                print("FAIL  --version must be 0.x.y")
                return 1
            assert_readme_version(args.version)
            if args.verify:
                # `--verify` 是**只读比对**：核对现有发行树能否由同版源树字节复现。
                # "同版不复用"管的是重建/发布——tag 已存在正是要核对的对象，不能挡在这里；
                # 也不在这里重建（比对通过即证明源树与发行树一致）。
                print("OK  source→release verified（未重建；重建请去掉 --verify）")
            else:
                assert_cli_packaging(None)  # 静态检查先于删除旧发行树
                assert_version_not_tagged(args.version)
                dev_manifest = preflight()
                if os.path.isdir(RELEASE_ROOT):
                    shutil.rmtree(RELEASE_ROOT)
                manifest, manifest_path = build(args.version, RELEASE_ROOT, dev_manifest)
                assert_cli_packaging(args.version)
                print_summary(manifest, manifest_path)
                print("OK  release tree written（提交与 tag 由人执行）")
        if not (args.version or args.verify or args.verify_token_parity):
            parser.print_help()
            return 1
    except BuildError as exc:
        print(f"FAIL  {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
