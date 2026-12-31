# MaaFramework 桌面分发

先读目标仓库的 GitHub Actions、组包脚本和 Project Interface。`assets/interface.json`、`assets/resource/` 和 `.github/workflows/install.yml` 是 MaaPracticeBoilerplate 的线索。`maa-project.json`、`pnpm sync:runtime` 和 `tools/build-release.mjs` 是 CMP 发布工具链的线索。衍生项目可能已经调整目录或更换客户端，以其实际工作流为准。自定义流程从客户端及原生库的下载步骤追到组包目录、归档和 Release 附件。

按目标平台、Project Interface 协议和项目使用的功能核对客户端支持。MFAAvalonia、MXU 和 MFW-CFA 是社区桌面 GUI，MWU 是 Web UI，MaaFwApp 是 Android GUI。选用的客户端超出模板已有支持时，读取该客户端的部署文档，核对二进制名称、Interface 查找位置、原生库布局和产物格式。客户端入口见 [MaaFramework 通用 UI](https://github.com/MaaXYZ/MaaFramework#通用-ui)。

## MaaPracticeBoilerplate

1. 通过 GitHub 的 **Use this template** 创建项目，在 `assets/interface.json` 和 `assets/resource/` 开发，按模板文档准备本地 OCR 并使用开发工具调试。 [模板开发指南](https://github.com/MaaXYZ/MaaPracticeBoilerplate/blob/main/docs/zh_cn/develop/how_to_develop.md)
2. `install.yml` 按目标平台把 MaaFramework 解压到 `deps/`，把预编译 MFAAvalonia 解压到 `MFA/`。`MAAFW_VERSION` 和 `MFAA_VERSION` 可指定各自的发行 tag，留空时下载上游 latest。桌面任务移除 MFA 自带的 `runtimes/`，再把客户端文件复制到 `install/`。替换客户端时，一起核对工作流的下载步骤和 `install.py` 的目录布局。 [Install 工作流](https://github.com/MaaXYZ/MaaPracticeBoilerplate/blob/main/.github/workflows/install.yml)
3. `tools/install.py <version> <os> <arch>` 将 `deps/` 里的 MaaFW 库、插件和 Agent 二进制放入对应的 `install/runtimes/<platform>/native`、`install/plugins/<platform>` 和 `install/libs/MaaAgentBinary`。脚本准备 OCR，复制 `assets/resource/`、`assets/interface.json` 和 `agent/`，将组包版本写入 `install/interface.json`。如果启用了 Python Agent，按项目的 `child_exec` 和 `child_args` 核对目标环境是否具备所需的解释器和依赖。模板的 Python 组包步骤只复制 `agent/` 源码。 [安装脚本](https://github.com/MaaXYZ/MaaPracticeBoilerplate/blob/main/tools/install.py)
4. 在分支 CI 或手动触发 Install 后查看 Actions artifact，核对客户端、包根的 Interface、资源和 MaaFW 原生库。`v*` tag 触发 Release job，将矩阵的归档压成 `.zip` 并上传。首次配置按模板文档核对工作流的 Release 写权限。矩阵中的 Android 分支跳过 MFAAvalonia，产出 `.zip`。 [Install 工作流](https://github.com/MaaXYZ/MaaPracticeBoilerplate/blob/main/.github/workflows/install.yml) · [模板发布步骤](https://github.com/MaaXYZ/MaaPracticeBoilerplate/blob/main/docs/zh_cn/develop/how_to_develop.md)

## create-maa-project

CMP 的 `github` add-on 提供发布工作流和组包脚本。大致流程是按目标平台同步预编译 UI、MaaFW 和项目所需的运行时，再把它们与 Project Interface、任务和资源组装为发布包，最后由 CI 验证、归档并上传到 GitHub Release。

已有项目先读 `maa-project.json`、`package.json` 和 `.github/workflows/`，沿工作流调用的脚本确认启用的客户端、平台矩阵、资源复制范围、Agent 依赖、验证步骤和发布触发条件。需要新增或刷新发布配置、确认上游模板行为时，按 [上游发现流程](upstream-skill-discovery.md) 查阅最新正式发行版的 Skill 和相关模板。验收时查看实际产物，核对自定义资源和 import 路径，以及 Agent 启动所需的文件。

确认产物的客户端和目标架构、Interface 引用、OCR、原生库及 Agent 启动命令，再按用户授权提交、推送或发布。
