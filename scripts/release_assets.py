"""生成 GitHub 下载表，检查待发布的附件集合与旧版 MFA 的选包顺序。"""

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

WINDOWS = {"x86_64": "Windows x64", "aarch64": "Windows ARM64"}
ANDROID = {"arm64": "Android ARM64", "x64": "Android x64"}


def windows_zip(tag: str, arch: str, gui: str) -> str:
    suffix = {"mfa": "MFAA", "mxu": "MXU"}[gui]
    return f"MaaStarResonance-win-{arch}-{tag}-{suffix}.zip"


def _apk(tag: str, arch: str) -> str:
    return f"MaaStarResonance-android-{arch}-{tag}.apk"


def _verify_checksum(path: Path, checksum: Path) -> None:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if checksum.read_text(encoding="utf-8").strip() != f"{digest}  {path.name}":
        raise ValueError(f"SHA-256 或文件名不匹配：{path}")


def collect_packages(tag: str, desktop: Path, assets: Path) -> None:
    # 源码版 MFA 工件是展开的目录，MXU 已在 Windows 上完成 ZIP 验包，不能重新压缩。
    for arch in WINDOWS:
        source = desktop / f"MaaStarResonance-win-{arch}"
        if not (source / "MFAAvalonia.exe").is_file() or not (source / "interface.json").is_file():
            raise ValueError(f"缺少 MFA 启动程序或项目文件：{source}")
        mfa = assets / windows_zip(tag, arch, "mfa")
        shutil.make_archive(str(mfa.with_suffix("")), "zip", root_dir=source)
        mxu = Path(windows_zip(tag, arch, "mxu"))
        package = desktop / mxu.stem / mxu
        _verify_checksum(package, package.with_suffix(".sha256"))
        package.replace(assets / mxu)
    for arch in ANDROID:
        apk = assets / _apk(tag, arch)
        _verify_checksum(apk, apk.with_suffix(".apk.sha256"))
    names = []
    for path in assets.iterdir():
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"附件为空或不是文件：{path}")
        names.append(path.name)
    check_assets(tag, names, draft=False)


def check_assets(tag: str, names: list[str], *, draft: bool) -> None:
    expected = {windows_zip(tag, arch, gui) for arch in WINDOWS for gui in ("mfa", "mxu")}
    expected.update(_apk(tag, arch) + ext for arch in ANDROID for ext in ("", ".sha256"))
    actual = set(names)
    if actual != expected or len(names) != len(expected):
        raise ValueError(f"附件集合不符或有重名：缺少 {expected - actual}，多出 {actual - expected}")
    if draft:
        # MFA 2.16.6 对文件名转小写后又查大写 MFA。同平台同架构的两个 ZIP 同分，取 API 首项。
        for arch in WINDOWS:
            if names.index(windows_zip(tag, arch, "mxu")) < names.index(windows_zip(tag, arch, "mfa")):
                raise ValueError(f"{arch} 旧版 MFA 会选中 MXU，请检查草稿附件顺序")


def download_table(tag: str, repository_url: str) -> str:
    base = f"{repository_url}/releases/download/{tag}"
    rows = ["", "## 下载哪个包", "", "| 系统 | 下载 |", "| --- | --- |"]
    for arch, label in WINDOWS.items():
        mfa = windows_zip(tag, arch, "mfa")
        mxu = windows_zip(tag, arch, "mxu")
        rows.append(f"| {label} | [MFA（推荐）]({base}/{mfa}) · [MXU]({base}/{mxu}) |")
    for arch, label in ANDROID.items():
        url = f"{base}/{_apk(tag, arch)}"
        rows.append(f"| {label} | [APK]({url}) · [SHA-256]({url}.sha256) |")
    rows.extend(["", "MXU 仅提供手动整包下载。请解压到新目录，不要覆盖原安装或将 MXU 包拖入 MFA 更新。"])
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--draft", action="store_true", help="从标准输入检查 GitHub REST Release 草稿")
    args = parser.parse_args()
    if args.draft:
        release = json.load(sys.stdin)
        if not release["draft"] or release["tag_name"] != args.tag:
            raise ValueError("必须检查本次 tag 的未发布草稿")
        for asset in release["assets"]:
            if asset["state"] != "uploaded" or not asset["size"]:
                raise ValueError(f"附件未上传完成：{asset['name']}")
        check_assets(args.tag, [asset["name"] for asset in release["assets"]], draft=True)
    else:
        collect_packages(args.tag, Path("desktop-artifacts"), Path("release-assets"))
        print(download_table(args.tag, f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"))


if __name__ == "__main__":
    main()
