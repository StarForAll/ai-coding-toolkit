# 项目基线

<!-- 本文件是 wf 项目的活基线：范围、不做项、验收口径、架构、外部依赖与风险、治理面、本地验证命令。
     初始化/接入任务按已批准 PRD 生成；此后只经 `baseline-apply` 的人审提案成组变更。 -->

## 目标与范围

{{WF_REQUIRED:scope}}

## 明确不做

{{WF_REQUIRED:non-goals}}

## 验收口径

{{WF_REQUIRED:acceptance}}

## 技术架构

{{WF_REQUIRED:architecture}}

## 外部依赖与风险/回退

{{WF_REQUIRED:risks}}

## 本地验证命令

{{WF_REQUIRED:verification-commands}}

## 治理面

<!-- 受特别约束的路径（spec、构建配置、对外接口、记录 schema 等）；由人审定。
     paths 为空表示本项目当前没有治理面条目，但块不可省略，且 reason/decided_by/decided_at
     三键**仍必填**（空 paths 只表示"没有条目"，不表示"没有决定"）。 -->

<!-- 治理面 = 改动后需要人重新确认风险的那组路径。`paths` 可写精确路径或 glob；
     治理面判定按"路径包含"：被某个条目包含即算命中（`.wf/spec/index.md` 被 `.wf/spec/**` 覆盖）。
     拿不准就先按真实风险枚举具体文件，别把整个目录写进去（宽泛会让日常任务全被判复杂）。
     例：{"paths": [".wf/spec/**", ".wf/project-config.json"], "reason": "spec 与配置决定验收口径",
           "decided_by": "human:<来源>", "decided_at": "<ISO 时间>"} -->

<!-- wf-governance:v1 -->
```json
{
  "paths": [],
  "reason": "__WF_REQUIRED__",
  "decided_by": "__WF_REQUIRED__",
  "decided_at": "__WF_REQUIRED__"
}
```
