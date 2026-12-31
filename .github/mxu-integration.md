# Windows 并行接入 MXU：本地 Issue 集

## 父项：默认使用 MFAAvalonia，提供可独立安装的 MXU 整包

Windows 正式包分别使用 `-MFAA.zip` 和 `-MXU.zip` 后缀。MXU 查找运行库和 ADB 辅助程序的位置与 MFA 不同，不能直接替换可执行文件。两个客户端使用同一份业务源码，分别装配到独立目录。

字母是本地编号。参见[本地打包说明][build]和[成品检查][check]。本地验包不代表 CI 已提供双客户端工件或 MuMu 已通过验收。
MXU 只提供 GitHub 手动整包下载，不迁移用户配置，不改 Android 外壳，不接入自动更新或 Mirror酱。

[build]: ../docs/开发者文档/content/开发随笔.md#装配-windows-客户端
[check]: ../docs/knowledge/test-feature.md#桌面成品检查

- [ ] A、B 的既有问题有回归证据，原 MFA 用户仍可按原方式启动；Android 打包回归通过。
- [ ] C、E、F 产出的同一提交、同一架构的两种客户端通过解包验证。首个可试用版本只要求 x64；ARM64 单列证据，不以 x64 结果代替。
- [ ] G 在授权的 MuMu 环境完成对照验收，D 给出可复核的分发结论。集成负责人据此列明各架构可用范围和未通过项；是否正式发行另行决定。

## 并行派工

集成负责人在派工时给出同一基线 SHA、任务字母、可写范围和可用环境。每条工作线使用独立检出，先读本节、公共契约和自己的子项。A 至 E 可以同时开始；F 可同时准备工作流，但不能以尚未接通的检查作为通过证据。

| 子项 | 唯一写入范围 | 交付依赖 |
| --- | --- | --- |
| A 参数修复 | `assets/interface.json` 的选项、对应参数读取及参数测试 | 不依赖新客户端 |
| B Python 运行环境 | `scripts/download_wheels.py`、`scripts/windows_python.py`、下述两个安装函数及测试 | 集成负责人同步 MFA 架构输入；双客户端工件交 F |
| C 客户端装配 | `scripts/build_all_platforms.py`、`scripts/install.py` 除 B 所属函数外的装配逻辑、客户端装配测试 | x64 用现有离线输入先做；ARM64 接 B |
| D 更新分发调查 | 只读，交付版本、选包证据及建议 | 不等构建；不改工作流 |
| E 成品检查 | `scripts/check_desktop_package.py` 和对应测试 | 可先验现有 MFA；MXU 正例用 C 的成品 |
| F CI 测试工件 | `.github/workflows/install.yml` 及必要的独立测试工作流 | x64 接 C、E；ARM64 再接 B |
| G 联合验收 | 指定测试目录、设备和脱敏验收记录，不写业务源码 | 取 A、C 集成后经 E 检查的本地包即可开始，不等 F、D |

B 只改 `scripts/install.py` 中的 `install_embed_python` 和 `copy_python_wheels`，保留调用方式。C 不搬动或重排这两个函数。
需要改签名、入口参数或公共路径时，先交集成负责人调整契约并通知直接使用方。B、C 分别合入，第二笔合入后复验两种布局。
E 复用 B 的 `validate_python_package`，从解压包读取事实，不导入有顶层副作用的装配脚本。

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
  MFA 保留原 RID。MXU 发行包和测试包的 PI 都不沿用生产 `mirrorchyan_rid`、`mirrorchyan_multiplatform` 或 GitHub 更新入口；
  在隔离目录验证不会下载或覆盖正式包。

## A 修复超时选项写错节点和数字输入类型

`area_change_timeout` 应写入场景切换节点，不能与登录超时共用登录节点。`pipeline_type` 决定覆盖值类型，`pattern_msg` 只是正则错误提示。两项比赛等待以显式 `0` 表示不限时，不要留空。

[MXU v2.13.1 的整数替换][mxu-int]会把空字符串转成 `0`。此时 Agent 无法区分空值和显式 `0`。
G 需核对客户端输入和最终覆盖值，不能只凭参数测试判定客户端已拦截空值。

[mxu-int]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/utils/pipelineOverride.ts#L492-L506

