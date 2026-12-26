"""用本地 wheel 索引覆盖 Windows 下载、装配及成品静态检查，不访问网络。"""

import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.windows_python import validate_get_pip, validate_interpreter, validate_python_package, validate_wheels

ROOT = Path(__file__).resolve().parents[1]
AMD64 = 0x8664
ARM64 = 0xAA64
BOOTSTRAP = """\
def start():
    from pip._internal.cli.main import main as run_pip
    run_pip(["install", "pip"])

if __name__ == "__main__":
    start()
"""


def pe(machine, version="3.13.7"):
    header = b"MZ" + bytes(58) + struct.pack("<I4sH", 64, b"PE\0\0", machine)
    return header + f"FileVersion\0\0{version}\0".encode("utf-16le")


def wheel(
    directory, name, version="1.0", tag="py3-none-any", requires=(), binaries=None, *, format_version="1.0", record=True
):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}-{version}-{tag}.whl"
    info = f"{name}-{version}.dist-info"
    metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
    metadata += "".join(f"Requires-Dist: {requirement}\n" for requirement in requires)
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{info}/METADATA", metadata)
        header = f"Wheel-Version: {format_version}\n" if format_version else ""
        archive.writestr(f"{info}/WHEEL", f"{header}Tag: {tag}\n")
        for entry, machine in (binaries or {}).items():
            archive.writestr(entry, pe(machine))
        if record is not False:
            manifest = f"{info}/RECORD"
            rows = "\n".join(f"{entry},," for entry in [*archive.namelist(), manifest])
            archive.writestr(manifest, rows if record is True else record)
    return path


class WindowsPythonTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.resource = self.root / "resource"
        self.resource.mkdir()
        (self.resource / "get-pip.py").write_text(BOOTSTRAP, encoding="utf-8")
        self.pyproject = self.root / "pyproject.toml"
        self.pyproject.write_text(
            '[project]\ndependencies = ["pip>=25.3", "maafw==6.1.0rc1", "loguru>=0.7.3"]\n', encoding="utf-8"
        )
        self.index = self.root / "index"
        wheel(self.index, "pip", "25.3")
        wheel(self.index, "setuptools", requires=['optional; extra == "tests"'])
        wheel(self.index, "wheel", requires=["packaging>=24.0"])
        self.packaging = wheel(self.index, "packaging", "24.1")
        wheel(
            self.index,
            "loguru",
            "0.7.3",
            requires=['colorama; sys_platform == "win32"', 'win32-setctime; sys_platform == "win32"'],
        )
        wheel(self.index, "colorama")
        wheel(self.index, "win32_setctime")
        self.add_native("win_amd64", AMD64)

    def add_native(self, platform, machine):
        wheel(self.index, "numpy", "2.0", f"cp313-cp313-{platform}", binaries={"numpy/core.pyd": machine})
        wheel(
            self.index,
            "maafw",
            "6.1.0rc1",
            f"py3-none-{platform}",
            requires=["numpy"],
            binaries={f"maa/bin/{name}.dll": machine for name in ("MaaFramework", "MaaAgentServer", "MaaToolkit")},
        )

    def embed(self, arch, machine, version="3.13.7"):
        directory = self.resource / "embeddable_python_zip"
        directory.mkdir(exist_ok=True)
        stdlib = io.BytesIO()
        with ZipFile(stdlib, "w") as lib:
            lib.writestr("encodings/__init__.pyc", b"encodings")
        with ZipFile(directory / f"python-3.13.7-embed-{arch}.zip", "w") as archive:
            archive.writestr("python.exe", pe(machine, version))
            archive.writestr("python313.dll", pe(machine, version))
            archive.writestr("python313.zip", stdlib.getvalue())
            archive.writestr("python313._pth", "python313.zip\n.\n#import site\n")
            suffix = "-arm64" if machine == ARM64 else ""
            for name in (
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
            ):
                archive.writestr(name, pe(machine))

    def assemble(self, arch):
        with patch.object(sys, "argv", ["scripts/install.py", "test", "win", arch]):
            from scripts import install

        output = self.root / arch / "install"
        with patch.multiple(install, working_dir=self.root, install_path=output, platform="win", arch=arch):
            install.install_embed_python()
            install.copy_python_wheels()
        return output

    def test_download_and_assemble_each_target_from_local_index(self):
        self.add_native("win_arm64", ARM64)
        env = {
            **os.environ,
            "PIP_CONFIG_FILE": os.devnull,
            "PIP_NO_INDEX": "1",
            "PIP_FIND_LINKS": self.index.as_uri(),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        }
        for arch, machine, platform, folder in (
            ("x86_64", AMD64, "win_amd64", "win-x64"),
            ("aarch64", ARM64, "win_arm64", "win-arm64"),
        ):
            with self.subTest(arch=arch):
                self.embed(arch, machine)
                command = [sys.executable, str(ROOT / "scripts/download_wheels.py"), "--platform", platform]
                if arch == "x86_64":
                    command.extend(["--python-version", "3.13", "--abi", "cp313", "--dest", "resource/wheels/win-x64"])
                result = subprocess.run(command, cwd=self.root, env=env, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue((self.resource / "wheels" / folder / self.packaging.name).is_file())
                output = self.assemble(arch)
                validate_python_package(output, arch)
                wheels = output / "deps/wheels"
                self.assertTrue((wheels / f"numpy-2.0-cp313-cp313-{platform}.whl").is_file())
                self.assertEqual((output / "pyproject.toml").read_bytes(), self.pyproject.read_bytes())
                (output / "deps/get-pip.py").unlink()
                with self.assertRaisesRegex(ValueError, rf"{arch}.*get-pip.py"):
                    validate_python_package(output, arch)

    def test_arm64_never_borrows_x64_wheels(self):
        self.embed("aarch64", ARM64)
        wheels = self.resource / "wheels"
        wheels.mkdir()
        self.index.rename(wheels / "win-x64")
        with self.assertRaisesRegex(ValueError, "aarch64.*win-arm64.*wheel"):
            self.assemble("aarch64")

    def test_wrong_embedded_interpreter(self):
        self.embed("aarch64", AMD64)
        with self.assertRaisesRegex(ValueError, "aarch64.*python.exe.*0x8664"):
            self.assemble("aarch64")
        self.embed("x86_64", AMD64, "3.13.6")
        with self.assertRaisesRegex(ValueError, "x86_64.*python.exe.*3.13.7"):
            self.assemble("x86_64")

    def test_interpreter_requires_native_dependencies_and_isolated_search_path(self):
        self.embed("x86_64", AMD64)
        (self.resource / "wheels").mkdir()
        self.index.rename(self.resource / "wheels/win-x64")
        directory = self.assemble("x86_64") / "python"
        for name in ("_ctypes.pyd", "libffi-8.dll", "_ssl.pyd", "libcrypto-3.dll"):
            with self.subTest(name=name):
                path = directory / name
                path.unlink()
                with self.assertRaisesRegex(ValueError, f"x86_64.*{name}"):
                    validate_interpreter(directory, "x86_64")
                path.write_bytes(pe(ARM64))
                with self.assertRaisesRegex(ValueError, f"x86_64.*{name}.*0xaa64"):
                    validate_interpreter(directory, "x86_64")
                path.write_bytes(pe(AMD64))
        with (directory / "python313._pth").open("a", encoding="utf-8") as stream:
            stream.write("..\\..\\host-packages\n")
        with self.assertRaisesRegex(ValueError, "python313._pth.*host-packages"):
            validate_interpreter(directory, "x86_64")

    def test_bootstrap_requires_reachable_pip_entry_without_executing_script(self):
        path = self.resource / "get-pip.py"
        modern = """\
import runpy
def launch():
    runpy.run_module("pip", run_name="__main__", alter_sys=True)
if __name__ == "__main__":
    launch()
"""
        marker = self.root / "executed"
        path.write_text(f"open({str(marker)!r}, 'w').close()\n" + modern, encoding="utf-8")
        validate_get_pip(path, "aarch64")
        self.assertFalse(marker.exists())
        for content in ("<html>Bad Gateway</html>", "# placeholder", "print('pip')", modern.split("if __name__")[0]):
            with self.subTest(content=content):
                path.write_text(content, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "aarch64.*get-pip.py"):
                    validate_get_pip(path, "aarch64")

    def test_reject_wheels_uninstallable_by_pip(self):
        for record in (False, "", "malformed", "packaging-24.1.dist-info/RECORD,,"):
            with self.subTest(record=record):
                wheel(self.index, "packaging", "24.1", record=record)
                with self.assertRaisesRegex(ValueError, "x86_64.*packaging-24.1.*RECORD"):
                    validate_wheels(self.index, self.pyproject, "x86_64")
        for version in (None, "1.x", "2.0"):
            with self.subTest(version=version):
                wheel(self.index, "packaging", "24.1", format_version=version)
                with self.assertRaisesRegex(ValueError, "x86_64.*packaging-24.1.*Wheel-Version"):
                    validate_wheels(self.index, self.pyproject, "x86_64")

    def test_bootstrap_requires_local_transitive_dependency(self):
        self.packaging.unlink()
        with self.assertRaisesRegex(ValueError, "x86_64.*wheel-1.0.*packaging>=24.0"):
            validate_wheels(self.index, self.pyproject, "x86_64")
        wheel(self.index, "packaging", "23.0")
        with self.assertRaisesRegex(ValueError, "packaging-23.0.*packaging>=24.0"):
            validate_wheels(self.index, self.pyproject, "x86_64")

    def test_windows_marker_uses_target_architecture(self):
        wheel(self.index, "setuptools", requires=['only-amd; platform_machine == "AMD64"'])
        with self.assertRaisesRegex(ValueError, "x86_64.*setuptools.*only-amd"):
            validate_wheels(self.index, self.pyproject, "x86_64")

    def test_wrong_abi_and_mixed_platform_are_rejected_even_with_valid_dependencies(self):
        for tag in ("cp312-cp312-win_amd64", "cp313-cp313-win_arm64"):
            with self.subTest(tag=tag):
                wrong = wheel(self.index, "unrelated", tag=tag)
                with self.assertRaisesRegex(ValueError, f"x86_64.*unrelated-1.0-{tag}"):
                    validate_wheels(self.index, self.pyproject, "x86_64")
                wrong.unlink()

    def test_relabelled_native_extension_fails_even_with_matching_wheel_tags(self):
        wheel(self.index, "numpy", "2.0", "cp313-cp313-win_amd64", binaries={"numpy/core.pyd": ARM64})
        with self.assertRaisesRegex(ValueError, "x86_64.*numpy-2.0.*core.pyd.*0xaa64"):
            validate_wheels(self.index, self.pyproject, "x86_64")

    def test_maafw_must_match_project_pin(self):
        self.pyproject.write_text('[project]\ndependencies = ["maafw==6.0.0"]\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "x86_64.*maafw-6.1.0rc1.*maafw==6.0.0"):
            validate_wheels(self.index, self.pyproject, "x86_64")
