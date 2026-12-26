# python scripts/download_wheels.py --platform win_amd64
# python scripts/download_wheels.py --platform win_arm64
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

if __package__:
    from .windows_python import BOOTSTRAP, PYTHON_VERSION, TARGETS, read_project_dependencies, validate_wheels
else:
    from windows_python import BOOTSTRAP, PYTHON_VERSION, TARGETS, read_project_dependencies, validate_wheels


def build_pip_command(
    dest: Path,
    packages: list[str],
    *,
    platform_tag: str | None,
    python_version: str | None,
    abi_tag: str | None,
    implementation: str | None,
) -> list[str]:
    command: list[str] = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "--dest",
        str(dest),
        "--only-binary",
        ":all:",
    ]
    if platform_tag:
        command.extend(["--platform", platform_tag])
    if python_version:
        command.extend(["--python-version", python_version])
    if abi_tag:
        command.extend(["--abi", abi_tag])
    if implementation:
        command.extend(["--implementation", implementation])
    command.extend(packages)
    return command


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download project wheels (including pip/setuptools/wheel) into resource/wheels."
    )
    parser.add_argument("--pyproject", default="pyproject.toml", type=Path)
    parser.add_argument("--dest", type=Path, help="Defaults to resource/wheels/<Windows target>.")
    parser.add_argument("--platform", dest="platform_tag")
    parser.add_argument("--python-version")
    parser.add_argument("--abi", dest="abi_tag")
    parser.add_argument("--implementation", default="cp")
    parser.add_argument(
        "--extra",
        action="append",
        default=[],
        help="Additional requirement specifiers to download.",
    )
    args = parser.parse_args()

    if not args.pyproject.is_file():
        parser.error(f"pyproject not found: {args.pyproject}")

    requirements = read_project_dependencies(args.pyproject)
    requirements.extend(BOOTSTRAP)
    requirements.extend(args.extra)
    arch = next((key for key, target in TARGETS.items() if target.platform == args.platform_tag), None)
    default_dest = Path("resource") / "wheels"
    if arch:
        if (
            args.python_version not in (None, "3.13", "313", PYTHON_VERSION)
            or args.abi_tag not in (None, "cp313")
            or args.implementation != "cp"
        ):
            parser.error(f"{arch} requires CPython {PYTHON_VERSION} (cp313)")
        args.python_version = PYTHON_VERSION
        args.abi_tag = "cp313"
        default_dest /= TARGETS[arch].wheel_dir
        # pip download 的 --platform 只决定 wheel 标签，loguru 的 marker 仍按宿主系统求值。
        if sys.platform != "win32":
            requirements.extend(["colorama", "win32-setctime"])
    dest = args.dest or default_dest
    dest.mkdir(parents=True, exist_ok=True)

    command = build_pip_command(
        dest=dest,
        packages=list(dict.fromkeys(requirements)),
        platform_tag=args.platform_tag,
        python_version=args.python_version,
        abi_tag=args.abi_tag,
        implementation=args.implementation,
    )

    print("Running:", " ".join(command))
    subprocess.check_call(command)
    if arch:
        validate_wheels(dest, args.pyproject, arch)


if __name__ == "__main__":
    main()
