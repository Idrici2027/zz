"""Scan project text files for common accidental secret patterns.

This lightweight guard is not a complete secret-detection system.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

TEXT_SUFFIXES = {".cfg", ".ini", ".json", ".md", ".py", ".spec", ".toml", ".txt", ".yaml", ".yml"}
IGNORED_DIRS = {".buildozer", ".git", ".venv", "__pycache__", "venv"}
PLACEHOLDERS = {
    "example",
    "placeholder",
    "replace_me",
    "your_api_key",
    "your_password",
    "changeme",
    "dummy",
    "none",
    "null",
}
PATTERNS = (
    ("private-key-header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("cloud-api-token", re.compile(r"\bsk-[A-Za-z0-9-]{20,}\b")),
    (
        "github-token",
        re.compile(r"\bgh[psuro]_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    ),
    ("aws-access-key-id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "credential-assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|client[_-]?secret|password|passwd|access[_-]?token|private[_-]?key)"
            r"\b\s*[:=]\s*(['\"])(?P<value>[^'\"\r\n]{8,})\1"
        ),
    ),
)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str


def scan_text(text: str, path: str = "<memory>") -> list[Finding]:
    """Return locations/rule names only; never retain or return matched values."""
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in PATTERNS:
            for match in pattern.finditer(line):
                if rule == "credential-assignment":
                    value = match.group("value").strip().lower()
                    if value in PLACEHOLDERS:
                        continue
                findings.append(Finding(path=path, line=line_number, rule=rule))
                break
    return findings


def project_text_files(root: Path):
    """Yield supported text files without traversing build or VCS directories."""
    for path in root.rglob("*"):
        is_env_file = path.name == ".env" or path.name.startswith(".env.")
        if not path.is_file() or (path.suffix.lower() not in TEXT_SUFFIXES and not is_env_file):
            continue
        if any(part in IGNORED_DIRS for part in path.relative_to(root).parts):
            continue
        yield path


def scan_project(root: Path) -> list[Finding]:
    root = root.resolve()
    findings: list[Finding] = []
    for path in project_text_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        findings.extend(scan_text(text, path.relative_to(root).as_posix()))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    findings = scan_project(args.root)
    for finding in findings:
        print(f"{finding.path}:{finding.line}: possible {finding.rule}")
    if findings:
        print(
            f"Found {len(findings)} possible secret pattern(s); values were not printed.",
            file=sys.stderr,
        )
        return 1
    print("No configured secret patterns found (not a comprehensive guarantee).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
