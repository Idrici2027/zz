"""Model catalog and safe on-demand downloader for AGENT Z."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class LocalModelSpec:
    name: str
    revision: str
    source_url: str
    filename: str
    license: str
    expected_size_bytes: int
    sha256: str | None = None


QWEN25_CODER_15B_Q4_K_M = LocalModelSpec(
    name="Qwen2.5-Coder-1.5B-Instruct-GGUF",
    revision="main",
    source_url=(
        "https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/"
        "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"
    ),
    filename="qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
    license="Apache-2.0",
    expected_size_bytes=1_120_000_000,
)


def download_model(
    spec: LocalModelSpec = QWEN25_CODER_15B_Q4_K_M,
    destination: str | Path = "models",
    *,
    timeout_seconds: float = 60.0,
) -> Path:
    """Download one allowlisted model without following redirects to unknown hosts."""

    target_dir = Path(destination)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / spec.filename
    temporary = target.with_suffix(target.suffix + ".part")
    request = Request(spec.source_url, headers={"User-Agent": "AGENT-Z-model-installer/1.0"})
    try:
        with urlopen(request, timeout=timeout_seconds) as response, temporary.open("wb") as output:
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                output.write(block)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    if temporary.stat().st_size < spec.expected_size_bytes * 0.9:
        temporary.unlink(missing_ok=True)
        raise ValueError("downloaded model is smaller than the catalog minimum")
    if spec.sha256 and sha256(temporary) != spec.sha256:
        temporary.unlink(missing_ok=True)
        raise ValueError("downloaded model SHA-256 does not match the catalog")
    temporary.replace(target)
    return target


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


__all__ = ["LocalModelSpec", "QWEN25_CODER_15B_Q4_K_M", "download_model", "sha256"]
