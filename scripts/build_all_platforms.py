#!/usr/bin/env python3
"""按目标下载官方 SDK 和一个桌面客户端，在独立工作目录装配并打包。

省略 --gui 默认 MFA；显式选择客户端时生成 preview 测试包，另加 --release 使用发行文件名。例如：
    python scripts/build_all_platforms.py --only-os win --only-arch x86_64 --gui mxu
    python scripts/build_all_platforms.py --tag v1.2.3 --only-os win --skip-deps
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Sequence
from urllib import request
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RELEASES_DIR = REPO_ROOT / "releases"
PLATFORM_MATRIX = [(system, arch) for system in ("win", "macos", "linux") for arch in ("aarch64", "x86_64")]
DEFAULT_VERSIONS = {"MaaFramework": "v6.1.0-rc.1", "MFAAvalonia": "v2.17.0", "MXU": "v2.13.1"}
# GitHub Release 公开的资产摘要。固定 Windows 基线可在没有 API 访问权限时校验离线缓存。
WINDOWS_SHA256 = {
    "MAA-win-x86_64-v6.1.0-rc.1.zip": "c42a40e28952b7634bc56bbbb4f584e9857d4c416aa2b311f4a63663d65424dd",
    "MAA-win-aarch64-v6.1.0-rc.1.zip": "a79bfe3fec84ea7a4bb3440293bba9c271c8fe4f4b31c949ad7f7fa9315b53f8",
    "MFAAvalonia-v2.17.0-win-x64.zip": "44a25eac169811e9c0c314e7e56a9ea4ab8305adb857acdc3e2373229f6b7725",
    "MFAAvalonia-v2.17.0-win-arm64.zip": "2fbda63498d9036b62e90a29f07ec51bbcb61a0afbd7c575d73f47662d4cf2d7",
    "MXU-win-x86_64-v2.13.1.zip": "c407c2336f4cab44cf0c681a0d99ef6dc2fc3b80cabb6c98a4b01f8f369bc980",
    "MXU-win-aarch64-v2.13.1.zip": "a6d139cf3fd9d05345cf0051c1b057bddd30edf6ab5a0848577d2b0f838e239c",
}


def git_short_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def api_get_json(url: str, token: str | None) -> dict:
    headers = {"User-Agent": "local-builder"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with request.urlopen(request.Request(url, headers=headers), timeout=60) as resp:
        return json.load(resp)


def compute_tag(explicit_tag: str | None, token: str | None, offline: bool) -> str:
    if explicit_tag:
        return explicit_tag
    try:
        tag = subprocess.check_output(["git", "describe", "--tags", "--match", "v*"], cwd=REPO_ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        tag = "v0.0.0"
        if not offline:
            try:
                url = "https://api.github.com/repos/AsterleedsGuild0/MaaStarResonance/releases/latest"
                tag = api_get_json(url, token)["tag_name"]
            except (OSError, ValueError, KeyError):
                print(f"[WARN] 无法获取项目版本，使用 {tag} 生成临时标记")
    today = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%y%m%d%H%M")
    return f"{tag}-{today}-{git_short_sha()}"


def validate_tag(tag: str) -> None:
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]*", tag) or tag.endswith("."):
        raise ValueError(f"不能用作构建目录或附件版本的标签: {tag!r}")


def sha256_of(file_path: Path) -> str:
    with file_path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def asset_name(repo: str, version: str, system: str, arch: str) -> str:
    from scripts.install import mfa_rid

    if repo == "MFAAvalonia":
        extension = "zip" if system == "win" else "tar.gz"
        return f"MFAAvalonia-{version}-{mfa_rid(system, arch)}.{extension}"
    prefix = "MAA" if repo == "MaaFramework" else "MXU"
    return f"{prefix}-{system}-{arch}-{version}.zip"


def expected_sha256(repo: str, version: str, name: str, token: str | None) -> str | None:
    if name in WINDOWS_SHA256:
        return WINDOWS_SHA256[name]
    release = api_get_json(f"https://api.github.com/repos/MaaXYZ/{repo}/releases/tags/{version}", token)
    if release.get("tag_name") != version:
        raise ValueError(f"MaaXYZ/{repo} 版本不符: 需要 {version}, 实际 {release.get('tag_name')}")
    asset = next((a for a in release["assets"] if a["name"] == name), None)
    if asset is None:
        raise FileNotFoundError(f"MaaXYZ/{repo} {version} 缺少官方附件: {name}")
    digest = asset.get("digest")
    # GitHub 早期的 MFA / SDK 附件没有公开摘要，仍允许按指定版本装配。
    if not digest and repo != "MXU":
        return None
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest):
        raise ValueError(f"{name} 缺少有效的官方 SHA256 摘要")
    return digest[7:].lower()


def fetch_archive(repo: str, version: str, name: str, token: str | None, skip_deps: bool) -> tuple[Path, str]:
    archive = RELEASES_DIR / "submodules" / repo / version / name
    if skip_deps and not archive.is_file():
        raise FileNotFoundError(f"--skip-deps 缺少缓存: {archive}")
    expected = WINDOWS_SHA256.get(name) if skip_deps else expected_sha256(repo, version, name, token)
    if repo == "MXU" and not expected:
        raise ValueError(f"{name} 没有内置 SHA256，请去掉 --skip-deps 以查询官方摘要")

    def verify(path: Path) -> str:
        actual = sha256_of(path)
        if expected and actual != expected:
            raise ValueError(f"{name} SHA256 不匹配: 需要 {expected}, 实际 {actual}")
        print(f"{name} SHA256: {actual}")
        return actual

    if archive.is_file():
        return archive, verify(archive)

    url = f"https://github.com/MaaXYZ/{repo}/releases/download/{version}/{name}"
    print(f"下载: {url}")
    archive.parent.mkdir(parents=True, exist_ok=True)
    # 公共下载可能跨域重定向，不向附件服务器转发 GitHub API 令牌。
    with request.urlopen(url, timeout=600) as resp:
        out = tempfile.NamedTemporaryFile(dir=archive.parent, suffix=".part", delete=False)
        pending = Path(out.name)
        try:
            with out:
                shutil.copyfileobj(resp, out)
            digest = verify(pending)
            pending.replace(archive)
        finally:
            pending.unlink(missing_ok=True)
    return archive, digest


def build_one(
    system: str,
    arch: str,
    tag: str,
    versions: dict[str, str],
    token: str | None,
    args: argparse.Namespace,
) -> dict:
    from scripts import install

    gui = args.gui or "mfa"
    target = f"{system}-{arch}"
    print(f"\n=== 构建 {gui} {target} {tag} ===")
    staging = RELEASES_DIR / ".build" / tag / f"staging-{gui}-{target}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    out = RELEASES_DIR / tag
    out.mkdir(exist_ok=True)
    if args.gui and not args.release:
        archive = out / f"preview-{gui}-{target}-{tag}.zip"
    elif system == "win":
        from scripts.release_assets import windows_zip

        archive = out / windows_zip(tag, arch, gui)
    else:
        archive = out / f"MaaStarResonance-{target}-{tag}.zip"
    archive.unlink(missing_ok=True)
    if args.gui:
        archive.with_suffix(".json").unlink(missing_ok=True)
        archive.with_suffix(".sha256").unlink(missing_ok=True)
    sources = {}
    try:
        for repo, version in versions.items():
            name = asset_name(repo, version, system, arch)
            path, digest = fetch_archive(repo, version, name, token, args.skip_deps)
            sources[repo] = {"tag": version, "file": name, "sha256": digest}
            destination = staging / ("deps" if repo == "MaaFramework" else gui.upper())
            if name.endswith(".tar.gz"):
                shutil.unpack_archive(path, destination, filter="data")
            else:
                shutil.unpack_archive(path, destination)

        install.assemble(tag, system, arch, gui, staging)
        # 归档完成前不使用最终文件名，失败时也不会将上次的包当成本次产物。
        pending = Path(shutil.make_archive(str(staging / "package"), "zip", root_dir=staging / "install"))
        digest = sha256_of(pending)
        pending.replace(archive)
        print(f"产物: {archive}")
        return {"file": archive.name, "sha256": digest, "os": system, "arch": arch, "upstream": sources}
    finally:
        if not args.keep_staging:
            shutil.rmtree(staging)


def write_release_metadata(tag: str, gui: str | None, versions: dict[str, str], artifacts: list[dict]) -> None:
    out = RELEASES_DIR / tag
    if gui:
        archive = out / artifacts[0]["file"]
        sums = archive.with_suffix(".sha256")
        metadata = archive.with_suffix(".json")
    else:
        sums = out / "SHA256SUMS.txt"
        metadata = out / "release.json"
    sums.write_text("".join(f"{a['sha256']}  {a['file']}\n" for a in artifacts), encoding="utf-8")
    meta = {
        "tag": tag,
        "gui": gui or "mfa",
        "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "git": {"short_sha": git_short_sha()},
        "artifacts": artifacts,
        "upstream": {repo: {"tag": version} for repo, version in versions.items()},
    }
    metadata.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_github_token_from_config() -> str | None:
    cfg_path = REPO_ROOT / "scripts" / "config.toml"
    if not cfg_path.is_file():
        return None
    try:
        token = tomllib.loads(cfg_path.read_text(encoding="utf-8")).get("github_token")
        if isinstance(token, str) and token.strip():
            return token.strip()
    except (OSError, ValueError):
        print("[WARN] 无法读取 scripts/config.toml，继续使用命令行或环境变量")
    return None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="在本机装配并打包多平台产物")
    ap.add_argument("--tag", help="版本标签，如 v1.2.3；若省略，将自动生成临时标记")
    ap.add_argument("--gui", choices=("mfa", "mxu"), help="显式选择客户端生成测试包；省略默认 MFA")
    ap.add_argument("--release", action="store_true", help="使用发行包名而非 preview 前缀，不上传")
    ap.add_argument(
        "--maafw-version", help=f"MaaFramework 标签，默认 {DEFAULT_VERSIONS['MaaFramework']}（MAAFW_VERSION）"
    )
    ap.add_argument("--mfaa-version", help=f"MFAAvalonia 标签，默认 {DEFAULT_VERSIONS['MFAAvalonia']}（MFAA_VERSION）")
    ap.add_argument("--mxu-version", help=f"MXU 标签，默认 {DEFAULT_VERSIONS['MXU']}（MXU_VERSION）")
    ap.add_argument("--skip-deps", action="store_true", help="离线使用缓存附件；MXU 仅支持内置摘要版本")
    ap.add_argument("--keep-archives", action="store_true", help="保留下载的压缩包（默认已缓存）")
    ap.add_argument("--keep-staging", action="store_true", help="保留 staging 工作目录")
    ap.add_argument("--github-token", dest="token", help="可选 GitHub Token（提升 API 速率限制）")
    ap.add_argument("--only-os", help="仅构建指定 OS，逗号分隔，例如 win,linux；MXU 默认仅 win")
    ap.add_argument("--only-arch", help="仅构建指定架构，逗号分隔，例如 x86_64,aarch64")
    ap.add_argument("--exclude", help="排除的 <os>:<arch>，逗号分隔，例如 win:x86_64")
    return ap.parse_args(argv)


def filter_matrix(args: argparse.Namespace) -> list[tuple[str, str]]:
    systems = {os_name for os_name, _ in PLATFORM_MATRIX}
    arches = {arch for _, arch in PLATFORM_MATRIX}
    selected_os = {s.strip() for s in args.only_os.split(",")} if args.only_os else systems
    selected_arch = {s.strip() for s in args.only_arch.split(",")} if args.only_arch else arches
    if args.gui == "mxu":
        if args.only_os and selected_os != {"win"}:
            raise ValueError("MXU 仅支持 Windows (--only-os win)")
        selected_os = {"win"}
    if not selected_os <= systems or not selected_arch <= arches:
        raise ValueError(f"不支持的目标: {args.only_os} {args.only_arch}")
    excluded = {s.strip() for s in args.exclude.split(",")} if args.exclude else set()
    matrix = [
        (system, arch)
        for system, arch in PLATFORM_MATRIX
        if system in selected_os and arch in selected_arch and f"{system}:{arch}" not in excluded
    ]
    if not matrix:
        raise ValueError("没有需要构建的目标")
    return matrix


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    matrix = filter_matrix(args)
    token = None if args.skip_deps else load_github_token_from_config() or args.token or os.environ.get("GITHUB_TOKEN")
    tag = compute_tag(args.tag, token, args.skip_deps)
    versions = {
        "MaaFramework": args.maafw_version or os.environ.get("MAAFW_VERSION") or DEFAULT_VERSIONS["MaaFramework"]
    }
    if args.gui == "mxu":
        versions["MXU"] = args.mxu_version or os.environ.get("MXU_VERSION") or DEFAULT_VERSIONS["MXU"]
    else:
        versions["MFAAvalonia"] = args.mfaa_version or os.environ.get("MFAA_VERSION") or DEFAULT_VERSIONS["MFAAvalonia"]
    for label in (tag, *versions.values()):
        validate_tag(label)
    if not args.gui:
        for name in ("SHA256SUMS.txt", "release.json"):
            (RELEASES_DIR / tag / name).unlink(missing_ok=True)
    artifacts = []
    for system, arch in matrix:
        artifact = build_one(system, arch, tag, versions, token, args)
        if args.gui:
            write_release_metadata(tag, args.gui, versions, [artifact])
        else:
            artifacts.append(artifact)
    if artifacts:
        write_release_metadata(tag, None, versions, artifacts)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, shutil.ReadError) as exc:
        sys.exit(f"[ERROR] {exc}")
