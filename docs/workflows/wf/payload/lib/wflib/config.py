"""config.py — 项目配置（机制稿 §8.1、§8.2）。

本模块只读取与校验，不做执行器匹配判定（匹配在引导层）。
2026-12-05（写权降级批 1）：执行器**确认记录**（`~/.wf/interpreters.json`）整套移除——
它没有写者（`cmd_confirm_executor` 自述"不再写确认记录"），读取侧只读到一个不存在的文件。
现在执行器只核"配置键可用 + `--version` 是 Python>=3.11"，运行期每次探测。
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os

from . import protocol as protocol_mod
from . import records
from .paths import join

PROJECT_CONFIG_REL = ".wf/project-config.json"
RESTORE_COMMAND = "repair --restore .wf/project-config.json --from <已核实的配置文件>"
RESTORE_HINT = (f"先预览 `{RESTORE_COMMAND}`；来源可用 `git show HEAD:{PROJECT_CONFIG_REL}` "
                "核对后另存；确认后带 --apply --preview-digest <指纹> 重跑")

# 阈值缺省与类型不在本模块：唯一存放处是 `protocol/thresholds.json`（机制稿 §8.1）。
_THRESHOLDS = protocol_mod.thresholds()
CONFIG_SCHEMA_VERSION = _THRESHOLDS["schema_version"]["default"]
DEFAULTS = {
    name: entry["default"]
    for name, entry in _THRESHOLDS.items()
    if entry.get("in_skeleton") and name != "schema_version"
}
POSITIVE_INT_KEYS = tuple(name for name, entry in _THRESHOLDS.items() if entry.get("type") == "positive_int")
# 取值为 0 表示"不设上界"的键：其余整型键仍要求正整数（机制稿 §8.1）
SPEC_ADVISORY_KEYS = frozenset({"spec_verify_days", "spec_reclaim_tasks", "inspection_every_tasks"})
ZERO_ALLOWED_KEYS = tuple(name for name, entry in _THRESHOLDS.items() if entry.get("type") == "int_zero_unbounded")
ENUM_KEYS = {name: tuple(entry.get("values") or ()) for name, entry in _THRESHOLDS.items() if entry.get("type") == "enum"}
KNOWN_KEYS = set(_THRESHOLDS)


class ConfigError(Exception):
    pass


# 仅影响提示/节奏/输出预算的配置键：未批准变化只影响这些只读提示，不把普通任务整体停摆；
# tdd_default 仍会改变新任务的验收义务，不在此列。非这些键（含未知新增键）仍须批准当前快照。
PROMPT_ONLY_KEYS = frozenset({
    "spec_verify_days", "spec_output_codepoints",
    "split_file_hint", "split_line_hint", "merge_line_hint",
    "review_file_hint", "review_line_hint",
    "inspection_every_tasks", "spec_reclaim_tasks",
})


def config_guard_digest(config):
    """提示类键以外配置内容的稳定摘要；用于判断未批准变化是否仅提示。"""
    if not isinstance(config, dict):
        return None
    kept = {key: value for key, value in config.items() if key not in PROMPT_ONLY_KEYS}
    payload = json.dumps(kept, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def current_config_guard_digest(root):
    config, _problems = load_project_config(root, allow_missing=True)
    return config_guard_digest(config)


def skeleton():
    """发行骨架：缺省值齐全；不含 python_executable 的键（未设置即回落系统 python3）。"""
    payload = {"schema_version": CONFIG_SCHEMA_VERSION}
    payload.update(DEFAULTS)
    return payload


def path_of(root):
    return join(root, PROJECT_CONFIG_REL)


def validate_config_data(raw):
    """校验已解析的项目配置对象（入口预览/应用与运行期读取共用同一判据）。"""
    if not isinstance(raw, dict):
        return None, [{"level": "structure", "key": None,
                       "message": "project config is not a JSON object"}]
    # problem 分两级：structure 约束相关配置解释；field 只影响依赖该键的判断（设计稿 §3）
    problems = []
    config = dict(raw)
    schema = config.get("schema_version")
    if type(schema) is not int or schema != CONFIG_SCHEMA_VERSION:
        problems.append({"level": "structure", "key": "schema_version",
                         "message": f"unsupported schema_version: {config.get('schema_version')!r}"})
    for key in POSITIVE_INT_KEYS:
        if key in config:
            value = config[key]
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                level = "warning" if key in SPEC_ADVISORY_KEYS else "field"
                problems.append({"level": level, "key": key, "message": f"{key} must be a positive integer"})
    for key in ZERO_ALLOWED_KEYS:
        if key in config:
            value = config[key]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                problems.append({"level": "field", "key": key,
                                 "message": f"{key} must be an integer >= 0 (0 = no upper bound)"})
    for key, allowed in ENUM_KEYS.items():
        if key in config and config[key] not in allowed:
            problems.append({"level": "field", "key": key,
                             "message": f"{key} must be one of {list(allowed)}"})
    if "tdd_default" in config and not isinstance(config["tdd_default"], bool):
        problems.append({"level": "field", "key": "tdd_default", "message": "tdd_default must be a boolean"})
    executable = config.get("python_executable")
    if executable is not None:
        if not isinstance(executable, str) or executable == "":
            problems.append({"level": "field", "key": "python_executable",
                             "message": "python_executable must be a non-empty string when set"})
        elif not os.path.isabs(executable):
            problems.append({"level": "field", "key": "python_executable",
                             "message": "python_executable must be an absolute path"})
    for key in raw:
        if key in KNOWN_KEYS:
            continue
        matches = difflib.get_close_matches(str(key), sorted(KNOWN_KEYS), n=1, cutoff=0.6)
        suggestion = matches[0] if matches else None
        if suggestion:
            effective = raw.get(suggestion, DEFAULTS.get(suggestion))
            message = (f"unknown config key {key!r} is ignored; did you mean {suggestion!r}? "
                       f"effective {suggestion} = {effective!r}")
        else:
            effective = None
            message = (f"unknown config key {key!r} is ignored (no matching config key); "
                       "release defaults remain in effect")
        problems.append({"level": "warning", "key": key, "message": message,
                         "suggestion": suggestion, "effective_default": effective})
    return config, problems


def load_project_config(root, *, allow_missing=False):
    """返回 (config, problems)。problems 非空时依赖这些键的判断应局部阻断。"""
    missing = object()
    try:
        raw = records.load_json(path_of(root), missing)
    except (records.RecordInvalid, UnicodeError) as exc:
        return None, [{"level": "structure", "key": None, "message": str(exc)}]
    if raw is missing:
        if allow_missing:
            return None, []
        return None, [{"level": "structure", "key": None,
                       "message": "missing project config: .wf/project-config.json"}]
    return validate_config_data(raw)


def warnings_of(problems):
    """problems 中的警告项（不阻断，只作可见提示）。"""
    return [item for item in problems or []
            if isinstance(item, dict) and item.get("level") == "warning"]


def diagnostic(problems):
    if not problems:
        return None
    return {"path": PROJECT_CONFIG_REL,
            "problems": [item for item in problems if item.get("level") != "warning"],
            "warnings": warnings_of(problems),
            **({"recovery": RESTORE_HINT}
               if any(item.get("level") == "structure" for item in problems) else {})}


def value_of(config, problems, key):
    """统一取值：键缺失→发行缺省；键或结构非法→(None, problem)；合法→(值, None)。

    structure 级问题约束所有相关键的解释；field 级只影响它自己的键（设计稿 §3）。
    """
    if key not in DEFAULTS:
        raise ConfigError(f"no default for key: {key}")
    items = list(problems or [])
    structural = [item for item in items if item.get("level") == "structure"]
    own = [item for item in items if item.get("key") == key and item.get("level") != "structure"]
    if not isinstance(config, dict):
        if structural:
            return None, structural[0]["message"]
        if config is None and not items:
            return DEFAULTS[key], None  # 配置文件缺失且允许缺失：取发行缺省
        return None, f"{key} unusable: project config is not readable"
    if own:
        return None, own[0]["message"]
    if key not in config:
        if structural:
            return None, structural[0]["message"]
        return DEFAULTS[key], None
    if structural:
        return None, structural[0]["message"]
    value = config.get(key)
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            return None, f"{key} must be a boolean"
        return value, None
    if key in ENUM_KEYS:
        if value not in ENUM_KEYS[key]:
            return None, f"{key} must be one of {list(ENUM_KEYS[key])}"
        return value, None
    if isinstance(value, bool) or not isinstance(value, int):
        return None, f"{key} must be an integer"
    if value < 0 or (value == 0 and key not in ZERO_ALLOWED_KEYS):
        return None, (f"{key} must be an integer >= 0 (0 = no upper bound)"
                      if key in ZERO_ALLOWED_KEYS else f"{key} must be a positive integer")
    return value, None


def effective(config, key):
    """项目键缺省取发行缺省；非法/未知不静默当无限。"""
    if config and key in config:
        return config[key]
    if key in DEFAULTS:
        return DEFAULTS[key]
    raise ConfigError(f"no default for key: {key}")
