"""Windows 离线输入的只读检查。不得导入或执行解压包、wheel 中的代码。"""

from __future__ import annotations

import ast
import csv
import mmap
import re
import tomllib
from email.parser import BytesHeaderParser
from io import TextIOWrapper
from pathlib import Path
from typing import BinaryIO, NamedTuple
from zipfile import BadZipFile, ZipFile

PYTHON_VERSION = "3.13.7"
BOOTSTRAP = ("pip", "setuptools", "wheel")


class Target(NamedTuple):
    platform: str
    wheel_dir: str
    machine: int
    platform_machine: str


TARGETS = {
    "x86_64": Target("win_amd64", "win-x64", 0x8664, "AMD64"),
    "aarch64": Target("win_arm64", "win-arm64", 0xAA64, "ARM64"),
}


def target_for(arch: str) -> Target:
    if arch not in TARGETS:
        raise ValueError(f"不支持的 Windows Python 架构: {arch}")
    return TARGETS[arch]


def _check_pe(stream: BinaryIO, name: str, arch: str) -> None:
    target = target_for(arch)
    header = stream.read(64)
    if len(header) != 64 or not header.startswith(b"MZ"):
        raise ValueError(f"{arch}: {name} 缺少 DOS 头")
    offset = int.from_bytes(header[60:64], "little")
    stream.seek(offset)
    pe = stream.read(6)
    if len(pe) != 6 or not pe.startswith(b"PE\0\0"):
        raise ValueError(f"{arch}: {name} 缺少 PE 头")
    machine = int.from_bytes(pe[4:], "little")
    if machine != target.machine:
        raise ValueError(f"{arch}: {name} PE Machine={machine:#06x}，应为 {target.machine:#06x}")


def validate_pe(path: Path, arch: str) -> None:
    try:
        with path.open("rb") as stream:
            _check_pe(stream, str(path), arch)
    except OSError as exc:
        raise ValueError(f"{arch}: 无法读取 {path}: {exc}") from exc


def validate_interpreter(directory: Path, arch: str) -> None:
    try:
        for name in ("python.exe", "python313.dll"):
            path = directory / name
            validate_pe(path, arch)
            # 官方嵌入版 PE 版本资源，不依赖可执行该架构的宿主。
            with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if data.find(f"FileVersion\0\0{PYTHON_VERSION}\0".encode("utf-16le")) < 0:
                    raise ValueError(f"{arch}: {path} 不是 CPython {PYTHON_VERSION}")
        # ctypes 加载 MaaFramework；pip 依赖 socket、hashlib 和 SSL，即使只从本地安装。
        suffix = "-arm64" if arch == "aarch64" else ""
        required = {
            "python3.dll",
            "vcruntime140.dll",
            "_ctypes.pyd",
            "libffi-8.dll",
            "_socket.pyd",
            "select.pyd",
            "_ssl.pyd",
            "_hashlib.pyd",
            f"libssl-3{suffix}.dll",
            f"libcrypto-3{suffix}.dll",
        }
        required.update(module.name for module in directory.glob("*.pyd"))
        for name in sorted(required):
            validate_pe(directory / name, arch)
        stdlib = directory / "python313.zip"
        with ZipFile(stdlib) as archive:
            if "encodings/__init__.pyc" not in archive.namelist():
                raise ValueError(f"{arch}: {stdlib} 缺少 encodings")
        pth = directory / "python313._pth"
        lines = pth.read_text(encoding="utf-8").splitlines()
        paths = {line for line in lines if line.strip() and not line.startswith("#")}
        allowed = {"python313.zip", ".", "import site", r"..\agent"}
        if paths != allowed:
            raise ValueError(f"{arch}: {pth} 缺少 {sorted(allowed - paths)}，不允许的条目 {sorted(paths - allowed)}")
    except (OSError, BadZipFile, UnicodeError) as exc:
        raise ValueError(f"{arch}: {directory} 的嵌入式 Python 输入无效: {exc}") from exc


