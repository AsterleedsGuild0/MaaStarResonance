import json
import re
import shutil
import sys
from pathlib import Path

working_dir = (Path(__file__).parent / "..").resolve()
if str(working_dir) not in sys.path:
    sys.path.insert(0, str(working_dir))
install_path = working_dir / Path("install")
if len(sys.argv) > 1:
    version = sys.argv[1]
    print(f"[install] 使用传入的版本号: {version}")
else:
    version = "v0.0.1"
    print(f"[install] 未传入版本号，使用默认值: {version}")

if len(sys.argv) > 2:
    platform = sys.argv[2]
    print(f"[install] 使用传入的平台标识: {platform}")
else:
    platform = "windows"
    print(f"[install] 未传入平台标识，使用默认值: {platform}")

if len(sys.argv) > 3:
    arch = sys.argv[3]
    print(f"[install] 使用传入的体系结构: {arch}")
else:
    arch = "x86_64"
    print(f"[install] 未传入体系结构，使用默认值: {arch}")


def install_deps():
    if not (working_dir / "deps" / "bin").exists():
        print('Please download the MaaFramework to "deps" first.')
        print('请先下载 MaaFramework 到 "deps"。')
        sys.exit(1)

    shutil.copytree(
        working_dir / "deps" / "bin",
        install_path,
        ignore=shutil.ignore_patterns(
            "*MaaDbgControlUnit*",
            "*MaaThriftControlUnit*",
            "*MaaRpc*",
            "*MaaHttp*",
        ),
        dirs_exist_ok=True,
    )
    shutil.copytree(
        working_dir / "deps" / "share" / "MaaAgentBinary",
        install_path / "MaaAgentBinary",
        dirs_exist_ok=True,
    )


def install_resource():
    from scripts.init_develop_environment import check_ocr_model_directory
    from scripts.json_utils import strip_interface_json_comments

    check_ocr_model_directory()

    shutil.copytree(
        working_dir / "assets" / "resource",
        install_path / "resource",
        dirs_exist_ok=True,
    )
    shutil.copy2(
        working_dir / "assets" / "interface.json",
        install_path,
    )
    shutil.copy2(
        working_dir / "assets" / "logo.ico",
        install_path,
    )

    ## 先将 assets/interface.json  中的 // 注释全部去掉
    strip_interface_json_comments(install_path / "interface.json")

    with open(install_path / "interface.json", "r", encoding="utf-8") as f:
        interface = json.load(f)

    interface["version"] = version
    interface["agent"]["child_exec"] = "{PROJECT_DIR}/python/python.exe"
    interface["agent"]["child_args"] = ["{PROJECT_DIR}/agent/main.py"]

    with open(install_path / "interface.json", "w", encoding="utf-8") as f:
        json.dump(interface, f, ensure_ascii=False, indent=4)


def install_chores():
    shutil.copy2(
        working_dir / "README.md",
        install_path,
    )
    shutil.copy2(
        working_dir / "LICENSE",
        install_path,
    )


def install_agent():
    shutil.copytree(
        working_dir / "agent",
        install_path / "agent",
        dirs_exist_ok=True,
    )
    # 取消 agent/main.py 中的 init_python_env 调用
    agent_main = install_path / "agent" / "main.py"
    if agent_main.exists():
        try:
            text = agent_main.read_text(encoding="utf-8")
            pattern = r"^([ \t]*)#\s*init_python_env\(\)"
            replacement = r"\1init_python_env()"
            new_text = re.sub(pattern, replacement, text, flags=re.MULTILINE)
            if new_text != text:
                agent_main.write_text(new_text, encoding="utf-8")
                print("已取消 agent/main.py 中的 init_python_env() 注释")
            else:
                print("agent/main.py 中未找到被注释的 init_python_env()")
        except Exception as e:
            print(f"修改 agent/main.py 失败: {e}")
    else:
        print("未找到 agent/main.py，无法取消注释 init_python_env()")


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


if __name__ == "__main__":
    install_deps()
    install_resource()
    install_chores()
    install_agent()
    install_embed_python()
    copy_python_wheels()

    print(f"Install to {install_path} successfully.")