- [x] 登录 241 秒、切换 91 秒分别写入两个节点，Python 读值互不覆盖。显式 PI 默认值为 240、90；无覆盖时保留 300、90。
- [x] 五项按 `pipeline_type: "int"` 生成整数。Agent 拒绝收到的无效值，两项比赛等待的 `0` 仍表示不限时并提示。已被客户端转换的空值见上文。
- [x] `tests/test_pi_inputs.py` 覆盖嵌套开关、默认选项和参数异常，基础资源加载及 `tests/test_android_packaging.py` 通过。界面实际取值由 G 复验。

## B 补齐 Windows ARM64 的离线 Python 输入

原工作流只为 x64 准备 wheels，导致 ARM64 成品缺少离线安装输入。
原有 MFA 任务按目标架构准备并取回 `wheels-win-x64` 或 `wheels-win-arm64`，不改变 Release 附件范围。
下载命令见[准备 Windows 离线依赖](../docs/开发者文档/content/开发随笔.md#准备-windows-离线依赖)。

- [x] 两架构均有 CPython 3.13.7、引导脚本及完整 wheel 依赖。检查按目标平台校验解释器和原生入口，接受通用纯 Python wheel，拒绝缺件和混用架构。
- [x] x64 两个成品均通过 `agent/main.py` 离线初始化和再次启动检查，见 E。ARM64 仅有静态证据，不能视作已启动。
- [x] 原有 x64 调用和目录通过回归；F 可复用两种架构的下载命令及工件路径。

## C 在本地生成独立的 MXU 桌面包

本地构建使用预编译 GUI；CI 在 `install.py` 装配后复制源码构建的 MFA。两条路径共用成品 PI 和 Agent 装配规则，不维护第二套业务资源，也不从源码编译 MXU。

- [x] 使用官方 SDK 和客户端缓存生成独立 MXU ZIP。核对官方附件名、版本及 SHA-256；缺包、校验失败或缺少运行库时报错，不复用旧产物冒充成功。
- [x] 同一 tag 下默认 MFA 和 MXU 的 ZIP、暂存路径、摘要及元数据互不覆盖，各自只需要所选 GUI。并行构建使用独立检出。
- [x] 两种架构均检查了实际 ZIP 的启动文件、PI 路径和运行库布局。GUI 进程启动由 G 验收。
  保留原 MFA 版本选择能力，参见 [#66](https://github.com/AsterleedsGuild0/MaaStarResonance/issues/66)。

## D 判定双客户端更新是否可能下载错包

截至 v0.13.2，Windows 包无 GUI 后缀。[MXU v2.13.1 的更新器][mxu-update] 在附件列表中优先选 MXU，但直链回退会先尝试无后缀包。以下旧版样本用于解释分发边界。

- [x] 对照 [MFA v2.17.0-beta.1 的选包规则][mfa-update] 和存量发行版，检查两架构的正常、API 失败和缺包路径。
- [x] 比较无后缀、双后缀方案及 Mirror酱全量和增量更新。离线样本不能证明共用渠道安全，禁止混发。
- [x] 给出旧版升级、配置保留、失败回退方案和需维护者确认的条件。

### GitHub 选包反例

以 [v0.13.0 的 Windows 附件][release]为基准。该版[使用 MFA v2.16.6 构建][legacy-pin]，不同于当前源码中的候选版本。
N 是实际发行名，M 和 X 是离线构造的替代名，不是已发布的包。

**下表只验证进入选包函数后的行为。** [MXU v2.13.1][mxu-gate] 将低于 `1.0.0` 的项目版本视为调试版。
`v0.13.0` 会跳过[自动检查][mxu-start]，设置页也[隐藏手动检查入口][mxu-manual]。
正式接通更新前，还须用满足版本条件的隔离样本验证。当前不下载不能证明渠道安全。

| 代号 | x64 | ARM64 |
| --- | --- | --- |
| N | `MaaStarResonance-win-x86_64-v0.13.0.zip` | `MaaStarResonance-win-aarch64-v0.13.0.zip` |
| M | `MaaStarResonance-win-x86_64-v0.13.0-MFA.zip` | `MaaStarResonance-win-aarch64-v0.13.0-MFA.zip` |
| X | `MaaStarResonance-win-x86_64-v0.13.0-MXU.zip` | `MaaStarResonance-win-aarch64-v0.13.0-MXU.zip` |

下表按附件顺序列出两种架构的共同结果。样本保留另一架构的 N 和 Android 附件。“无”表示该路径没有下载链接，不代表已安装版本会被删除。

| 同架构附件 | [MFA 2.16.6][legacy-update] | [MFA 2.17 beta.1][mfa-update] | [MXU 2.13.1][mxu-update] | MXU 直链回退 |
| --- | --- | --- | --- | --- |
| N | N | N | **N 错包** | **N 错包** |
| N、X | N | N | X | **N 错包** |
| X、N | **X 错包** | N | X | **N 错包** |
| M、X | M | M | X | X |
| X、M | **X 错包** | M | X | X |
| 仅 M | M | M | **M 错包** | 无 |
| 仅 X | **X 错包** | **X 错包** | X | X |
| 无 | **另一架构的 N** | 无 | 无 | 无 |

- GitHub API 失败时，两个 MFA 版本均不自行拼直链。旧版同分取首项，新版优先 M，但不会排除 X。预览包即使改用 `preview-` 前缀，也不能挂在生产 Release。
- MXU 已知目标版本与项目名时，GitHub API 失败或无匹配可触发直链尝试。上表假设列出的 ZIP 可达、没有 EXE 附件。MXU 先试 N 再试 X，因此即使正常路径正确，回退也可能选错包。
- [MXU 更新源选择][mxu-source]先查 Mirror酱；缺 RID 或服务报错不等于进入 GitHub 回退。不能把上述离线选包反例当作已触发的线上更新。

### 分发边界与恢复

1. 同一 Release 按架构成对发布 `-MFAA.zip` 和 `-MXU.zip`，不再附无后缀包。MFA 保留 `MaaStarResonance` RID；MXU 独立安装，不带生产更新入口，不共享配置、缓存或待安装包。
   **不要把 MXU ZIP 拖入 MFA 更新。** 缺少 RID 时，[MFA 可能只比较项目名和版本][mfa-drag]，无法据此区分 GUI。
2. Mirror酱全量由服务端按 RID、平台、架构和频道返回 URL，客户端不再按 GUI 选文件。[增量更新][incremental]还依赖已装版本；同版本号不能证明文件来自同一 GUI。[每个 GUI 需要独立 RID][rid]。
3. [MFA v2.17.0](https://github.com/MaaXYZ/MFAAvalonia/blob/v2.17.0/MFAAvalonia/Helper/Updates/GitHubAssetPriority.cs) 把 `MFAA` 当作未标注，仍优先于同架构的 `MXU`。旧版同分取首项，发布前必须核对草稿 REST 附件顺序。该检查无法保证 GitHub 日后不重新排序。若开放 MXU 更新，先按 [M9A 的分流方式][m9a-rid] 与 Mirror酱确认独立 RID、上传匹配和增量基线。
4. 切换 GUI 用新目录全量安装。保留原目录和对应配置；失败时停用自动覆盖，恢复同 GUI、同架构的已验证整包和备份。基线不明时不用增量。上线前还要隔离实测升级、中断恢复及另一目录不受影响。

[mxu-gate]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/services/updateService.ts#L462-L486
[mxu-start]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/App.tsx#L1175-L1216
[mxu-manual]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/components/settings/UpdateSection.tsx#L437-L445
[mfa-drag]: https://github.com/MaaXYZ/MFAAvalonia/blob/v2.16.6/MFAAvalonia/Helper/VersionChecker.cs#L157-L195
[release]: https://github.com/AsterleedsGuild0/MaaStarResonance/releases/tag/v0.13.0
[legacy-pin]: https://github.com/AsterleedsGuild0/MaaStarResonance/blob/v0.13.0/.github/workflows/install.yml#L42-L43
[legacy-update]: https://github.com/MaaXYZ/MFAAvalonia/blob/v2.16.6/MFAAvalonia/Helper/VersionChecker.cs#L2887-L3056
[mxu-source]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/services/updateService.ts#L957-L1013
[rid]: https://github.com/MirrorChyan/docs/blob/main/FAQ.md#同时发布多个-gui需要几个-rid
[incremental]: https://github.com/MirrorChyan/docs/blob/main/Incremental.md

[mxu-update]: https://github.com/MaaXYZ/MXU/blob/v2.13.1/src/services/updateService.ts#L610-L804
[mfa-update]: https://github.com/MaaXYZ/MFAAvalonia/blob/v2.17.0-beta.1/MFAAvalonia/Helper/GitHubAssetPriority.cs
[m9a-rid]: https://github.com/MAA1999/M9A/blob/v4.17.0/.github/workflows/mirrorchyan.yml

## E 从真实解压目录验证桌面成品

现有资源检查不验证随包解释器和原生库。新增检查入口 `scripts/check_desktop_package.py <解压目录> --gui mfa|mxu --arch x86_64|aarch64`。
默认只读检查布局，显式 `--runtime` 才在同架构、可丢弃的解压副本中运行离线初始化。无设备依赖，不启动用户任务。

- [x] 四份真实 ZIP 解压后静态检查通过。删除 OCR 字典、混入另一 GUI、放入异架构框架或替换通信库均非零退出，报告具体路径和原因。
- [x] 两个 x64 包均使用随包 Python 3.13.7 首次初始化，重启后注册 36 个动作、2 个识别器，另起进程用 CPU 加载资源。不加载用户侧载插件。
- [x] 输出区分静态通过、运行通过、未运行和失败。F 复用[成品检查][check]命令，负例见 `tests/test_check_desktop_package.py`。

x64 的 `maafw` 包和原生库均报告 `v6.1.0-rc.1`。探针实际加载的 `MaaFramework.dll` 来自以下目录：

| 成品 | 客户端库探针 | Python 资源探针 |
| --- | --- | --- |
| MFA | 根目录和 `runtimes/win-x64/native/` | `python/Lib/site-packages/maa/bin/` |
| MXU | `maafw/` | `python/Lib/site-packages/maa/bin/` |

探针验证的是包内文件，不是运行中的 GUI 进程。两端实际选中哪份库、IPC 和设备控制仍须在 G 中验证。
ARM64 未执行 `--runtime`，需要对应架构的 Windows 环境。

## F 在 CI 增加独立测试工件

分支保留可追溯的双客户端测试工件；推送 `v*` 标签时，`install` 从源码生成 MFA，`desktop-package` 只构建正式 MXU，二者都是发布前置条件。

- [x] `desktop-package` 仅在非发布分支上下文生成预览包。MFA 和 MXU 按架构取回同一提交的 wheels，各自在独立 runner 用 C 的 `--gui` 入口装配。
- [x] 复核最终 ZIP 的提交、文件名、架构、版本和 SHA-256，重新解压后运行 E。x64 必须通过 `--runtime`，ARM64 在 x64 runner 上只做静态检查。失败不上传。
- [x] 工作流与样例附件清单已离线核对。`preview-<gui>-win-<arch>-<tag>` 不进入正式附件集合，发布、Mirror酱和更新日志任务均不依赖预览任务。
- [ ] [x64 双客户端预览](https://github.com/AsterleedsGuild0/MaaStarResonance/actions/runs/52888514274)已通过。ARM64 仍需用非发版事件核对。每份应含同名 `.zip`、`.sha256` 和 `.json`；
  核对 JSON 中的 `git.sha`、`validation.level` 和 `validation.runner_arch`。禁止推 tag 试验。

## G 在 MuMu 上对照验收两种客户端

由集成负责人协调设备和账号，测试负责人一次只让一个客户端控制指定实例。先核对实例、ADB 地址和截图；不确定时停止。不得重启共享 ADB、抢占其他会话或用真实聊天、购买和付费操作作探针。

- [ ] 在各自的干净目录首次启动并重启。核对实际加载的 GUI 与 Agent 原生库版本、IPC 连接、自定义回调、停止后再启动、异常退出反馈。未授权的插件不加载。
- [ ] 以同提交的 `assets/interface.json` 为准对照任务和选项。抽测 A 的数字项、地图传送嵌套选项、世界分线字符串；核对界面、最终覆盖值和 Agent 读值。
- [ ] 在获准场景验证 MuMu 多开选窗、截图、钓鱼双触点按下与释放、地图传送、任务内导航和组队战斗。确认停止后没有持续输入，另一实例不受影响。记录两端差异，缺场景保留未验项。
- [ ] 保留原 MFA 配置和目录，验证 MXU 不会用生产渠道覆盖它。交付脱敏结果、复现步骤和阻塞项，不把试用结论直接当作发版许可。
