# {{WF_REQUIRED:title}}

## 目标

{{WF_REQUIRED:goal}}

## 范围与触碰面

{{WF_REQUIRED:scope}}

## 方案说明

{{WF_REQUIRED:approach}}

## 不做项

{{WF_REQUIRED:non-goals}}

## 机读块

<!-- 唯一 wf-plan 块；批准/开工按此块核验。touch_paths 为仓库相对 glob。
     块内 JSON 字符串不要出现三反引号字面量（会让 Markdown 代码块提前结束）。要在验证脚本里
     拼出 Markdown 代码围栏时，别在 JSON 字符串里写围栏字面量——用 `chr(96)*3`（反引号 = 0x60）
     生成，例：["/usr/bin/python3","-c","import re,sys;t=open('.wf/baseline.md').read();"
     "assert re.search(r'^'+chr(96)*3+r'json',t,re.M)"]。
     manual 验证项与无 verification_ids 的验收项可加 "content_paths": ["路径", ...]：
     人工结论只绑这些路径的内容摘要（其他路径的修复不使本项结论失效）；不声明则绑全任务交付摘要。
     需要人判断的验证项写 "invocation": {"kind": "manual", "criterion": "人看什么算通过"}——
     `criterion` 必须在这一层（invocation 内），写到条目顶层或省略都会被批准入口判为
     "manual 验证项缺少 criterion"。 -->

<!-- wf-plan:v1 -->
```json
{
  "schema_version": 1,
  "touch_paths": [],
  "acceptance": [
    {"id": "a1", "statement": "__WF_REQUIRED__", "verification_ids": ["v1"]}
  ],
  "verifications": [
    {
      "id": "v1",
      "invocation": {"kind": "argv", "argv": ["__WF_REQUIRED__"]},
      "cwd": ".",
      "input_refs": [],
      "required": true,
      "consume_at": "check"
    }
  ]

}
```

## 待决问题

<!-- 需要人裁决的问题按 `plan-q-<n>：` 起始行编号（可带 `-`/`1.`/`###` 前缀），同行或紧邻行给推荐答案；批准时一轮内批量作答。 -->
