"""检查解压后的 Windows 桌面包。默认只读，--runtime 会在干净的可丢弃副本中安装离线依赖。"""

from __future__ import annotations

import argparse
import ast
import ctypes
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from zipfile import BadZipFile, ZipFile

FRAMEWORK_VERSION = "v6.1.0-rc.1"
WHEEL_VERSION = "6.1.0rc1"
GUI_EXE = {"mfa": "MFAAvalonia.exe", "mxu": "mxu.exe"}
RID = {"x86_64": "win-x64", "aarch64": "win-arm64"}
BUILTINS = ("attach", "constant", "custom", "utils")


def _require(path: Path) -> Path:
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"{path}: missing or empty file")
    return path


def _check_mfa_startup(root: Path) -> None:
    _require(root / "MFAAvalonia.dll")
    _require(root / "MFAAvalonia.deps.json")
    config = _require(root / "MFAAvalonia.runtimeconfig.json")
    try:
        options = json.loads(config.read_text(encoding="utf-8-sig"))["runtimeOptions"]
        hooks = options.get("configProperties", {}).get("STARTUP_HOOKS", "").split(";")
    except (KeyError, ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"{config}: invalid .NET runtime options: {exc}") from exc
    if "libloader" in hooks:
        _require(root / "libloader.dll")
    core = root / "MFAAvalonia.Core.dll"
    _require(root / "libs" / core.name if "libloader" in hooks and not core.is_file() else core)


def _check_gui(root: Path, gui: str, arch: str) -> list[Path]:
    from scripts.windows_python import validate_pe

    validate_pe(_require(root / GUI_EXE[gui]), arch)
    other = "mxu" if gui == "mfa" else "mfa"
    for name in (GUI_EXE[other], "maafw" if gui == "mfa" else "MaaFramework.dll"):
        if (root / name).exists():
            raise ValueError(f"{root / name}: mixed {other} and {gui} layouts")

    sdk = root / "maafw" if gui == "mxu" else root
    helpers = sdk / "MaaAgentBinary"
    _require(helpers / "maatouch/universal/maatouch")
    for abi in ("x86", "x86_64", "armeabi", "armeabi-v7a", "arm64-v8a"):
        _require(helpers / "minitouch" / abi / "minitouch")

    # 预编译 MFA 优先使用 RID 副本；CI 的 dotnet publish 可能将原生库平铺或放进 libs。
    # 每份都单独核验，不允许正确的根目录 SDK 掩盖错版的客户端运行库。
    runtimes = [sdk]
    if gui == "mfa":
        _check_mfa_startup(root)
        if (root / "runtimes").exists():
            runtimes.insert(0, root / "runtimes" / RID[arch] / "native")
        if (root / "libs/MaaFramework.dll").exists():
            runtimes.insert(0, root / "libs")
    for directory in runtimes:
        for dll in (
            "MaaFramework",
            "MaaToolkit",
            "MaaAgentClient",
            "MaaAdbControlUnit",
            "MaaControlUnit",
            "MaaUtils",
            "opencv_world4_maa",
            "onnxruntime_maa",
            "fastdeploy_ppocr_maa",
        ):
            validate_pe(_require(directory / f"{dll}.dll"), arch)
    return runtimes