def read_project_dependencies(pyproject: Path) -> list[str]:
    with pyproject.open("rb") as stream:
        dependencies = tomllib.load(stream).get("project", {}).get("dependencies")
    if not isinstance(dependencies, list) or not dependencies or not all(isinstance(d, str) for d in dependencies):
        raise ValueError(f"{pyproject} 缺少有效的 project.dependencies")
    return dependencies


def _validate_record(wheel: ZipFile, files: list[str], record: str) -> None:
    if record not in files:
        raise ValueError(f"缺少 {record}")
    remaining = {name for name in files if not name.endswith("/")}
    try:
        with wheel.open(record) as stream, TextIOWrapper(stream, encoding="utf-8", newline="") as text:
            for row in csv.reader(text, strict=True):
                if len(row) != 3 or row[0] not in remaining:
                    raise ValueError(f"{record} 条目无效或重复: {row}")
                name, _, size = row
                if size and size != str(wheel.getinfo(name).file_size):
                    raise ValueError(f"{record} 的 {name} 大小不符")
                remaining.remove(name)
    except (UnicodeError, csv.Error) as exc:
        raise ValueError(f"{record} 格式无效: {exc}") from exc
    remaining.difference_update((record + ".jws", record + ".p7s"))
    if remaining:
        raise ValueError(f"{record} 缺少条目: {min(remaining)}")


def _wheel_metadata(path: Path, arch: str, name: str):
    with ZipFile(path) as wheel:
        files = wheel.namelist()
        metadata = [n for n in files if n.endswith(".dist-info/METADATA") and n.count("/") == 1]
        if len(metadata) != 1:
            raise ValueError("应有唯一的 .dist-info/METADATA")
        info = metadata[0].removesuffix("METADATA")
        if info + "WHEEL" not in files:
            raise ValueError(f"缺少 {info}WHEEL")
        parser = BytesHeaderParser()
        headers = parser.parsebytes(wheel.read(metadata[0]))
        wheel_headers = parser.parsebytes(wheel.read(info + "WHEEL"))
        versions = wheel_headers.get_all("Wheel-Version", [])
        if len(versions) != 1 or not re.fullmatch(r"1\.[0-9]+", versions[0]):
            raise ValueError(f"{info}WHEEL 缺少或不支持 Wheel-Version: {versions}")
        _validate_record(wheel, files, info + "RECORD")
        tags = wheel_headers.get_all("Tag", [])
        # 只检查会被 Python 加载的扩展和框架入口，不把多架构再发行文件当作入口。
        entries = [n for n in files if n.lower().endswith(".pyd")]
        if name == "maafw":
            entries.extend(["maa/bin/MaaFramework.dll", "maa/bin/MaaAgentServer.dll", "maa/bin/MaaToolkit.dll"])
        for entry in entries:
            if entry not in files:
                raise ValueError(f"缺少 {entry}")
            with wheel.open(entry) as stream:
                _check_pe(stream, entry, arch)
        return headers, tags, bool(entries)


