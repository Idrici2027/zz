"""Generate a direct-dependency SPDX 2.3 SBOM from verified license metadata."""

from __future__ import annotations

import argparse
import configparser
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

COMPONENTS: tuple[dict[str, Any], ...] = (
    {
        "name": "CPython",
        "version": "3.12.3",
        "license": "PSF-2.0",
        "scope": "Android runtime interpreter, pinned as python3 and hostpython3",
        "source": "https://raw.githubusercontent.com/python/cpython/v3.12.3/LICENSE",
        "pin_kind": "runtime",
        "pin_names": ("python3", "hostpython3"),
    },
    {
        "name": "Kivy",
        "version": "2.3.1",
        "license": "MIT",
        "scope": "Android runtime UI dependency",
        "source": "https://raw.githubusercontent.com/kivy/kivy/2.3.1/LICENSE",
        "pin_kind": "runtime",
        "pin_names": ("kivy",),
    },
    {
        "name": "python-for-android",
        "version": "58d21141f17c889bf8585f5665921d72028f8831",
        "license": "MIT",
        "scope": "Android packaging toolchain; tracked local pip/venv patch applied by workflow",
        "source": "https://github.com/kivy/python-for-android/blob/58d21141f17c889bf8585f5665921d72028f8831/LICENSE",
        "pin_kind": "spec",
        "pin_names": ("p4a.commit",),
    },
    {
        "name": "Buildozer",
        "version": "1.5.0",
        "license": "MIT",
        "scope": "Build-time packaging tool",
        "source": "https://raw.githubusercontent.com/kivy/buildozer/1.5.0/LICENSE",
        "pin_kind": "build",
        "pin_names": ("buildozer",),
    },
    {
        "name": "Cython",
        "version": "3.3.2",
        "license": "Apache-2.0",
        "scope": "Build-time native recipe tool",
        "source": "https://raw.githubusercontent.com/cython/cython/3.3.2/LICENSE.txt",
        "pin_kind": "build",
        "pin_names": ("cython",),
    },
    {
        "name": "setuptools",
        "version": "84.2.1",
        "license": "MIT",
        "scope": "Build-time compatibility tool",
        "source": "https://pypi.org/project/setuptools/84.2.1/",
        "pin_kind": "build",
        "pin_names": ("setuptools",),
    },
    {
        "name": "Ruff",
        "version": "0.11.4",
        "license": "MIT",
        "scope": "Development and CI only; not bundled into the APK",
        "source": "https://raw.githubusercontent.com/astral-sh/ruff/0.11.4/LICENSE",
        "pin_kind": "dev",
        "pin_names": ("ruff",),
    },
    {
        "name": "Android SDK Platform",
        "version": "API 31",
        "license": "NOASSERTION",
        "scope": "Declared Android compile/target platform; minimum supported API is 27; build not yet verified",
        "source": "https://dl.google.com/android/repository/repository2-1.xml",
        "pin_kind": "api",
        "pin_names": ("android.api",),
    },
    {
        "name": "Android NDK",
        "version": "r28c (28.2.13676358)",
        "license": "NOASSERTION",
        "scope": "Declared native build toolchain; package-wide SPDX license not established",
        "source": "https://developer.android.com/ndk/downloads",
        "pin_kind": "ndk",
        "pin_names": ("android.ndk",),
    },
)


def _requirements(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", maxsplit=1)[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^;\s]+)", line)
        if not match:
            raise ValueError(f"Unpinned or unsupported requirement in {path.name}")
        values[match.group(1).lower().replace("_", "-")] = match.group(2)
    return values


def _build_spec(root: Path) -> configparser.ConfigParser:
    spec = configparser.ConfigParser(interpolation=None)
    spec_path = root / "buildozer.spec"
    if not spec_path.is_file():
        raise ValueError("buildozer.spec is required to validate the SBOM pins")
    spec.read(spec_path, encoding="utf-8")
    return spec