def _check_interface(root: Path, gui: str) -> dict[str, list[str]]:
    from scripts.json_utils import remove_line_comments

    pi = _require(root / "interface.json")
    try:
        data = json.loads(pi.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{pi}: {exc}") from exc
    if not isinstance(data, dict) or data.get("interface_version") != 2 or not data.get("version"):
        raise ValueError(f"{pi}: expected PI v2 with a project version")
    if data.get("name") != "MaaStarResonance":
        raise ValueError(f"{pi}: expected project name MaaStarResonance")
    controllers = data.get("controller")
    if not isinstance(controllers, list) or not any(
        isinstance(controller, dict)
        and controller.get("type") == "Adb"
        and isinstance(controller.get("name"), str)
        and controller["name"].strip()
        for controller in controllers
    ):
        raise ValueError(f"{pi}: missing named Adb controller")
    if data.get("agent") != {"child_exec": "python/python.exe", "child_args": ["agent/main.py"]}:
        raise ValueError(f"{pi}: expected agent command python/python.exe agent/main.py")
    if gui == "mxu":
        for field in ("github", "mirrorchyan_rid", "mirrorchyan_multiplatform"):
            if field in data:
                raise ValueError(f"{pi}: MXU preview must not contain {field}")
    for field, name in (("icon", "logo.ico"), ("license", "LICENSE"), ("contact", "CONTACT")):
        if data.get(field) != name:
            raise ValueError(f"{pi}: {field} must point to {name}")
        _require(root / name)
    resources = data.get("resource")
    if (
        not isinstance(resources, list)
        or not resources
        or any(
            not isinstance(entry, dict) or entry.get("path") not in (["./resource/base"], ["resource/base"])
            for entry in resources
        )
    ):
        raise ValueError(f"{pi}: expected resource path ./resource/base")
    tasks = data.get("task")
    if not isinstance(tasks, list) or not tasks or not isinstance(data.get("option"), dict):
        raise ValueError(f"{pi}: missing tasks or options")
    if any(not isinstance(task, dict) or not isinstance(task.get("entry"), str) for task in tasks):
        raise ValueError(f"{pi}: invalid task entry")

    base = root / "resource/base"
    for model in ("det.onnx", "rec.onnx", "keys.txt"):
        _require(base / "model/ocr" / model)
    if not any((base / "image").rglob("*.png")):
        raise ValueError(f"{base / 'image'}: missing PNG templates")
    missing = {task["entry"] for task in tasks}
    callbacks: dict[str, set[str]] = {"action": set(), "recognition": set()}
    for path in (base / "pipeline").rglob("*.json"):
        try:
            nodes = json.loads(remove_line_comments(path.read_text(encoding="utf-8-sig")))
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
        if not isinstance(nodes, dict):
            raise ValueError(f"{path}: expected a pipeline object")
        missing.difference_update(nodes)
        for node in nodes.values():
            if not isinstance(node, dict):
                continue
            for kind, names in callbacks.items():
                operation = node.get(kind)
                params = operation.get("param", {}) if isinstance(operation, dict) else node
                if isinstance(params, dict) and (name := params.get(f"custom_{kind}")):
                    if not isinstance(name, str):
                        raise ValueError(f"{path}: invalid custom_{kind} name")
                    names.add(name)
    if missing:
        raise ValueError(f"{base / 'pipeline'}: missing {pi.name} entries: {sorted(missing)}")
    print(f"PI version={data['version']} tasks={len(tasks)} options={len(data['option'])}")
    return {kind: sorted(names) for kind, names in callbacks.items()}


def _check_agent(root: Path, callbacks: dict[str, list[str]]) -> None:
    for name in ("agent/plugins", "scripts/config.toml", "config", "debug", "logs", ".pyproject_hash"):
        if (root / name).exists():
            raise ValueError(f"{root / name}: not allowed in a clean desktop package")
    _require(root / "README.md")
    _require(root / "agent/module_loader.py")
    for name in ("", *BUILTINS):
        init = root / "agent" / name / "__init__.py"
        if not init.is_file():
            raise ValueError(f"{init}: missing built-in package")
    # 静态阶段不导入 Agent。先找出因源码漏装而不存在的回调，运行阶段再核验原生注册结果。
    custom = root / "agent/custom"
    missing = {f"custom_{kind}": set(names) for kind, names in callbacks.items()}
    for source in custom.rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8-sig"), filename=str(source))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for decorator in node.decorator_list:
                    match decorator:
                        case ast.Call(func=ast.Attribute(attr=method), args=[ast.Constant(value=name)]):
                            if method in missing:
                                missing[method].discard(name)
    for kind, names in missing.items():
        if names:
            raise ValueError(f"{custom}: missing {kind} implementations: {sorted(names)}")
    path = _require(root / "agent/main.py")
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    for function in tree.body:
        if isinstance(function, ast.FunctionDef) and function.name == "main":
            for statement in function.body:
                match statement:
                    case ast.Expr(value=ast.Call(func=ast.Name(id="init_python_env"))):
                        return
    raise ValueError(f"{path}: main() must call init_python_env()")


def _verify_native(actual: Path, expected: Path, version: str) -> None:
    if actual != expected or not actual.is_relative_to(Path.cwd()):
        raise ValueError(f"{expected}: loaded unexpected native library {actual}")
    if version != FRAMEWORK_VERSION:
        raise ValueError(f"{actual}: MaaVersion={version}, expected {FRAMEWORK_VERSION}")
    print(f"MaaVersion={version} library={actual}")


def _check_native(library: ctypes.CDLL, expected: Path) -> None:
    # _name 只记录传给 LoadLibrary 的名字。通过实际句柄查询 Windows 最终映射的文件。
    filename = ctypes.create_unicode_buffer(32768)
    if not ctypes.windll.kernel32.GetModuleFileNameW(ctypes.c_void_p(library._handle), filename, len(filename)):
        raise ctypes.WinError()
    library.MaaVersion.restype = ctypes.c_char_p
    _verify_native(Path(filename.value).resolve(), expected, library.MaaVersion().decode())


def _register(root: Path, required: dict[str, list[str]]) -> None:
    from maa.agent.agent_server import AgentServer
    from maa.library import Library

    from agent.module_loader import load_modules

    _check_native(Library.agent_server(), root / "python/Lib/site-packages/maa/bin/MaaAgentServer.dll")
    for name in BUILTINS:
        directory = root / "agent" / name
        loaded = load_modules(str(directory), f"agent.{name}")
        # load_modules 会记录并吞掉导入异常，不能仅凭它正常返回判定成功。
        expected = {
            ".".join(path.relative_to(root).with_suffix("").parts)
            for path in directory.rglob("*.py")
            if not path.name.startswith("_")
        }
        missing = expected.difference(module.name for module in loaded)
        if missing:
            raise ValueError(f"{directory}: failed to load {sorted(missing)}")
    for kind, registered in (
        ("action", AgentServer._custom_action_holder),
        ("recognition", AgentServer._custom_recognition_holder),
    ):
        missing = set(required[kind]).difference(registered)
        if missing or not registered:
            raise ValueError(f"agent/custom: missing registered {kind}: {sorted(missing)}")
        print(f"registered {kind}={len(registered)}")


def _verify_distribution(site: Path, version: str) -> None:
    # 官方 wheel 文件名是 6.1.0rc1，METADATA 的 Version 则是 v6.1.0-rc.1。
    from pip._vendor.packaging.version import Version

    if Version(version) != Version(WHEEL_VERSION):
        raise ValueError(f"{site}: maafw={version}, expected {WHEEL_VERSION}")
    print(f"maafw={version} dependencies={site}")


def _probe(stage: str, argument: str) -> None:
    """仅由解压目录中的独立解释器执行；不调用 main、插件加载器或 IPC 入口。"""
    root = Path.cwd()
    python = root / "python"
    if Path(sys.executable).resolve() != python / "python.exe" or sys.version_info[:3] != (3, 13, 7):
        raise ValueError(f"expected embedded Python 3.13.7, got {sys.executable} {sys.version}")
    for path in sys.path:
        if not Path(path).resolve().is_relative_to(root):
            raise ValueError(f"unexpected external Python path: {path}")
    print(f"probe={stage} pid={os.getpid()} python={platform.python_version()} executable={sys.executable}", flush=True)
    if stage == "gui":
        dll = Path(argument) / "MaaFramework.dll"
        _check_native(ctypes.WinDLL(str(dll)), dll)
        return
    site = python / "Lib/site-packages"
    if stage == "resource":
        from maa.library import Library
        from maa.resource import Resource

        _check_native(Library.framework(), site / "maa/bin/MaaFramework.dll")
        bundle = root / "resource/base"
        resource = Resource()
        # 验包只验证资源能否加载，不能依赖构建机的 GPU 驱动和着色器缓存。
        if not resource.use_cpu():
            raise ValueError(f"{bundle}: cannot select CPU inference")
        if not resource.post_bundle(bundle).wait().status.succeeded:
            raise ValueError(f"{bundle}: resource load failed")
        print(f"resource loaded: {bundle} (CPU)")
        return

    sys.path.insert(0, str(root))
    from agent.main import calculate_file_hash, init_python_env

    marker = root / ".pyproject_hash"
    previous = marker.stat().st_mtime_ns if stage == "second" else None
    init_python_env()
    if marker.read_text().strip() != calculate_file_hash(root / "pyproject.toml"):
        raise ValueError(f"{marker}: dependency initialization incomplete")
    if previous is not None and marker.stat().st_mtime_ns != previous:
        raise ValueError(f"{marker}: dependencies reinstalled on second startup")
    for name in ("loguru", "maa", "pip", "rapidfuzz", "tzdata", "numpy"):
        origin = Path(importlib.import_module(name).__file__).resolve()
        if not origin.is_relative_to(site):
            raise ValueError(f"{name}: imported outside packaged site-packages: {origin}")
    _verify_distribution(site, importlib.metadata.version("maafw"))
    if stage == "second":
        _register(root, json.loads(argument))


def _check_agent_client(root: Path, runtimes: list[Path]) -> None:
    # MaaAgentClient.dll 不导出 MaaVersion。两种架构的官方 SDK 与同版 wheel 均逐字节相同。
    wheels = root / "deps/wheels"
    wheel = next((path for path in wheels.glob("*.whl") if path.name.lower().startswith("maafw-")), None)
    if wheel is None:
        raise ValueError(f"{wheels}: missing maafw wheel")
    try:
        with ZipFile(wheel) as archive, archive.open("maa/bin/MaaAgentClient.dll") as stream:
            expected = hashlib.file_digest(stream, "sha256").digest()
    except (KeyError, BadZipFile) as exc:
        raise ValueError(f"{wheel}: cannot read maa/bin/MaaAgentClient.dll: {exc}") from exc
    for directory in runtimes:
        actual = directory / "MaaAgentClient.dll"
        with actual.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").digest() != expected:
                raise ValueError(f"{actual}: AgentClient differs from {wheel.name}")
        print(f"AgentClient matches {wheel.name}: {actual}")


def _run_runtime(root: Path, arch: str, runtimes: list[Path], callbacks: dict[str, list[str]]) -> None:
    machine = platform.machine().lower()
    if sys.platform != "win32" or {"amd64": "x86_64", "arm64": "aarch64"}.get(machine, machine) != arch:
        raise ValueError(f"--runtime needs native Windows {arch}, got {sys.platform} {machine}")
    site = root / "python/Lib/site-packages"
    if site.exists() and any(site.iterdir()):
        raise ValueError(f"{site}: --runtime requires a fresh extraction")
    windows = os.environ["SystemRoot"]
    with tempfile.TemporaryDirectory() as temporary:
        env = {
            "SystemRoot": windows,
            "WINDIR": windows,
            "PATH": os.pathsep.join((str(root / "python"), str(Path(windows) / "System32"))),
            "PIP_CONFIG_FILE": os.devnull,
            "PIP_NO_INDEX": "1",
            "PIP_NO_CACHE_DIR": "1",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
            **dict.fromkeys(("USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"), temporary),
        }
        command = [
            str(root / "python/python.exe"),
            "-I",
            "-B",
            "-X",
            "utf8",
            "-c",
            "import runpy, sys; runpy.run_path(sys.argv[1])['_probe'](*sys.argv[2:])",
            str(Path(__file__).resolve()),
        ]
        for directory in runtimes:
            subprocess.run([*command, "gui", str(directory)], cwd=root, env=env, check=True)
        subprocess.run([*command, "first", ""], cwd=root, env=env, check=True)
        subprocess.run([*command, "second", json.dumps(callbacks)], cwd=root, env=env, check=True)
        subprocess.run([*command, "resource", ""], cwd=root, env=env, check=True, timeout=90)


def main(argv: list[str] | None = None) -> int:
    from scripts.windows_python import validate_python_package

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--gui", choices=GUI_EXE, required=True)
    parser.add_argument("--arch", choices=RID, required=True)
    parser.add_argument("--runtime", action="store_true", help="仅在同架构 Windows 的全新可丢弃副本中运行")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        callbacks = _check_interface(root, args.gui)
        _check_agent(root, callbacks)
        runtimes = _check_gui(root, args.gui, args.arch)
        validate_python_package(root, args.arch)
        project = root / "pyproject.toml"
        dependencies = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["dependencies"]
        if f"maafw=={WHEEL_VERSION}" not in dependencies:
            raise ValueError(f"{project}: expected maafw=={WHEEL_VERSION}")
        _check_agent_client(root, runtimes)
    except (ValueError, OSError, SyntaxError) as exc:
        print(f"[static] FAIL: {exc}\n[runtime] NOT RUN", file=sys.stderr)
        return 1
    print(f"[static] PASS gui={args.gui} arch={args.arch} root={root}", flush=True)
    if not args.runtime:
        print("[runtime] NOT RUN (requires --runtime)")
        return 0
    try:
        _run_runtime(root, args.arch, runtimes, callbacks)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"[runtime] FAIL: {exc}", file=sys.stderr)
        return 1
    print("[runtime] PASS")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    raise SystemExit(main())
