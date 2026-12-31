---
name: maa-pipeline-generate
description: 从已观察的画面、OCR 框或本地截图生成识别节点和多档 ROI 探针。只输出候选片段，交互截图和裁图用 maa-crop-replay。
---

# Maa Pipeline Generate

遵循[项目规则](../../../AGENTS.md#everything-maa)。

优先复用已有节点，先在[项目工作流](../maa-feature-development/SKILL.md)中确认调用者、起始画面和预期状态。用[Maa Crop](../maa-crop-replay/SKILL.md)取得无损原图和真实识别框。

## 离线生成

从项目根目录运行。将 `$frame` 设为本地原始帧路径。图像模式使用项目锁定的 MaaFramework、单帧 `CustomController` 和本地 OCR，按控制器返回的识别帧确定坐标尺寸，不接触 ADB 或下载模型。目标重复、缺失或误读时不自动猜测，核对后改用 `--box`。

```powershell
$scripts = '.agents/skills/maa-pipeline-generate/scripts'
uv run --locked python "$scripts/generate_node.py" '连接开始' '检测_连接开始' --image $frame
uv run --locked python "$scripts/generate_node.py" '国新出审' '检测_版号' --box 705,681,43,16 --screen-width 1280 --screen-height 720 --expand 0
uv run --locked python "$scripts/generate_sweep.py" '国新出审' 705,681,43,16 0,5,10,20 --screen-width 1280 --screen-height 720
```

- 手动框按 `x,y,w,h` 提供。优先用成对参数，其次是 `SCREEN_SIZE=宽x高` 或 `SCREEN_WIDTH` 和 `SCREEN_HEIGHT`。必须是同一控制器坐标空间；缩略图、物理屏幕和控制器画幅不能混用。尺寸缺失、与识别帧不符或框越界时先纠正输入。
- [单节点](scripts/generate_node.py)默认 `DoNothing`，可显式生成 `Click` 或 `LongPress`；[多档探针](scripts/generate_sweep.py)只识别。`expected` 是正则，按目标字面量转义。不连接设备、不执行动作。输出为 JSON 片段，脚本不接收目标文件，也不重写 JSONC。
- [按样本验证](../maa-pipeline-testing/SKILL.md)后，按周边格式局部编辑 `assets/resource/base/pipeline/`。先排除重名，保留注释和既有字段结构，不整文件重新序列化。需完成接线时同时核对入口、后继和失败分支。

### 历史审查后的生成策略

- 先判断节点类型，不要默认所有问题都是 OCR：稳定图标/按钮优先 TemplateMatch，颜色状态可用 ColorMatch，动态文本用 OCR，列表/复杂图像后处理用 CustomRecognition。
- **点击目标必须由识别结果推导**：生成 Click 节点时不写 `target`，让 MaaFramework 点识别框中心；非文字元素用 `screencap` 裁图存进该资源根的 image 目录后走 TemplateMatch。不要用 `DirectHit` + 硬编码 `target` 跳过识别，也不要识别命中后再用写死的 `target_offset` 挪到未被识别的控件上。写法与例外见 [coordinate-hygiene](../maa-pipeline-guide/references/coordinate-hygiene.md)。
- 未观察过目标状态时先补充证据，不自行控制游戏。
- MaaGumballs 的历史文件多为平铺字段风格；M9A HEAD 多为 v5 object-form：`action: { type, param }`、`recognition: { type, param }`。生成时沿用目标文件的既有风格，不要在同一局部混用两套格式。
- 生成链路时先画父级 `next` 状态机：稳定页面、成功态、弹窗 `[JumpBack]`、加载 `[JumpBack]`、危险确认分支分开建节点。
- 对会消耗资源或改变账号状态的节点，默认生成 `DoNothing` 或单独验证节点；只有用户明确要执行时才生成直接点击确认。
- 如果需要 Python，先决定是 CustomAction 还是 CustomRecognition：动作/控制流用 CustomAction；识别后处理和动态 box 返回用 CustomRecognition。

### 用 `color_filter` 减少 OCR 干扰(实战技巧)

**场景**:ROI 里同时有**目标文字 + 周边装饰**(如"0/31"绿色能量条 vs "0/23"绿色节点数),OCR 可能误识别装饰色块。

**方案**:先建一个 `ColorMatch` 节点(限定像素颜色范围),然后在其他 OCR 节点上加 `color_filter` 字段引用它。

```jsonc
"AutoSky_GreenCheck": {
    "recognition": "ColorMatch",
    "roi": [558, 802, 157, 45],
    "method": 4,
    "lower": [22, 123, 57],      // RGB 下界(暗绿)
    "upper": [55, 215, 102],     // RGB 上界(亮绿)
    "action": "DoNothing",
    "post_delay": 200,
    "timeout": 2000
},

"AutoSky_CheckEnergyZero": {
    "recognition": "OCR",
    "expected": ["0/\\d+"],
    "roi": [850, 1280, 220, 50],
    "color_filter": "AutoSky_GreenCheck",  // ← 只在绿色区域 OCR
    "action": "DoNothing"
}
```

**取色技巧**(用截图工具):
- 目标区域:取目标**装饰/边框**色(非文字色,文字一般会变色)
- RGB 范围要**宽松**一些(±20),覆盖光照变化
- method=4 是 RGB(0=HSV)

**实战案例**:本项目(MaaGumballs)用这个方法区分"能量条 0/31"vs"节点数 0/23",两者都是绿色 OCR 文本,周围装饰色也不同。


更复杂的跨页跳转见[流程指南](../maa-pipeline-guide/SKILL.md)。
