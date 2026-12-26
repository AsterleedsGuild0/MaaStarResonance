"""用最小解压目录覆盖 Windows 双客户端的静态边界；不执行包内代码。"""

import contextlib
import io
import json
import platform
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import check_desktop_package as check


def pe(machine: int) -> bytes:
    return b"MZ" + bytes(58) + struct.pack("<I4sH", 64, b"PE\0\0", machine)


class DesktopPackageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "解压 目录"
        self.pi = {
            "interface_version": 2,
            "name": "MaaStarResonance",
            "controller": [{"name": "模拟器", "type": "Adb"}],
            "version": "v1.2.3-test",
            "agent": {"child_exec": "python/python.exe", "child_args": ["agent/main.py"]},
            "resource": [{"name": "国服", "path": ["./resource/base"]}],
            "task": [{"name": "钓鱼", "entry": "入口"}],
            "option": {"鱼竿": {}},
            "icon": "logo.ico",
            "license": "LICENSE",
            "contact": "CONTACT",
        }
        self.write("interface.json", json.dumps(self.pi))
        for name in ("README.md", "logo.ico", "LICENSE", "CONTACT", "agent/module_loader.py"):
            self.write(name)
        self.write("agent/__init__.py", "")
        for package in ("attach", "custom", "constant", "utils"):
            self.write(f"agent/{package}/__init__.py", "")
        self.write("agent/custom/fish.py", '@AgentServer.custom_action("Fish")\nclass Fish: pass')
        self.write("agent/main.py", "raise RuntimeError('do not import')\ndef main():\n    init_python_env()\n")
        self.write(
            "resource/base/pipeline/fish.json",
            '{// 测试 JSONC\n"入口":{"action":{"type":"Custom","param":{"custom_action":"Fish"}}}}',
        )
        self.write("resource/base/image/fish.png")
        for name in ("rec.onnx", "det.onnx", "keys.txt"):
            self.write(f"resource/base/model/ocr/{name}")

    def write(self, name, contents=b"data"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents.encode() if isinstance(contents, str) else contents)
        return path

    def gui(self, name, machine=0x8664, rid=None):
        sdk = "maafw/" if name == "mxu" else ""
        self.write("mxu.exe" if sdk else "MFAAvalonia.exe", pe(machine))
        if not sdk:
            for ext in ("dll", "deps.json"):
                self.write("MFAAvalonia." + ext)
            options = {}
            if rid:
                options = {"configProperties": {"STARTUP_HOOKS": "libloader"}}
                self.write("libloader.dll")
                self.write("libs/MFAAvalonia.Core.dll")
            else:
                self.write("MFAAvalonia.Core.dll")
            self.write("MFAAvalonia.runtimeconfig.json", json.dumps({"runtimeOptions": options}))
        self.write(sdk + "MaaAgentBinary/maatouch/universal/maatouch")
        for abi in ("x86", "x86_64", "armeabi", "armeabi-v7a", "arm64-v8a"):
            self.write(f"{sdk}MaaAgentBinary/minitouch/{abi}/minitouch")
        for prefix in [sdk] + ([f"runtimes/{rid}/native/"] if rid else []):
            for dll in (
                "MaaFramework",
                "MaaToolkit",
                "MaaAgentClient",
                "MaaUtils",
                "MaaAdbControlUnit",
                "MaaControlUnit",
                "opencv_world4_maa",
                "onnxruntime_maa",
                "fastdeploy_ppocr_maa",
            ):
                self.write(f"{prefix}{dll}.dll", pe(machine))

    def python_inputs(self):
        for name in ("python.exe", "python313.dll"):
            version = "FileVersion\x00\x003.13.7\x00".encode("utf-16le")
            self.write(f"python/{name}", pe(0x8664) + version)
        for name in (
            "python3.dll",
            "vcruntime140.dll",
            "_ctypes.pyd",
            "libffi-8.dll",
            "_socket.pyd",
            "select.pyd",
            "_ssl.pyd",
            "_hashlib.pyd",
            "libssl-3.dll",
            "libcrypto-3.dll",
        ):
            self.write(f"python/{name}", pe(0x8664))
        self.write("python/python313._pth", "python313.zip\n.\nimport site\n..\\agent\n")
        with zipfile.ZipFile(self.root / "python/python313.zip", "w") as archive:
            archive.writestr("encodings/__init__.pyc", b"data")
        self.write("pyproject.toml", '[project]\ndependencies=["maafw==6.1.0rc1"]')
        self.write(
            "deps/get-pip.py",
            "def start():\n"
            "    from pip._internal.cli.main import main\n"
            "    main(['install', 'pip'])\n"
            "if __name__ == '__main__':\n"
            "    start()\n",
        )
        wheels = self.root / "deps/wheels"
        wheels.mkdir()
        for name in ("maafw", "pip", "wheel", "setuptools"):
            version = "6.1.0rc1" if name == "maafw" else "1.0"
            tag = "py3-none-win_amd64" if name == "maafw" else "py3-none-any"
            with zipfile.ZipFile(wheels / f"{name}-{version}-{tag}.whl", "w") as archive:
                info = f"{name}-{version}.dist-info"
                raw_version = "v6.1.0-rc.1" if name == "maafw" else version
                archive.writestr(f"{info}/METADATA", f"Name: {name}\nVersion: {raw_version}\n")
                archive.writestr(f"{info}/WHEEL", f"Wheel-Version: 1.0\nTag: {tag}\n")
                if name == "maafw":
                    for dll in ("MaaAgentServer", "MaaFramework", "MaaToolkit", "MaaAgentClient"):
                        archive.writestr(f"maa/bin/{dll}.dll", pe(0x8664))
                record = f"{info}/RECORD"
                archive.writestr(record, "\n".join(f"{entry},," for entry in [*archive.namelist(), record]))

    def run_check(self, gui="mxu", arch="x86_64", runtime=False):
        args = [str(self.root), "--gui", gui, "--arch", arch]
        if runtime:
            args.append("--runtime")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = check.main(args)
        return status, output.getvalue()

    def test_static_only_does_not_import_agent_or_install(self):
        self.gui("mxu")
        self.python_inputs()
        before = {path: path.stat().st_mtime_ns for path in self.root.rglob("*")}
        status, output = self.run_check()
        self.assertEqual(status, 0, output)
        self.assertIn("[static] PASS", output)
        self.assertIn("[runtime] NOT RUN", output)
        self.assertEqual(before, {path: path.stat().st_mtime_ns for path in self.root.rglob("*")})
        (self.root / "deps/wheels/pip-1.0-py3-none-any.whl").unlink()
        status, output = self.run_check(runtime=True)
        self.assertNotEqual(status, 0)
        self.assertIn("pip", output)
        self.assertIn("[runtime] NOT RUN", output)

    def test_mfa_ci_flat_layout_and_prebuilt_rid_are_distinct(self):
        self.gui("mfa")
        self.python_inputs()
        status, output = self.run_check("mfa")
        self.assertEqual(status, 0, output)
        self.gui("mfa", rid="win-x64")
        self.write("runtimes/win-x64/native/MaaFramework.dll", pe(0xAA64))
        status, output = self.run_check("mfa")
        self.assertNotEqual(status, 0)
        self.assertIn("win-x64", output)
        self.assertIn("MaaFramework.dll", output)

    def test_mfa_startup_hook_and_managed_core_are_required(self):
        self.gui("mfa", rid="win-x64")
        for name in ("libloader.dll", "libs/MFAAvalonia.Core.dll"):
            with self.subTest(name=name):
                path = self.root / name
                path.unlink()
                with self.assertRaisesRegex(ValueError, path.name):
                    check._check_gui(self.root, "mfa", "x86_64")
                self.write(name)

    def test_rid_ocr_architecture_cannot_be_masked_by_root_sdk(self):
        self.gui("mfa", rid="win-x64")
        self.write("runtimes/win-x64/native/onnxruntime_maa.dll", pe(0xAA64))
        with self.assertRaisesRegex(ValueError, "onnxruntime_maa.dll"):
            check._check_gui(self.root, "mfa", "x86_64")

    def test_same_arch_old_agent_client_is_rejected(self):
        self.gui("mfa", rid="win-x64")
        self.python_inputs()
        old = self.write("runtimes/win-x64/native/MaaAgentClient.dll", pe(0x8664) + b"outdated")
        status, output = self.run_check("mfa", runtime=True)
        self.assertNotEqual(status, 0)
        self.assertIn(str(old), output)
        self.assertIn("[runtime] NOT RUN", output)

    def test_arm64_rid_is_required_even_with_root_sdk(self):
        self.gui("mfa", 0xAA64, "win-arm64")
        native = self.root / "runtimes/win-arm64/native"
        self.assertIn(native, check._check_gui(self.root, "mfa", "aarch64"))
        (native / "MaaToolkit.dll").unlink()
        with self.assertRaisesRegex(ValueError, "MaaToolkit.dll"):
            check._check_gui(self.root, "mfa", "aarch64")

    def test_missing_or_misplaced_inputs_report_paths(self):
        self.gui("mxu")
        for name in (
            "maafw/MaaAgentBinary/minitouch/x86_64/minitouch",
            "maafw/MaaAgentBinary/maatouch/universal/maatouch",
            "maafw/MaaAdbControlUnit.dll",
            "resource/base/model/ocr/rec.onnx",
            "CONTACT",
            "agent/module_loader.py",
            "mxu.exe",
        ):
            with self.subTest(name=name):
                path = self.root / name
                moved = path.rename(self.root / "misplaced")
                status, output = self.run_check()
                self.assertNotEqual(status, 0)
                self.assertIn(str(path), output)
                moved.rename(path)

    def test_mixed_clients_and_sideloaded_plugins_stop_before_initialization(self):
        self.gui("mxu")
        for name in ("MFAAvalonia.exe", "config/settings.json", "agent/plugins/extra/__init__.py"):
            with self.subTest(name=name):
                self.write(name)
                status, output = self.run_check(runtime=True)
                self.assertNotEqual(status, 0)
                self.assertIn(name.split("/")[0], output)
                self.assertIn("[runtime] NOT RUN", output)

    def test_development_agent_and_invalid_pi_are_not_launchable(self):
        for key, value in (
            ("agent", {"child_exec": "{PROJECT_DIR}/python/python.exe", "child_args": ["agent/main.py"]}),
            ("name", ""),
            ("controller", None),
            ("controller", [{"name": "桌面", "type": "Win32"}]),
            ("github", "https://example.org/release"),
            ("mirrorchyan_rid", "production"),
            ("resource", [{"path": ["../resource/base"]}]),
            ("task", [{"entry": "MissingNode"}]),
        ):
            with self.subTest(key=key):
                self.write("interface.json", json.dumps({**self.pi, key: value}))
                status, output = self.run_check()
                self.assertNotEqual(status, 0)
                self.assertIn("interface.json", output)

    def test_missing_callback_and_disabled_bootstrap_fail_static_checks(self):
        (self.root / "agent/custom/fish.py").unlink()
        status, output = self.run_check()
        self.assertNotEqual(status, 0)
        self.assertIn("Fish", output)
        self.write("agent/main.py", "def main():\n    # init_python_env()\n    return\n")
        with self.assertRaisesRegex(ValueError, "init_python_env"):
            check._check_agent(self.root, {})

    def test_accepts_official_metadata_spelling_but_not_another_release(self):
        with contextlib.redirect_stdout(io.StringIO()):
            check._verify_distribution(self.root, "v6.1.0-rc.1")
        for version in ("6.1.0rc2", "6.1.0"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "expected 6.1.0rc1"):
                check._verify_distribution(self.root, version)

    def test_wrong_native_version_or_python_library_cannot_pass_for_gui(self):
        gui = Path.cwd() / "maafw/MaaFramework.dll"
        python = Path.cwd() / "python/Lib/site-packages/maa/bin/MaaFramework.dll"
        with self.assertRaisesRegex(ValueError, "v5.12.3"):
            check._verify_native(gui, gui, "v5.12.3")
        with self.assertRaisesRegex(ValueError, "site-packages"):
            check._verify_native(python, gui, "v6.1.0-rc.1")

    def test_runtime_refuses_other_architecture(self):
        other = "aarch64" if platform.machine().lower() in ("amd64", "x86_64") else "x86_64"
        with self.assertRaisesRegex(ValueError, other):
            check._run_runtime(self.root, other, [], {})
