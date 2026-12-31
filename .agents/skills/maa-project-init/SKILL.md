---
name: maa-project-init
description: 用户明确要求盘点或初始化已有 Maa 项目时，离线索引 PI、Pipeline、模板和 Python 调用，按需生成项目概览。非日常功能开发的前置步骤。
---

# Maa Project Init

遵循[项目规则](../../../AGENTS.md#everything-maa)。

只在明确要求盘点时，从目标仓库根目录运行[静态分析器](scripts/analyze_pipeline_project.py)，不用启动客户端或导入 Agent：

```powershell
uv run --locked python .agents/skills/maa-project-init/scripts/analyze_pipeline_project.py .
```

默认为摘要；需要结构化结果时加 `--json`。核对控制器、入口数、声明资源组、导入警告、Agent 参数与解析失败项。对本项目应找到 `assets/interface.json` 和 `agent/main.py`；只在所选根内查找，不从祖先、安装包或发布目录推断源码。分析结果属于本地材料，含路径及业务信息，不能直接公开。

只有用户要求写入时才加 `--write-basic-info` 生成 [basic_info.md 对应格式](assets/basic_info.md)，文件已存在时拒绝替换。摘要与报告都是静态索引，不是运行时事实，不自动刷新或提交。用[调用图谱](../maa-pipeline-graph/SKILL.md)复查动态引用。

## What The Analyzer Reads

- the main `interface.json` / `interface.jsonc` and its direct `import[]` declaration files
- `pipeline/**/*.json` and `default_pipeline.json` under each resource path declared by the main Interface
- all files under each declared resource root's `image/**`
- static string targets passed to `context.run_task()` and `context.run_recognition()` under `agent/**/*.py`
- `@AgentServer.custom_action(...)` registrations under `agent/**/*.py`
- 以 PI 所在目录及目标项目根为界核对 Agent 路径；不会执行入口。

## Relationship Rules

Parse these pipeline link fields:

- `next`
- `on_error`
- `interrupt`

Support these node reference forms:

- plain strings: `"ConfirmButton"`
- lists: `["A", "B"]`
- NodeAttr objects: `{ "name": "A", "jump_back": true }`
- prefixed strings: `"[JumpBack]BackText"`, `"[Anchor]SomeNode"`

Strip bracket prefixes when resolving the target node, but preserve the prefix in summaries where useful.

### Node-level `anchor` declarations

A node's own top-level `anchor` field (`string | list | object`) is a distinct concept from the `next`-element `anchor` attribute above: it declares an anchor *name* that `[Anchor]X` references resolve against, not a reference itself.

- `"anchor": "Cooking"` — anchor `Cooking` now targets this node.
- `"anchor": ["A", "B"]` — several anchors now target this node.
- `"anchor": { "Cooking": "TargetNode" }` — object form: explicit target, which need not be this node.
- `"anchor": { "Cooking": "" }` — clears the anchor; the name stays declared with no current target.

Resolve every `[Anchor]X` / `{"anchor": true}` reference through the anchor name → target node table built from these declarations (case-insensitive on the `anchor` attr) before computing unresolved references, in-degree, isolated nodes, and orphan candidates — otherwise every anchor reference is misreported as a dangling node reference. One anchor name may legitimately map to many target nodes (whichever node declared it last wins at runtime); treat that as normal, not a conflict. Report an anchor name that is never declared (`unresolved_anchor_refs`) separately from a declared anchor whose explicit object-form target does not exist (`dangling_anchor_targets`) — they indicate different problems.

## Entry Flowcharts

Generate bounded Mermaid flowcharts from each `interface.json` task entry. These diagrams are meant to orient MaaMCP and future skills quickly, not to replace a full graph database.

- Start from the task `entry` node.
- Expand `next`, `on_error`, and `interrupt` edges with edge labels.
- Preserve branch hints such as `JumpBack`, `jump_back`, and `anchor` in edge labels.
- Limit depth and edge count so loops and shared utility nodes do not overwhelm `basic_info.md`.
- Include a short primary path text summary for agents that cannot render Mermaid.
- When a reachable node uses `action: Custom` (including v2 object form), add a
  separate Python Agent block. Link the Pipeline node to the block as a
  `CustomAction call`, link the block back as `returns`, and show the matched
  `@AgentServer.custom_action(...)` handler and source location when available.

## Public Node Detection

Treat a node as likely reusable when either condition is true:

- it has high in-degree across the merged graph
- its name or behavior indicates a common UI operation

Important common categories:

- Back / Return / Exit / Close / Logout / Stop
- Confirm / Cancel / Retry
- Wait / Loading / Communicating / PowerLack
- Flag / Check / State probe
- `ClickKey` with Android key `4`
- shared TemplateMatch assets such as back buttons, return buttons, confirm buttons, settings buttons

## `basic_info.md` Contents

The generated document must be concise and useful to an AI agent. Include:

1. Project overview
2. Resource groups and task entries
3. Main pipeline inventory
4. Common public nodes
5. Back / Return / Exit / popup handling
6. Node relationship summary
7. OCR expected text conventions
8. TemplateMatch image inventory
9. Resolution and ROI conventions
10. Risks and open checks
11. Maa skill handoff routing and live verification status
