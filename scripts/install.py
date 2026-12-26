"""装配单个桌面客户端；直接调用时保留 CI 先装配再复制源码版 MFA 的步骤。"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

working_dir = (Path(__file__).parent / "..").resolve()
if str(working_dir) not in sys.path:
    sys.path.insert(0, str(working_dir))
install_path = working_dir / "install"
platform = "win"
arch = "x86_64"

# 不复制本机运行产生的用户数据。SDK bin/plugins 属于官方 SDK，不能套用此规则。
IGNORE_LOCAL = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "plugins",
    "*.log",
    "logs",
    "log",
    "debug",
    "config",
    "config.toml",
    ".env",
    ".env.*",
    ".venv",
)


def mfa_rid(system: str, target_arch: str) -> str:
    os_name = {"win": "win", "macos": "osx", "linux": "linux"}[system]
    arch_name = {"x86_64": "x64", "aarch64": "arm64"}[target_arch]
    return f"{os_name}-{arch_name}"


def require_file(path: Path) -> None:
    if not path.is_file() or not path.stat().st_size:
        raise FileNotFoundError(f"缺失或为空: {path}")


def install_gui(source: Path, gui: str, copy_gui: bool) -> None:
    if platform == "win":
        if gui == "mxu":
            require_file(source / "mxu.exe")
        else:
            for suffix in ("exe", "dll", "deps.json", "runtimeconfig.json"):
                require_file(source / f"MFAAvalonia.{suffix}")
    elif not any(p.is_file() for p in source.rglob("MFAAvalonia")):
        raise FileNotFoundError(f"{source} 缺少 MFAAvalonia 启动程序")
    if not copy_gui:
        return
    if gui == "mxu":
        # 官方 Windows 压缩包还含调试符号、LICENSE 与 README，不能覆盖项目文件。
        shutil.copy2(source / "mxu.exe", install_path)
    else:
        shutil.copytree(source, install_path, ignore=IGNORE_LOCAL, dirs_exist_ok=True)


def install_deps(deps: Path, gui: str, copy_gui: bool) -> None:
    binaries = deps / "bin"
    adb = deps / "share" / "MaaAgentBinary"
    if platform == "win":
        for name in (
            "MaaFramework.dll",
            "MaaToolkit.dll",
            "MaaAgentClient.dll",
            "MaaAdbControlUnit.dll",
            "MaaControlUnit.dll",
            "MaaUtils.dll",
            "onnxruntime_maa.dll",
            "fastdeploy_ppocr_maa.dll",
            "opencv_world4_maa.dll",
        ):
            require_file(binaries / name)
        require_file(adb / "maatouch/universal/maatouch")
        for abi in ("x86_64", "arm64-v8a"):
            require_file(adb / "minitouch" / abi / "minitouch")

    if gui == "mxu":
        runtime = install_path / "maafw"
        shutil.copytree(binaries, runtime)
    else:
        runtime = install_path
        shutil.copytree(
            binaries,
            runtime,
            ignore=shutil.ignore_patterns("*MaaDbgControlUnit*", "*MaaThriftControlUnit*", "*MaaRpc*", "*MaaHttp*"),
            dirs_exist_ok=True,
        )
        if copy_gui:
            # 预编译 MFA 会优先使用自带的 RID 库，必须与项目 Agent 对齐。CI 的源码版已在编译时对齐。
            native = runtime / "runtimes" / mfa_rid(platform, arch) / "native"
            shutil.copytree(binaries, native, dirs_exist_ok=True)
    shutil.copytree(adb, runtime / "MaaAgentBinary", dirs_exist_ok=True)


def copy_project_sources() -> None:
    """仅复制 Git 可见的业务文件；侧载插件和 OCR 不参与枚举。"""
    output = subprocess.check_output(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--exclude=/agent/plugins/",
            "--",
            "agent",
            "assets/resource",
            ":(exclude)agent/plugins",
            ":(exclude)assets/resource/base/model/ocr",
        ],
        cwd=working_dir,
    )
    for name in output.decode("utf-8").split("\0"):
        if not name:
            continue
        relative = Path(name)
        if IGNORE_LOCAL(str(working_dir), relative.parts):
            continue
        source = working_dir / relative
        if source.is_symlink() or not source.is_file():
            continue
        if relative.parts[0] == "assets":
            relative = relative.relative_to("assets")
        destination = install_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def install_resource(version: str, gui: str) -> None:
    from scripts.json_utils import remove_line_comments

    assets = working_dir / "assets"
    # OCR 目录受 Git 忽略；不可混用不完整的本地模型和子模块文件。
    names = ("det.onnx", "rec.onnx", "keys.txt")
    models = assets / "resource/base/model/ocr"
    if not all((models / name).is_file() and (models / name).stat().st_size for name in names):
        models = assets / "MaaCommonAssets/OCR/ppocr_v5/zh_cn"
    destination = install_path / "resource/base/model/ocr"
    destination.mkdir(parents=True, exist_ok=True)
    for name in names:
        require_file(models / name)
        shutil.copy2(models / name, destination)
    shutil.copy2(assets / "logo.ico", install_path)

    raw = (assets / "interface.json").read_text(encoding="utf-8-sig")
    interface = json.loads(remove_line_comments(raw))
    interface["version"] = version
    if platform == "win":
        interface["agent"]["child_exec"] = "python/python.exe"
        interface["agent"]["child_args"] = ["agent/main.py"]
    else:
        interface["agent"]["child_exec"] = "{PROJECT_DIR}/python/python.exe"
        interface["agent"]["child_args"] = ["{PROJECT_DIR}/agent/main.py"]
    if gui == "mxu":
        for key in ("mirrorchyan_rid", "mirrorchyan_multiplatform", "github"):
            interface.pop(key, None)
    (install_path / "interface.json").write_text(json.dumps(interface, ensure_ascii=False, indent=4), encoding="utf-8")


def install_chores() -> None:
    for name in ("README.md", "LICENSE", "CONTACT"):
        shutil.copy2(working_dir / name, install_path)


def install_agent() -> None:
    agent_main = install_path / "agent" / "main.py"
    text = agent_main.read_text(encoding="utf-8")
    text, count = re.subn(
        r"^([ \t]*)#[ \t]*init_python_env\(\)[ \t]*$", r"\1init_python_env()", text, flags=re.MULTILINE
    )
    if count != 1:
        raise ValueError(f"{agent_main} 需要且仅需一个被注释的 init_python_env() 调用，实际为 {count}")
    agent_main.write_text(text, encoding="utf-8")


# 安装 embeddable python(仅适用于 Windows)
def install_embed_python():
    if platform != "win":
        print(f"当前平台为 {platform} {arch}, 暂不支持 embeddable python 安装")
        return

    from scripts.windows_python import PYTHON_VERSION, target_for, validate_interpreter

    target_for(arch)
    archive = working_dir / "resource" / "embeddable_python_zip" / f"python-{PYTHON_VERSION}-embed-{arch}.zip"
    directory = install_path / "python"
    directory.mkdir(parents=True)
    shutil.unpack_archive(archive, directory, "zip")
    with (directory / "python313._pth").open("a", encoding="utf-8") as stream:
        stream.write("\nimport site\n..\\agent\n")
    validate_interpreter(directory, arch)


# 拷贝 python wheels 以及 get-pip.py 和 pyproject.toml
def copy_python_wheels():
    if platform != "win":
        print(f"当前平台为 {platform} {arch}, 跳过 wheels 拷贝步骤")
        return

    from scripts.windows_python import target_for, validate_get_pip, validate_wheels

    wheels = working_dir / "resource" / "wheels" / target_for(arch).wheel_dir
    get_pip = working_dir / "resource" / "get-pip.py"
    pyproject = working_dir / "pyproject.toml"
    validate_get_pip(get_pip, arch)
    validate_wheels(wheels, pyproject, arch)

    destination = install_path / "deps" / "wheels"
    destination.mkdir(parents=True)
    for wheel in wheels.glob("*.whl"):
        shutil.copy2(wheel, destination)
    shutil.copy2(get_pip, install_path / "deps")
    shutil.copy2(pyproject, install_path)


def assemble(version: str, system: str, target_arch: str, gui: str, staging: Path, *, copy_gui: bool = True) -> None:
    """仅从项目根读取公共资源，SDK、所选 GUI 和写入目录均属于当前目标。"""
    global platform, arch, install_path
    if gui == "mxu" and system != "win":
        raise ValueError("MXU 仅支持 Windows")
    platform, arch = system, target_arch
    install_path = staging / "install"
    if install_path.exists() and any(install_path.iterdir()):
        raise FileExistsError(f"装配目录非空，请使用独立的空目录: {install_path}")
    install_path.mkdir(exist_ok=True)
    install_gui(staging / gui.upper(), gui, copy_gui)
    install_deps(staging / "deps", gui, copy_gui)
    copy_project_sources()
    install_resource(version, gui)
    install_chores()
    install_agent()
    install_embed_python()
    copy_python_wheels()

    print(f"Install to {install_path} successfully.")


def main() -> None:
    parser = argparse.ArgumentParser(description="装配桌面包到 install/")
    parser.add_argument("version", nargs="?", default="v0.0.1")
    parser.add_argument("platform", nargs="?", default="win", choices=("win", "linux", "macos"))
    parser.add_argument("arch", nargs="?", default="x86_64", choices=("x86_64", "aarch64"))
    parser.add_argument("--gui", choices=("mfa", "mxu"), help="装配预编译客户端；省略则由 CI 另行复制源码版 MFA")
    args = parser.parse_args()
    assemble(args.version, args.platform, args.arch, args.gui or "mfa", working_dir, copy_gui=args.gui is not None)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"[ERROR] {exc}")
