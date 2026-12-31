---
name: maa-pipeline-graph
description: 在 MaaStarResonance 中梳理 Pipeline 入口、跨文件跳转、Python 调用、共享节点影响范围或疑似孤立节点。用户要求画节点图、追查谁能到达某节点时使用；不负责实现功能或运行任务。
---

# 从入口追到节点

按 [项目规则](../../../AGENTS.md)只读分析。先确定问题是「谁会调用它」还是「从这里可能去哪里」，以及任务选项、控制器和资源组合。画局部图即可回答时，不扫描整仓历史。

1. **先建索引。** 从 `assets/interface.json` 出发，按声明解析导入、资源目录和加载顺序。收集有效 Pipeline 的节点名、文件、行号及同名定义；保留 JSONC 和新旧字段形式。未找到定义时先检查资源组合、外部覆盖和锚点，不能将文件遍历顺序当作加载顺序。
2. **再连边。** 标明任务 `entry`、有序 `next`、`on_error`、`[JumpBack]`、锚点及运行时改写。按[项目协议参考](../../../docs/knowledge/pipeline-reference.md)区分正常转移、错误转移和子流程返回。保留候选顺序和启用条件；声明可达不表示这次运行会走到。
3. **补全 Python 边界。** 从 `custom_action` / `custom_recognition` 找注册类和回调，再追 `run_task`、`run_recognition`、`get_node_data`、`override_pipeline`、`override_next` 及包装函数。检查动作参数携带的节点名、装饰器读取的 `attach`、选项覆盖和动态拼名。区分执行、仅识别、读取数据和修改配置；模板复用不是控制流。
4. **反查遗漏。** 判断孤立前检查 PI、Python、组合识别、参数和覆写的反向引用。对依赖运行值的目标给出构造位置与未知条件，不以「没有 next 入边」为由建议直接删除。

按问题交付一张带边类型的局部 Mermaid 图或一张调用关系表，附关键 `文件:行号`、未解析引用及需要补测的任务。除非明确要求，不写报告、不启动 Agent、不改资源。

方法改编自 [Everything-Maa v0.2.1](https://github.com/KhazixW2/Everything-Maa/tree/v0.2.1/skills/maa-pipeline-graph)，见[许可](../Everything-Maa.LICENSE)。
