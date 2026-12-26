# Windows 并行接入 MXU：本地 Issue 集

## 父项：保留 MFAAvalonia，提供可独立验证的 MXU 测试包

现有 Windows 包按 MFAAvalonia 的目录和启动方式装配。仅替换可执行文件，MXU 找不到预期位置的运行库和 ADB 辅助程序，Agent 路径也依赖 MFA 的宏替换。目标是让两个客户端使用同一份业务源码，在各自的解压目录中独立运行。

这是实施分工和 Issue 草稿，字母是本地编号。下文的新增命令、目录和工件是目标契约，不是已提供的功能。首轮只做 Windows 测试工件，不替换默认客户端，不迁移用户配置，不改 Android 外壳，不发布或申请更新渠道。

- [ ] A、B 的既有问题有回归证据，原 MFA 用户仍可按原方式启动；Android 打包回归通过。
- [ ] C、E、F 产出的同一提交、同一架构的两种客户端通过解包验证。首个可试用版本只要求 x64；ARM64 单列证据，不以 x64 结果代替。
- [ ] G 在授权的 MuMu 环境完成对照验收，D 给出可复核的分发结论。集成负责人据此列明各架构可用范围和未通过项；是否正式发行另行决定。

## 并行派工

集成负责人在派工时给出同一基线 SHA、任务字母、可写范围和可用环境。每条工作线使用独立检出，先读本节、公共契约和自己的子项。A 至 E 可以同时开始；F 可同时准备工作流，但不能以尚未接通的检查作为通过证据。

| 子项 | 唯一写入范围 | 交付依赖 |
| --- | --- | --- |
| A 参数修复 | `assets/interface.json` 的选项、对应参数读取及参数测试 | 不依赖新客户端 |
| B Python 运行环境 | `scripts/download_wheels.py`、下述两个安装函数及运行环境测试 | 可用现有 MFA 验证；CI 接线交 F |
| C 客户端装配 | `scripts/build_all_platforms.py`、`scripts/install.py` 除 B 所属函数外的装配逻辑、客户端装配测试 | x64 用现有离线输入先做；ARM64 接 B |
| D 更新分发调查 | 只读，交付版本、选包证据及建议 | 不等构建；不改工作流 |
| E 成品检查 | `scripts/check_desktop_package.py` 和对应测试 | 可先验现有 MFA；MXU 正例用 C 的成品 |
| F CI 测试工件 | `.github/workflows/install.yml` 及必要的独立测试工作流 | x64 接 C、E；ARM64 再接 B |
| G 联合验收 | 指定测试目录、设备和脱敏验收记录，不写业务源码 | 取 A、C 集成后经 E 检查的本地包即可开始，不等 F、D |

B 只改 `scripts/install.py` 中的 `install_embed_python` 和 `copy_python_wheels`，保留调用方式。C 不搬动或重排这两个函数。
需要改签名、入口参数或公共路径时，先交集成负责人调整契约并通知直接使用方。B、C 分别合入，第二笔合入后复验两种布局。
任何一方都不把另一方未完成的代码当作必需导入。E 从解压包读取事实，不导入有顶层副作用的装配脚本。

各负责人回交基线与交付 SHA、实际改动、检查命令和结果、工件位置及未验证项。集成负责人安排未参与实现者只读审查，按依赖合入，复验受影响入口，统一更新本清单及对外文档。一个平台缺设备，只阻塞该平台相应的验收结论。

## 公共契约

