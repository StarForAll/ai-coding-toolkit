# 用户工作流定义

<!-- 定义只表达顺序工作与显式输入/产物引用；格式能力上限见 charter T3。
     机读块由唯一标记与其紧邻 json 围栏构成，其余 Markdown 为说明。
     step 最小形状（task step）：{"id":"s1","title":"...","task_kind":"ordinary",
     "goal":"...","acceptance":[{"id":"a1","statement":"...","verification_ids":["v1"]}],
     "verifications":[{"id":"v1","source":"current_plan"}]}；其余字段见 help definition。 -->

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "__WF_REQUIRED__",
  "content_version": 1,
  "purpose": "__WF_REQUIRED__",
  "applicability": "__WF_REQUIRED__",
  "inputs": {},
  "steps": [],
  "completion": ["__WF_REQUIRED__"]
}
```

## 说明

{{WF_REQUIRED:notes}}
