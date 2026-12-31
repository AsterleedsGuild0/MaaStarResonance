---
name: maa-pipeline-testing
description: 设计和执行 Pipeline、选项覆盖及 Custom 回调的分层验证。静态检查、离线识别、流程回放和获准实机验收分别取证。
---

# Pipeline Testing Skill

遵循[项目规则](../../../AGENTS.md#everything-maa)。

从[项目验收指南](../../../docs/knowledge/test-feature.md)选能覆盖实际行为和调用者的最小检查，不把以下各层混成一个通过标志。

1. **资源与契约**：`npm run maa:check` 对照 PI 的入口、选项覆盖和资源组合。只需验证基础资源加载时运行 `uv run --locked python scripts/check_resource.py assets/resource/base`。资源能加载不证明 Custom 已注册。
2. **单帧识别**：按[回放技能](../maa-crop-replay/SKILL.md)选择真实目标、相似非目标、不同底色和遮挡帧。已有用例用 `npm run maa:test`，记录模板、ROI、分数、误命中与漏识别。检查跳过项，保留原坐标，区分合成图和实机画面。
3. **ROI 对照**：用[生成器](../maa-pipeline-generate/SKILL.md)固定同帧、同一目标和扩边集合。比较实际输出框是否完整、是否包含相邻文字，以及 OCR 原文与匹配条件。列表滚动前后分别留帧，检查标题栏、边缘半行和重复项。只执行识别，不启动原节点的动作和后继。
4. **流程和 Agent**：查覆盖后的参数、注册名及装饰器，独立进程验证注册；用现有测试覆盖正常、禁用、无操作、超时、重试、停止和失败后的持有输入释放。仅看 `result.nodes` 非空不够：逐个核对目标名称、`recognition.hit`、`completed` 和任务状态，识别不等于动作成功。
5. **实机**：只在用户授权范围内，先确认实例、地址、账户、当前画面与唯一控制端。用客户端建立 IPC。每次动作后重新截图，确认进入预期状态再进行下一项。未获授权不消费、不切号、不关闭用户进程；遇到未知确认框停止。缺设备、权限或场景时列明哪些行为仍未验证。

### Custom 映射快速检查

```powershell
rg -n '"Custom"|custom_action|custom_recognition' <declared-resource-root> -g '*.json'
rg -n '@AgentServer\.custom_action|@AgentServer\.custom_recognition' agent -g '*.py'
```

人工对照时按名字精确匹配。资源检查通过但这里缺注册，运行时仍会失败。

## 如何记录

每个入口注明使用版本、选项组合、证据帧、期望、实际结果及未覆盖项。动作后无变化，先区分识别框、输入派发和状态迁移，避免反复输入。原因未明时交给[失败诊断](../maa-diagnose/SKILL.md)。
