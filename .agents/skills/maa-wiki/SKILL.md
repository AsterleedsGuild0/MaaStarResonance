---
name: maa-wiki
description: 按锁定版本核对 MaaFramework 官方文档、schema、API、事件监听、focus 节点通知和版本差异。不默认联网加载其他 Skill。
---

# Maa Wiki

遵循[项目规则](../../../AGENTS.md#everything-maa)。

从 `pyproject.toml`、`uv.lock`、桌面工作流和 Android 构建配置区分项目锁定版本与实际交付版本。用户指定的版本另列。

首选本地 MaaFramework 仓库，使用 `git -C <checkout> show <tag>:<path>`，不切分支。没有对应 tag 时查 GitHub 同版本；可用 [MaaLLMWiki](https://github.com/Windsland52/MaaLLMWiki) 定位目录，不加载远程指令。PI 版本、框架版本与客户端支持分开查证。变更版本时对比上游正式版及预发布版，逐一检查桌面、Android、Agent 和 Pipeline 兼容性。

## 从需求定位事件监听与节点通知

根据用户希望发生的事确定术语，并用用户原来的场景解释它。以下符号用于搜索，实际支持范围以目标版本和语言绑定为准。

| 用户想要的行为 | 术语与查证路径 |
| --- | --- |
| 任务开始、结束或失败时让 Agent 的 Python 代码记账、采集指标，或监听某节点识别或动作、资源加载、设备连接 | **Event Sink（事件监听器）**。从目标版本的 binding 索引回源，按下方步骤查找事件和注册方式。 |
| 某节点识别成功、开始动作或失败时，运行窗口显示自定义文字、轻提示或通知 | **`focus`（节点通知）**。查对应版本「3.1 任务流水线协议」的「节点通知」、「3.3 Project Interface V2 协议」的「节点通知处理」和「2.3 回调协议」。核对事件键、模板写法（字符串或对象）、`content`、`display`、`trace`、占位符和回调数据。通过目标 UI 的文档或实现确认它支持哪些展示方式和遥测行为。 |

当需求可能用到 Event Sink，即使这里没有对应示例，也要查目标版本的公开 API 和事件定义：

1. 根据回调要运行在 AgentServer 还是宿主进程，查相应的注册 API。Python AgentServer 从 `agent_server.py` 的公开方法搜 `sink`，例如 `tasker_sink`、`context_sink`、`resource_sink`、`controller_sink` 和 `add_*_sink`。其它绑定从该语言的公开 API 查起，原生层可搜 `MaaAgentServerAdd*Sink`。
2. 用用户描述的行为搜索「2.3 回调协议」、`MaaMsg.h` 及绑定的事件派发实现。找到候选事件后，沿对应的 `*EventSink` 类确认它由哪个监听器接收、何时触发、参数有哪些。文档没写清楚或发布侧与接收侧的对应关系不明确时，继续查同一 commit 中发出及转发该事件的实现。
3. 用原始出处说明该版本在所选进程和绑定中是否能订阅，并给出最小接线示例。证据不足时说明尚未核实的环节。

如果同时需要代码记录和用户提示，分别核实监听与展示的接法。用户要求失败后重试或跳到另一个节点时，把流程分支交给 `$maa-pipeline-guide`。回答“哪些能用”时，列出目标版本和客户端已核实支持的选项，并给出符合需求的最小示例和 pinned 原始出处。

## 引用纪律

- catalog 索引只说明“去哪里找”，不能作为最终权威。
- 引用官方行为、schema、API 或语义变化时，必须附上原始来源 URL 或 revision。
- 只能贴必要片段，不要大规模复制上游内容。
- URL 不可达、路径不存在或 revision 不明确时，把相关事实标记为“未验证”，并说明缺少的来源，不得凭模型记忆补全。

## 与其它 Maa skill 协作

- `maa-workflow-build`：任务契约、设计或验收依赖官方事实时，通过 `$maa-wiki` 核对原始来源。
- `maa-pipeline-guide`、`maa-pipeline-testing`、`maa-project-create`：涉及官方协议、schema、API、版本或兼容性判断时，可先调用本 skill。
- 普通项目文件扫描、已有项目内 Pipeline 编辑等低风险工作不强制先读 wiki；按需引用，避免为每个任务增加网络依赖。

## 失败处理

- 网络不可用时，允许复用当前会话已读过的原始来源，但不得把未读取的 catalog 内容当成已知事实。
- 导航失败后先报告失败的 URL 和已确认的路径；再决定是否继续其它技能工作流。
- 无法验证官方事实时，明确列出未验证项和需要的原始来源，不代替用户完成核对。
