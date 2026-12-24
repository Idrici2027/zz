"""Capture a reproducible, secret-free summary of the local Android build context."""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TRACKED_BUILD_INPUTS = (
    "buildozer.spec",
    "requirements-build.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    "tools/p4a-pip-venv.patch",
)
TOOL_COMMANDS = {
    "buildozer": ("buildozer", "--version"),
    "cython": ("cython", "--version"),
    "java": ("java", "-version"),
    "adb": ("adb", "version"),
}


def _first_line(text: str) -> str | None:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return None


def _tool_version(command: tuple[str, ...]) -> str | None:
    executable = shutil.which(command[0])
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, *command[1:]],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _first_line(result.stdout) or _first_line(result.stderr)


def _git(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _hash_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None
    return digest


def _android_build_settings(root: Path) -> dict[str, Any]:
    spec = configparser.ConfigParser()
    spec_path = root / "buildozer.spec"
    if not spec_path.is_file():
        return {"available": False}
    spec.read(spec_path, encoding="utf-8")
    app = spec["app"] if spec.has_section("app") else {}
    return {
        "available": True,
        "android_api": app.get("android.api"),
        "android_minapi": app.get("android.minapi"),
        "android_ndk": app.get("android.ndk"),
        "android_archs": app.get("android.archs"),
        "runtime_requirements": app.get("requirements"),
        "p4a_commit": app.get("p4a.commit"),
        "p4a_source_dir": app.get("p4a.source_dir"),
    }


def collect_snapshot(root: Path) -> dict[str, Any]:
    """Return build provenance without collecting environment variables or secrets."""
    root = root.resolve()
    input_hashes = {
        name: _hash_file(root / name) for name in TRACKED_BUILD_INPUTS if (root / name).is_file()
    }
    android_settings = _android_build_settings(root)
    configured_p4a_dir = android_settings.get("p4a_source_dir")
    if configured_p4a_dir:
        p4a_dir = Path(configured_p4a_dir).expanduser()
        if not p4a_dir.is_absolute():
            p4a_dir = root / p4a_dir
    else:
        p4a_dir = root / ".buildozer/android/platform/python-for-android"
    p4a_revision = _git(p4a_dir, "rev-parse", "HEAD") if p4a_dir.is_dir() else None
    return {
        "schema_version": 1,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git(root, "rev-parse", "HEAD"),
        "git_dirty": bool(_git(root, "status", "--porcelain")),
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "host": {"system": platform.system(), "machine": platform.machine()},
        "tools": {name: _tool_version(command) for name, command in TOOL_COMMANDS.items()},
        "android": android_settings,
        "p4a_checkout_commit": p4a_revision,
        "input_sha256": input_hashes,
        "secret_policy": "No environment variables, credentials, or file contents are collected.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Project directory (defaults to the repository root).",
    )
    parser.add_argument("--output", type=Path, help="Write JSON to this file instead of stdout.")
    args = parser.parse_args()
    payload = json.dumps(collect_snapshot(args.repo_root), indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
