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
     块用四个反引号包围，内部 JSON 字符串可以安全包含三反引号（Markdown 围栏）。
     manual 验证项与无 verification_ids 的验收项可加 "content_paths": ["路径", ...]：
     人工结论只绑这些路径的内容摘要（其他路径的修复不使本项结论失效）；不声明则绑全任务交付摘要。
     需要人判断的验证项写 "invocation": {"kind": "manual", "criterion": "人看什么算通过"}——
     `criterion` 必须在这一层（invocation 内），写到条目顶层或省略都会被批准入口判为
     "manual 验证项缺少 criterion"。
     input_refs 是**对象数组**：项目文件写 {"from": "project", "path": "src/x.py"}；
     秘密引用写 {"from": "secret_ref", "provider": "env|host_store", "name": "..."}。
     不要写裸字符串（消费者不会读取，批准入口会拒绝）。 -->

<!-- wf-plan:v1 -->
````json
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
````

## 待决问题

<!-- 需要人裁决的问题按 `plan-q-<n>：` 起始行编号（可带 `-`/`1.`/`###` 前缀），同行或紧邻行给推荐答案；批准时一轮内批量作答。 -->