- 基线：MaaFramework `v6.1.0-rc.1`、Python `maafw==6.1.0rc1`、MFAAvalonia `v2.17.0-beta.1`、
  候选 [MXU v2.13.1](https://github.com/MaaXYZ/MXU/releases/tag/v2.13.1)。本次不顺带升级。项目版本取构建传入的 tag。
- 一个 `assets/interface.json`，一份 `assets/resource/` 和 `agent/`。保留开发入口。Windows 只在装配副本写版本和 Agent 相对路径：
  `child_exec` 为 `python/python.exe`，`child_args` 为 `["agent/main.py"]`。工作目录为 PI 所在目录，连接标识由宿主追加。
  Android 仍由 `android/prepare.py` 独立处理。
- 本地入口 `scripts/build_all_platforms.py` 和内部入口 `scripts/install.py <tag> win <arch>` 增加 `--gui mfa|mxu`，
  省略仍用 MFA。本地入口保留已有版本覆盖参数，新增 `--mxu-version`。每次调用只装配所选 GUI；不支持的组合或所选客户端缺失应明确失败，不能打出仅有框架的成功包。
- Windows 输入按架构映射：`x86_64 → win_amd64 → resource/wheels/win-x64`，`aarch64 → win_arm64 → resource/wheels/win-arm64`。
  沿用 `resource/embeddable_python_zip/python-3.13.7-embed-<arch>.zip` 和 `resource/get-pip.py`。
  同一架构可共用只读下载物，不共用可写安装目录。
- 在独立工作目录内生成 `install/`。ZIP 根直接包含 GUI、`interface.json`、图标、`resource/base/`、`agent/`、`python/`、
  `deps/wheels/`、`deps/get-pip.py`、`pyproject.toml`、许可和 PI 引用的本地文件。不带开发机配置、日志或侧载插件。
  MFA 保留当前布局和本地 RID 运行库覆盖；MXU 将 SDK 的 `bin/` 内容放进 `maafw/`，
  将 `share/MaaAgentBinary/` 放进 `maafw/MaaAgentBinary/`。
- 测试工件按 `preview-<gui>-win-<arch>-<tag>` 区分，不能被正式发布的 `MaaStarResonance-win-*` 匹配。
  保持现有 MFA 正式包名、RID 和发布步骤。MXU 测试 PI 不沿用生产 `mirrorchyan_rid`、`mirrorchyan_multiplatform` 或 GitHub 更新入口；
  在隔离目录验证不会下载或覆盖正式包。

## A 修复超时选项写错节点和数字输入类型

`场景切换超时时长` 把 `area_change_timeout` 写进登录节点，但 `agent/attach/common_attach.py` 从场景切换节点取值。另有五项用 `pattern_msg: "int"` 表示类型，该字段实际是正则错误提示。仅修复这些选项，不调整游戏策略或客户端启动路径。

- [ ] 分别设置登录 241 秒、切换 91 秒，检查两个节点和 Python 实际读值，互不覆盖。显式 PI 默认值为 240、90；区分缺少覆盖时登录节点原有的 300 秒，不擅自统一。
- [ ] 最大重启次数、登录及场景切换超时、麻将及载具赛等待时长均按 `pipeline_type: "int"` 生成整数。覆盖非默认值、空输入和非数字；不把无效值静默转为无限等待。两项比赛等待的 `0` 仍表示不限时。
- [ ] 检查嵌套开关和默认选项，运行针对性参数测试、基础资源加载及 `tests/test_android_packaging.py`。界面实际取值由 G 复验。

## B 补齐 Windows ARM64 的离线 Python 输入

现有 CI 只下载 x64 wheels，装配脚本在 ARM64 跳过 wheels、引导脚本和项目依赖清单。目标是两种架构的随包 Python 都能在无系统 Python、无网络的环境初始化。不改 GUI、Android 或项目依赖版本。

- [ ] 分别准备 CPython 3.13 的两个目标平台，核对解释器与原生 wheel 的架构，允许通用纯 Python wheel。缺少目标依赖或混入另一架构的原生包时，报出目标和问题文件，不借用宿主环境。
- [ ] 对照实际 `agent/main.py` 的离线安装步骤，确认两种包都含完整输入，首次安装与再次启动均可用；记录解释器、`maafw` 版本和原生库路径。无 ARM64 运行环境时只报静态检查结果。
- [ ] 回归原有 x64 调用和目录。提交前把所需下载命令和工件路径交 F，不自行修改 CI。

## C 在本地生成独立的 MXU 桌面包

现有本地构建和 CI 分别准备 MFA，且在不同位置改写 Agent 配置。让两条路径使用同一套 Windows 装配规则，保留 MFA 的预编译包与源码构建差异。不改源码 PI，不维护第二套资源，也不从源码编译 MXU。

- [ ] 在干净目录用 `uv run --locked python scripts/build_all_platforms.py --only-os win --only-arch x86_64 --gui mxu`
  生成可解压的测试包。核对官方附件名、版本及 SHA-256；缺包、校验失败或缺少运行库时非零退出，不复用旧产物冒充成功。
- [ ] 同一 tag 下分别构建默认 MFA 和 MXU，检查 ZIP、暂存路径、摘要及元数据互不覆盖。MXU 构建不下载 MFA，MFA 默认调用不依赖 MXU。
  注意本地入口会重建 `releases/source_code` 并清理 `releases/.build`，同一检出内不可并发运行。
- [ ] 用真实解压包验证两种 GUI 的启动入口、PI 路径及运行库布局，向 E 交付 x64 对照包。保留原 MFA 版本选择能力，参见已关闭的 [#66](https://github.com/AsterleedsGuild0/MaaStarResonance/issues/66)。

## D 判定双客户端更新是否可能下载错包

现有 Windows 包无 GUI 后缀。[MXU v2.13.1 的更新器][mxu-update] 在附件列表中优先选 MXU，但直链回退会先尝试无后缀包。只调查，不改生产渠道或发布附件。

- [ ] 对照 [MFA v2.17.0-beta.1 的选包规则][mfa-update] 和实际存量发行版，分别列出 x64、ARM64 在正常、API 失败、缺少本客户端附件时会选中的完整文件名或失败结果。
- [ ] 比较现有无后缀包与双后缀 `-MFA`、`-MXU` 方案，区分 GitHub、Mirror酱全量和增量更新。用隔离文件或离线样本复核，不向真实用户推送。无法证明不会跨客户端覆盖时明确阻止该渠道上线。
- [ ] 给出旧版升级、配置保留、失败回退方案和需维护者确认的条件。参考 [M9A v4.17.0 分发配置][m9a-rid]，独立 RID 须由维护者与 Mirror酱确认，不能假定已经可用。

[mxu-update]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/services/updateService.ts#L610-L804
[mfa-update]: https://github.com/MaaXYZ/MFAAvalonia/blob/v2.17.0-beta.1/MFAAvalonia/Helper/GitHubAssetPriority.cs
[m9a-rid]: https://github.com/MAA1999/M9A/blob/v4.17.0/.github/workflows/mirrorchyan.yml

## E 从真实解压目录验证桌面成品

现有资源检查不验证随包解释器和原生库。新增检查入口 `scripts/check_desktop_package.py <解压目录> --gui mfa|mxu --arch x86_64|aarch64`。
默认只读检查布局，显式 `--runtime` 才在同架构、可丢弃的解压副本中运行离线初始化。无设备依赖，不启动用户任务。

- [ ] 用真实 MFA、MXU 包检查 PI、GUI、运行库、ADB 辅助文件、OCR、Agent 和 Python 输入。去掉必要文件、放错架构或混入另一 GUI 后应非零退出，指出具体路径和原因。
- [ ] 运行模式使用包内 Python，隔离系统环境；分别验证依赖导入、内置自定义模块注册、框架版本与实际加载路径。资源加载和 Agent 注册分进程运行，不加载侧载插件。错版原生库必须能使检查失败。
- [ ] 输出区分静态通过、运行通过、未运行和失败。把可复现命令及正反例交 F。不得把 `--help`、单独运行 `agent/main.py` 或仓库 `.venv` 的成功当作成品启动证据。

## F 在 CI 增加独立测试工件

CI 当前只发布两种 Windows 架构的 MFA 和两种 Android APK。让维护者先下载可追溯的双客户端测试工件，不改变正式发版条件、权限和附件集合。

- [ ] 同一提交按架构准备 B 的离线输入，按 GUI 隔离装配目录，复用 C 的入口。x64 可先接通；ARM64 只在具备对应输入后启用，运行验证须匹配 runner 架构。
- [ ] 对最终压缩包重新解压并运行 E。必需检查失败不能上传为合格工件；记录提交、平台、架构、客户端、版本、摘要和验证层级。
- [ ] 用工作流检查和样例附件清单证明测试工件不进入 Release、Mirror酱或更新日志回写。获授权后以非发版事件验证实际工件；未运行远端 CI 时明确标注，禁止推 tag 试验。

## G 在 MuMu 上对照验收两种客户端

由集成负责人协调设备和账号，测试负责人一次只让一个客户端控制指定实例。先核对实例、ADB 地址和截图；不确定时停止。不得重启共享 ADB、抢占其他会话或用真实聊天、购买和付费操作作探针。

- [ ] 在各自的干净目录首次启动并重启。核对实际加载的 GUI 与 Agent 原生库版本、IPC 连接、自定义回调、停止后再启动、异常退出反馈。未授权的插件不加载。
- [ ] 以同提交 PI 为准对照任务和选项，基线为 22 个任务、43 个选项。抽测 A 的数字项、地图嵌套选项、世界分线字符串；核对界面、最终覆盖值和 Agent 读值。
- [ ] 在获准场景验证 MuMu 多开选窗、截图、钓鱼双触点按下与释放、地图导航和组队战斗。确认停止后没有持续输入，另一实例不受影响。记录两端差异，缺场景保留未验项。
- [ ] 保留原 MFA 配置和目录，验证 MXU 不会用生产渠道覆盖它。交付脱敏结果、复现步骤和阻塞项，不把试用结论直接当作发版许可。