def validate_pins(root: Path) -> None:
    """Fail closed if declared input pins drift from the license inventory."""
    build = _requirements(root / "requirements-build.txt")
    dev = _requirements(root / "requirements-dev.txt")
    spec = _build_spec(root)
    app = spec["app"] if spec.has_section("app") else {}
    runtime: dict[str, str] = {}
    for requirement in app.get("requirements", "").split(","):
        match = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)==([^;\s]+)\s*", requirement)
        if match:
            runtime[match.group(1).lower().replace("_", "-")] = match.group(2)
    app_values = {key.lower(): value.strip() for key, value in app.items()}

    for component in COMPONENTS:
        kind = component["pin_kind"]
        names = component["pin_names"]
        expected = component["version"]
        if kind == "runtime":
            actuals = [runtime.get(name.replace("_", "-")) for name in names]
            if any(value != expected for value in actuals):
                raise ValueError(f"Runtime pin mismatch for {component['name']}: {actuals}")
        elif kind in {"build", "dev"}:
            pins = build if kind == "build" else dev
            actuals = [pins.get(name) for name in names]
            if any(value != expected for value in actuals):
                raise ValueError(f"{kind} pin mismatch for {component['name']}: {actuals}")
        elif kind == "spec":
            actuals = [app_values.get(name) for name in names]
            if any(value != expected for value in actuals):
                raise ValueError(f"Buildozer spec pin mismatch for {component['name']}: {actuals}")
        elif kind == "api":
            expected_api = expected.split()[1]
            if app_values.get("android.api") != expected_api:
                raise ValueError("Android SDK compile/target API pin mismatch")
        elif kind == "ndk":
            if app_values.get("android.ndk", "").lower() != "28c":
                raise ValueError("Android NDK pin mismatch")


def _spdx_id(name: str) -> str:
    token = re.sub(r"[^A-Za-z0-9.-]+", "-", name).strip("-")
    return f"SPDXRef-Package-{token}"


def build_sbom(root: Path, created: str | None = None) -> dict[str, Any]:
    validate_pins(root)
    timestamp = created or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )
    date = timestamp[:10]
    packages: list[dict[str, Any]] = []
    relationships: list[dict[str, str]] = []
    for component in COMPONENTS:
        package_id = _spdx_id(component["name"])
        packages.append(
            {
                "name": component["name"],
                "SPDXID": package_id,
                "versionInfo": component["version"],
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": component["license"],
                "copyrightText": "NOASSERTION",
                "sourceInfo": (
                    f"Scope: {component['scope']}. Official license evidence: {component['source']}. "
                    "Package-level/direct-dependency record only; does not enumerate transitive, bundled, "
                    "generated, or native APK components."
                ),
            }
        )
        relationships.append(
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": package_id,
            }
        )
    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "AGENT Z declared direct dependencies (incomplete; no APK built)",
        "documentNamespace": f"https://spdx.org/spdxdocs/agent-z-direct-dependencies-{date}",
        "creationInfo": {
            "created": timestamp,
            "creators": ["Tool: AGENT-Z direct SBOM generator"],
        },
        "comment": (
            "Direct declared dependency and toolchain inventory only. Not an APK SBOM: the APK has not been built, "
            "so transitive/native packaged components and their licenses are not enumerated. NOASSERTION is used "
            "where no single package-wide SPDX expression was established."
        ),
        "packages": packages,
        "relationships": relationships,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "docs" / "direct-dependencies.spdx.json",
    )
    parser.add_argument(
        "--created", help="Optional ISO-8601 UTC timestamp for deterministic regeneration."
    )
    args = parser.parse_args()
    try:
        payload = json.dumps(build_sbom(args.root, args.created), indent=2, sort_keys=True) + "\n"
    except (OSError, ValueError) as error:
        print(f"SBOM generation failed: {error}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload, encoding="utf-8")
    print(f"Wrote direct-dependency SBOM with {len(COMPONENTS)} components to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
