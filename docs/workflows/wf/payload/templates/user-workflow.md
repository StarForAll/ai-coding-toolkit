# 用户工作流定义

<!-- 定义只表达顺序工作与显式输入/产物引用；能力上限：不做并行调度、嵌套仓库与子项目；多分支只由人处理。
     机读块由唯一标记与其紧邻 json 围栏构成，其余 Markdown 为说明。
     step 最小形状（task step，照抄后只替换 ... 与标题）：
     {"type":"task","id":"s1","title":"...","task_kind":"ordinary","goal":"...",
      "acceptance":[{"id":"a1","statement":"...","verification_ids":["v1"]}],
      "verifications":[{"id":"v1","source":"current_plan","consume_at":"check",
                        "established_by":{"kind":"current_task"},
                        "stored_in":{"kind":"task_plan","verification_id":"v1"}}]}
     stored_in 是扁平对象：用 kind 区分 task_plan/project_file/step_output，
     不要再套一层 stored_in.task_plan。其余字段见 `wf help definition`。 -->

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
