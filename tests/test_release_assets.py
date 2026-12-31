"""离线验证同一 Release 的下载链接、旧 MFA 同分选包和公开前的草稿检查。"""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.release_assets import check_assets, collect_packages, download_table

TAG = "v1.2.3-beta.1"
REPO = "https://github.com/AsterleedsGuild0/MaaStarResonance"
ARCHES = ("x86_64", "aarch64")
MFA = [f"MaaStarResonance-win-{arch}-{TAG}-MFAA.zip" for arch in ARCHES]
MXU = [f"MaaStarResonance-win-{arch}-{TAG}-MXU.zip" for arch in ARCHES]
ANDROID = [f"MaaStarResonance-android-{arch}-{TAG}.apk{ext}" for arch in ("arm64", "x64") for ext in ("", ".sha256")]
ASSETS = MFA + ANDROID + MXU


class ReleaseAssetsTest(unittest.TestCase):
    def test_collect_keeps_mxu_and_apk_intact_and_only_publishes_installers_and_apk_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            desktop = Path(root) / "desktop-artifacts"
            assets = Path(root) / "release-assets"
            assets.mkdir()
            for arch, name in zip(ARCHES, MXU, strict=True):
                source = desktop / f"MaaStarResonance-win-{arch}"
                source.mkdir(parents=True)
                (source / "MFAAvalonia.exe").write_bytes(arch.encode())
                (source / "interface.json").write_text("{}")
                mxu = desktop / Path(name).stem / name
                mxu.parent.mkdir()
                with ZipFile(mxu, "w") as archive:
                    archive.writestr("mxu.exe", arch)
                mxu.with_suffix(".json").write_text("{}")
                digest = hashlib.sha256(mxu.read_bytes()).hexdigest()
                mxu.with_suffix(".sha256").write_text(f"{digest}  {name}\n")
            for name in ANDROID[::2]:
                (assets / name).write_bytes(name.encode())
                digest = hashlib.sha256(name.encode()).hexdigest()
                (assets / f"{name}.sha256").write_text(f"{digest}  {name}\n")
            collect_packages(TAG, desktop, assets)
            self.assertCountEqual([p.name for p in assets.iterdir()], ASSETS)
            for arch, mfa, mxu in zip(ARCHES, MFA, MXU, strict=True):
                with ZipFile(assets / mfa) as archive:
                    self.assertEqual(archive.read("MFAAvalonia.exe"), arch.encode())
                with ZipFile(assets / mxu) as archive:
                    self.assertEqual(archive.read("mxu.exe"), arch.encode())
            for name in ANDROID[::2]:
                self.assertEqual((assets / name).read_bytes(), name.encode())

    def test_corrupt_mxu_cannot_be_published(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            desktop = Path(root) / "desktop-artifacts"
            assets = Path(root) / "release-assets"
            assets.mkdir()
            source = desktop / "MaaStarResonance-win-x86_64"
            source.mkdir(parents=True)
            (source / "MFAAvalonia.exe").write_bytes(b"mfa")
            (source / "interface.json").write_text("{}")
            mxu = desktop / Path(MXU[0]).stem / MXU[0]
            mxu.parent.mkdir()
            mxu.write_bytes(b"corrupt")
            mxu.with_suffix(".sha256").write_text(f"{hashlib.sha256(b'original').hexdigest()}  {mxu.name}\n")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                collect_packages(TAG, desktop, assets)
            self.assertFalse((assets / mxu.name).exists())

    def test_downloads_match_all_assets_for_exact_tag(self) -> None:
        table = download_table(TAG, REPO)
        urls = re.findall(r"\]\(([^)]+)\)", table)
        self.assertCountEqual(urls, [f"{REPO}/releases/download/{TAG}/{n}" for n in ASSETS])
        for arch, name in zip(ARCHES, MFA, strict=True):
            line = next(row for row in table.splitlines() if f"win-{arch}-" in row)
            self.assertIn(f"[MFA（推荐）]({REPO}/releases/download/{TAG}/{name})", line)
            self.assertIn(f"win-{arch}-{TAG}-MXU.zip", line)

    def test_legacy_mfa_selects_first_matching_windows_zip(self) -> None:
        # 2.16.6 的最高分是完全匹配的 win-<arch>。本项目两个 ZIP 同分，其他平台和架构分数更低。
        for names in (ASSETS, sorted(ASSETS), ANDROID + MFA[::-1] + MXU):
            check_assets(TAG, names, draft=True)
            for arch, mfa in zip(ARCHES, MFA, strict=True):
                self.assertEqual(next(n for n in names if f"win-{arch}-" in n.lower()), mfa)
        for i, arch in enumerate(ARCHES):
            names = ASSETS.copy()
            mxu_index = names.index(MXU[i])
            names[i], names[mxu_index] = MXU[i], MFA[i]
            with self.subTest(arch=arch), self.assertRaisesRegex(ValueError, arch):
                check_assets(TAG, names, draft=True)

    def test_incomplete_mixed_or_duplicate_assets_block_publication(self) -> None:
        for name in ASSETS:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check_assets(TAG, [n for n in ASSETS if n != name], draft=False)
        for extra in (MFA[0], f"preview-mxu-win-x86_64-{TAG}.zip", MFA[0].replace("-MFAA", ""), "wheels-win-x64.zip"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check_assets(TAG, [*ASSETS, extra], draft=True)
        with self.assertRaises(ValueError):
            check_assets("v1.2.3", ASSETS, draft=True)

    def test_only_complete_draft_for_this_tag_passes(self) -> None:
        assets = [{"name": name, "state": "uploaded", "size": 1024} for name in ASSETS]
        draft = {"draft": True, "tag_name": TAG, "assets": assets}
        for change in (
            {},
            {"draft": False},
            {"tag_name": "v1.2.3"},
            {"assets": [dict(assets[0], state="starter"), *assets[1:]]},
            {"assets": [dict(assets[0], size=0), *assets[1:]]},
            {"assets": assets[::-1]},
        ):
            with self.subTest(change=change):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve().parents[1] / "scripts/release_assets.py"),
                        TAG,
                        "--draft",
                    ],
                    input=json.dumps(draft | change).encode(),
                    capture_output=True,
                )
                self.assertEqual(result.returncode == 0, not change, result.stderr)