def validate_wheels(directory: Path, pyproject: Path, arch: str) -> None:
    """按目标环境核对离线依赖闭包，不查询构建机上已安装的发行包。"""
    # 项目已依赖 pip；复用构建机 pip 的 PEP 440/508 实现，不从待验包导入 packaging。
    # 这是 pip 私有接口，升级 pip 时需复验此处的标签和 marker 处理。
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.specifiers import SpecifierSet
    from pip._vendor.packaging.tags import compatible_tags, cpython_tags, parse_tag
    from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
    from pip._vendor.packaging.version import Version

    target = target_for(arch)
    platforms = [target.platform]
    supported = set(cpython_tags((3, 13), abis=["cp313"], platforms=platforms))
    supported.update(compatible_tags((3, 13), interpreter="cp313", platforms=platforms))
    environment = {
        "implementation_name": "cpython",
        "implementation_version": PYTHON_VERSION,
        "os_name": "nt",
        "platform_machine": target.platform_machine,
        "platform_python_implementation": "CPython",
        "platform_system": "Windows",
        "python_full_version": PYTHON_VERSION,
        "python_version": "3.13",
        "sys_platform": "win32",
    }
    source = pyproject
    try:
        dependencies = read_project_dependencies(pyproject)
        pending = [(Requirement(req), source, "") for req in (*dependencies, *BOOTSTRAP)]
        wheels = {}
        for source in directory.glob("*.whl"):
            name, version, _, tags = parse_wheel_filename(source.name)
            if not tags & supported or any(tag.platform not in ("any", target.platform) for tag in tags):
                raise ValueError(f"不兼容 CPython {PYTHON_VERSION} {target.platform}")
            if name in wheels:
                raise ValueError(f"与 {wheels[name][0]} 重复，请使用干净的 wheel 目录")
            headers, declared, native = _wheel_metadata(source, arch, name)
            if tags != {tag for line in declared for tag in parse_tag(line)}:
                raise ValueError("WHEEL 标签与文件名不一致")
            if native and any(tag.platform == "any" for tag in tags):
                raise ValueError("原生扩展不能使用通用平台标签")
            if canonicalize_name(headers.get("Name", "")) != name or Version(headers.get("Version", "")) != version:
                raise ValueError("METADATA 名称或版本与文件名不一致")
            if not SpecifierSet(headers.get("Requires-Python", "")).contains(PYTHON_VERSION):
                raise ValueError(f"Requires-Python 不兼容 {PYTHON_VERSION}")
            wheels[name] = source, version, [Requirement(r) for r in headers.get_all("Requires-Dist", [])]

        visited = set()
        while pending:
            req, source, extra = pending.pop()
            if req.marker and not req.marker.evaluate({**environment, "extra": extra}):
                continue
            name = canonicalize_name(req.name)
            if name not in wheels:
                raise ValueError(f"{directory} 缺少 {req} 对应的 wheel")
            wheel, version, requires = wheels[name]
            if req.url or not req.specifier.contains(version, prereleases=True):
                raise ValueError(f"{wheel} 无法离线满足 {req}")
            for selected in {"", *req.extras}:
                if (name, selected) not in visited:
                    visited.add((name, selected))
                    pending.extend((child, wheel, selected) for child in requires)
    except (OSError, ValueError, BadZipFile) as exc:
        raise ValueError(f"{arch}: {source}: {exc}") from exc


def _has_pip_entry(tree: ast.Module) -> bool:
    # 只沿脚本入口的本地调用查找 pip 启动方式，不执行下载物或导入其中的模块。
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    pending = []
    for node in tree.body:
        match node:
            case ast.If(
                test=ast.Compare(left=ast.Name(id="__name__"), ops=[ast.Eq()], comparators=[ast.Constant("__main__")])
            ):
                pending.extend(node.body)
    while pending:
        block = pending.pop()
        pip_entries = {
            alias.asname or alias.name
            for node in ast.walk(block)
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("pip.")
            for alias in node.names
            if alias.name == "main"
        }
        for node in ast.walk(block):
            match node:
                case ast.Call(func=ast.Name(id=name)):
                    if name in pip_entries:
                        return True
                    if name in functions:
                        pending.append(functions.pop(name))
                case ast.Call(func=ast.Attribute(attr="run_module"), args=[ast.Constant("pip"), *_]):
                    return True
    return False


def validate_get_pip(path: Path, arch: str) -> None:
    try:
        tree = ast.parse(path.read_bytes(), filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise ValueError(f"{arch}: 无法解析 {path}: {exc}") from exc
    if not _has_pip_entry(tree):
        raise ValueError(f"{arch}: {path} 缺少 pip 引导入口")


def validate_python_package(root: Path, arch: str) -> None:
    validate_interpreter(root / "python", arch)
    validate_get_pip(root / "deps" / "get-pip.py", arch)
    validate_wheels(root / "deps" / "wheels", root / "pyproject.toml", arch)
