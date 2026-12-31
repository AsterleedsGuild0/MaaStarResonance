"""以微型上游 ZIP 验证客户端装配，不联网、不读取开发机配置或启动 GUI。"""

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts import build_all_platforms as build, install

TAG = "v1.2.3-preview"
SDK = {
    f"bin/{name}.dll": b"sdk"
    for name in (
        "MaaFramework",
        "MaaToolkit",
        "MaaAgentClient",
        "MaaAdbControlUnit",
        "MaaControlUnit",
        "MaaUtils",
        "onnxruntime_maa",
        "fastdeploy_ppocr_maa",
        "opencv_world4_maa",
        "plugins/MaaPluginDemo",
    )
}
SDK.update(
    {
        "share/MaaAgentBinary/maatouch/universal/maatouch": b"touch",
        "share/MaaAgentBinary/minitouch/x86_64/minitouch": b"x86_64",
        "share/MaaAgentBinary/minitouch/arm64-v8a/minitouch": b"arm64",
    }
)
MFA_X64_ARCHIVE = f"MFAAvalonia-{build.DEFAULT_VERSIONS['MFAAvalonia']}-win-x64.zip"
MFA = {
    "MFAAvalonia.exe": b"mfa",
    "MFAAvalonia.dll": b"assembly",
    "MFAAvalonia.deps.json": b"{}",
    "MFAAvalonia.runtimeconfig.json": b"{}",
}
MXU = {"mxu.exe": b"mxu", "README.md": b"upstream", "LICENSE": b"upstream", "mxu.pdb": b"debug"}


class DesktopPackagingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        subprocess.run(["git", "init", "--quiet"], cwd=self.root, check=True)
        self.write(".gitignore", ".env.local\n.venv/\nlocal-only.json\nassets/resource/base/model/ocr/\n")
        self.releases = self.root / "releases"
        self.out = self.releases / TAG
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, MAAFW_VERSION="", MFAA_VERSION="", MXU_VERSION=""))
        self.enterContext(patch.object(build, "RELEASES_DIR", self.releases))
        self.enterContext(patch.object(build, "load_github_token_from_config", side_effect=AssertionError("配置访问")))
        self.enterContext(patch.object(build.request, "urlopen", side_effect=AssertionError("网络访问")))
        self.enterContext(patch.object(build, "git_short_sha", return_value="abc1234"))
        self.enterContext(patch.dict(build.WINDOWS_SHA256))
        self.enterContext(
            patch.multiple(
                install, working_dir=self.root, install_path=self.root / "install", platform="win", arch="x86_64"
            )
        )
        # 只隔离独立的 Python 输入检查；组件装配和最终 ZIP 均经过正式入口。
        self.enterContext(patch.object(install, "install_embed_python"))
        self.enterContext(patch.object(install, "copy_python_wheels"))
        self.pi = {
            "agent": {"child_exec": "dev", "child_args": ["dev.py"]},
            "github": "https://github.com/org/repo",
            "mirrorchyan_rid": "production",
            "mirrorchyan_multiplatform": True,
            "contact": "CONTACT",
            "license": "LICENSE",
            "icon": "logo.ico",
        }
        self.write("assets/interface.json", "// JSONC\n" + json.dumps(self.pi))
        self.write("assets/resource/base/pipeline/test.json", "{}")
        self.write("agent/main.py", "def main():\n    # init_python_env()\n")
        for name in ("det.onnx", "rec.onnx", "keys.txt"):
            self.write(f"assets/MaaCommonAssets/OCR/ppocr_v5/zh_cn/{name}")
        for name in ("README.md", "LICENSE", "CONTACT", "assets/logo.ico", "agent/constant/data.json"):
            self.write(name)
        for path in (
            "agent/plugins/demo.py",
            "agent/__pycache__/a.pyc",
            "agent/app.log",
            "agent/.venv/Lib/private.py",
            "agent/.env.local",
            "agent/local-only.json",
            "assets/resource/base/local-only.json",
            "assets/config/local.json",
        ):
            self.write(path, "private")

    def write(self, name: str, content: str = "project") -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def cache(self, repo: str, name: str, files: dict[str, bytes], version: str | None = None) -> Path:
        archive = self.releases / "submodules" / repo / (version or build.DEFAULT_VERSIONS[repo]) / name
        archive.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive, "w") as z:
            for entry, data in files.items():
                z.writestr(entry, data)
        build.WINDOWS_SHA256[name] = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive

    def package(self, *extra: str, arch: str = "x86_64") -> None:
        build.main(["--tag", TAG, "--only-os", "win", "--only-arch", arch, "--skip-deps", "--keep-staging", *extra])

    def test_same_tag_independent_packages(self) -> None:
        self.cache("MaaFramework", "MAA-win-x86_64-v6.1.0-rc.1.zip", SDK)
        mfa = self.cache(
            "MFAAvalonia",
            MFA_X64_ARCHIVE,
            {**MFA, "runtimes/win-x64/native/MaaFramework.dll": b"old"},
        )
        self.package()
        mfa.unlink()  # MXU 不依赖 MFA；也不会清理 MFA 已产生的目录和摘要。
        mxu = self.cache("MXU", "MXU-win-x86_64-v2.13.1.zip", MXU)
        self.package("--gui", "mxu")
        for gui, filename in (
            ("mfa", f"MaaStarResonance-win-x86_64-{TAG}-MFAA.zip"),
            ("mxu", f"preview-mxu-win-x86_64-{TAG}.zip"),
        ):
            package = self.out / filename
            stage = self.releases / ".build" / TAG / f"staging-{gui}-win-x86_64"
            self.assertTrue((stage / "install/interface.json").is_file())
            digest = hashlib.sha256(package.read_bytes()).hexdigest()
            sums = self.out / "SHA256SUMS.txt" if gui == "mfa" else package.with_suffix(".sha256")
            metadata = self.out / "release.json" if gui == "mfa" else package.with_suffix(".json")
            self.assertEqual(sums.read_text().strip(), f"{digest}  {package.name}")
            meta = json.loads(metadata.read_text(encoding="utf-8"))
            self.assertEqual(meta["artifacts"][0]["sha256"], digest)
            self.assertEqual(set(meta["upstream"]), {"MaaFramework", "MXU" if gui == "mxu" else "MFAAvalonia"})
            with ZipFile(package) as z:
                pi = json.loads(z.read("interface.json"))
                self.assertEqual(pi["version"], TAG)
                self.assertEqual(pi["agent"], {"child_exec": "python/python.exe", "child_args": ["agent/main.py"]})
                for key in ("contact", "license", "icon"):
                    self.assertEqual(z.read(pi[key]), b"project")
                self.assertEqual(z.read("README.md"), b"project")
                self.assertEqual(z.read("agent/constant/data.json"), b"project")
                self.assertEqual(z.read("resource/base/pipeline/test.json"), b"{}")
                self.assertIn(b"    init_python_env()", z.read("agent/main.py"))
                self.assertEqual(z.read("resource/base/model/ocr/rec.onnx"), b"project")
                self.assertFalse(any(z.read(name) == b"private" for name in z.namelist()))
                if gui == "mfa":
                    self.assertEqual(z.read("MFAAvalonia.exe"), b"mfa")
                    self.assertNotIn("mxu.exe", z.namelist())
                    self.assertEqual(z.read("MaaFramework.dll"), b"sdk")
                    self.assertEqual(z.read("runtimes/win-x64/native/MaaFramework.dll"), b"sdk")
                    self.assertEqual(z.read("MaaAgentBinary/maatouch/universal/maatouch"), b"touch")
                    for key in ("github", "mirrorchyan_rid", "mirrorchyan_multiplatform"):
                        self.assertEqual(pi[key], self.pi[key])
                else:
                    self.assertEqual(z.read("mxu.exe"), b"mxu")
                    self.assertFalse({"mxu.pdb", "MFAAvalonia.exe", "MaaFramework.dll"}.intersection(z.namelist()))
                    self.assertEqual(z.read("maafw/MaaFramework.dll"), b"sdk")
                    self.assertEqual(z.read("maafw/plugins/MaaPluginDemo.dll"), b"sdk")
                    self.assertEqual(z.read("maafw/MaaAgentBinary/minitouch/arm64-v8a/minitouch"), b"arm64")
                    self.assertFalse({"github", "mirrorchyan_rid", "mirrorchyan_multiplatform"}.intersection(pi))
                    self.assertEqual(meta["artifacts"][0]["upstream"]["MXU"]["file"], mxu.name)
        self.assertIn("# init_python_env", (self.root / "agent/main.py").read_text())
        self.assertFalse((self.root / "assets/resource/base/model/ocr").exists())
        self.assertEqual((self.root / "assets/interface.json").read_text(), "// JSONC\n" + json.dumps(self.pi))

    def test_release_mxu_is_separate_from_preview_and_has_no_production_updates(self) -> None:
        for arch in ("x86_64", "aarch64"):
            with self.subTest(arch=arch):
                self.cache("MaaFramework", f"MAA-win-{arch}-v6.1.0-rc.1.zip", SDK)
                self.cache("MXU", f"MXU-win-{arch}-v2.13.1.zip", MXU)
                self.package("--gui", "mxu", arch=arch)
                self.package("--gui", "mxu", "--release", arch=arch)
                self.assertTrue((self.out / f"preview-mxu-win-{arch}-{TAG}.zip").is_file())
                package = self.out / f"MaaStarResonance-win-{arch}-{TAG}-MXU.zip"
                with ZipFile(package) as z:
                    pi = json.loads(z.read("interface.json"))
                    self.assertEqual(pi["version"], TAG)
                    self.assertFalse({"github", "mirrorchyan_rid", "mirrorchyan_multiplatform"}.intersection(pi))
                    self.assertEqual(z.read("mxu.exe"), b"mxu")
                digest = hashlib.sha256(package.read_bytes()).hexdigest()
                self.assertEqual(package.with_suffix(".sha256").read_text().strip(), f"{digest}  {package.name}")

    def test_offline_default_mfa_rejects_corrupt_cache(self) -> None:
        version = build.DEFAULT_VERSIONS["MFAAvalonia"]
        cache = self.releases / "submodules" / "MFAAvalonia" / version
        cache.mkdir(parents=True)
        for arch in ("x86_64", "aarch64"):
            with self.subTest(arch=arch):
                name = build.asset_name("MFAAvalonia", version, "win", arch)
                (cache / name).write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "SHA256"):
                    build.fetch_archive("MFAAvalonia", version, name, None, True)

    def test_arm64_mfa_version_override(self) -> None:
        self.cache("MaaFramework", "MAA-win-aarch64-v6.1.0-rc.1.zip", SDK)
        self.cache("MFAAvalonia", "MFAAvalonia-v2.16.0-win-arm64.zip", {**MFA, "MFAAvalonia.exe": b"arm64"}, "v2.16.0")
        self.package("--gui", "mfa", "--mfaa-version", "v2.16.0", arch="aarch64")
        with ZipFile(self.out / f"preview-mfa-win-aarch64-{TAG}.zip") as z:
            self.assertEqual(z.read("MFAAvalonia.exe"), b"arm64")
            self.assertEqual(z.read("runtimes/win-arm64/native/MaaToolkit.dll"), b"sdk")

    def test_failed_rebuild_does_not_reuse_previous_archive(self) -> None:
        self.cache("MaaFramework", "MAA-win-aarch64-v6.1.0-rc.1.zip", SDK)
        archive = self.cache("MXU", "MXU-win-aarch64-v2.13.1.zip", MXU)
        self.package("--gui", "mxu", arch="aarch64")
        archive.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            self.package("--gui", "mxu", arch="aarch64")
        self.assertFalse(list(self.out.glob("preview-mxu-win-aarch64-*")))

    def test_missing_or_incomplete_inputs(self) -> None:
        self.cache("MaaFramework", "MAA-win-x86_64-v6.1.0-rc.1.zip", SDK)
        with self.assertRaisesRegex(FileNotFoundError, "MFAAvalonia"):
            self.package()
        self.cache("MXU", "MXU-win-x86_64-v2.13.1.zip", {"README.md": b"wrong"})
        with self.assertRaisesRegex(FileNotFoundError, "mxu.exe"):
            self.package("--gui", "mxu")
        self.cache("MXU", "MXU-win-x86_64-v2.13.1.zip", MXU)
        for missing in ("bin/MaaToolkit.dll", "share/MaaAgentBinary/maatouch/universal/maatouch"):
            sdk = SDK.copy()
            sdk.pop(missing)
            self.cache("MaaFramework", "MAA-win-x86_64-v6.1.0-rc.1.zip", sdk)
            with self.assertRaisesRegex(FileNotFoundError, Path(missing).name):
                self.package("--gui", "mxu")
        self.assertFalse(list(self.out.glob("*.zip")))

    def test_empty_and_partial_ocr_fall_back_to_a_complete_model(self) -> None:
        self.cache("MaaFramework", "MAA-win-x86_64-v6.1.0-rc.1.zip", SDK)
        self.cache("MXU", "MXU-win-x86_64-v2.13.1.zip", MXU)
        models = self.root / "assets/resource/base/model/ocr"
        models.mkdir(parents=True)
        names = ("det.onnx", "rec.onnx", "keys.txt")
        for available in (0, 1, 3):
            with self.subTest(available=available):
                for name in names[:available]:
                    (models / name).write_bytes(b"local")
                if available:
                    (models / "private.txt").write_bytes(b"private")
                self.package("--gui", "mxu")
                with ZipFile(self.out / f"preview-mxu-win-x86_64-{TAG}.zip") as z:
                    for name in names:
                        self.assertEqual(
                            z.read(f"resource/base/model/ocr/{name}"), b"local" if available == 3 else b"project"
                        )
                    self.assertNotIn("resource/base/model/ocr/private.txt", z.namelist())
                self.assertEqual(sum((models / name).exists() for name in names), available)

    def test_incomplete_mfa_publish_fails_before_installation(self) -> None:
        self.cache("MaaFramework", "MAA-win-x86_64-v6.1.0-rc.1.zip", SDK)
        for missing in MFA:
            with self.subTest(missing=missing):
                incomplete = MFA.copy()
                incomplete.pop(missing)
                self.cache("MFAAvalonia", MFA_X64_ARCHIVE, incomplete)
                with self.assertRaisesRegex(FileNotFoundError, missing):
                    self.package("--gui", "mfa")
                self.assertFalse(list(self.out.glob("*.zip")))

    def test_source_built_mfa_ci_copy_is_separate(self) -> None:
        for path, content in SDK.items():
            self.write(f"deps/{path}", content.decode())
        for path, content in MFA.items():
            self.write(f"MFA/{path}", content.decode())
        with patch.object(sys, "argv", ["install.py", TAG, "win", "x86_64"]):
            install.main()
        self.assertTrue((self.root / "install/MaaFramework.dll").is_file())
        self.assertFalse((self.root / "install/runtimes").exists())
        self.assertFalse((self.root / "install/MFAAvalonia.exe").exists())
        with self.assertRaisesRegex(FileExistsError, "非空"):
            install.assemble(TAG, "win", "x86_64", "mxu", self.root)

    def test_failed_mxu_download_is_not_cached(self) -> None:
        name = "MXU-win-x86_64-v2.14.0.zip"
        digest = hashlib.sha256(b"complete").hexdigest()
        release = {"tag_name": "v2.14.0", "assets": [{"name": name, "digest": f"sha256:{digest}"}]}
        with (
            patch.object(build, "api_get_json", return_value=release),
            patch.object(build.request, "urlopen", side_effect=[io.BytesIO(b"partial"), io.BytesIO(b"complete")]),
        ):
            with self.assertRaisesRegex(ValueError, "SHA256"):
                build.fetch_archive("MXU", "v2.14.0", name, None, False)
            self.assertFalse((self.releases / "submodules/MXU/v2.14.0" / name).exists())
            path, _ = build.fetch_archive("MXU", "v2.14.0", name, None, False)
            self.assertEqual(path.read_bytes(), b"complete")

    def test_invalid_target_and_unverified_override(self) -> None:
        with self.assertRaisesRegex(ValueError, "Windows"):
            build.main(["--gui", "mxu", "--only-os", "linux"])
        name = "MXU-win-x86_64-v2.14.0.zip"
        release = {"tag_name": "v2.14.0", "assets": [{"name": name}]}
        with patch.object(build, "api_get_json", return_value=release):
            with self.assertRaisesRegex(ValueError, "SHA256"):
                build.fetch_archive("MXU", "v2.14.0", name, None, False)


if __name__ == "__main__":
    unittest.main()
